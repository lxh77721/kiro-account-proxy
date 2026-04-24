"""Admin API handlers."""
import asyncio
import json
import uuid
import time
import httpx
from collections import deque
from pathlib import Path
from datetime import datetime
from dataclasses import asdict
from urllib.parse import urlsplit
from fastapi import Request, HTTPException, Query

from ..config import TOKEN_PATH, KIRO_API_URL
from ..core import state, Account, stats_manager, get_browsers_info, open_url, flow_monitor, get_account_usage
from ..credential import quota_manager, CredentialStatus, KiroCredentials, TokenRefresher
from ..auth import start_device_flow, poll_device_flow, cancel_device_flow, get_login_state, save_credentials_to_file
from ..auth import start_social_auth, exchange_social_auth_token, cancel_social_auth, get_social_auth_state
from ..auth.kiro_register_flow import (
    cancel_registration,
    get_registration_result,
    get_registration_status,
    set_registration_account_id,
    start_registration,
    verify_registration,
)
from ..http_client import get_httpx_verify_setting
from ..providers.kiro import KiroProvider


_registration_batches: dict[str, dict] = {}
_REGISTRATION_BATCH_LOG_LINES = 250
_REGISTRATION_BATCH_MAX_ATTEMPTS = 2
_REGISTRATION_BATCH_START_STAGGER_SECONDS = 1.0
_REGISTRATION_BATCH_RETRY_DELAY_SECONDS = 6.0
_REGISTRATION_BATCH_POLL_SECONDS = 2.0
_REGISTRATION_BATCH_MAX_TOTAL = 5000
_REGISTRATION_BATCH_MAX_CONCURRENCY = 100
_proxy_geo_cache: dict[str, dict] = {}


async def _probe_generate_response_with_credentials(credentials: dict, timeout: int = 20) -> tuple[int, str]:
    """Probe the actual Kiro chat endpoint for a raw credential payload."""
    creds = KiroCredentials.from_dict(credentials)
    if not creds.access_token:
        return 0, "Missing accessToken"

    provider = KiroProvider(credentials=creds)
    headers = provider.build_headers(creds.access_token)
    payload = provider.build_request(
        user_content="ping",
        model="claude-haiku-4.5",
        history=[],
    )

    async with httpx.AsyncClient(verify=get_httpx_verify_setting(), timeout=timeout) as client:
        resp = await client.post(KIRO_API_URL, headers=headers, json=payload)
        return resp.status_code, resp.text[:500]


async def _probe_generate_response_for_account(account: Account, timeout: int = 20) -> tuple[int, str, float]:
    """Probe the actual Kiro chat endpoint for an existing account."""
    token = account.get_token()
    if not token:
        return 0, "Missing accessToken", 0.0

    from ..core.auth_guard import ensure_profile_arn_ready

    profile_ok, profile_msg = await ensure_profile_arn_ready(account)
    if not profile_ok:
        return 0, profile_msg, 0.0

    creds = account.get_credentials()
    if not creds:
        return 0, "Unable to load credentials", 0.0

    provider = KiroProvider(credentials=creds)
    headers = provider.build_headers(token, machine_id=account.get_machine_id())
    payload = provider.build_request(
        user_content="ping",
        model="claude-haiku-4.5",
        history=[],
    )

    start = time.time()
    async with httpx.AsyncClient(verify=get_httpx_verify_setting(), timeout=timeout) as client:
        resp = await client.post(KIRO_API_URL, headers=headers, json=payload)
    latency_ms = (time.time() - start) * 1000
    return resp.status_code, resp.text[:500], latency_ms


async def _validate_proxy_credentials(credentials: dict) -> tuple[bool, str]:
    """Validate that credentials can really call the Kiro chat endpoint."""
    creds = KiroCredentials.from_dict(credentials)
    if not creds.access_token:
        return False, "当前凭证缺少 accessToken，无法加入账号池。"

    status_code, response_text = await _probe_generate_response_with_credentials(credentials)
    if status_code == 200:
        return True, ""

    response_lower = (response_text or "").lower()
    invalid_bearer = status_code in (401, 403) and (
        "bearer token included in the request is invalid" in response_lower
        or "invalid token" in response_lower
        or "unauthorized" in response_lower
        or "not authorized" in response_lower
    )

    refresh_error = ""
    if invalid_bearer and creds.refresh_token:
        refreshed, refresh_result = await TokenRefresher(creds).refresh()
        if refreshed:
            if isinstance(refresh_result, str) and refresh_result:
                creds.access_token = refresh_result
            credentials.update({k: v for k, v in creds.to_dict().items() if v is not None})
            status_code, response_text = await _probe_generate_response_with_credentials(credentials)
            if status_code == 200:
                return True, ""
            response_lower = (response_text or "").lower()
            invalid_bearer = status_code in (401, 403) and (
                "bearer token included in the request is invalid" in response_lower
                or "invalid token" in response_lower
                or "unauthorized" in response_lower
                or "not authorized" in response_lower
            )
        else:
            refresh_error = refresh_result or ""

    if status_code == 403 and "bearer token included in the request is invalid" in response_lower:
        if creds.auth_method == "idc":
            if creds.session_token and not creds.csrf_token:
                return (
                    False,
                    "当前凭证属于旧版 Builder ID/SSO 注册凭证，缺少可续期的 Kiro chat 凭据，"
                    "刷新后仍不能通过对话接口校验。请改用 Web 登录、远程登录，或导入已验证可对话的 token。",
                )
            if refresh_error:
                return (
                    False,
                    "当前凭证先被 Kiro 对话接口拒绝，且自动刷新也未恢复可用状态。"
                    f"刷新结果：{refresh_error}",
                )
            return (
                False,
                "注册已完成，但当前自动流程拿到的仍是 AWS SSO 凭证，还不是可用于 Kiro 对话接口的 token。"
                "账号未自动加入账号池，请先使用 Web 登录、远程登录或导入一个可用 token。",
            )
        return False, "当前 accessToken 不能用于 Kiro 对话接口，账号未加入账号池。"

    if status_code in (401, 403):
        return False, f"当前凭证未通过 Kiro 对话接口校验：HTTP {status_code}。"

    detail = response_text or "No response body"
    return False, f"当前凭证校验失败：HTTP {status_code} - {detail}"


async def _add_account_from_credentials(
    *,
    credentials: dict,
    account_name: str,
    file_prefix: str,
    enabled: bool = True,
) -> Account:
    """Persist credentials and register them as a proxy account."""
    file_path = await save_credentials_to_file(credentials, file_prefix)
    account = Account(
        id=uuid.uuid4().hex[:8],
        name=account_name,
        token_path=file_path,
        enabled=enabled,
    )
    state.accounts.append(account)
    account.load_credentials()
    state._save_accounts()
    return account


def _is_registration_terminal(status: str | None) -> bool:
    return status in {"completed", "failed", "cancelled"}


def _registration_status_message(status: str | None, error: str | None = None) -> str:
    if status == "completed":
        return "注册完成，账号已添加到当前项目。"
    if status == "awaiting_otp":
        return "验证码已发送，请输入验证码完成注册。"
    if status == "waiting_mailbox_otp":
        return "正在等待邮箱验证码，请留意下方日志。"
    if status == "preparing_mailbox":
        return "正在创建邮箱账号..."
    if status == "starting":
        return "正在初始化注册流程..."
    if status == "verifying":
        return "正在校验验证码并完成注册..."
    if status == "cancelled":
        return "注册已取消。"
    if status == "failed":
        return error or "注册失败"
    return ""


async def _resolve_registration_status_payload(session_id: str) -> dict:
    status = get_registration_status(session_id)
    result = get_registration_result(session_id)

    if status.get("status") == "completed" and result and not status.get("account_id"):
        valid, validation_message = await _validate_proxy_credentials(result["credentials"])
        if not valid:
            return {
                "ok": False,
                **status,
                "completed": True,
                "account_added": False,
                "password": result["password"],
                "generated_password": result["generated_password"],
                "message": validation_message,
                "error": validation_message,
            }
        account_name = result["name"] or result["email"] or "Kiro Registered Account"
        account = await _add_account_from_credentials(
            credentials=result["credentials"],
            account_name=account_name,
            file_prefix=f"kiro-register-{uuid.uuid4().hex[:8]}",
        )
        set_registration_account_id(session_id, account.id)
        status = get_registration_status(session_id)
        return {
            "ok": True,
            **status,
            "password": result["password"],
            "generated_password": result["generated_password"],
            "message": "注册完成，账号已自动添加到当前项目。",
        }

    response = {"ok": True, **status}
    if result:
        response["password"] = result.get("password")
        response["generated_password"] = result.get("generated_password")
    if status.get("status") == "failed":
        response["ok"] = False
    response["message"] = _registration_status_message(status.get("status"), status.get("error"))
    return response


def _make_registration_batch_item(index: int) -> dict:
    return {
        "index": index,
        "session_id": None,
        "email": "",
        "name": "",
        "status": "queued",
        "account_id": None,
        "error": None,
        "message": "排队中",
        "password_generated": False,
        "generated_password": None,
        "logs": [],
        "attempt_count": 0,
        "worker_id": None,
        "proxy": None,
        "proxy_region": None,
        "started_at": None,
        "finished_at": None,
    }


def _sync_batch_item_from_payload(item: dict, payload: dict) -> None:
    item["session_id"] = payload.get("session_id") or item.get("session_id")
    item["email"] = payload.get("email") or item.get("email") or ""
    item["name"] = payload.get("name") or item.get("name") or ""
    item["account_id"] = payload.get("account_id") or item.get("account_id")
    item["password_generated"] = bool(payload.get("password_generated", item.get("password_generated")))
    item["generated_password"] = (
        payload.get("generated_password")
        or item.get("generated_password")
        or (payload.get("password") if payload.get("password_generated") else None)
    )
    item["logs"] = list(payload.get("logs") or item.get("logs") or [])
    item["error"] = payload.get("error")
    item["message"] = payload.get("message") or item.get("message") or ""

    item_status = payload.get("status") or item.get("status") or "queued"
    if item_status == "completed" and payload.get("ok") is False and not payload.get("account_id"):
        item_status = "failed"
    item["status"] = item_status
    if item["status"] == "failed" and not item["message"]:
        item["message"] = item.get("error") or "注册失败"
    if _is_registration_terminal(item["status"]) and not item.get("finished_at"):
        item["finished_at"] = time.time()


def _split_registration_batch_proxies(raw_proxy: str | None) -> list[str]:
    if not raw_proxy:
        return []
    normalized = str(raw_proxy).replace(",", "\n")
    return [entry.strip() for entry in normalized.splitlines() if entry.strip()]


def _format_proxy_endpoint(proxy: str | None) -> str:
    proxy = (proxy or "").strip()
    if not proxy:
        return "-"
    try:
        parsed = urlsplit(proxy)
        host = parsed.hostname or parsed.netloc or proxy
        port = f":{parsed.port}" if parsed.port else ""
        scheme = f"{parsed.scheme}://" if parsed.scheme else ""
        return f"{scheme}{host}{port}"
    except Exception:
        return proxy


def _build_proxy_region_label(info: dict | None) -> str:
    if not info:
        return "未知地区"
    parts = [info.get("country"), info.get("region"), info.get("city")]
    location = " / ".join(part for part in parts if part)
    ip = info.get("ip")
    isp = info.get("isp")
    extras = [segment for segment in [ip, isp] if segment]
    if location and extras:
        return f"{location} | {' | '.join(extras)}"
    if location:
        return location
    if extras:
        return " | ".join(extras)
    return "未知地区"


async def _lookup_proxy_region(proxy: str | None) -> dict:
    proxy = (proxy or "").strip()
    if not proxy:
        return {
            "proxy": None,
            "endpoint": "-",
            "label": "未配置代理",
            "country": None,
            "region": None,
            "city": None,
            "ip": None,
            "isp": None,
            "ok": False,
        }

    cached = _proxy_geo_cache.get(proxy)
    if cached:
        return dict(cached)

    endpoint = _format_proxy_endpoint(proxy)
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) KiroProxy/1.0",
        "Accept": "application/json,text/plain,*/*",
    }
    errors: list[str] = []
    result = {
        "proxy": proxy,
        "endpoint": endpoint,
        "label": "未知地区",
        "country": None,
        "region": None,
        "city": None,
        "ip": None,
        "isp": None,
        "ok": False,
    }

    async def _request_json(url: str) -> dict | None:
        async with httpx.AsyncClient(
            proxy=proxy,
            verify=get_httpx_verify_setting(),
            timeout=12,
            follow_redirects=True,
            headers=headers,
        ) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            return resp.json()

    for url in (
        "https://ipwho.is/",
        "http://ip-api.com/json/?fields=status,country,regionName,city,query,isp,countryCode",
    ):
        try:
            data = await _request_json(url)
        except Exception as exc:
            errors.append(str(exc))
            continue

        if not isinstance(data, dict):
            continue

        if "ipwho.is" in url:
            if data.get("success", True) is False:
                errors.append(str(data.get("message") or data.get("reason") or "ipwho.is lookup failed"))
                continue
            result.update(
                {
                    "country": data.get("country"),
                    "region": data.get("region"),
                    "city": data.get("city"),
                    "ip": data.get("ip"),
                    "isp": data.get("connection", {}).get("isp") if isinstance(data.get("connection"), dict) else None,
                    "ok": True,
                }
            )
        else:
            if data.get("status") not in {None, "success"}:
                errors.append(str(data.get("message") or "ip-api lookup failed"))
                continue
            result.update(
                {
                    "country": data.get("country"),
                    "region": data.get("regionName"),
                    "city": data.get("city"),
                    "ip": data.get("query"),
                    "isp": data.get("isp"),
                    "ok": True,
                }
            )

        result["label"] = _build_proxy_region_label(result)
        _proxy_geo_cache[proxy] = dict(result)
        return dict(result)

    if errors:
        result["label"] = f"地区探测失败 | {errors[0]}"
    _proxy_geo_cache[proxy] = dict(result)
    return dict(result)


def _is_retryable_registration_batch_error(message: str | None) -> bool:
    text = (message or "").strip().lower()
    if not text:
        return False
    retryable_tokens = (
        "timed out",
        "timeout",
        "temporarily",
        "temporary",
        "try again",
        "proxy",
        "network",
        "connection",
        "connect",
        "remote disconnected",
        "failed to obtain portal tokens",
        "http 429",
        "http 500",
        "http 502",
        "http 503",
        "http 504",
        "too many requests",
        "mailbox",
        "invalid bearer token",
        "not authorized",
        "未通过 kiro 对话接口校验",
    )
    return any(token in text for token in retryable_tokens)


async def _get_next_registration_batch_proxy(batch: dict) -> str | None:
    async with batch["state_lock"]:
        proxy_pool = batch.get("proxy_pool") or []
        if not proxy_pool:
            return batch.get("default_proxy")
        proxy = proxy_pool[batch["proxy_index"] % len(proxy_pool)]
        batch["proxy_index"] += 1
        return proxy


async def _claim_registration_batch_item(batch: dict, worker_id: int) -> dict | None:
    async with batch["state_lock"]:
        if batch.get("cancel_requested"):
            return None
        pending = batch.get("pending_indices")
        if not pending:
            return None
        index = pending.popleft()
        item = batch["items"][index]
        item["worker_id"] = worker_id
        if not item.get("started_at"):
            item["started_at"] = time.time()
        return item


async def _sleep_with_cancel(batch: dict, seconds: float) -> bool:
    deadline = time.time() + max(0.0, seconds)
    while time.time() < deadline:
        if batch.get("cancel_requested"):
            return False
        await asyncio.sleep(min(0.5, deadline - time.time()))
    return not batch.get("cancel_requested")


def _summarize_registration_batch(batch: dict) -> dict:
    counts = {
        "queued": 0,
        "running": 0,
        "success": 0,
        "failed": 0,
        "cancelled": 0,
    }
    for item in batch["items"]:
        status = item.get("status")
        if status == "queued":
            counts["queued"] += 1
        elif status in {"starting", "preparing_mailbox", "waiting_mailbox_otp", "awaiting_otp", "verifying"}:
            counts["running"] += 1
        elif status == "completed" and item.get("account_id"):
            counts["success"] += 1
        elif status == "cancelled":
            counts["cancelled"] += 1
        elif status in {"failed", "completed"}:
            counts["failed"] += 1
        else:
            counts["running"] += 1
    counts["completed"] = counts["success"] + counts["failed"] + counts["cancelled"]
    return counts


def _build_registration_batch_logs(batch: dict) -> list[str]:
    lines = [
        f"[batch] 总数={batch['total']} 并发={batch['concurrency']} 状态={batch['status']}"
    ]
    for item in batch["items"]:
        if item.get("status") == "queued":
            continue
        title = item.get("email") or item.get("name") or f"任务 {item['index']}"
        summary = f"[{item['index']}/{batch['total']}] {title} | {item.get('status', 'queued')}"
        if item.get("attempt_count"):
            summary += f" | attempt={item['attempt_count']}"
        if item.get("worker_id"):
            summary += f" | worker={item['worker_id']}"
        if item.get("proxy"):
            summary += f" | proxy={item['proxy']}"
        if item.get("proxy_region"):
            summary += f" | region={item['proxy_region']}"
        if item.get("account_id"):
            summary += f" | account={item['account_id']}"
        if item.get("error"):
            summary += f" | error={item['error']}"
        lines.append(summary)
        for log in (item.get("logs") or [])[-8:]:
            lines.append(f"  {log}")
    return lines[-_REGISTRATION_BATCH_LOG_LINES:]


def _finalize_registration_batch_status(batch: dict) -> None:
    summary = _summarize_registration_batch(batch)
    if batch.get("cancel_requested"):
        batch["status"] = "cancelled"
    elif summary["running"] > 0 or summary["queued"] > 0:
        batch["status"] = "running"
    elif summary["success"] == batch["total"]:
        batch["status"] = "completed"
    elif summary["failed"] == batch["total"]:
        batch["status"] = "failed"
    else:
        batch["status"] = "completed"
    batch["updated_at"] = time.time()


def _build_registration_batch_response(batch: dict) -> dict:
    _finalize_registration_batch_status(batch)
    summary = _summarize_registration_batch(batch)
    message = (
        f"总数 {batch['total']}，运行中 {summary['running']}，成功 {summary['success']}，"
        f"失败 {summary['failed']}，已取消 {summary['cancelled']}，排队 {summary['queued']}"
    )
    return {
        "ok": batch["status"] not in {"failed"} or summary["success"] > 0,
        "batch_id": batch["batch_id"],
        "status": batch["status"],
        "total": batch["total"],
        "concurrency": batch["concurrency"],
        "created_at": batch["created_at"],
        "updated_at": batch["updated_at"],
        "queued_count": summary["queued"],
        "running_count": summary["running"],
        "completed_count": summary["completed"],
        "success_count": summary["success"],
        "failed_count": summary["failed"],
        "cancelled_count": summary["cancelled"],
        "items": [
            {
                "index": item["index"],
                "session_id": item.get("session_id"),
                "email": item.get("email"),
                "name": item.get("name"),
                "status": item.get("status"),
                "account_id": item.get("account_id"),
                "error": item.get("error"),
                "message": item.get("message"),
                "password_generated": item.get("password_generated"),
                "generated_password": item.get("generated_password"),
                "attempt_count": item.get("attempt_count"),
                "worker_id": item.get("worker_id"),
                "proxy": item.get("proxy"),
                "proxy_region": item.get("proxy_region"),
            }
            for item in batch["items"]
        ],
        "logs": _build_registration_batch_logs(batch),
        "message": message,
    }


async def _run_registration_batch(batch_id: str) -> None:
    batch = _registration_batches.get(batch_id)
    if not batch:
        return

    async def _poll_batch_session(item: dict, session_id: str) -> dict:
        while True:
            if batch.get("cancel_requested"):
                cancel_registration(session_id)
                return {
                    "ok": False,
                    "session_id": session_id,
                    "status": "cancelled",
                    "message": "注册已取消。",
                }

            try:
                payload = await _resolve_registration_status_payload(session_id)
            except Exception as exc:
                payload = {
                    "ok": False,
                    "session_id": session_id,
                    "status": "failed",
                    "error": str(exc),
                    "message": str(exc),
                }

            _sync_batch_item_from_payload(item, payload)
            batch["updated_at"] = time.time()
            if _is_registration_terminal(item.get("status")):
                return payload
            await asyncio.sleep(batch["poll_interval_seconds"])

    async def _run_batch_item(worker_id: int, item: dict) -> None:
        max_attempts = batch["max_attempts"]
        while item["attempt_count"] < max_attempts and not batch.get("cancel_requested"):
            item["attempt_count"] += 1
            item["worker_id"] = worker_id
            item["finished_at"] = None
            item["error"] = None
            item["logs"] = []

            if item["attempt_count"] > 1:
                item["message"] = f"第 {item['attempt_count']} 次尝试启动注册..."
                batch["updated_at"] = time.time()
                if not await _sleep_with_cancel(batch, batch["retry_delay_seconds"]):
                    break

            proxy = await _get_next_registration_batch_proxy(batch)
            item["proxy"] = proxy
            proxy_info = await _lookup_proxy_region(proxy)
            item["proxy_region"] = proxy_info.get("label")
            item["status"] = "starting"
            item["message"] = (
                "正在启动注册流程..."
                if item["attempt_count"] == 1
                else f"正在重试注册流程（第 {item['attempt_count']} 次）..."
            )
            batch["updated_at"] = time.time()

            start_kwargs = dict(batch["start_kwargs"])
            start_kwargs["proxy"] = proxy
            start_kwargs["proxy_info"] = proxy_info
            if batch["name"]:
                start_kwargs["name"] = (
                    batch["name"]
                    if batch["total"] == 1
                    else f"{batch['name']} #{item['index']}"
                )

            try:
                result = await start_registration(**start_kwargs)
            except Exception as exc:
                error_text = str(exc)
                item["error"] = error_text
                item["message"] = error_text
                item["status"] = "retrying" if (
                    item["attempt_count"] < max_attempts
                    and _is_retryable_registration_batch_error(error_text)
                ) else "failed"
                batch["updated_at"] = time.time()
                if item["status"] == "failed":
                    item["finished_at"] = time.time()
                    return
                continue

            _sync_batch_item_from_payload(item, result)
            session_id = item.get("session_id")
            if not session_id:
                item["error"] = "注册会话未返回 session_id"
                item["message"] = item["error"]
                item["status"] = "retrying" if item["attempt_count"] < max_attempts else "failed"
                batch["updated_at"] = time.time()
                if item["status"] == "failed":
                    item["finished_at"] = time.time()
                    return
                continue

            payload = await _poll_batch_session(item, session_id)
            if item.get("status") == "completed" and item.get("account_id"):
                item["finished_at"] = time.time()
                return

            retryable = _is_retryable_registration_batch_error(
                item.get("error") or item.get("message") or payload.get("message")
            )
            if item["attempt_count"] < max_attempts and retryable and not batch.get("cancel_requested"):
                item["status"] = "retrying"
                item["finished_at"] = None
                item["message"] = item.get("message") or "注册失败，准备重试。"
                batch["updated_at"] = time.time()
                continue

            if batch.get("cancel_requested"):
                item["status"] = "cancelled"
                item["message"] = "注册已取消。"
            elif item.get("status") == "completed" and not item.get("account_id"):
                item["status"] = "failed"
            item["finished_at"] = time.time()
            batch["updated_at"] = time.time()
            return

        if batch.get("cancel_requested") and not _is_registration_terminal(item.get("status")):
            item["status"] = "cancelled"
            item["message"] = "注册已取消。"
            item["finished_at"] = time.time()

    async def _run_batch_worker(worker_id: int) -> None:
        if worker_id > 1:
            if not await _sleep_with_cancel(batch, batch["start_stagger_seconds"] * (worker_id - 1)):
                return
        while not batch.get("cancel_requested"):
            item = await _claim_registration_batch_item(batch, worker_id)
            if item is None:
                return
            await _run_batch_item(worker_id, item)

    batch["status"] = "running"
    batch["updated_at"] = time.time()

    try:
        worker_count = min(batch["concurrency"], batch["total"])
        workers = [
            asyncio.create_task(_run_batch_worker(worker_id))
            for worker_id in range(1, worker_count + 1)
        ]
        results = await asyncio.gather(*workers, return_exceptions=True)
        worker_errors = [str(result) for result in results if isinstance(result, Exception)]
        if worker_errors:
            batch["error"] = "; ".join(worker_errors[:3])
    except Exception as exc:
        batch["status"] = "failed"
        batch["error"] = str(exc)
        batch["updated_at"] = time.time()
        for item in batch["items"]:
            if item.get("status") in {"queued", "retrying", "starting"}:
                item["status"] = "failed"
                item["error"] = str(exc)
                item["message"] = str(exc)
                item["finished_at"] = time.time()
    finally:
        if batch.get("cancel_requested"):
            for item in batch["items"]:
                if item.get("status") == "queued":
                    item["status"] = "cancelled"
                    item["message"] = "注册已取消。"
                    item["finished_at"] = time.time()
        _finalize_registration_batch_status(batch)


async def get_status():
    """Handler."""
    stats = state.get_stats()
    has_accounts = stats["accounts_total"] > 0
    has_available = stats["accounts_available"] > 0
    return {
        "ok": True,
        "has_accounts": has_accounts,
        "has_available_accounts": has_available,
        "port": state.current_port,
        "stats": stats,
    }


async def get_stats():
    """Handler."""
    return state.get_stats()


async def event_logging_batch(request: Request):
    """Handler."""
    try:
        await request.json()
    except Exception:
        pass
    return {"ok": True}


async def get_logs(limit: int = Query(100, le=1000)):
    """Handler."""
    logs = list(state.request_logs)[-limit:]
    return {
        "logs": [asdict(log) for log in reversed(logs)],
        "total": len(state.request_logs)
    }


async def get_accounts():
    """Handler."""
    return {
        "accounts": state.get_accounts_status()
    }


async def get_account_detail(account_id: str):
    """Handler."""
    for acc in state.accounts:
        if acc.id == account_id:
            creds = acc.get_credentials()
            return {
                "id": acc.id,
                "name": acc.name,
                "enabled": acc.enabled,
                "status": acc.status.value,
                "available": acc.is_available(),
                "request_count": acc.request_count,
                "error_count": acc.error_count,
                "last_used": acc.last_used,
                "token_path": acc.token_path,
                "machine_id": acc.get_machine_id()[:16] + "...",
                "credentials": {
                    "has_access_token": bool(creds and creds.access_token),
                    "has_refresh_token": bool(creds and creds.refresh_token),
                    "has_client_id": bool(creds and creds.client_id),
                    "auth_method": creds.auth_method if creds else None,
                    "region": creds.region if creds else None,
                    "expires_at": creds.expires_at if creds else None,
                    "is_expired": acc.is_token_expired(),
                    "is_expiring_soon": acc.is_token_expiring_soon(),
                } if creds else None,
                "cooldown": {
                    "is_cooldown": not quota_manager.is_available(acc.id),
                    "remaining_seconds": quota_manager.get_cooldown_remaining(acc.id),
                }
            }
    raise HTTPException(404, "Account not found")


async def add_account(request: Request):
    """Handler."""
    body = await request.json()
    name = body.get("name", f"璐﹀彿{len(state.accounts)+1}")
    token_path = body.get("token_path")
    
    if not token_path or not Path(token_path).exists():
        raise HTTPException(400, "Invalid token path")
    
    account = Account(
        id=uuid.uuid4().hex[:8],
        name=name,
        token_path=token_path
    )
    state.accounts.append(account)
    
    # 棰勫姞杞藉嚟璇?    account.load_credentials()
    
    # 淇濆瓨閰嶇疆
    state._save_accounts()
    
    return {"ok": True, "account_id": account.id}


async def delete_account(account_id: str):
    """Handler."""
    state.accounts = [a for a in state.accounts if a.id != account_id]
    # 娓呯悊閰嶉璁板綍
    quota_manager.restore(account_id)
    # 淇濆瓨閰嶇疆
    state._save_accounts()
    return {"ok": True}


async def toggle_account(account_id: str):
    """Handler."""
    for acc in state.accounts:
        if acc.id == account_id:
            acc.enabled = not acc.enabled
            # 淇濆瓨閰嶇疆
            state._save_accounts()
            return {"ok": True, "enabled": acc.enabled}
    raise HTTPException(404, "Account not found")


async def refresh_account_token(account_id: str):
    """Handler."""
    success, message = await state.refresh_account_token(account_id)
    return {"ok": success, "message": message}


async def refresh_all_tokens():
    """Handler."""
    results = await state.refresh_expiring_tokens()
    return {
        "ok": True,
        "results": results,
        "refreshed": len([r for r in results if r["success"]])
    }


async def restore_account(account_id: str):
    """Handler."""
    restored = quota_manager.restore(account_id)
    if restored:
        for acc in state.accounts:
            if acc.id == account_id:
                from ..credential import CredentialStatus
                acc.status = CredentialStatus.ACTIVE
                break
    return {"ok": restored}


async def speedtest():
    """Handler."""
    account = state.get_available_account()
    if not account:
        return {"ok": False, "error": "No available account"}
    
    try:
        status_code, response_text, latency_ms = await _probe_generate_response_for_account(account, timeout=15)
        return {
            "ok": status_code == 200,
            "latency_ms": round(latency_ms, 2),
            "status": status_code,
            "account_id": account.id,
            "error": None if status_code == 200 else (response_text or f"HTTP {status_code}"),
        }
    except Exception as e:
        return {"ok": False, "error": str(e), "latency_ms": 0}


async def scan_tokens():
    """Handler."""
    found = []
    sso_cache = Path.home() / ".aws/sso/cache"
    if sso_cache.exists():
        for f in sso_cache.glob("*.json"):
            try:
                with open(f) as fp:
                    data = json.load(fp)
                    if "accessToken" in data:
                        # 妫€鏌ユ槸鍚﹀凡娣诲姞
                        already_added = any(a.token_path == str(f) for a in state.accounts)
                        
                        auth_method = data.get("authMethod", "social")
                        client_id_hash = data.get("clientIdHash")
                        
                        # 妫€鏌?IdC 閰嶇疆瀹屾暣鎬?                        idc_complete = None
                        if auth_method == "idc" and client_id_hash:
                            hash_file = sso_cache / f"{client_id_hash}.json"
                            if hash_file.exists():
                                try:
                                    with open(hash_file) as hf:
                                        hash_data = json.load(hf)
                                        idc_complete = bool(hash_data.get("clientId") and hash_data.get("clientSecret"))
                                except:
                                    idc_complete = False
                            else:
                                idc_complete = False
                        
                        found.append({
                            "path": str(f),
                            "name": f.stem,
                            "expires": data.get("expiresAt"),
                            "auth_method": auth_method,
                            "region": data.get("region", "us-east-1"),
                            "has_refresh_token": "refreshToken" in data,
                            "already_added": already_added,
                            "idc_config_complete": idc_complete,
                        })
            except:
                pass
    return {"tokens": found}


async def add_from_scan(request: Request):
    """Handler."""
    body = await request.json()
    token_path = body.get("path")
    name = body.get("name", "鎵弿璐﹀彿")
    
    if not token_path or not Path(token_path).exists():
        raise HTTPException(400, "Token file not found")
    
    if any(a.token_path == token_path for a in state.accounts):
        raise HTTPException(400, "璇ヨ处鍙峰凡娣诲姞")
    
    try:
        with open(token_path) as f:
            data = json.load(f)
            if "accessToken" not in data:
                raise HTTPException(400, "鏃犳晥鐨?token 鏂囦欢")
    except json.JSONDecodeError:
        raise HTTPException(400, "鏃犳晥鐨?JSON 鏂囦欢")
    
    account = Account(
        id=uuid.uuid4().hex[:8],
        name=name,
        token_path=token_path
    )
    state.accounts.append(account)
    
    # 棰勫姞杞藉嚟璇?    account.load_credentials()
    
    # 淇濆瓨閰嶇疆
    state._save_accounts()
    
    return {"ok": True, "account_id": account.id}


async def export_config():
    """Handler."""
    return {
        "accounts": [
            {"name": a.name, "token_path": a.token_path, "enabled": a.enabled}
            for a in state.accounts
        ],
        "exported_at": datetime.now().isoformat()
    }


async def import_config(request: Request):
    """Handler."""
    body = await request.json()
    accounts = body.get("accounts", [])
    imported = 0
    
    for acc_data in accounts:
        token_path = acc_data.get("token_path", "")
        if Path(token_path).exists():
            if not any(a.token_path == token_path for a in state.accounts):
                account = Account(
                    id=uuid.uuid4().hex[:8],
                    name=acc_data.get("name", "瀵煎叆璐﹀彿"),
                    token_path=token_path,
                    enabled=acc_data.get("enabled", True)
                )
                state.accounts.append(account)
                account.load_credentials()
                imported += 1
    
    # 淇濆瓨閰嶇疆
    state._save_accounts()
    
    return {"ok": True, "imported": imported}


async def refresh_token_check():
    """Handler."""
    results = []
    for acc in state.accounts:
        creds = acc.get_credentials()
        if creds:
            results.append({
                "id": acc.id,
                "name": acc.name,
                "valid": not acc.is_token_expired(),
                "expiring_soon": acc.is_token_expiring_soon(),
                "expires": creds.expires_at,
                "auth_method": creds.auth_method,
                "has_refresh_token": bool(creds.refresh_token),
            })
        else:
            results.append({
                "id": acc.id,
                "name": acc.name,
                "valid": False,
                "error": "鏃犳硶鍔犺浇鍑瘉"
            })
    
    return {"accounts": results}


async def get_quota_status():
    """Handler."""
    return {
        "cooldown_seconds": quota_manager.cooldown_seconds,
        "exceeded_count": len(quota_manager.exceeded_records),
        "exceeded_credentials": [
            {
                "credential_id": r.credential_id,
                "exceeded_at": r.exceeded_at,
                "cooldown_until": r.cooldown_until,
                "remaining_seconds": max(0, int(r.cooldown_until - time.time())),
                "reason": r.reason
            }
            for r in quota_manager.exceeded_records.values()
        ]
    }


async def get_kiro_login_url():
    """Handler."""
    return {
        "message": "Kiro 浣跨敤 AWS Identity Center 璁よ瘉锛屾棤娉曠洿鎺?OAuth",
        "instructions": [
            "1. 鎵撳紑 Kiro IDE",
            "2. 鐐瑰嚮鐧诲綍鎸夐挳锛屼娇鐢?Google/GitHub 璐﹀彿鐧诲綍",
            "3. 鐧诲綍鎴愬姛鍚庯紝token 浼氳嚜鍔ㄤ繚瀛樺埌 ~/.aws/sso/cache/",
            "4. 鏈唬鐞嗕細鑷姩璇诲彇璇?token"
        ],
        "token_path": str(TOKEN_PATH),
        "token_exists": TOKEN_PATH.exists()
    }


async def get_detailed_stats():
    """Handler."""
    basic_stats = state.get_stats()
    detailed = stats_manager.get_all_stats()
    
    return {
        **basic_stats,
        "detailed": detailed
    }


async def run_health_check():
    """Handler."""
    results = []
    
    for acc in state.accounts:
        if not acc.enabled:
            results.append({
                "id": acc.id,
                "name": acc.name,
                "status": "disabled",
                "healthy": False
            })
            continue
        
        try:
            token = acc.get_token()
            if not token:
                acc.status = CredentialStatus.UNHEALTHY
                results.append({
                    "id": acc.id,
                    "name": acc.name,
                    "status": "no_token",
                    "healthy": False
                })
                continue
            
            status_code, response_text, latency_ms = await _probe_generate_response_for_account(acc, timeout=15)

            if status_code == 200:
                if acc.status == CredentialStatus.UNHEALTHY:
                    acc.status = CredentialStatus.ACTIVE
                results.append({
                    "id": acc.id,
                    "name": acc.name,
                    "status": "healthy",
                    "healthy": True,
                    "latency_ms": latency_ms
                })
            elif status_code == 429:
                results.append({
                    "id": acc.id,
                    "name": acc.name,
                    "status": "rate_limited",
                    "healthy": True
                })
            elif status_code in (0, 401, 403):
                acc.status = CredentialStatus.UNHEALTHY
                results.append({
                    "id": acc.id,
                    "name": acc.name,
                    "status": "auth_failed",
                    "healthy": False,
                    "error": response_text or f"HTTP {status_code}"
                })
            else:
                results.append({
                    "id": acc.id,
                    "name": acc.name,
                    "status": f"error_{status_code}",
                    "healthy": False,
                    "error": response_text or f"HTTP {status_code}"
                })
                    
        except Exception as e:
            results.append({
                "id": acc.id,
                "name": acc.name,
                "status": "error",
                "healthy": False,
                "error": str(e)
            })
    
    healthy_count = len([r for r in results if r["healthy"]])
    return {
        "ok": True,
        "total": len(results),
        "healthy": healthy_count,
        "unhealthy": len(results) - healthy_count,
        "results": results
    }


# ==================== Kiro 鐧诲綍 API ====================

async def get_browsers():
    """Handler."""
    return {"browsers": get_browsers_info()}


async def start_kiro_login(request: Request):
    """Handler."""
    body = await request.json() if request.headers.get("content-type") == "application/json" else {}
    region = body.get("region", "us-east-1")
    browser = body.get("browser", "default")
    incognito = body.get("incognito", False)
    
    success, result = await start_device_flow(region)
    
    if success:
        # 鐢ㄦ寚瀹氭祻瑙堝櫒鎵撳紑鎺堟潈椤甸潰
        open_url(result["verification_uri"], browser, incognito)
        
        return {
            "ok": True,
            "user_code": result["user_code"],
            "verification_uri": result["verification_uri"],
            "expires_in": result["expires_in"],
            "interval": result["interval"],
        }
    else:
        return {"ok": False, "error": result.get("error", "鏈煡閿欒")}


async def poll_kiro_login():
    """Handler."""
    success, result = await poll_device_flow()

    if not success:
        return {"ok": False, "error": result.get("error", "Unknown error")}

    if result.get("completed"):
        account = await _add_account_from_credentials(
            credentials=result["credentials"],
            account_name="Online Login Account",
            file_prefix="kiro-proxy-auth",
        )
        return {
            "ok": True,
            "completed": True,
            "account_id": account.id,
            "message": "Login completed and the account was added",
        }

    return {
        "ok": True,
        "completed": False,
        "status": result.get("status", "pending"),
    }


async def cancel_kiro_login():
    """Handler."""
    cancelled = cancel_device_flow()
    return {"ok": cancelled}


async def get_kiro_login_status():
    """Handler."""
    login_state = get_login_state()
    if login_state:
        return {
            "ok": True,
            "in_progress": True,
            **login_state
        }
    else:
        return {"ok": True, "in_progress": False}


async def start_kiro_registration(request: Request):
    """Handler."""
    body = await request.json()
    proxy = (body.get("proxy") or "").strip()
    if not proxy:
        return {"ok": False, "error": "注册代理为必填项，请先填写可用代理。"}

    proxy_info = await _lookup_proxy_region(proxy)
    try:
        result = await start_registration(
            email=body.get("email", ""),
            name=body.get("name", ""),
            password=body.get("password", ""),
            proxy=proxy,
            proxy_info=proxy_info,
            mailbox_provider=body.get("mailbox_provider"),
            mailbox_config=body.get("mailbox_config"),
            otp_timeout=body.get("otp_timeout", 120),
        )
        return {
            "ok": True,
            "session_id": result["session_id"],
            "email": result["email"],
            "name": result["name"],
            "status": result.get("status", "starting"),
            "completed": False,
            "password_generated": result["password_generated"],
            "generated_password": result["generated_password"],
            "expires_in": result["expires_in"],
            "logs": result["logs"],
            "message": "注册任务已启动，请在日志窗口查看实时进度。",
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


async def verify_kiro_registration(request: Request):
    """Handler."""
    body = await request.json()
    session_id = body.get("session_id", "")
    otp = body.get("otp", "")

    try:
        result = await verify_registration(session_id=session_id, otp=otp)
        valid, validation_message = await _validate_proxy_credentials(result["credentials"])
        if not valid:
            return {
                "ok": False,
                "completed": True,
                "account_added": False,
                "email": result["email"],
                "name": result["name"],
                "password": result["password"],
                "password_generated": result["password_generated"],
                "logs": result["logs"],
                "error": validation_message,
                "message": validation_message,
            }
        account_name = result["name"] or result["email"] or "Kiro Registered Account"
        account = await _add_account_from_credentials(
            credentials=result["credentials"],
            account_name=account_name,
            file_prefix=f"kiro-register-{uuid.uuid4().hex[:8]}",
        )
        set_registration_account_id(session_id, account.id)
        return {
            "ok": True,
            "completed": True,
            "account_id": account.id,
            "email": result["email"],
            "name": account_name,
            "password": result["password"],
            "password_generated": result["password_generated"],
            "logs": result["logs"],
            "message": "注册完成，账号已添加到当前项目。",
        }
    except Exception as e:
        logs = []
        if session_id:
            try:
                logs = get_registration_status(session_id).get("logs", [])
            except Exception:
                logs = []
        return {"ok": False, "error": str(e), "logs": logs}


async def cancel_kiro_registration(request: Request):
    """Handler."""
    body = await request.json() if request.headers.get("content-type") == "application/json" else {}
    cancelled = cancel_registration(body.get("session_id", ""))
    return {"ok": cancelled}


async def get_kiro_registration_status(session_id: str):
    """Handler."""
    try:
        return await _resolve_registration_status_payload(session_id)
    except Exception as e:
        return {"ok": False, "error": str(e)}


async def start_kiro_registration_batch(request: Request):
    """Handler."""
    body = await request.json()
    total = max(1, min(int(body.get("count", 1) or 1), _REGISTRATION_BATCH_MAX_TOTAL))
    concurrency = max(1, min(int(body.get("threads", 1) or 1), min(total, _REGISTRATION_BATCH_MAX_CONCURRENCY)))
    mailbox_provider = (body.get("mailbox_provider") or "").strip()
    raw_proxy = body.get("proxy")

    if total <= 1:
        return {"ok": False, "error": "批量注册数量必须大于 1。"}
    if not mailbox_provider:
        return {"ok": False, "error": "批量注册仅支持邮箱服务自动收码，请先选择邮箱服务。"}

    proxy_pool = _split_registration_batch_proxies(raw_proxy)
    if not proxy_pool:
        return {"ok": False, "error": "注册代理为必填项，请至少填写一个可用代理。"}
    default_proxy = proxy_pool[0] if len(proxy_pool) == 1 else None

    batch_id = uuid.uuid4().hex
    batch = {
        "batch_id": batch_id,
        "status": "starting",
        "total": total,
        "concurrency": concurrency,
        "created_at": time.time(),
        "updated_at": time.time(),
        "cancel_requested": False,
        "error": None,
        "name": (body.get("name") or "").strip(),
        "start_kwargs": {
            "email": body.get("email", ""),
            "name": (body.get("name") or "").strip(),
            "password": body.get("password", ""),
            "proxy": default_proxy,
            "mailbox_provider": mailbox_provider,
            "mailbox_config": body.get("mailbox_config"),
            "otp_timeout": body.get("otp_timeout", 120),
        },
        "items": [_make_registration_batch_item(index + 1) for index in range(total)],
        "pending_indices": deque(range(total)),
        "proxy_pool": proxy_pool,
        "proxy_index": 0,
        "default_proxy": default_proxy,
        "state_lock": asyncio.Lock(),
        "max_attempts": _REGISTRATION_BATCH_MAX_ATTEMPTS,
        "retry_delay_seconds": _REGISTRATION_BATCH_RETRY_DELAY_SECONDS,
        "poll_interval_seconds": _REGISTRATION_BATCH_POLL_SECONDS,
        "start_stagger_seconds": _REGISTRATION_BATCH_START_STAGGER_SECONDS,
        "task": None,
    }
    _registration_batches[batch_id] = batch
    batch["task"] = asyncio.create_task(_run_registration_batch(batch_id))

    response = _build_registration_batch_response(batch)
    response["message"] = f"批量注册已启动，共 {total} 个任务，并发 {concurrency}。"
    return response


async def get_kiro_registration_batch_status(batch_id: str):
    """Handler."""
    batch = _registration_batches.get(batch_id)
    if not batch:
        return {"ok": False, "error": "Registration batch not found"}
    return _build_registration_batch_response(batch)


async def cancel_kiro_registration_batch(request: Request):
    """Handler."""
    body = await request.json() if request.headers.get("content-type") == "application/json" else {}
    batch_id = body.get("batch_id", "")
    batch = _registration_batches.get(batch_id)
    if not batch:
        return {"ok": False}
    batch["cancel_requested"] = True
    batch["status"] = "cancelling"
    batch["updated_at"] = time.time()
    return {"ok": True}


# ==================== Social Auth API (Google/GitHub) ====================

async def start_social_login(request: Request):
    """Handler."""
    body = await request.json() if request.headers.get("content-type") == "application/json" else {}
    provider = body.get("provider", "google")
    browser = body.get("browser", "default")
    incognito = body.get("incognito", False)

    success, result = await start_social_auth(provider)

    if success:
        open_url(result["login_url"], browser, incognito)
        return {
            "ok": True,
            "provider": result["provider"],
            "login_url": result["login_url"],
            "state": result["state"],
        }
    else:
        return {"ok": False, "error": result.get("error", "Unknown error")}


async def exchange_social_token(request: Request):
    """Handler."""
    body = await request.json()
    code = body.get("code")
    oauth_state = body.get("state")

    if not code or not oauth_state:
        return {"ok": False, "error": "Missing code or state"}

    success, result = await exchange_social_auth_token(code, oauth_state)

    if not success:
        return {"ok": False, "error": result.get("error", "Unknown error")}

    if result.get("completed"):
        provider = result.get("provider", "Social")
        account = await _add_account_from_credentials(
            credentials=result["credentials"],
            account_name=f"{provider} Login Account",
            file_prefix=f"kiro-{provider.lower()}-auth",
        )
        return {
            "ok": True,
            "completed": True,
            "account_id": account.id,
            "provider": provider,
            "message": f"{provider} login completed and the account was added",
        }

    return {"ok": False, "error": "Token exchange failed"}


async def cancel_social_login():
    """Handler."""
    cancelled = cancel_social_auth()
    return {"ok": cancelled}


async def get_social_login_status():
    """Handler."""
    auth_state = get_social_auth_state()
    if auth_state:
        return {
            "ok": True,
            "in_progress": True,
            **auth_state
        }
    else:
        return {"ok": True, "in_progress": False}


# ==================== Flow Monitor API ====================

async def get_flows(
    protocol: str = None,
    model: str = None,
    account_id: str = None,
    state_filter: str = None,
    has_error: bool = None,
    bookmarked: bool = None,
    search: str = None,
    limit: int = 50,
    offset: int = 0,
):
    """鏌ヨ Flows"""
    from ..core.flow_monitor import FlowState
    
    state_enum = None
    if state_filter:
        try:
            state_enum = FlowState(state_filter)
        except ValueError:
            pass
    
    flows = flow_monitor.query(
        protocol=protocol,
        model=model,
        account_id=account_id,
        state=state_enum,
        has_error=has_error,
        bookmarked=bookmarked,
        search=search,
        limit=limit,
        offset=offset,
    )
    
    return {
        "flows": [f.to_dict() for f in flows],
        "total": len(flows),
    }


async def get_flow_detail(flow_id: str):
    """Handler."""
    flow = flow_monitor.get_flow(flow_id)
    if not flow:
        raise HTTPException(404, "Flow not found")
    return flow.to_full_dict()


async def get_flow_stats():
    """Handler."""
    return flow_monitor.get_stats()


async def bookmark_flow(flow_id: str, request: Request):
    """Handler."""
    body = await request.json()
    bookmarked = body.get("bookmarked", True)
    flow_monitor.bookmark_flow(flow_id, bookmarked)
    return {"ok": True}


async def add_flow_note(flow_id: str, request: Request):
    """Handler."""
    body = await request.json()
    note = body.get("note", "")
    flow_monitor.add_note(flow_id, note)
    return {"ok": True}


async def add_flow_tag(flow_id: str, request: Request):
    """Handler."""
    body = await request.json()
    tag = body.get("tag", "")
    if tag:
        flow_monitor.add_tag(flow_id, tag)
    return {"ok": True}


async def export_flows(request: Request):
    """Handler."""
    body = await request.json()
    flow_ids = body.get("flow_ids", [])
    format = body.get("format", "json")
    
    content = flow_monitor.export(flow_ids if flow_ids else None, format)
    return {"content": content, "format": format}


# ==================== Usage API ====================

async def get_account_usage_info(account_id: str):
    """Handler."""
    for acc in state.accounts:
        if acc.id == account_id:
            success, result = await get_account_usage(acc)
            if success:
                return {
                    "ok": True,
                    "account_id": account_id,
                    "account_name": acc.name,
                    "usage": {
                        "subscription_title": result.subscription_title,
                        "usage_limit": result.usage_limit,
                        "current_usage": result.current_usage,
                        "balance": result.balance,
                        "is_low_balance": result.is_low_balance,
                        "free_trial_limit": result.free_trial_limit,
                        "free_trial_usage": result.free_trial_usage,
                        "bonus_limit": result.bonus_limit,
                        "bonus_usage": result.bonus_usage,
                    }
                }
            else:
                return {"ok": False, "error": result.get("error", "鏌ヨ澶辫触")}
    raise HTTPException(404, "Account not found")


# ==================== 璐﹀彿瀵煎叆瀵煎嚭 API ====================

async def export_accounts():
    """Handler."""
    accounts_data = []
    for acc in state.accounts:
        creds = acc.get_credentials()
        if creds:
            accounts_data.append({
                "name": acc.name,
                "enabled": acc.enabled,
                "credentials": {
                    "accessToken": creds.access_token,
                    "refreshToken": creds.refresh_token,
                    "csrfToken": getattr(creds, "csrf_token", None),
                    "sessionToken": getattr(creds, "session_token", None),
                    "expiresAt": creds.expires_at,
                    "region": creds.region,
                    "authMethod": creds.auth_method,
                    "clientId": creds.client_id,
                    "clientSecret": creds.client_secret,
                    "profileArn": creds.profile_arn,
                }
            })
    return {
        "ok": True,
        "accounts": accounts_data,
        "exported_at": datetime.now().isoformat(),
        "version": "1.0"
    }


async def import_accounts(request: Request):
    """Handler."""
    body = await request.json()
    accounts_data = body.get("accounts", [])
    imported = 0
    errors = []

    for acc_data in accounts_data:
        try:
            creds = acc_data.get("credentials", {})
            if not creds.get("accessToken"):
                errors.append(f"{acc_data.get('name', 'Unknown')}: missing accessToken")
                continue

            await _add_account_from_credentials(
                credentials={
                    "accessToken": creds.get("accessToken"),
                    "refreshToken": creds.get("refreshToken"),
                    "csrfToken": creds.get("csrfToken"),
                    "sessionToken": creds.get("sessionToken"),
                    "expiresAt": creds.get("expiresAt"),
                    "region": creds.get("region", "us-east-1"),
                    "authMethod": creds.get("authMethod", "social"),
                    "clientId": creds.get("clientId"),
                    "clientSecret": creds.get("clientSecret"),
                    "profileArn": creds.get("profileArn"),
                },
                account_name=acc_data.get("name", "Imported Account"),
                file_prefix=f"imported-{uuid.uuid4().hex[:8]}",
                enabled=acc_data.get("enabled", True),
            )
            imported += 1
        except Exception as e:
            errors.append(f"{acc_data.get('name', 'Unknown')}: {str(e)}")

    return {"ok": True, "imported": imported, "errors": errors}


async def add_manual_token(request: Request):
    """Handler."""
    body = await request.json()
    access_token = body.get("access_token", "").strip()
    refresh_token = body.get("refresh_token", "").strip()
    name = body.get("name", "Manual Account")

    if not access_token:
        raise HTTPException(400, "Missing access_token")

    account = await _add_account_from_credentials(
        credentials={
            "accessToken": access_token,
            "refreshToken": refresh_token if refresh_token else None,
            "region": body.get("region", "us-east-1"),
            "authMethod": "social",
        },
        account_name=name,
        file_prefix=f"manual-{uuid.uuid4().hex[:8]}",
    )

    return {"ok": True, "account_id": account.id}


# ==================== ????????? API ====================

# ????????????
_remote_login_sessions = {}


async def create_remote_login_link(request: Request):
    """Handler."""
    body = await request.json() if request.headers.get("content-type") == "application/json" else {}
    
    # 鐢熸垚鍞竴 session ID
    session_id = uuid.uuid4().hex
    expires_at = time.time() + 600  # 10 鍒嗛挓鏈夋晥鏈?    
    _remote_login_sessions[session_id] = {
        "status": "pending",
        "created_at": time.time(),
        "expires_at": expires_at,
        "provider": body.get("provider", "google"),
    }
    
    # 鑾峰彇鏈嶅姟鍣ㄥ湴鍧€
    host = request.headers.get("host", "localhost:8080")
    scheme = "https" if request.headers.get("x-forwarded-proto") == "https" else "http"
    
    login_url = f"{scheme}://{host}/remote-login/{session_id}"
    
    return {
        "ok": True,
        "session_id": session_id,
        "login_url": login_url,
        "expires_in": 600,
    }


async def get_remote_login_status(session_id: str):
    """Handler."""
    session = _remote_login_sessions.get(session_id)
    if not session:
        raise HTTPException(404, "Session not found")
    
    if time.time() > session["expires_at"]:
        del _remote_login_sessions[session_id]
        return {"ok": False, "error": "Session expired"}
    
    return {
        "ok": True,
        "status": session["status"],
        "account_id": session.get("account_id"),
    }


async def complete_remote_login(session_id: str, request: Request):
    """Handler."""
    session = _remote_login_sessions.get(session_id)
    if not session:
        raise HTTPException(404, "Session not found or expired")
    
    if time.time() > session["expires_at"]:
        del _remote_login_sessions[session_id]
        raise HTTPException(400, "Session expired")
    
    body = await request.json()
    code = body.get("code")
    oauth_state = body.get("state")
    
    if not code or not oauth_state:
        raise HTTPException(400, "Missing code or state")
    
    # 浜ゆ崲 token
    success, result = await exchange_social_auth_token(code, oauth_state)
    
    if not success:
        session["status"] = "failed"
        session["error"] = result.get("error", "Token exchange failed")
        return {"ok": False, "error": session["error"]}
    
    if result.get("completed"):
        credentials = result["credentials"]
        provider = result.get("provider", "Social")
        
        # 淇濆瓨鍑瘉
        file_path = await save_credentials_to_file(credentials, f"remote-{provider.lower()}")
        
        # 娣诲姞璐﹀彿
        account = Account(
            id=uuid.uuid4().hex[:8],
            name=f"杩滅▼鐧诲綍 ({provider})",
            token_path=file_path
        )
        state.accounts.append(account)
        account.load_credentials()
        state._save_accounts()
        
        session["status"] = "completed"
        session["account_id"] = account.id
        
        return {
            "ok": True,
            "completed": True,
            "account_id": account.id,
        }
    
    return {"ok": False, "error": "Unexpected state"}


def get_remote_login_page(session_id: str) -> str:
    """Handler."""
    session = _remote_login_sessions.get(session_id)
    if not session or time.time() > session.get("expires_at", 0):
        return """
        <!DOCTYPE html>
        <html><head><title>閾炬帴宸茶繃鏈?/title></head>
        <body style="font-family:sans-serif;text-align:center;padding:50px">
        <h1>鉂?閾炬帴宸茶繃鏈?/h1>
        <p>璇烽噸鏂扮敓鎴愮櫥褰曢摼鎺?/p>
        </body></html>
        """
    
    return f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Kiro Proxy 杩滅▼鐧诲綍</title>
        <style>
            * {{ margin: 0; padding: 0; box-sizing: border-box; }}
            body {{ font-family: -apple-system, BlinkMacSystemFont, sans-serif; background: #f5f5f5; min-height: 100vh; display: flex; align-items: center; justify-content: center; }}
            .card {{ background: white; border-radius: 12px; padding: 2rem; max-width: 450px; width: 90%; box-shadow: 0 4px 6px rgba(0,0,0,0.1); }}
            h1 {{ font-size: 1.5rem; margin-bottom: 1rem; text-align: center; }}
            p {{ color: #666; margin-bottom: 1rem; text-align: center; }}
            .btn {{ display: flex; align-items: center; justify-content: center; gap: 0.5rem; width: 100%; padding: 0.75rem; border: 1px solid #ddd; border-radius: 8px; background: white; cursor: pointer; font-size: 1rem; margin-bottom: 0.75rem; transition: background 0.2s; }}
            .btn:hover {{ background: #f5f5f5; }}
            .btn.primary {{ background: #000; color: white; border: none; }}
            .btn.primary:hover {{ background: #333; }}
            .btn:disabled {{ opacity: 0.5; cursor: not-allowed; }}
            .status {{ text-align: center; padding: 1rem; border-radius: 8px; margin-top: 1rem; }}
            .status.info {{ background: #f0f9ff; color: #0284c7; }}
            .status.success {{ background: #f0fdf4; color: #16a34a; }}
            .status.error {{ background: #fef2f2; color: #dc2626; }}
            .code-display {{ font-size: 2rem; font-weight: bold; letter-spacing: 0.5rem; text-align: center; padding: 1rem; background: #f5f5f5; border-radius: 8px; margin: 1rem 0; font-family: monospace; }}
            .divider {{ text-align: center; color: #999; margin: 1.5rem 0; position: relative; }}
            .divider::before, .divider::after {{ content: ''; position: absolute; top: 50%; width: 40%; height: 1px; background: #ddd; }}
            .divider::before {{ left: 0; }}
            .divider::after {{ right: 0; }}
            .input {{ width: 100%; padding: 0.75rem; border: 1px solid #ddd; border-radius: 8px; margin-bottom: 0.75rem; font-size: 1rem; }}
            .hidden {{ display: none; }}
        </style>
    </head>
    <body>
        <div class="card">
            <h1>馃攼 Kiro Proxy 杩滅▼鐧诲綍</h1>
            
            <div id="step1">
                <p>鐐瑰嚮涓嬫柟鎸夐挳寮€濮嬬櫥褰曟祦绋?/p>
                <button class="btn primary" id="startBtn" onclick="startDeviceFlow()">寮€濮嬬櫥褰?/button>
            </div>
            
            <div id="step2" class="hidden">
                <p>璇峰湪娴忚鍣ㄤ腑杈撳叆浠ヤ笅楠岃瘉鐮侊細</p>
                <div class="code-display" id="userCode">----</div>
                <p style="font-size:0.875rem">鎺堟潈椤甸潰灏嗚嚜鍔ㄦ墦寮€锛屾垨鐐瑰嚮涓嬫柟鎸夐挳</p>
                <button class="btn" id="openAuthBtn" onclick="openAuthPage()">鎵撳紑鎺堟潈椤甸潰</button>
                <div class="status info" id="waitStatus">鈴?绛夊緟鎺堟潈瀹屾垚...</div>
            </div>
            
            <div id="step3" class="hidden">
                <div class="status success">鉁?鐧诲綍鎴愬姛锛佽处鍙峰凡娣诲姞</div>
                <p style="margin-top:1rem">鎮ㄥ彲浠ュ叧闂椤甸潰浜?/p>
            </div>
            
            <div class="divider">鎴?/div>
            
            <div id="manualSection">
                <p style="font-size:0.875rem;margin-bottom:0.5rem">鎵嬪姩娣诲姞 Token锛?/p>
                <input type="text" class="input" id="accessToken" placeholder="绮樿创 accessToken...">
                <input type="text" class="input" id="refreshToken" placeholder="绮樿创 refreshToken (鍙€?...">
                <button class="btn" onclick="submitManualToken()">娣诲姞璐﹀彿</button>
            </div>
            
            <div id="statusMsg" class="status hidden"></div>
        </div>
        
        <script>
            const sessionId = '{session_id}';
            let verificationUri = null;
            let pollInterval = null;
            
            async function startDeviceFlow() {{
                const btn = document.getElementById('startBtn');
                btn.disabled = true;
                btn.textContent = '鍚姩涓?..';
                
                try {{
                    const r = await fetch('/api/kiro/login/start', {{
                        method: 'POST',
                        headers: {{'Content-Type': 'application/json'}},
                        body: JSON.stringify({{}})
                    }});
                    const d = await r.json();
                    
                    if (d.ok) {{
                        document.getElementById('step1').classList.add('hidden');
                        document.getElementById('step2').classList.remove('hidden');
                        document.getElementById('userCode').textContent = d.user_code;
                        verificationUri = d.verification_uri;
                        
                        // 鑷姩鎵撳紑鎺堟潈椤甸潰
                        window.open(verificationUri, '_blank');
                        
                        // 寮€濮嬭疆璇?                        startPolling();
                    }} else {{
                        showError('鍚姩澶辫触: ' + d.error);
                        btn.disabled = false;
                        btn.textContent = '寮€濮嬬櫥褰?;
                    }}
                }} catch(e) {{
                    showError('缃戠粶閿欒: ' + e.message);
                    btn.disabled = false;
                    btn.textContent = '寮€濮嬬櫥褰?;
                }}
            }}
            
            function openAuthPage() {{
                if (verificationUri) {{
                    window.open(verificationUri, '_blank');
                }}
            }}
            
            function startPolling() {{
                pollInterval = setInterval(async () => {{
                    try {{
                        const r = await fetch('/api/kiro/login/poll');
                        const d = await r.json();
                        
                        if (d.ok && d.completed) {{
                            clearInterval(pollInterval);
                            // 鏇存柊杩滅▼鐧诲綍鐘舵€?                            await fetch('/api/remote-login/' + sessionId + '/complete', {{
                                method: 'POST',
                                headers: {{'Content-Type': 'application/json'}},
                                body: JSON.stringify({{device_flow_completed: true, account_id: d.account_id}})
                            }});
                            
                            document.getElementById('step2').classList.add('hidden');
                            document.getElementById('step3').classList.remove('hidden');
                            document.getElementById('manualSection').classList.add('hidden');
                        }} else if (!d.ok) {{
                            clearInterval(pollInterval);
                            showError(d.error || '杞澶辫触');
                        }}
                    }} catch(e) {{
                        // 蹇界暐缃戠粶閿欒锛岀户缁疆璇?                    }}
                }}, 3000);
            }}
            
            async function submitManualToken() {{
                const accessToken = document.getElementById('accessToken').value.trim();
                const refreshToken = document.getElementById('refreshToken').value.trim();
                
                if (!accessToken) {{
                    showError('璇疯緭鍏?accessToken');
                    return;
                }}
                
                try {{
                    const r = await fetch('/api/accounts/manual', {{
                        method: 'POST',
                        headers: {{'Content-Type': 'application/json'}},
                        body: JSON.stringify({{
                            access_token: accessToken,
                            refresh_token: refreshToken,
                            name: '杩滅▼鐧诲綍璐﹀彿'
                        }})
                    }});
                    const d = await r.json();
                    
                    if (d.ok) {{
                        document.getElementById('step1').classList.add('hidden');
                        document.getElementById('step2').classList.add('hidden');
                        document.getElementById('step3').classList.remove('hidden');
                        document.getElementById('manualSection').classList.add('hidden');
                    }} else {{
                        showError(d.error || '娣诲姞澶辫触');
                    }}
                }} catch(e) {{
                    showError('缃戠粶閿欒: ' + e.message);
                }}
            }}
            
            function showError(msg) {{
                const el = document.getElementById('statusMsg');
                el.className = 'status error';
                el.textContent = '鉂?' + msg;
                el.classList.remove('hidden');
            }}
        </script>
    </body>
    </html>
    """


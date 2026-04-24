"""Kiro registration flow built from the vendored protocol implementation."""

from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from ..credential import KiroCredentials, TokenRefresher
from .kiro_register_core import KiroRegister, _pwd
from .kiro_register_mailbox import BaseMailbox, MailboxAccount, create_mailbox


SESSION_TTL_SECONDS = 15 * 60
MAX_LOG_LINES = 200


@dataclass
class RegistrationSession:
    session_id: str
    email: str
    name: str
    password: str
    password_generated: bool
    proxy: Optional[str]
    client: KiroRegister
    mailbox_provider: Optional[str] = None
    mailbox: Optional[BaseMailbox] = None
    mailbox_account: Optional[MailboxAccount] = None
    mailbox_before_ids: set[str] = field(default_factory=set)
    otp_timeout: int = 120
    created_at: float = field(default_factory=time.time)
    expires_at: float = field(default_factory=lambda: time.time() + SESSION_TTL_SECONDS)
    status: str = "starting"
    logs: List[str] = field(default_factory=list)
    error: Optional[str] = None
    result: Optional[dict] = None
    account_id: Optional[str] = None
    task: Optional[asyncio.Task] = None


_sessions: Dict[str, RegistrationSession] = {}


def _cleanup_expired_sessions() -> None:
    now = time.time()
    expired = [sid for sid, session in _sessions.items() if session.expires_at <= now]
    for sid in expired:
        session = _sessions.pop(sid, None)
        if session and session.task and not session.task.done():
            session.task.cancel()


def _append_log(session: RegistrationSession, message: str) -> None:
    session.logs.append(str(message))
    if len(session.logs) > MAX_LOG_LINES:
        session.logs[:] = session.logs[-MAX_LOG_LINES:]


def _attach_logger(session: RegistrationSession) -> None:
    session.client.log = lambda msg: _append_log(session, msg)


def _friendly_mailbox_error(
    *,
    provider: str | None,
    stage: str,
    exc: Exception,
    proxy: str | None,
) -> RuntimeError:
    provider_name = provider or "mailbox"
    raw = str(exc).strip() or exc.__class__.__name__
    text = f"{exc.__class__.__name__}: {raw}".lower()

    if "country you are requesting from" in text and provider_name == "tempmail_lol":
        return RuntimeError(
            "TempMail.lol 免费接口会限制中国大陆请求。请使用可用的海外代理、付费 TempMail 方案，"
            "或切换到 MoeMail / Testmail / CFWorker 等邮箱服务。"
        )

    if any(token in text for token in ("proxyerror", "remotedisconnected", "unable to connect to proxy")):
        if proxy:
            return RuntimeError(
                f"邮箱服务 {provider_name} 在 {stage} 阶段失败：当前代理无法连通，"
                f"或代理端主动断开连接。原始错误：{raw}"
            )
        return RuntimeError(
            f"邮箱服务 {provider_name} 在 {stage} 阶段失败：网络或代理连接异常。"
            f"原始错误：{raw}"
        )

    if "waiting for otp timed out" in text:
        return RuntimeError(
            f"邮箱服务 {provider_name} 在 {stage} 阶段超时：在 {stage} 等待期内没有收到验证码邮件。"
        )

    return RuntimeError(f"邮箱服务 {provider_name} 在 {stage} 阶段失败：{raw}")


async def _refresh_credentials(credentials: dict) -> dict:
    creds_obj = KiroCredentials.from_dict(credentials)
    try:
        refreshed, _ = await TokenRefresher(creds_obj).refresh()
        if refreshed:
            credentials.update(creds_obj.to_dict())
    except Exception:
        pass
    return credentials


def _require_session(session_id: str) -> RegistrationSession:
    _cleanup_expired_sessions()
    session = _sessions.get(session_id)
    if not session:
        raise RuntimeError("Registration session not found or expired")
    return session


def _build_completion_result(session: RegistrationSession, credentials: dict) -> dict:
    return {
        "email": session.email,
        "name": session.name,
        "password": session.password,
        "password_generated": session.password_generated,
        "generated_password": session.password if session.password_generated else None,
        "credentials": credentials,
        "logs": list(session.logs),
    }


def _set_failed(session: RegistrationSession, exc: Exception | str) -> None:
    message = str(exc).strip() if isinstance(exc, Exception) else str(exc).strip()
    session.error = message or "Unknown registration error"
    session.status = "failed"
    _append_log(session, f"[error] {session.error}")


def _run_until_otp(session: RegistrationSession) -> None:
    client = session.client
    redirect_url = client.step1_kiro_init()
    if not redirect_url:
        raise RuntimeError("InitiateLogin failed")
    if not client.step2_get_wsh(redirect_url):
        raise RuntimeError("Failed to get workflow state handle")
    if not client.step3_signin_flow(session.email):
        raise RuntimeError("Signin flow failed")
    if not client.step4_signup_flow(session.email):
        raise RuntimeError("Signup flow failed")
    if not client.profile_wf_id:
        raise RuntimeError("Profile workflow ID not found")
    client.step5_get_tes_token()
    if not client.step6_profile_load():
        raise RuntimeError("Profile bootstrap failed")
    if client.step7_send_otp(session.email) is None:
        raise RuntimeError("Sending OTP failed")


def _run_after_otp(session: RegistrationSession, otp: str) -> dict:
    client = session.client

    identity = client.step8_create_identity(otp, session.email, session.name)
    if not identity:
        raise RuntimeError("Identity creation failed")

    registration_code = identity.get("registrationCode")
    sign_in_state = identity.get("signInState")
    if not registration_code or not sign_in_state:
        raise RuntimeError("Registration state is incomplete")

    signup_state = client.step9_signup_registration(registration_code, sign_in_state)
    if not signup_state:
        raise RuntimeError("Signup registration failed")

    password_state = client.step10_set_password(session.password, session.email, signup_state)
    if not password_state:
        raise RuntimeError("Password setup failed")

    login_state = client.step11_final_login(session.email, password_state)
    if not login_state:
        raise RuntimeError("Final sign-in failed")

    portal_tokens = client.step12_get_tokens()
    if not portal_tokens:
        raise RuntimeError("Failed to obtain portal tokens")
    if not portal_tokens.get("accessToken"):
        raise RuntimeError("Failed to obtain Kiro access token")

    expires_at = None
    expires_in = portal_tokens.get("expiresIn")
    if expires_in:
        expires_at = (
            datetime.now(timezone.utc) + timedelta(seconds=int(expires_in))
        ).isoformat()

    return {
        "accessToken": portal_tokens.get("accessToken"),
        "refreshToken": portal_tokens.get("refreshToken"),
        "clientId": portal_tokens.get("clientId"),
        "clientSecret": portal_tokens.get("clientSecret"),
        "profileArn": portal_tokens.get("profileArn"),
        "region": "us-east-1",
        "idcRegion": "us-east-1",
        "authMethod": "idc" if portal_tokens.get("clientId") and portal_tokens.get("clientSecret") else "social",
        "expiresAt": expires_at,
        "csrfToken": portal_tokens.get("csrfToken"),
        "sessionToken": portal_tokens.get("sessionToken"),
        "startUrl": "https://view.awsapps.com/start",
        "provider": "BuilderId",
    }


async def _prepare_mailbox(
    *,
    session: RegistrationSession,
    mailbox_provider: str,
    mailbox_config: dict,
) -> None:
    session.status = "preparing_mailbox"
    _append_log(session, f"[mailbox] 正在初始化邮箱服务 {mailbox_provider} ...")

    try:
        mailbox = create_mailbox(
            mailbox_provider,
            mailbox_config,
            session.proxy,
            log_fn=lambda msg: _append_log(session, msg),
        )
        mailbox_account = await asyncio.to_thread(mailbox.get_email)
        email = (mailbox_account.email or "").strip()
        mailbox_before_ids = await asyncio.to_thread(mailbox.get_current_ids, mailbox_account)
    except Exception as exc:
        raise _friendly_mailbox_error(
            provider=mailbox_provider,
            stage="mailbox initialization",
            exc=exc,
            proxy=session.proxy,
        ) from exc

    session.mailbox = mailbox
    session.mailbox_account = mailbox_account
    session.mailbox_before_ids = mailbox_before_ids
    session.email = email
    session.name = session.name or email.split("@", 1)[0] or "Kiro User"
    _append_log(session, f"[mailbox] 已创建邮箱 {session.email}")


async def _run_registration_background(session: RegistrationSession) -> None:
    try:
        session.status = "starting"
        _append_log(session, "[register] 正在启动注册流程...")
        await asyncio.to_thread(_run_until_otp, session)

        if session.mailbox and session.mailbox_account:
            session.status = "waiting_mailbox_otp"
            _append_log(session, f"[mailbox] 正在等待验证码邮件，最长 {session.otp_timeout} 秒...")
            try:
                otp = await asyncio.to_thread(
                    session.mailbox.wait_for_code,
                    session.mailbox_account,
                    keyword="",
                    timeout=session.otp_timeout,
                    before_ids=session.mailbox_before_ids,
                )
            except Exception as exc:
                raise _friendly_mailbox_error(
                    provider=session.mailbox_provider,
                    stage="OTP polling",
                    exc=exc,
                    proxy=session.proxy,
                ) from exc

            _append_log(session, "[mailbox] 已收到验证码，正在提交注册...")
            session.status = "verifying"
            credentials = await asyncio.to_thread(_run_after_otp, session, otp)
            credentials = await _refresh_credentials(credentials)
            session.result = _build_completion_result(session, credentials)
            session.status = "completed"
            _append_log(session, "[register] 注册完成，等待写入账号管理。")
            return

        session.status = "awaiting_otp"
        _append_log(session, "[register] 验证码已发送，请在页面输入验证码继续。")
    except asyncio.CancelledError:
        session.error = "Registration cancelled"
        session.status = "cancelled"
        _append_log(session, "[register] 注册任务已取消。")
        raise
    except Exception as exc:
        _set_failed(session, exc)


async def start_registration(
    *,
    email: str,
    name: str,
    password: Optional[str] = None,
    proxy: Optional[str] = None,
    proxy_info: Optional[dict] = None,
    mailbox_provider: Optional[str] = None,
    mailbox_config: Optional[dict] = None,
    otp_timeout: int = 120,
) -> dict:
    email = (email or "").strip()
    name = (name or "").strip()
    password = (password or "").strip()
    proxy = (proxy or "").strip() or None
    mailbox_provider = (mailbox_provider or "").strip() or None
    mailbox_config = dict(mailbox_config or {})

    if not proxy:
        raise ValueError("Proxy is required")

    session = RegistrationSession(
        session_id=uuid.uuid4().hex,
        email=email,
        name=name or (email.split("@", 1)[0] if email else "Kiro User"),
        password=password or _pwd(),
        password_generated=not bool(password),
        proxy=proxy,
        client=KiroRegister(proxy=proxy, tag=f"REG-{uuid.uuid4().hex[:6]}"),
        mailbox_provider=mailbox_provider,
        otp_timeout=max(30, int(otp_timeout or 120)),
        status="preparing_mailbox" if mailbox_provider else "starting",
    )
    _attach_logger(session)

    if session.proxy:
        _append_log(session, f"[config] proxy={session.proxy}")
        proxy_label = (proxy_info or {}).get("label")
        proxy_endpoint = (proxy_info or {}).get("endpoint")
        if proxy_label:
            if proxy_endpoint:
                _append_log(session, f"[proxy] endpoint={proxy_endpoint}")
            _append_log(session, f"[proxy] region={proxy_label}")
        else:
            _append_log(session, "[proxy] region=unknown")

    if mailbox_provider:
        await _prepare_mailbox(
            session=session,
            mailbox_provider=mailbox_provider,
            mailbox_config=mailbox_config,
        )
    elif not session.email:
        raise ValueError("Email is required")

    if not session.email:
        raise ValueError("Email is required")

    _sessions[session.session_id] = session
    session.task = asyncio.create_task(_run_registration_background(session))

    return {
        "completed": False,
        "session_id": session.session_id,
        "email": session.email,
        "name": session.name,
        "status": session.status,
        "password_generated": session.password_generated,
        "generated_password": session.password if session.password_generated else None,
        "expires_in": int(session.expires_at - time.time()),
        "logs": list(session.logs),
    }


async def verify_registration(*, session_id: str, otp: str) -> dict:
    session = _require_session(session_id)
    otp = (otp or "").strip()
    if not otp:
        raise ValueError("OTP is required")
    if session.status == "completed" and session.result:
        return session.result
    if session.status == "failed":
        raise RuntimeError(session.error or "Registration failed")

    session.status = "verifying"
    session.error = None
    _append_log(session, "[register] 正在校验验证码...")
    try:
        credentials = await asyncio.to_thread(_run_after_otp, session, otp)
    except Exception as exc:
        session.error = str(exc)
        session.status = "awaiting_otp"
        _append_log(session, f"[error] {session.error}")
        raise

    credentials = await _refresh_credentials(credentials)
    session.result = _build_completion_result(session, credentials)
    session.status = "completed"
    _append_log(session, "[register] 注册完成，等待写入账号管理。")
    return session.result


def cancel_registration(session_id: str) -> bool:
    _cleanup_expired_sessions()
    session = _sessions.pop(session_id, None)
    if not session:
        return False
    if session.task and not session.task.done():
        session.task.cancel()
    return True


def get_registration_result(session_id: str) -> Optional[dict]:
    return _require_session(session_id).result


def set_registration_account_id(session_id: str, account_id: str) -> None:
    session = _require_session(session_id)
    session.account_id = account_id


def get_registration_status(session_id: str) -> dict:
    session = _require_session(session_id)
    return {
        "session_id": session.session_id,
        "email": session.email,
        "name": session.name,
        "status": session.status,
        "expires_in": max(0, int(session.expires_at - time.time())),
        "password_generated": session.password_generated,
        "generated_password": session.password if session.password_generated else None,
        "mailbox_provider": session.mailbox_provider,
        "logs": list(session.logs),
        "error": session.error,
        "completed": session.status == "completed",
        "account_id": session.account_id,
    }

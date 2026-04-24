"""Token refresher."""

import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from typing import Tuple

import httpx

from .fingerprint import generate_machine_id, get_kiro_version, get_system_info
from .types import KiroCredentials
from ..http_client import get_httpx_verify_setting


class TokenRefresher:
    """Refresh social or IDC credentials."""

    KIRO_API_URL = "https://q.us-east-1.amazonaws.com/generateAssistantResponse"

    def __init__(self, credentials: KiroCredentials):
        self.credentials = credentials

    def _resolve_auth_method(self) -> str:
        method = (self.credentials.auth_method or "").strip().lower()
        if method in {"idc", "builder-id", "builder_id"}:
            return "idc"
        if method == "social":
            return "social"
        if self.credentials.client_id and self.credentials.client_secret:
            return "idc"
        return "social"

    def get_refresh_url(self) -> str:
        """Return the upstream refresh endpoint for the current credential type."""
        auth_method = self._resolve_auth_method()
        region = (self.credentials.region or "us-east-1").strip()
        idc_region = (self.credentials.idc_region or self.credentials.region or "us-east-1").strip()

        if auth_method == "idc":
            return f"https://oidc.{idc_region}.amazonaws.com/token"
        return f"https://prod.{region}.auth.desktop.kiro.dev/refreshToken"

    def validate_refresh_token(self) -> Tuple[bool, str]:
        """Validate refresh token shape before hitting upstream."""
        refresh_token = self.credentials.refresh_token

        if not refresh_token:
            return False, "缺少 refresh_token"
        if len(refresh_token.strip()) == 0:
            return False, "refresh_token 为空"
        if len(refresh_token) < 100 or refresh_token.endswith("..."):
            return False, f"refresh_token 可能被截断（长度 {len(refresh_token)}）"

        return True, ""

    def _get_machine_id(self) -> str:
        """Build a stable machine id for the current credential."""
        return generate_machine_id(
            profile_arn=self.credentials.profile_arn,
            client_id=self.credentials.client_id,
            uuid=getattr(self.credentials, "uuid", None),
        )

    def _apply_refresh_payload(self, data: dict) -> str:
        new_token = data.get("accessToken") or data.get("access_token")
        if not new_token:
            raise ValueError("响应中没有 accessToken")

        self.credentials.access_token = new_token

        if rt := data.get("refreshToken") or data.get("refresh_token"):
            self.credentials.refresh_token = rt
        if arn := data.get("profileArn"):
            self.credentials.profile_arn = arn
        if session_token := data.get("sessionToken") or data.get("session_token"):
            self.credentials.session_token = session_token
        if start_url := data.get("startUrl") or data.get("start_url"):
            self.credentials.start_url = start_url

        expires_in = data.get("expiresIn") or data.get("expires_in")
        if expires_in:
            expires_at = datetime.now(timezone.utc) + timedelta(seconds=int(expires_in))
            self.credentials.expires_at = expires_at.isoformat()

        self.credentials.last_refresh = datetime.now(timezone.utc).isoformat()
        return new_token

    async def _probe_kiro_chat_token(self, access_token: str) -> bool:
        """Return False only when Kiro clearly rejects the token as invalid."""
        access_token = (access_token or "").strip()
        if not access_token:
            return False
        auth_method = self._resolve_auth_method()

        machine_id = self._get_machine_id()
        kiro_version = get_kiro_version()
        os_name, node_version = get_system_info()
        headers = {
            "content-type": "application/json",
            "x-amzn-codewhisperer-optout": "true",
            "x-amzn-kiro-agent-mode": "vibe",
            "x-amz-user-agent": f"aws-sdk-js/1.0.0 KiroIDE-{kiro_version}-{machine_id}",
            "user-agent": (
                "aws-sdk-js/1.0.0 ua/2.1 "
                f"os/{os_name} lang/js md/nodejs#{node_version} "
                f"api/codewhispererruntime#1.0.0 m/E KiroIDE-{kiro_version}-{machine_id}"
            ),
            "amz-sdk-invocation-id": str(uuid.uuid4()),
            "amz-sdk-request": "attempt=1; max=1",
            "authorization": f"Bearer {access_token}",
            "connection": "close",
        }
        user_input = {
            "content": "ping",
            "modelId": "claude-haiku-4.5",
            "origin": "AI_EDITOR",
        }
        conversation_state = {
            "agentContinuationId": str(uuid.uuid4()),
            "agentTaskType": "vibe",
            "chatTriggerType": "MANUAL",
            "conversationId": str(uuid.uuid4()),
            "currentMessage": {"userInputMessage": user_input},
        }
        payload = {"conversationState": conversation_state}
        if auth_method != "idc" and self.credentials.profile_arn:
            conversation_state["profileArn"] = self.credentials.profile_arn
            payload["profileArn"] = self.credentials.profile_arn

        try:
            async with httpx.AsyncClient(verify=get_httpx_verify_setting(), timeout=30) as client:
                resp = await client.post(self.KIRO_API_URL, headers=headers, json=payload)
        except Exception:
            return True

        if resp.status_code == 200:
            return True
        if resp.status_code not in (401, 403):
            return True

        body = (resp.text or "").lower()
        return not (
            "bearer token included in the request is invalid" in body
            or "invalid token" in body
            or "unauthorized" in body
            or "not authorized" in body
        )

    async def _repair_idc_token_with_session(self) -> Tuple[bool, str]:
        """Use an existing portal session to silently mint a fresh IDC token."""
        session_token = (self.credentials.session_token or "").strip()
        if not session_token:
            return False, "IDC 凭证缺少 sessionToken，无法静默修复 invalid bearer"

        try:
            from ..auth.kiro_register_core import KiroRegister

            helper = KiroRegister(tag="IDC-REFRESH")
            helper.log = lambda _msg: None
            repaired = await asyncio.to_thread(helper.step12f_device_auth, session_token)
        except Exception as e:
            return False, f"IDC session repair 异常: {e}"

        if not repaired or not repaired.get("accessToken"):
            return False, "IDC session repair 未能换回可用 token"

        repaired.setdefault("sessionToken", session_token)
        if self.credentials.start_url and not repaired.get("startUrl"):
            repaired["startUrl"] = self.credentials.start_url
        if self.credentials.profile_arn and not repaired.get("profileArn"):
            repaired["profileArn"] = self.credentials.profile_arn

        try:
            new_token = self._apply_refresh_payload(repaired)
        except Exception as e:
            return False, f"IDC session repair 响应无效: {e}"

        if not await self._probe_kiro_chat_token(new_token):
            return False, "IDC session repair 后的 token 仍被 Kiro 对话接口拒绝"

        return True, new_token

    async def refresh(self) -> Tuple[bool, str]:
        """Refresh token and return `(success, new_token_or_error)`."""
        is_valid, error = self.validate_refresh_token()
        if not is_valid:
            return False, error

        refresh_url = self.get_refresh_url()
        auth_method = self._resolve_auth_method()
        self.credentials.auth_method = auth_method
        if auth_method == "idc":
            self.credentials.profile_arn = None

        machine_id = self._get_machine_id()
        kiro_version = get_kiro_version()

        try:
            async with httpx.AsyncClient(verify=get_httpx_verify_setting(), timeout=30) as client:
                if auth_method == "idc":
                    if not self.credentials.client_id or not self.credentials.client_secret:
                        return False, "IDC 认证缺少 client_id 或 client_secret"

                    body = {
                        "refreshToken": self.credentials.refresh_token,
                        "clientId": self.credentials.client_id,
                        "clientSecret": self.credentials.client_secret,
                        "grantType": "refresh_token",
                    }
                    headers = {
                        "Content-Type": "application/json",
                        "x-amz-user-agent": f"aws-sdk-js/3.738.0 KiroIDE-{kiro_version}-{machine_id}",
                        "User-Agent": "node",
                    }
                else:
                    body = {"refreshToken": self.credentials.refresh_token}
                    headers = {
                        "Content-Type": "application/json",
                        "User-Agent": f"KiroIDE-{kiro_version}-{machine_id}",
                        "Accept": "application/json, text/plain, */*",
                    }

                resp = await client.post(refresh_url, json=body, headers=headers)

                if resp.status_code != 200:
                    error_text = resp.text
                    if resp.status_code == 401:
                        return False, "凭证已过期或无效，需要重新登录"
                    if resp.status_code == 429:
                        return False, "请求过于频繁，请稍后重试"
                    return False, f"刷新失败: {resp.status_code} - {error_text[:200]}"

                try:
                    data = resp.json()
                except Exception:
                    return False, f"刷新响应不是 JSON: {resp.text[:200]}"

                try:
                    new_token = self._apply_refresh_payload(data)
                except Exception as e:
                    return False, str(e)

                if auth_method == "idc" and not await self._probe_kiro_chat_token(new_token):
                    repaired, repair_result = await self._repair_idc_token_with_session()
                    if repaired:
                        return True, repair_result
                    return False, (
                        "IDC refresh 成功，但 Kiro 对话接口仍然拒绝 bearer token；"
                        f"{repair_result}"
                    )

                return True, new_token

        except Exception as e:
            return False, f"刷新异常: {str(e)}"

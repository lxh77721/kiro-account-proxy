"""Lightweight mailbox providers reused by the Kiro registration flow."""

from __future__ import annotations

import html
import hashlib
import json
import random
import re
import string
import time
import quopri
from abc import ABC, abstractmethod
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Callable, Optional
from urllib.parse import urlencode, urlparse

import requests

try:
    import urllib3
    from urllib3.exceptions import InsecureRequestWarning

    urllib3.disable_warnings(InsecureRequestWarning)
except Exception:
    pass


DEFAULT_LAOUDO_API_URL = "https://laoudo.com/api/email"
DEFAULT_TEMPMAIL_LOL_API_URL = "https://api.tempmail.lol/v2"
DEFAULT_TESTMAIL_API_URL = "https://api.testmail.app/api/json"


@dataclass
class MailboxAccount:
    email: str
    account_id: str = ""
    extra: dict | None = None


class BaseMailbox(ABC):
    @abstractmethod
    def get_email(self) -> MailboxAccount:
        """Allocate an email inbox."""

    @abstractmethod
    def get_current_ids(self, account: MailboxAccount) -> set[str]:
        """Return current message ids to filter old emails."""

    @abstractmethod
    def wait_for_code(
        self,
        account: MailboxAccount,
        *,
        keyword: str = "",
        timeout: int = 120,
        before_ids: set[str] | None = None,
        code_pattern: str | None = None,
    ) -> str:
        """Wait until a verification code arrives."""


class LoggingMailboxMixin:
    def __init__(self, *, log_fn: Callable[[str], None] | None = None):
        self._log_fn = log_fn

    def _log(self, message: str) -> None:
        if self._log_fn:
            self._log_fn(str(message))


@contextmanager
def _suppress_insecure_warning():
    try:
        import warnings
        from urllib3.exceptions import InsecureRequestWarning

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", InsecureRequestWarning)
            yield
    except Exception:
        yield


def _normalize_api_base_url(value: str | None, *, default: str, label: str) -> str:
    raw = str(value or "").strip() or default
    if not raw:
        raise ValueError(f"{label} is required")
    if "://" not in raw:
        raw = f"https://{raw.lstrip('/')}"
    parsed = urlparse(raw)
    if not parsed.scheme or not parsed.netloc:
        raise ValueError(f"Invalid {label}: {value!r}")
    return raw.rstrip("/")


def _proxy_dict(proxy: str | None) -> Optional[dict]:
    proxy = str(proxy or "").strip()
    return {"http": proxy, "https": proxy} if proxy else None


def _extract_code(text: str, code_pattern: str | None = None) -> str | None:
    pattern = code_pattern or r"(?<!#)(?<!\d)(\d{6})(?!\d)"
    match = re.search(pattern, str(text or ""))
    if not match:
        return None
    return match.group(1) if match.groups() else match.group(0)


def _normalize_mail_text(*parts: object) -> str:
    chunks: list[str] = []
    for part in parts:
        value = str(part or "")
        if not value:
            continue
        chunks.append(value)

        # Some providers return quoted-printable fragments in body/html fields.
        if "=" in value:
            try:
                decoded = quopri.decodestring(value).decode("utf-8", errors="ignore")
                if decoded and decoded != value:
                    chunks.append(decoded)
            except Exception:
                pass

        unescaped = html.unescape(value)
        if unescaped and unescaped != value:
            chunks.append(unescaped)
            try:
                decoded = quopri.decodestring(unescaped).decode("utf-8", errors="ignore")
                if decoded and decoded != unescaped:
                    chunks.append(decoded)
            except Exception:
                pass

    combined = " ".join(chunks)
    combined = re.sub(r"<[^>]+>", " ", combined)
    combined = combined.replace("\u200b", " ").replace("\xa0", " ")
    combined = re.sub(r"\s+", " ", combined)
    return combined.strip()


def _mail_item_id(item: dict) -> str:
    direct = str(
        item.get("id")
        or item.get("_id")
        or item.get("messageId")
        or item.get("mailId")
        or ""
    ).strip()
    if direct:
        return direct

    basis = {
        "date": item.get("date"),
        "from": item.get("from") or item.get("sender"),
        "to": item.get("to") or item.get("recipient"),
        "subject": item.get("subject"),
        "body": item.get("body"),
        "html": item.get("html"),
        "text": item.get("text"),
        "content": item.get("content"),
    }
    raw = json.dumps(basis, ensure_ascii=False, sort_keys=True, default=str)
    if not raw.strip("{}"):
        return ""
    return "msg-" + hashlib.md5(raw.encode("utf-8", errors="ignore")).hexdigest()


class TempMailLolMailbox(LoggingMailboxMixin, BaseMailbox):
    def __init__(
        self,
        *,
        proxy: str | None = None,
        api_url: str = "",
        domain: str = "",
        prefix: str = "",
        log_fn: Callable[[str], None] | None = None,
    ):
        super().__init__(log_fn=log_fn)
        self.api = (api_url or DEFAULT_TEMPMAIL_LOL_API_URL).rstrip("/")
        self.proxy = _proxy_dict(proxy)
        self.domain = str(domain or "").strip()
        self.prefix = str(prefix or "").strip()

    def get_email(self) -> MailboxAccount:
        payload = {}
        if self.domain:
            payload["domain"] = self.domain
        if self.prefix:
            payload["prefix"] = self.prefix
        self._log(
            "[mailbox] TempMail.lol 正在创建邮箱"
            + (
                f" (domain={self.domain or 'random'}, prefix={self.prefix or 'random'})"
            )
        )
        response = requests.post(
            f"{self.api}/inbox/create",
            json=payload,
            proxies=self.proxy,
            timeout=15,
            verify=False,
        )
        response.raise_for_status()
        data = response.json()
        email = str(data.get("address") or data.get("email") or "").strip()
        token = str(data.get("token") or "").strip()
        if not email or not token:
            raise RuntimeError(f"TempMail.lol create inbox failed: {response.text[:300]}")
        self._log(f"[mailbox] TempMail.lol 已创建邮箱: {email}")
        return MailboxAccount(email=email, account_id=token)

    def get_current_ids(self, account: MailboxAccount) -> set[str]:
        try:
            response = requests.get(
                f"{self.api}/inbox",
                params={"token": account.account_id},
                proxies=self.proxy,
                timeout=10,
                verify=False,
            )
            emails = response.json().get("emails", [])
            ids = {_mail_item_id(item) for item in emails}
            ids.discard("")
            self._log(f"[mailbox] TempMail.lol 当前已有邮件 {len(emails)} 封，可识别邮件 {len(ids)} 封")
            return ids
        except Exception:
            return set()

    def wait_for_code(
        self,
        account: MailboxAccount,
        *,
        keyword: str = "",
        timeout: int = 120,
        before_ids: set[str] | None = None,
        code_pattern: str | None = None,
    ) -> str:
        seen = set(before_ids or [])
        start = time.time()
        attempt = 0
        while time.time() - start < timeout:
            attempt += 1
            try:
                response = requests.get(
                    f"{self.api}/inbox",
                    params={"token": account.account_id},
                    proxies=self.proxy,
                    timeout=10,
                    verify=False,
                )
                response.raise_for_status()
                emails = response.json().get("emails", [])
                self._log(
                    f"[mailbox] TempMail.lol 第 {attempt} 次轮询，收件箱共有 {len(emails)} 封邮件"
                )
                for item in sorted(emails, key=lambda row: row.get("date", 0), reverse=True):
                    message_id = _mail_item_id(item)
                    if not message_id:
                        self._log(
                            "[mailbox] 收到一封无法生成消息指纹的邮件，keys="
                            + ",".join(sorted(item.keys()))
                        )
                        continue
                    if message_id in seen:
                        continue
                    seen.add(message_id)
                    subject = str(item.get("subject") or "").strip()
                    sender = str(item.get("from") or item.get("sender") or "").strip()
                    self._log(
                        f"[mailbox] 检查新邮件 id={message_id} subject={subject or '(no subject)'} from={sender or '-'}"
                    )
                    self._log(
                        "[mailbox] 邮件字段: " + ",".join(sorted(item.keys()))
                    )
                    text = _normalize_mail_text(
                        item.get("subject"),
                        item.get("body"),
                        item.get("html"),
                        item.get("text"),
                        item.get("content"),
                    )
                    if keyword and keyword.lower() not in text.lower():
                        continue
                    code = _extract_code(text, code_pattern)
                    if code:
                        self._log(f"[mailbox] 已提取到验证码: {code}")
                        return code
                    snippet = text[:160] if text else "(empty)"
                    self._log(f"[mailbox] 未在邮件中提取到验证码，正文片段: {snippet}")
            except Exception as exc:
                self._log(f"[mailbox] TempMail.lol 轮询异常: {exc}")
            time.sleep(3)
        raise TimeoutError(f"Waiting for OTP timed out after {timeout}s")


class DuckMailMailbox(BaseMailbox):
    def __init__(
        self,
        *,
        api_url: str,
        provider_url: str,
        bearer: str,
        proxy: str | None = None,
    ):
        self.api = _normalize_api_base_url(api_url, default="", label="DuckMail API URL")
        self.provider_url = _normalize_api_base_url(provider_url, default="", label="DuckMail provider URL")
        self.bearer = str(bearer or "").strip()
        self.proxy = _proxy_dict(proxy)
        if not self.bearer:
            raise ValueError("DuckMail bearer is required")

    def _headers(self) -> dict:
        return {
            "authorization": f"Bearer {self.bearer}",
            "content-type": "application/json",
            "x-api-provider-base-url": self.provider_url,
        }

    def get_email(self) -> MailboxAccount:
        username = "".join(random.choices(string.ascii_lowercase + string.digits, k=10))
        password = "Test" + "".join(random.choices(string.digits, k=8)) + "!"
        domain = self.provider_url.replace("https://api.", "").replace("https://", "")
        address = f"{username}@{domain}"
        response = requests.post(
            f"{self.api}/api/mail?endpoint=%2Faccounts",
            json={"address": address, "password": password},
            headers=self._headers(),
            proxies=self.proxy,
            timeout=15,
            verify=False,
        )
        response.raise_for_status()
        email = str(response.json().get("address") or address).strip()

        login_response = requests.post(
            f"{self.api}/api/mail?endpoint=%2Ftoken",
            json={"address": email, "password": password},
            headers=self._headers(),
            proxies=self.proxy,
            timeout=15,
            verify=False,
        )
        login_response.raise_for_status()
        token = str(login_response.json().get("token") or "").strip()
        if not token:
            raise RuntimeError("DuckMail login did not return a token")
        return MailboxAccount(email=email, account_id=token)

    def get_current_ids(self, account: MailboxAccount) -> set[str]:
        try:
            response = requests.get(
                f"{self.api}/api/mail?endpoint=%2Fmessages%3Fpage%3D1",
                headers={
                    "authorization": f"Bearer {account.account_id}",
                    "x-api-provider-base-url": self.provider_url,
                },
                proxies=self.proxy,
                timeout=10,
                verify=False,
            )
            return {
                str(item.get("id", ""))
                for item in response.json().get("hydra:member", [])
                if item.get("id")
            }
        except Exception:
            return set()

    def wait_for_code(
        self,
        account: MailboxAccount,
        *,
        keyword: str = "",
        timeout: int = 120,
        before_ids: set[str] | None = None,
        code_pattern: str | None = None,
    ) -> str:
        seen = set(before_ids or [])
        start = time.time()
        while time.time() - start < timeout:
            try:
                response = requests.get(
                    f"{self.api}/api/mail?endpoint=%2Fmessages%3Fpage%3D1",
                    headers={
                        "authorization": f"Bearer {account.account_id}",
                        "x-api-provider-base-url": self.provider_url,
                    },
                    proxies=self.proxy,
                    timeout=10,
                    verify=False,
                )
                messages = response.json().get("hydra:member", [])
                for message in messages:
                    message_id = str(message.get("id") or message.get("msgid") or "")
                    if not message_id or message_id in seen:
                        continue
                    seen.add(message_id)

                    try:
                        detail_response = requests.get(
                            f"{self.api}/api/mail?endpoint=%2Fmessages%2F{message_id}",
                            headers={
                                "authorization": f"Bearer {account.account_id}",
                                "x-api-provider-base-url": self.provider_url,
                            },
                            proxies=self.proxy,
                            timeout=10,
                            verify=False,
                        )
                        detail = detail_response.json()
                        text = " ".join(
                            str(detail.get(key) or "")
                            for key in ("subject", "text", "html")
                        )
                    except Exception:
                        text = str(message.get("subject") or "")

                    if keyword and keyword.lower() not in text.lower():
                        continue
                    code = _extract_code(text, code_pattern)
                    if code:
                        return code
            except Exception:
                pass
            time.sleep(3)
        raise TimeoutError(f"Waiting for OTP timed out after {timeout}s")


class CFWorkerMailbox(BaseMailbox):
    def __init__(
        self,
        *,
        api_url: str,
        admin_token: str = "",
        domain: str = "",
        fingerprint: str = "",
        proxy: str | None = None,
    ):
        self.api = _normalize_api_base_url(api_url, default="", label="CFWorker API URL")
        self.admin_token = str(admin_token or "").strip()
        self.domain = str(domain or "").strip()
        self.fingerprint = str(fingerprint or "").strip()
        self.proxy = _proxy_dict(proxy)
        if not self.admin_token:
            raise ValueError("CFWorker admin token is required")

    def _headers(self) -> dict:
        headers = {
            "accept": "application/json, text/plain, */*",
            "content-type": "application/json",
            "x-admin-auth": self.admin_token,
        }
        if self.fingerprint:
            headers["x-fingerprint"] = self.fingerprint
        return headers

    def get_email(self) -> MailboxAccount:
        name = "".join(random.choices(string.ascii_lowercase + string.digits, k=10))
        payload = {"enablePrefix": True, "name": name}
        if self.domain:
            payload["domain"] = self.domain
        response = requests.post(
            f"{self.api}/admin/new_address",
            json=payload,
            headers=self._headers(),
            proxies=self.proxy,
            timeout=15,
            verify=False,
        )
        response.raise_for_status()
        data = response.json()
        email = str(data.get("email") or data.get("address") or "").strip()
        token = str(data.get("token") or data.get("id") or "").strip()
        if not email:
            raise RuntimeError(f"CFWorker did not return an email: {response.text[:300]}")
        return MailboxAccount(email=email, account_id=token or email)

    def _fetch_messages(self, email: str) -> list[dict]:
        response = requests.get(
            f"{self.api}/admin/address",
            params={"address": email},
            headers=self._headers(),
            proxies=self.proxy,
            timeout=15,
            verify=False,
        )
        response.raise_for_status()
        data = response.json()
        messages = data.get("mails") or data.get("messages") or data.get("emails") or []
        return messages if isinstance(messages, list) else []

    def get_current_ids(self, account: MailboxAccount) -> set[str]:
        try:
            return {
                str(item.get("id") or item.get("mailId") or item.get("messageId") or "")
                for item in self._fetch_messages(account.email)
                if item.get("id") or item.get("mailId") or item.get("messageId")
            }
        except Exception:
            return set()

    def wait_for_code(
        self,
        account: MailboxAccount,
        *,
        keyword: str = "",
        timeout: int = 120,
        before_ids: set[str] | None = None,
        code_pattern: str | None = None,
    ) -> str:
        seen = set(before_ids or [])
        start = time.time()
        while time.time() - start < timeout:
            try:
                for message in self._fetch_messages(account.email):
                    message_id = str(
                        message.get("id") or message.get("mailId") or message.get("messageId") or ""
                    )
                    if not message_id or message_id in seen:
                        continue
                    seen.add(message_id)
                    text = " ".join(
                        str(message.get(key) or "")
                        for key in ("subject", "content", "html", "text", "body")
                    )
                    if keyword and keyword.lower() not in text.lower():
                        continue
                    code = _extract_code(text, code_pattern)
                    if code:
                        return code
            except Exception:
                pass
            time.sleep(3)
        raise TimeoutError(f"Waiting for OTP timed out after {timeout}s")


class FreemailMailbox(BaseMailbox):
    def __init__(
        self,
        *,
        api_url: str,
        admin_token: str = "",
        username: str = "",
        password: str = "",
        proxy: str | None = None,
    ):
        self.api = _normalize_api_base_url(api_url, default="", label="Freemail API URL")
        self.admin_token = str(admin_token or "").strip()
        self.username = str(username or "").strip()
        self.password = str(password or "")
        self.proxy = _proxy_dict(proxy)
        self.session: requests.Session | None = None
        if not self.admin_token and not (self.username and self.password):
            raise ValueError("Freemail requires admin_token or username/password")

    def _get_session(self) -> requests.Session:
        if self.session is not None:
            return self.session
        session = requests.Session()
        session.proxies = self.proxy or {}
        session.verify = False
        if self.admin_token:
            session.headers.update({"Authorization": f"Bearer {self.admin_token}"})
        elif self.username and self.password:
            session.post(
                f"{self.api}/api/login",
                json={"username": self.username, "password": self.password},
                timeout=15,
            )
        self.session = session
        return session

    def get_email(self) -> MailboxAccount:
        response = self._get_session().get(f"{self.api}/api/generate", timeout=15)
        response.raise_for_status()
        email = str(response.json().get("email") or "").strip()
        if not email:
            raise RuntimeError(f"Freemail did not return an email: {response.text[:300]}")
        return MailboxAccount(email=email, account_id=email)

    def get_current_ids(self, account: MailboxAccount) -> set[str]:
        try:
            response = self._get_session().get(
                f"{self.api}/api/emails",
                params={"mailbox": account.email, "limit": 50},
                timeout=10,
            )
            return {str(item.get("id", "")) for item in response.json() if item.get("id")}
        except Exception:
            return set()

    def wait_for_code(
        self,
        account: MailboxAccount,
        *,
        keyword: str = "",
        timeout: int = 120,
        before_ids: set[str] | None = None,
        code_pattern: str | None = None,
    ) -> str:
        seen = set(before_ids or [])
        start = time.time()
        while time.time() - start < timeout:
            try:
                response = self._get_session().get(
                    f"{self.api}/api/emails",
                    params={"mailbox": account.email, "limit": 20},
                    timeout=10,
                )
                for item in response.json():
                    message_id = str(item.get("id", ""))
                    if not message_id or message_id in seen:
                        continue
                    seen.add(message_id)
                    code = str(item.get("verification_code") or "").strip()
                    if code and code.lower() != "none":
                        return code
                    text = " ".join(str(item.get(key) or "") for key in ("preview", "subject", "html", "text"))
                    if keyword and keyword.lower() not in text.lower():
                        continue
                    extracted = _extract_code(text, code_pattern)
                    if extracted:
                        return extracted
            except Exception:
                pass
            time.sleep(3)
        raise TimeoutError(f"Waiting for OTP timed out after {timeout}s")


class MoeMailMailbox(BaseMailbox):
    _PREFERRED_DOMAINS = ("sall.cc", "cnmlgb.de", "zhooo.org", "coolkid.icu")

    def __init__(
        self,
        *,
        api_url: str,
        username: str = "",
        password: str = "",
        session_token: str = "",
        proxy: str | None = None,
    ):
        self.api = _normalize_api_base_url(api_url, default="", label="MoeMail API URL")
        self.proxy = _proxy_dict(proxy)
        self.configured_username = str(username or "").strip()
        self.configured_password = str(password or "")
        self.configured_session_token = str(session_token or "").strip()
        self.session_token = self.configured_session_token or None
        self.session: requests.Session | None = None
        self.username = self.configured_username
        self.password = self.configured_password

    def _new_session(self) -> requests.Session:
        session = requests.Session()
        session.proxies = self.proxy or {}
        session.verify = False
        session.headers.update(
            {
                "user-agent": (
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36"
                ),
                "origin": self.api,
                "referer": f"{self.api}/zh-CN/login",
            }
        )
        return session

    def _extract_session_token(self, session: requests.Session) -> str:
        for cookie in session.cookies:
            if "session-token" in cookie.name:
                return cookie.value
        return ""

    def _apply_session_token(self, session: requests.Session, token: str) -> None:
        domain = urlparse(self.api).hostname or ""
        for name in (
            "__Secure-authjs.session-token",
            "authjs.session-token",
            "__Secure-next-auth.session-token",
            "next-auth.session-token",
        ):
            session.cookies.set(name, token, domain=domain, path="/")
            session.cookies.set(name, token, path="/")

    def _login_with_existing_account(self) -> str:
        session = self._new_session()
        if self.configured_session_token:
            self._apply_session_token(session, self.configured_session_token)
            self.session = session
            self.session_token = self.configured_session_token
            return self.configured_session_token

        if not (self.configured_username and self.configured_password):
            raise RuntimeError("MoeMail requires session_token or username/password")

        with _suppress_insecure_warning():
            csrf_response = session.get(f"{self.api}/api/auth/csrf", timeout=10)
            csrf = csrf_response.json().get("csrfToken", "")
            login_response = session.post(
                f"{self.api}/api/auth/callback/credentials",
                headers={"content-type": "application/x-www-form-urlencoded"},
                data=urlencode(
                    {
                        "username": self.configured_username,
                        "password": self.configured_password,
                        "csrfToken": csrf,
                        "redirect": "false",
                        "callbackUrl": self.api,
                    }
                ),
                allow_redirects=True,
                timeout=15,
            )
        token = self._extract_session_token(session)
        if not token:
            raise RuntimeError(
                "MoeMail login failed: session-token cookie not found "
                f"(HTTP {login_response.status_code})"
            )
        self.session = session
        self.session_token = token
        self.username = self.configured_username
        self.password = self.configured_password
        return token

    def _register_and_login(self) -> str:
        session = self._new_session()
        self.username = "".join(random.choices(string.ascii_lowercase + string.digits, k=12))
        self.password = "Test" + "".join(random.choices(string.digits, k=8)) + "!"

        with _suppress_insecure_warning():
            register_response = session.post(
                f"{self.api}/api/auth/register",
                json={
                    "username": self.username,
                    "password": self.password,
                    "turnstileToken": "",
                },
                timeout=15,
            )
        if register_response.status_code >= 400:
            try:
                error_message = register_response.json().get("error") or register_response.text
            except Exception:
                error_message = register_response.text
            raise RuntimeError(f"MoeMail register failed: {str(error_message).strip()}")

        with _suppress_insecure_warning():
            csrf_response = session.get(f"{self.api}/api/auth/csrf", timeout=10)
            csrf = csrf_response.json().get("csrfToken", "")
            login_response = session.post(
                f"{self.api}/api/auth/callback/credentials",
                headers={"content-type": "application/x-www-form-urlencoded"},
                data=urlencode(
                    {
                        "username": self.username,
                        "password": self.password,
                        "csrfToken": csrf,
                        "redirect": "false",
                        "callbackUrl": self.api,
                    }
                ),
                allow_redirects=True,
                timeout=15,
            )
        token = self._extract_session_token(session)
        if not token:
            raise RuntimeError(
                "MoeMail login failed after register: session-token cookie not found "
                f"(HTTP {login_response.status_code})"
            )
        self.session = session
        self.session_token = token
        return token

    def _ensure_session(self) -> str:
        if self.session is not None and self.session_token:
            return self.session_token
        if self.configured_session_token or self.configured_username:
            return self._login_with_existing_account()
        return self._register_and_login()

    def get_email(self) -> MailboxAccount:
        self._ensure_session()
        name = "".join(random.choices(string.ascii_letters + string.digits, k=8))
        domain = "sall.cc"
        try:
            response = self.session.get(f"{self.api}/api/config", timeout=10)
            domains = [
                item.strip()
                for item in str(response.json().get("emailDomains", "sall.cc")).split(",")
                if item.strip()
            ]
            preferred = [item for item in self._PREFERRED_DOMAINS if item in domains]
            if preferred:
                domain = random.choice(preferred)
            elif domains:
                domain = random.choice(domains)
        except Exception:
            pass

        response = self.session.post(
            f"{self.api}/api/emails/generate",
            json={"name": name, "domain": domain, "expiryTime": 86400000},
            timeout=15,
        )
        data = response.json()
        email = str(data.get("email") or data.get("address") or "").strip()
        email_id = str(data.get("id") or "").strip()
        if not email or not email_id:
            error_message = data.get("error") or data.get("message") or response.text
            raise RuntimeError(f"MoeMail generate email failed: {str(error_message).strip()}")
        return MailboxAccount(email=email, account_id=email_id)

    def get_current_ids(self, account: MailboxAccount) -> set[str]:
        try:
            response = self.session.get(f"{self.api}/api/emails/{account.account_id}", timeout=10)
            return {
                str(item.get("id", ""))
                for item in response.json().get("messages", [])
                if item.get("id")
            }
        except Exception:
            return set()

    def wait_for_code(
        self,
        account: MailboxAccount,
        *,
        keyword: str = "",
        timeout: int = 120,
        before_ids: set[str] | None = None,
        code_pattern: str | None = None,
    ) -> str:
        seen = set(before_ids or [])
        start = time.time()
        while time.time() - start < timeout:
            try:
                response = self.session.get(f"{self.api}/api/emails/{account.account_id}", timeout=10)
                for item in response.json().get("messages", []):
                    message_id = str(item.get("id", ""))
                    if not message_id or message_id in seen:
                        continue
                    seen.add(message_id)
                    text = " ".join(
                        str(item.get(key) or "")
                        for key in ("content", "text", "body", "html", "subject")
                    )
                    if keyword and keyword.lower() not in text.lower():
                        continue
                    code = _extract_code(text, code_pattern)
                    if code:
                        return code
            except Exception:
                pass
            time.sleep(3)
        raise TimeoutError(f"Waiting for OTP timed out after {timeout}s")


class TestmailMailbox(BaseMailbox):
    def __init__(
        self,
        *,
        api_url: str = "",
        api_key: str = "",
        namespace: str = "",
        tag_prefix: str = "",
        proxy: str | None = None,
    ):
        self.api = _normalize_api_base_url(
            api_url,
            default=DEFAULT_TESTMAIL_API_URL,
            label="Testmail API URL",
        )
        self.api_key = str(api_key or "").strip()
        self.namespace = str(namespace or "").strip()
        self.tag_prefix = str(tag_prefix or "").strip().strip(".")
        self.proxy = _proxy_dict(proxy)
        if not self.api_key:
            raise ValueError("Testmail API key is required")
        if not self.namespace:
            raise ValueError("Testmail namespace is required")

    def _build_tag(self) -> str:
        suffix = "".join(random.choices(string.ascii_lowercase + string.digits, k=12))
        return f"{self.tag_prefix}.{suffix}" if self.tag_prefix else suffix

    def _query_inbox(
        self,
        *,
        tag: str,
        timestamp_from: int | None,
        limit: int = 20,
    ) -> list[dict]:
        response = requests.get(
            self.api,
            params={
                "apikey": self.api_key,
                "namespace": self.namespace,
                "tag": tag,
                "limit": limit,
                **({"timestamp_from": int(timestamp_from)} if timestamp_from is not None else {}),
            },
            proxies=self.proxy,
            timeout=15,
            verify=False,
        )
        payload = response.json()
        if payload.get("result") == "fail":
            raise RuntimeError(f"Testmail query failed: {payload.get('message') or response.text}")
        return payload.get("emails", []) or []

    @staticmethod
    def _message_id(item: dict) -> str:
        return str(
            item.get("id")
            or item.get("message_id")
            or f"{item.get('timestamp', '')}:{item.get('tag', '')}:{item.get('subject', '')}"
        )

    def get_email(self) -> MailboxAccount:
        created_at_ms = int(time.time() * 1000)
        tag = self._build_tag()
        email = f"{self.namespace}.{tag}@inbox.testmail.app"
        return MailboxAccount(
            email=email,
            account_id=tag,
            extra={"created_at_ms": created_at_ms},
        )

    def get_current_ids(self, account: MailboxAccount) -> set[str]:
        tag = str(account.account_id or "")
        if not tag:
            return set()
        started = (account.extra or {}).get("created_at_ms")
        try:
            emails = self._query_inbox(tag=tag, timestamp_from=started, limit=50)
            return {self._message_id(item) for item in emails}
        except Exception:
            return set()

    def wait_for_code(
        self,
        account: MailboxAccount,
        *,
        keyword: str = "",
        timeout: int = 120,
        before_ids: set[str] | None = None,
        code_pattern: str | None = None,
    ) -> str:
        tag = str(account.account_id or "")
        if not tag:
            raise RuntimeError("Testmail account tag is missing")
        seen = set(before_ids or [])
        started = (account.extra or {}).get("created_at_ms")
        start = time.time()
        while time.time() - start < timeout:
            try:
                emails = self._query_inbox(tag=tag, timestamp_from=started, limit=20)
                for item in emails:
                    message_id = self._message_id(item)
                    if message_id in seen:
                        continue
                    seen.add(message_id)
                    text = " ".join(str(item.get(key) or "") for key in ("subject", "text", "html"))
                    if keyword and keyword.lower() not in text.lower():
                        continue
                    code = _extract_code(text, code_pattern)
                    if code:
                        return code
            except Exception:
                pass
            time.sleep(3)
        raise TimeoutError(f"Waiting for OTP timed out after {timeout}s")


class LaoudoMailbox(BaseMailbox):
    def __init__(
        self,
        *,
        auth_token: str,
        email: str,
        account_id: str,
        api_url: str = "",
    ):
        self.auth = str(auth_token or "").strip()
        self.email = str(email or "").strip()
        self.account_id = str(account_id or "").strip()
        self.api = (api_url or DEFAULT_LAOUDO_API_URL).rstrip("/")
        self.user_agent = "Mozilla/5.0"
        if not self.auth or not self.email or not self.account_id:
            raise ValueError("Laoudo requires auth_token, email, and account_id")

    def get_email(self) -> MailboxAccount:
        return MailboxAccount(email=self.email, account_id=self.account_id)

    def _fetch_messages(self) -> list[dict]:
        from curl_cffi import requests as curl_requests

        response = curl_requests.get(
            f"{self.api}/list",
            params={
                "accountId": self.account_id,
                "allReceive": 0,
                "emailId": 0,
                "timeSort": 1,
                "size": 50,
                "type": 0,
            },
            headers={"authorization": self.auth, "user-agent": self.user_agent},
            timeout=15,
            impersonate="chrome131",
        )
        if response.status_code != 200:
            raise RuntimeError(f"Laoudo request failed: HTTP {response.status_code}")
        return response.json().get("data", {}).get("list", []) or []

    def get_current_ids(self, account: MailboxAccount) -> set[str]:
        try:
            return {
                str(item.get("id") or item.get("emailId") or "")
                for item in self._fetch_messages()
                if item.get("id") or item.get("emailId")
            }
        except Exception:
            return set()

    def wait_for_code(
        self,
        account: MailboxAccount,
        *,
        keyword: str = "",
        timeout: int = 120,
        before_ids: set[str] | None = None,
        code_pattern: str | None = None,
    ) -> str:
        seen = set(before_ids or [])
        start = time.time()
        while time.time() - start < timeout:
            try:
                for item in self._fetch_messages():
                    message_id = str(item.get("id") or item.get("emailId") or "")
                    if not message_id or message_id in seen:
                        continue
                    seen.add(message_id)
                    text = " ".join(
                        str(item.get(key) or "")
                        for key in ("subject", "content", "html")
                    )
                    if keyword and keyword.lower() not in text.lower():
                        continue
                    code = _extract_code(text, code_pattern)
                    if code:
                        return code
            except Exception:
                pass
            time.sleep(4)
        raise TimeoutError(f"Waiting for OTP timed out after {timeout}s")


def create_mailbox(
    provider: str,
    config: dict | None = None,
    proxy: str | None = None,
    log_fn: Callable[[str], None] | None = None,
) -> BaseMailbox:
    provider_key = str(provider or "").strip().lower()
    settings = dict(config or {})

    if provider_key in ("tempmail_lol", "tempmail.lol"):
        return TempMailLolMailbox(
            proxy=proxy,
            api_url=str(settings.get("api_url") or settings.get("tempmail_lol_api_url") or ""),
            domain=str(settings.get("domain") or settings.get("tempmail_lol_domain") or ""),
            prefix=str(settings.get("prefix") or settings.get("tempmail_lol_prefix") or ""),
            log_fn=log_fn,
        )
    if provider_key == "duckmail":
        return DuckMailMailbox(
            api_url=str(settings.get("api_url") or settings.get("duckmail_api_url") or ""),
            provider_url=str(settings.get("provider_url") or settings.get("duckmail_provider_url") or ""),
            bearer=str(settings.get("bearer") or settings.get("duckmail_bearer") or ""),
            proxy=proxy,
        )
    if provider_key in ("cfworker", "cfworker_admin_api"):
        return CFWorkerMailbox(
            api_url=str(settings.get("api_url") or settings.get("cfworker_api_url") or ""),
            admin_token=str(settings.get("admin_token") or settings.get("cfworker_admin_token") or ""),
            domain=str(settings.get("domain") or settings.get("cfworker_domain") or ""),
            fingerprint=str(settings.get("fingerprint") or settings.get("cfworker_fingerprint") or ""),
            proxy=proxy,
        )
    if provider_key == "freemail":
        return FreemailMailbox(
            api_url=str(settings.get("api_url") or settings.get("freemail_api_url") or ""),
            admin_token=str(settings.get("admin_token") or settings.get("freemail_admin_token") or ""),
            username=str(settings.get("username") or settings.get("freemail_username") or ""),
            password=str(settings.get("password") or settings.get("freemail_password") or ""),
            proxy=proxy,
        )
    if provider_key == "moemail":
        return MoeMailMailbox(
            api_url=str(settings.get("api_url") or settings.get("moemail_api_url") or ""),
            username=str(settings.get("username") or settings.get("moemail_username") or ""),
            password=str(settings.get("password") or settings.get("moemail_password") or ""),
            session_token=str(settings.get("session_token") or settings.get("moemail_session_token") or ""),
            proxy=proxy,
        )
    if provider_key == "testmail":
        return TestmailMailbox(
            api_url=str(settings.get("api_url") or settings.get("testmail_api_url") or ""),
            api_key=str(settings.get("api_key") or settings.get("testmail_api_key") or ""),
            namespace=str(settings.get("namespace") or settings.get("testmail_namespace") or ""),
            tag_prefix=str(settings.get("tag_prefix") or settings.get("testmail_tag_prefix") or ""),
            proxy=proxy,
        )
    if provider_key == "laoudo":
        return LaoudoMailbox(
            api_url=str(settings.get("api_url") or settings.get("laoudo_api_url") or ""),
            auth_token=str(settings.get("auth_token") or settings.get("laoudo_auth") or ""),
            email=str(settings.get("email") or settings.get("laoudo_email") or ""),
            account_id=str(settings.get("account_id") or settings.get("laoudo_account_id") or ""),
        )

    raise ValueError(f"Unsupported mailbox provider: {provider}")

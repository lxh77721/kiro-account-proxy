import json
import unittest
from contextlib import ExitStack
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from kiro_proxy.main import app
from kiro_proxy.core import state


def _aws_event_chunk(payload: dict, header_hint: str) -> bytes:
    payload_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    header_bytes = header_hint.encode("utf-8")
    total_len = 12 + len(header_bytes) + len(payload_bytes) + 4
    return (
        total_len.to_bytes(4, "big")
        + len(header_bytes).to_bytes(4, "big")
        + b"\x00\x00\x00\x00"
        + header_bytes
        + payload_bytes
        + b"\x00\x00\x00\x00"
    )


class _DummyCreds:
    def __init__(self):
        self.profile_arn = "arn:aws:codewhisperer:us-east-1:123456789012:profile/test"
        self.client_id = "client-id"
        self.refresh_token = "refresh-token"


class _DummyAccount:
    def __init__(self):
        self.id = "test-account"
        self.name = "test-account"
        self.request_count = 0
        self.last_used = None
        self.error_count = 0
        self.enabled = True
        self._token = "stale-token"
        self._creds = _DummyCreds()
        self.refresh_calls = 0

    def is_token_expiring_soon(self, _minutes=5):
        return False

    async def refresh_token(self):
        self.refresh_calls += 1
        self._token = "fresh-token"
        return True, "ok"

    def get_token(self):
        return self._token

    def get_credentials(self):
        return self._creds

    def get_machine_id(self):
        return "test-machine-id"

    def mark_quota_exceeded(self, _reason=""):
        return None


class _FakeHTTPResponse:
    def __init__(self, status_code=200, content=b"", text=None):
        self.status_code = status_code
        self.content = content
        self._text = text

    @property
    def text(self):
        if self._text is not None:
            return self._text
        return self.content.decode("utf-8", errors="ignore")


class _UpstreamStub:
    def __init__(self):
        self.post_requests = []
        self._responses = [
            _FakeHTTPResponse(
                status_code=403,
                text='{"message":"The bearer token included in the request is invalid.","reason":null}',
            ),
            _FakeHTTPResponse(
                status_code=200,
                content=_aws_event_chunk(
                    {"assistantResponseEvent": {"content": "ok"}},
                    "assistantResponseEvent",
                ),
            ),
        ]

    def client_class(self):
        stub = self

        class FakeAsyncClient:
            def __init__(self, *args, **kwargs):
                return None

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return False

            async def post(self, url, json=None, headers=None):
                stub.post_requests.append({"url": url, "json": json, "headers": headers})
                return stub._responses.pop(0)

        return FakeAsyncClient


class HandlerAuthRefreshTests(unittest.TestCase):
    def test_anthropic_handler_refreshes_and_retries_invalid_bearer(self):
        upstream = _UpstreamStub()
        account = _DummyAccount()

        with ExitStack() as stack:
            fake_client = upstream.client_class()
            stack.enter_context(patch("kiro_proxy.main.scheduler.start", new=AsyncMock(return_value=None)))
            stack.enter_context(patch("kiro_proxy.main.scheduler.stop", new=AsyncMock(return_value=None)))
            stack.enter_context(patch.object(state, "get_available_account", return_value=account))
            stack.enter_context(patch.object(state, "get_next_available_account", return_value=None))
            stack.enter_context(patch("kiro_proxy.handlers.anthropic.httpx.AsyncClient", fake_client))
            stack.enter_context(
                patch("kiro_proxy.handlers.anthropic.ensure_profile_arn_ready", new=AsyncMock(return_value=(True, "")))
            )

            with TestClient(app) as client:
                resp = client.post(
                    "/v1/messages",
                    json={
                        "model": "claude-haiku-4.5",
                        "messages": [{"role": "user", "content": "hello"}],
                        "stream": False,
                    },
                )

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(account.refresh_calls, 1)
        self.assertEqual(len(upstream.post_requests), 2)
        self.assertEqual(upstream.post_requests[0]["headers"]["Authorization"], "Bearer stale-token")
        self.assertEqual(upstream.post_requests[1]["headers"]["Authorization"], "Bearer fresh-token")
        self.assertEqual(
            upstream.post_requests[1]["json"].get("profileArn"),
            account.get_credentials().profile_arn,
        )


if __name__ == "__main__":
    unittest.main()

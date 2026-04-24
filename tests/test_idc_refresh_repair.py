import unittest
from unittest.mock import AsyncMock, patch

from kiro_proxy.credential.refresher import TokenRefresher
from kiro_proxy.credential.types import KiroCredentials


class _FakeResponse:
    def __init__(self, status_code=200, json_data=None, text=""):
        self.status_code = status_code
        self._json_data = json_data or {}
        self.text = text

    def json(self):
        return self._json_data


class _AsyncClientFactory:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, *args, **kwargs):
        factory = self

        class _Client:
            async def __aenter__(self_inner):
                return self_inner

            async def __aexit__(self_inner, exc_type, exc, tb):
                return False

            async def post(self_inner, url, json=None, headers=None):
                factory.calls.append({"url": url, "json": json, "headers": headers})
                return factory.responses.pop(0)

        return _Client()


class IdcRefreshRepairTests(unittest.IsolatedAsyncioTestCase):
    async def test_idc_refresh_succeeds_when_probe_accepts_token(self):
        creds = KiroCredentials(
            access_token="old-token",
            refresh_token="r" * 120,
            client_id="client-id",
            client_secret="client-secret",
            auth_method="idc",
            profile_arn="arn:aws:codewhisperer:us-east-1:123456789012:profile/test",
        )
        refresher = TokenRefresher(creds)
        http_client = _AsyncClientFactory(
            [
                _FakeResponse(
                    json_data={
                        "accessToken": "new-token",
                        "refreshToken": "new-refresh-token",
                        "expiresIn": 3600,
                    }
                )
            ]
        )

        with (
            patch("kiro_proxy.credential.refresher.httpx.AsyncClient", new=http_client),
            patch.object(refresher, "_probe_kiro_chat_token", new=AsyncMock(return_value=True)) as probe,
        ):
            ok, result = await refresher.refresh()

        self.assertTrue(ok)
        self.assertEqual(result, "new-token")
        self.assertEqual(creds.access_token, "new-token")
        self.assertEqual(creds.refresh_token, "new-refresh-token")
        self.assertEqual(probe.await_count, 1)

    async def test_idc_refresh_falls_back_to_session_repair_when_probe_rejects_token(self):
        creds = KiroCredentials(
            access_token="old-token",
            refresh_token="r" * 120,
            session_token="session-token",
            client_id="client-id",
            client_secret="client-secret",
            auth_method="idc",
        )
        refresher = TokenRefresher(creds)
        http_client = _AsyncClientFactory(
            [
                _FakeResponse(
                    json_data={
                        "accessToken": "still-invalid-token",
                        "refreshToken": "still-invalid-refresh-token",
                        "expiresIn": 3600,
                    }
                )
            ]
        )

        with (
            patch("kiro_proxy.credential.refresher.httpx.AsyncClient", new=http_client),
            patch.object(refresher, "_probe_kiro_chat_token", new=AsyncMock(return_value=False)) as probe,
            patch.object(refresher, "_repair_idc_token_with_session", new=AsyncMock(return_value=(True, "fixed-token"))) as repair,
        ):
            ok, result = await refresher.refresh()

        self.assertTrue(ok)
        self.assertEqual(result, "fixed-token")
        self.assertEqual(probe.await_count, 1)
        self.assertEqual(repair.await_count, 1)


if __name__ == "__main__":
    unittest.main()

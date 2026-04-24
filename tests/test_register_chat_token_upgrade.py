import unittest
from unittest.mock import patch

import cbor2

from kiro_proxy.auth.kiro_register_core import KiroRegister


class _FakeResponse:
    def __init__(self, status_code, payload=None, text=""):
        self.status_code = status_code
        self.content = cbor2.dumps(payload or {}) if payload is not None else b""
        self.text = text


class _FakeSession:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    def post(self, url, headers=None, data=None, cookies=None, json=None):
        self.calls.append(
            {
                "url": url,
                "headers": headers or {},
                "data": data,
                "cookies": cookies or {},
                "json": json,
            }
        )
        return self._responses.pop(0)


class RegisterChatTokenUpgradeTests(unittest.TestCase):
    def _make_client(self, responses):
        client = KiroRegister(tag="TEST")
        client.log = lambda _msg: None
        client.s = _FakeSession(responses)
        client.vid = "visitor-1"
        return client

    def test_upgrade_prefers_refresh_token_response(self):
        client = self._make_client([
            _FakeResponse(
                200,
                payload={
                    "accessToken": "chat-token",
                    "csrfToken": "chat-csrf",
                    "expiresIn": 604800,
                },
            )
        ])

        upgraded = client._upgrade_kiro_chat_token(
            {
                "accessToken": "exchange-token",
                "csrfToken": "exchange-csrf",
                "profileArn": "arn:aws:codewhisperer:us-east-1:123456789012:profile/test",
                "sessionToken": "session-token",
                "expiresIn": 60,
            },
            source="unit",
        )

        self.assertEqual(upgraded["accessToken"], "chat-token")
        self.assertEqual(upgraded["csrfToken"], "chat-csrf")
        self.assertEqual(
            upgraded["profileArn"],
            "arn:aws:codewhisperer:us-east-1:123456789012:profile/test",
        )
        self.assertEqual(upgraded["sessionToken"], "session-token")
        self.assertEqual(len(client.s.calls), 1)
        self.assertTrue(client.s.calls[0]["url"].endswith("/RefreshToken"))
        self.assertEqual(
            client.s.calls[0]["headers"]["authorization"],
            "Bearer exchange-token",
        )
        self.assertEqual(client.s.calls[0]["headers"]["x-csrf-token"], "exchange-csrf")
        self.assertEqual(client.s.calls[0]["data"], cbor2.dumps({}))

    def test_upgrade_falls_back_to_get_token_and_keeps_existing_csrf(self):
        client = self._make_client([
            _FakeResponse(403, payload=None, text='{"message":"forbidden"}'),
            _FakeResponse(
                200,
                payload={
                    "accessToken": "get-token-value",
                },
            ),
        ])

        upgraded = client._upgrade_kiro_chat_token(
            {
                "accessToken": "exchange-token",
                "csrfToken": "exchange-csrf",
                "profileArn": "arn:aws:codewhisperer:us-east-1:123456789012:profile/test",
                "sessionToken": None,
                "expiresIn": 60,
            },
            source="unit",
        )

        self.assertEqual(upgraded["accessToken"], "get-token-value")
        self.assertEqual(upgraded["csrfToken"], "exchange-csrf")
        self.assertEqual(
            upgraded["profileArn"],
            "arn:aws:codewhisperer:us-east-1:123456789012:profile/test",
        )
        self.assertEqual(len(client.s.calls), 2)
        self.assertTrue(client.s.calls[0]["url"].endswith("/RefreshToken"))
        self.assertTrue(client.s.calls[1]["url"].endswith("/GetToken"))
        self.assertEqual(client.s.calls[0]["data"], cbor2.dumps({}))
        self.assertEqual(client.s.calls[1]["data"], cbor2.dumps({}))

    def test_direct_exchange_shortcut_returns_none_when_chat_probe_rejects_token(self):
        client = self._make_client([
            _FakeResponse(
                200,
                payload={
                    "accessToken": "exchange-token",
                    "csrfToken": "exchange-csrf",
                    "expiresIn": 60,
                },
            )
        ])
        client._app_oauth_code = "oauth-code"
        client._app_oauth_state = "oauth-state"
        client.cv = "code-verifier"
        client.state = "fallback-state"

        upgraded = {
            "accessToken": "chat-token",
            "csrfToken": "chat-csrf",
            "profileArn": None,
            "sessionToken": None,
            "expiresIn": 3600,
        }

        with (
            patch.object(client, "_upgrade_kiro_chat_token", return_value=upgraded),
            patch.object(client, "_token_survives_chat_probe", return_value=False) as probe,
        ):
            result = client._exchange_app_oauth_code()

        self.assertIsNone(result)
        self.assertEqual(len(client.s.calls), 1)
        self.assertTrue(client.s.calls[0]["url"].endswith("/ExchangeToken"))
        probe.assert_called_once_with(upgraded, source="direct ExchangeToken")

    def test_direct_exchange_shortcut_keeps_token_when_chat_probe_succeeds(self):
        client = self._make_client([
            _FakeResponse(
                200,
                payload={
                    "accessToken": "exchange-token",
                    "csrfToken": "exchange-csrf",
                    "expiresIn": 60,
                },
            )
        ])
        client._app_oauth_code = "oauth-code"
        client._app_oauth_state = "oauth-state"
        client.cv = "code-verifier"
        client.state = "fallback-state"

        upgraded = {
            "accessToken": "chat-token",
            "csrfToken": "chat-csrf",
            "profileArn": None,
            "sessionToken": None,
            "expiresIn": 3600,
        }

        with (
            patch.object(client, "_upgrade_kiro_chat_token", return_value=upgraded),
            patch.object(client, "_token_survives_chat_probe", return_value=True) as probe,
        ):
            result = client._exchange_app_oauth_code()

        self.assertEqual(result, upgraded)
        probe.assert_called_once_with(upgraded, source="direct ExchangeToken")


if __name__ == "__main__":
    unittest.main()

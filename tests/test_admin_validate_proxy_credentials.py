import unittest
from unittest.mock import AsyncMock, patch

from kiro_proxy.handlers.admin import _validate_proxy_credentials


class ValidateProxyCredentialsTests(unittest.IsolatedAsyncioTestCase):
    async def test_validation_retries_with_refreshed_credentials(self):
        credentials = {
            "accessToken": "expired-token",
            "refreshToken": "refresh-token",
            "clientId": "client-id",
            "clientSecret": "client-secret",
            "authMethod": "idc",
        }

        with (
            patch(
                "kiro_proxy.handlers.admin._probe_generate_response_with_credentials",
                new=AsyncMock(
                    side_effect=[
                        (403, '{"message":"The bearer token included in the request is invalid.","reason":null}'),
                        (200, "ok"),
                    ]
                ),
            ) as probe,
            patch(
                "kiro_proxy.handlers.admin.TokenRefresher.refresh",
                new=AsyncMock(return_value=(True, "new-access-token")),
            ) as refresh,
        ):
            ok, message = await _validate_proxy_credentials(credentials)

        self.assertTrue(ok)
        self.assertEqual(message, "")
        self.assertEqual(probe.await_count, 2)
        self.assertEqual(refresh.await_count, 1)
        self.assertEqual(credentials["accessToken"], "new-access-token")

    async def test_validation_reports_old_register_credentials_more_clearly(self):
        credentials = {
            "accessToken": "expired-token",
            "refreshToken": "refresh-token",
            "clientId": "client-id",
            "clientSecret": "client-secret",
            "authMethod": "idc",
            "sessionToken": "session-token",
            "profileArn": "arn:aws:codewhisperer:us-east-1:123456789012:profile/test",
        }

        invalid_body = '{"message":"The bearer token included in the request is invalid.","reason":null}'
        with (
            patch(
                "kiro_proxy.handlers.admin._probe_generate_response_with_credentials",
                new=AsyncMock(side_effect=[(403, invalid_body), (403, invalid_body)]),
            ),
            patch(
                "kiro_proxy.handlers.admin.TokenRefresher.refresh",
                new=AsyncMock(return_value=(True, "still-invalid-token")),
            ),
        ):
            ok, message = await _validate_proxy_credentials(credentials)

        self.assertFalse(ok)
        self.assertIn("旧版 Builder ID/SSO 注册凭证", message)

    async def test_validation_refreshes_when_chat_api_says_not_authorized(self):
        credentials = {
            "accessToken": "expired-token",
            "refreshToken": "refresh-token",
            "clientId": "client-id",
            "clientSecret": "client-secret",
            "authMethod": "idc",
        }

        with (
            patch(
                "kiro_proxy.handlers.admin._probe_generate_response_with_credentials",
                new=AsyncMock(
                    side_effect=[
                        (403, '{"message":"User is not authorized to make this call.","reason":null}'),
                        (200, "ok"),
                    ]
                ),
            ) as probe,
            patch(
                "kiro_proxy.handlers.admin.TokenRefresher.refresh",
                new=AsyncMock(return_value=(True, "new-access-token")),
            ) as refresh,
        ):
            ok, message = await _validate_proxy_credentials(credentials)

        self.assertTrue(ok)
        self.assertEqual(message, "")
        self.assertEqual(probe.await_count, 2)
        self.assertEqual(refresh.await_count, 1)
        self.assertEqual(credentials["accessToken"], "new-access-token")


if __name__ == "__main__":
    unittest.main()

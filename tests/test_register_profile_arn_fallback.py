import unittest

from kiro_proxy.auth.kiro_register_core import KiroRegister, OFFICIAL_STAGE_PROFILE_ARNS


class RegisterProfileArnFallbackTests(unittest.TestCase):
    def test_builder_id_prod_profile_arn_matches_official_frontend_constant(self):
        self.assertEqual(
            OFFICIAL_STAGE_PROFILE_ARNS["builder_id"]["prod"],
            "arn:aws:codewhisperer:us-east-1:638616132270:profile/AAAACCCCXXXX",
        )

    def test_normalize_exchange_token_response_keeps_profile_arn_optional(self):
        client = KiroRegister(tag="TEST")
        client.log = lambda _msg: None
        token_info = client._normalize_exchange_token_response(
            {
                "accessToken": "at",
                "csrfToken": "ct",
                "expiresIn": 60,
            },
            session_token=None,
            source="unit",
        )

        self.assertIsNotNone(token_info)
        self.assertEqual(token_info["accessToken"], "at")
        self.assertEqual(token_info["csrfToken"], "ct")
        self.assertIsNone(token_info["profileArn"])

    def test_normalize_exchange_token_response_keeps_server_profile_arn(self):
        client = KiroRegister(tag="TEST")
        client.log = lambda _msg: None
        token_info = client._normalize_exchange_token_response(
            {
                "accessToken": "at",
                "csrfToken": "ct",
                "profileArn": "arn:aws:codewhisperer:us-east-1:123456789012:profile/custom",
                "expiresIn": 60,
            },
            session_token="st",
            source="unit",
        )

        self.assertIsNotNone(token_info)
        self.assertEqual(
            token_info["profileArn"],
            "arn:aws:codewhisperer:us-east-1:123456789012:profile/custom",
        )
        self.assertEqual(token_info["sessionToken"], "st")


if __name__ == "__main__":
    unittest.main()

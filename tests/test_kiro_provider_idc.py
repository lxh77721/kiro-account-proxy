import unittest

from kiro_proxy.credential.types import KiroCredentials
from kiro_proxy.providers.kiro import KiroProvider


class KiroProviderIdcTests(unittest.TestCase):
    def test_build_request_omits_profile_arn_for_idc_credentials(self):
        creds = KiroCredentials(
            access_token="token",
            profile_arn="arn:aws:codewhisperer:us-east-1:123456789012:profile/test",
            auth_method="idc",
        )
        provider = KiroProvider(credentials=creds)

        payload = provider.build_request(user_content="ping", model="claude-haiku-4.5", history=[])

        self.assertNotIn("profileArn", payload)
        self.assertNotIn("profileArn", payload["conversationState"])


if __name__ == "__main__":
    unittest.main()

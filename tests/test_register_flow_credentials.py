import unittest

from kiro_proxy.auth.kiro_register_flow import _run_after_otp, RegistrationSession


class _DummyClient:
    def __init__(self, portal_tokens):
        self._portal_tokens = portal_tokens

    def step8_create_identity(self, otp, email, name):
        return {"registrationCode": "reg-code", "signInState": "sign-in-state"}

    def step9_signup_registration(self, registration_code, sign_in_state):
        return {"signup": True}

    def step10_set_password(self, password, email, signup_state):
        return {"password": True}

    def step11_final_login(self, email, password_state):
        return {"login": True}

    def step12_get_tokens(self):
        return dict(self._portal_tokens)


class RegisterFlowCredentialTests(unittest.TestCase):
    def test_run_after_otp_keeps_device_auth_credentials_when_present(self):
        session = RegistrationSession(
            session_id="sid",
            email="user@example.com",
            name="User",
            password="Secret123!",
            password_generated=False,
            proxy=None,
            client=_DummyClient(
                {
                    "accessToken": "at",
                    "refreshToken": "rt",
                    "clientId": "cid",
                    "clientSecret": "sec",
                }
            ),
        )

        credentials = _run_after_otp(session, "123456")

        self.assertEqual(credentials["accessToken"], "at")
        self.assertEqual(credentials["refreshToken"], "rt")
        self.assertEqual(credentials["clientId"], "cid")
        self.assertEqual(credentials["clientSecret"], "sec")
        self.assertEqual(credentials["authMethod"], "idc")


if __name__ == "__main__":
    unittest.main()

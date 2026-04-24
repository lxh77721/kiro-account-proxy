import unittest
from urllib.parse import quote

from kiro_proxy.auth.kiro_register_core import KiroRegister


class _Headers(dict):
    def multi_items(self):
        return list(self.items())


class _FakeResponse:
    def __init__(self, url, status_code=200, headers=None):
        self.url = url
        self.status_code = status_code
        self.headers = _Headers(headers or {})


class _FakeSession:
    def __init__(self, responses):
        self._responses = list(responses)

    def get(self, _url, headers=None, allow_redirects=False):
        return self._responses.pop(0)


class RegisterRedirectContextTests(unittest.TestCase):
    def test_extract_auth_context_recurses_into_nested_redirect_url(self):
        client = KiroRegister(tag="TEST")
        client.log = lambda _msg: None

        nested = (
            "https://view.awsapps.com/start/#/"
            "?callback_url=https://oidc.us-east-1.amazonaws.com/authentication_result"
            "&orchestrator_id=orch-123"
        )
        outer = (
            "https://portal.sso.us-east-1.amazonaws.com/login"
            f"?directory_id=view&redirect_url={quote(nested, safe='')}"
        )

        ctx = client._extract_auth_context_from_url(outer, "unit")

        self.assertEqual(ctx["orchestrator_id"], "orch-123")
        self.assertEqual(
            ctx["callback_url"],
            "https://oidc.us-east-1.amazonaws.com/authentication_result",
        )
        self.assertEqual(client._orchestrator_id, "orch-123")
        self.assertEqual(
            client._callback_url,
            "https://oidc.us-east-1.amazonaws.com/authentication_result",
        )

    def test_extract_auth_context_still_captures_direct_app_oauth_code(self):
        client = KiroRegister(tag="TEST")
        client.log = lambda _msg: None

        url = "https://app.kiro.dev/signin/oauth?code=oauth-code&state=oauth-state"
        ctx = client._extract_auth_context_from_url(url, "unit")

        self.assertIsNone(ctx["orchestrator_id"])
        self.assertEqual(client._app_oauth_code, "oauth-code")
        self.assertEqual(client._app_oauth_state, "oauth-state")

    def test_step2_get_wsh_keeps_orchestrator_from_intermediate_redirect(self):
        client = KiroRegister(tag="TEST")
        client.log = lambda _msg: None
        client.s = _FakeSession(
            [
                _FakeResponse(
                    "https://us-east-1.signin.aws/platform/authorize?request_uri=opaque",
                    status_code=302,
                    headers={
                        "location": (
                            "https://view.awsapps.com/start/#/"
                            "?callback_url=https://oidc.us-east-1.amazonaws.com/authentication_result"
                            "&orchestrator_id=orch-123"
                        )
                    },
                ),
                _FakeResponse(
                    "https://view.awsapps.com/start/#/?callback_url=https://oidc.us-east-1.amazonaws.com/authentication_result&orchestrator_id=orch-123",
                    status_code=302,
                    headers={
                        "location": "https://app.kiro.dev/signin/oauth?code=oauth-code&state=oauth-state"
                    },
                ),
                _FakeResponse(
                    "https://app.kiro.dev/signin/oauth?code=oauth-code&state=oauth-state",
                    status_code=200,
                    headers={},
                ),
            ]
        )

        ok = client.step2_get_wsh(
            "https://us-east-1.signin.aws/platform/authorize?request_uri=opaque"
        )

        self.assertTrue(ok)
        self.assertEqual(client._orchestrator_id, "orch-123")
        self.assertEqual(client._app_oauth_code, "oauth-code")
        self.assertEqual(client._app_oauth_state, "oauth-state")


if __name__ == "__main__":
    unittest.main()

import unittest

from kiro_proxy.handlers import admin


class _DummyRequest:
    headers = {"content-type": "application/json"}

    def __init__(self, body):
        self._body = body

    async def json(self):
        return self._body


class RegisterBatchTests(unittest.IsolatedAsyncioTestCase):
    def tearDown(self):
        admin._registration_batches.clear()

    async def test_batch_start_requires_mailbox_provider(self):
        result = await admin.start_kiro_registration_batch(
            _DummyRequest(
                {
                    "count": 3,
                    "threads": 2,
                    "email": "",
                    "name": "Batch User",
                }
            )
        )

        self.assertFalse(result["ok"])
        self.assertIn("邮箱服务", result["error"])

    async def test_batch_response_summarizes_item_counts(self):
        batch = {
            "batch_id": "batch-1",
            "status": "running",
            "total": 4,
            "concurrency": 2,
            "created_at": 1.0,
            "updated_at": 1.0,
            "cancel_requested": False,
            "error": None,
            "name": "Batch User",
            "start_kwargs": {},
            "items": [
                {
                    "index": 1,
                    "session_id": "s1",
                    "email": "ok@example.com",
                    "name": "Batch User #1",
                    "status": "completed",
                    "account_id": "acc-1",
                    "error": None,
                    "message": "done",
                    "password_generated": False,
                    "generated_password": None,
                    "logs": ["line-1"],
                },
                {
                    "index": 2,
                    "session_id": "s2",
                    "email": "fail@example.com",
                    "name": "Batch User #2",
                    "status": "failed",
                    "account_id": None,
                    "error": "boom",
                    "message": "boom",
                    "password_generated": False,
                    "generated_password": None,
                    "logs": ["line-2"],
                },
                {
                    "index": 3,
                    "session_id": "s3",
                    "email": "",
                    "name": "",
                    "status": "queued",
                    "account_id": None,
                    "error": None,
                    "message": "queued",
                    "password_generated": False,
                    "generated_password": None,
                    "logs": [],
                },
                {
                    "index": 4,
                    "session_id": "s4",
                    "email": "run@example.com",
                    "name": "Batch User #4",
                    "status": "waiting_mailbox_otp",
                    "account_id": None,
                    "error": None,
                    "message": "waiting",
                    "password_generated": False,
                    "generated_password": None,
                    "logs": ["line-4"],
                },
            ],
            "task": None,
        }

        result = admin._build_registration_batch_response(batch)

        self.assertTrue(result["ok"])
        self.assertEqual(result["success_count"], 1)
        self.assertEqual(result["failed_count"], 1)
        self.assertEqual(result["queued_count"], 1)
        self.assertEqual(result["running_count"], 1)
        self.assertIn("总数 4", result["message"])
        self.assertGreaterEqual(len(result["logs"]), 4)


    def test_split_registration_batch_proxies_supports_commas_and_lines(self):
        proxies = admin._split_registration_batch_proxies(
            "http://p1:1,\nhttp://p2:2\n\nhttp://p3:3"
        )

        self.assertEqual(
            proxies,
            ["http://p1:1", "http://p2:2", "http://p3:3"],
        )

    def test_retryable_registration_batch_error_detects_transient_failures(self):
        self.assertTrue(
            admin._is_retryable_registration_batch_error(
                "Failed to obtain portal tokens"
            )
        )
        self.assertTrue(
            admin._is_retryable_registration_batch_error(
                "当前凭证未通过 Kiro 对话接口校验：HTTP 403。"
            )
        )
        self.assertFalse(
            admin._is_retryable_registration_batch_error(
                "Email is required"
            )
        )


if __name__ == "__main__":
    unittest.main()

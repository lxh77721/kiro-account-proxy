import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from kiro_proxy import config


class ConfigTokenDirTests(unittest.TestCase):
    def test_get_token_cache_dir_falls_back_to_later_writable_candidate(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            blocked_path = Path(tmpdir) / "blocked"
            blocked_path.write_text("not-a-dir", encoding="utf-8")
            writable_path = Path(tmpdir) / "writable" / "tokens"

            with patch(
                "kiro_proxy.config._iter_token_dir_candidates",
                return_value=iter([blocked_path, writable_path]),
            ):
                result = config.get_token_cache_dir()

            self.assertEqual(result, writable_path)
            self.assertTrue(result.exists())
            self.assertTrue(result.is_dir())

    def test_get_token_cache_dir_raises_when_all_candidates_fail(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            blocked_a = Path(tmpdir) / "blocked-a"
            blocked_b = Path(tmpdir) / "blocked-b"
            blocked_a.write_text("not-a-dir", encoding="utf-8")
            blocked_b.write_text("not-a-dir", encoding="utf-8")

            with patch(
                "kiro_proxy.config._iter_token_dir_candidates",
                return_value=iter([blocked_a, blocked_b]),
            ):
                with self.assertRaises(PermissionError):
                    config.get_token_cache_dir()


if __name__ == "__main__":
    unittest.main()

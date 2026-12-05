"""Unit tests for the backup helper. Synthetic inputs only."""
import unittest
from unittest.mock import patch
import secure_backup as helper


class BackupHelperTests(unittest.TestCase):
    def test_external_url_and_encoded_password(self):
        self.assertEqual(
            helper.parse_source("postgresql://test:p%40ss%3Aword@dpg-example-a.oregon-postgres.render.com/test_db"),
            ("dpg-example-a.oregon-postgres.render.com", "5432", "test_db", "test", "p@ss:word"),
        )

    def test_reject_internal_and_wrong_hosts(self):
        for host in ("dpg-example-a", "dpg-example-a.render.com.invalid", "example.org"):
            with self.subTest(host=host), self.assertRaises(ValueError):
                helper.parse_source("postgresql://test:fake@" + host + "/test_db")

    def test_reject_wrong_port_and_encoded_newline(self):
        for url in (
            "postgresql://test:fake@dpg-example-a.oregon-postgres.render.com:6543/test_db",
            "postgresql://test:fake%0Apass@dpg-example-a.oregon-postgres.render.com/test_db",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                helper.parse_source(url)

    def test_pgpass_escape(self):
        self.assertEqual(
            helper.pgpass(("host", "5432", "db", "user", "a:b\\c")),
            "host:5432:db:user:a\\:b\\\\c\n",
        )

    def test_table_inventory(self):
        self.assertEqual(len(set(helper.TABLES)), 21)

    def test_missing_tool_fails_before_credentials(self):
        with patch.object(helper.shutil, "which", return_value=None), patch.object(helper.getpass, "getpass") as prompt:
            with self.assertRaises(RuntimeError):
                helper.main()
            prompt.assert_not_called()


if __name__ == "__main__":
    unittest.main()

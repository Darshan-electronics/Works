import unittest

from app.session_security import is_local_dashboard_request


class DashboardSessionSecurityTests(unittest.TestCase):
    def test_allows_same_origin_get_without_origin_header(self):
        self.assertTrue(is_local_dashboard_request("127.0.0.1", "127.0.0.1:8787", ""))

    def test_allows_explicit_local_origin(self):
        self.assertTrue(is_local_dashboard_request("::1", "localhost:8787", "http://localhost:8787"))

    def test_rejects_non_local_peer(self):
        self.assertFalse(is_local_dashboard_request("192.168.1.10", "127.0.0.1:8787", ""))

    def test_rejects_unexpected_host_header(self):
        self.assertFalse(is_local_dashboard_request("127.0.0.1", "attacker.example", ""))

    def test_rejects_foreign_origin_when_present(self):
        self.assertFalse(is_local_dashboard_request("127.0.0.1", "127.0.0.1:8787", "https://attacker.example"))


if __name__ == "__main__":
    unittest.main()

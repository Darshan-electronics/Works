import unittest
from datetime import datetime

from app.services.time_tools import get_current_time


class TimeToolTests(unittest.TestCase):
    def test_current_time_uses_local_date_time_and_timezone_offset(self):
        before = datetime.now().astimezone()
        result = get_current_time()
        after = datetime.now().astimezone()

        self.assertRegex(result, r"\d{2}:\d{2} (AM|PM) on ")
        self.assertRegex(result, r".+ \(UTC[+-]\d{4}\)$")
        self.assertIn(before.strftime("%d %B %Y"), result)
        self.assertIn(after.strftime("%d %B %Y"), result)


if __name__ == "__main__":
    unittest.main()

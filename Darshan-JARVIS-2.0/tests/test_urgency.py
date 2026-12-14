import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.services import urgency


class AlertEscalationTests(unittest.TestCase):
    def test_critical_call_requires_explicit_approval(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "alerts.sqlite"
            with patch.object(urgency, "DB_PATH", database):
                pending = urgency.decide("CRITICAL", "test-event")
                self.assertFalse(pending.call)
                self.assertTrue(pending.call_requires_confirmation)

                approved = urgency.decide("CRITICAL", "test-event", allow_call=True)
                self.assertTrue(approved.call)
                self.assertFalse(approved.call_requires_confirmation)

                duplicate = urgency.decide("CRITICAL", "test-event", allow_call=True)
                self.assertFalse(duplicate.call)

    def test_low_alert_never_places_a_phone_call(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(urgency, "DB_PATH", Path(directory) / "alerts.sqlite"):
                decision = urgency.decide("LOW", "routine")
                self.assertFalse(decision.call)
                self.assertFalse(decision.call_requires_confirmation)


if __name__ == "__main__":
    unittest.main()

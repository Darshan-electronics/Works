import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.services import business_workspace as business


class BusinessWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.database = Path(self.temp.name) / "business.sqlite"
        self.db_patch = patch.object(business, "DB_PATH", self.database)
        self.db_patch.start()
        business.init_business()

    def tearDown(self):
        self.db_patch.stop()
        self.temp.cleanup()

    def test_leads_can_be_created_searched_and_updated(self):
        lead = business.create_lead(
            company="Example Circuits",
            contact_name="Anil",
            email="anil@example.com",
            stage="new",
            source="website",
        )
        self.assertEqual(lead["company"], "Example Circuits")
        self.assertEqual(len(business.list_leads("Anil")), 1)

        updated = business.update_lead(lead["id"], {"stage": "qualified", "notes": "Call next week"})
        self.assertEqual(updated["stage"], "qualified")
        self.assertEqual(business.list_leads(stage="new"), [])
        self.assertEqual(business.list_leads(stage="qualified")[0]["notes"], "Call next week")

    def test_tasks_link_to_leads_and_can_be_completed(self):
        lead = business.create_lead(company="Prototype Client")
        task = business.create_task(
            title="Prepare quotation",
            due_date="2026-12-20",
            priority="high",
            lead_id=lead["id"],
        )
        self.assertEqual(task["priority"], "high")
        completed = business.update_task(task["id"], {"status": "done"})
        self.assertEqual(completed["status"], "done")
        self.assertEqual(business.overview()["open_tasks"], 0)

    def test_task_rejects_unknown_lead(self):
        with self.assertRaisesRegex(KeyError, "Lead not found"):
            business.create_task(title="Unlinked task", lead_id=9999)

    def test_task_rejects_invalid_priority(self):
        with self.assertRaisesRegex(ValueError, "Priority"):
            business.create_task(title="Bad priority", priority="urgent")

    def test_task_rejects_invalid_dates_and_lead_updates(self):
        with self.assertRaisesRegex(ValueError, "YYYY-MM-DD"):
            business.create_task(title="Bad date", due_date="not-a-date")
        task = business.create_task(title="Follow up")
        with self.assertRaisesRegex(KeyError, "Lead not found"):
            business.update_task(task["id"], {"lead_id": 9999})

    def test_notes_and_summary_are_local(self):
        business.create_note("Pricing", "Draft price list", "sales")
        notes = business.list_notes("price")
        self.assertEqual(len(notes), 1)
        summary = business.overview()
        self.assertEqual(summary["leads"], 0)
        self.assertEqual(summary["notes"], 1)

    def test_business_question_context_is_bounded_and_relevant(self):
        lead = business.create_lead(company="Photonics Demo", contact_name="Meera")
        business.create_task(title="Call photonics buyer", lead_id=lead["id"])
        business.create_note("Photonics meeting", "Discuss prototype scope", "sales")
        context = business.context_for_question("Photonics", limit=5)
        self.assertEqual(len(context["matching_leads"]), 1)
        self.assertEqual(len(context["open_tasks"]), 1)
        self.assertEqual(len(context["matching_notes"]), 1)
        self.assertEqual(context["overview"]["leads"], 1)

        general = business.context_for_question("Which leads need follow-up?")
        self.assertEqual(len(general["recent_leads"]), 1)
        self.assertEqual(len(general["open_tasks"]), 1)


if __name__ == "__main__":
    unittest.main()

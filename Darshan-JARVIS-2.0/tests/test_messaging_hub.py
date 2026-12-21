import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from app.services import messaging_hub as hub


class MessagingHubTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp.name) / "messaging-test.db"
        self.db_patch = patch.object(hub, "DB_PATH", self.db_path)
        self.db_patch.start()
        hub.init_messaging()

    def tearDown(self):
        self.db_patch.stop()
        self.temp.cleanup()

    def event(self, message_id="source-1"):
        return {
            "provider_message_id": message_id,
            "conversation_id": "chat-42",
            "contact_id": "contact-7",
            "contact_name": "Ravi",
            "body": "Can we discuss the project tomorrow?",
            "metadata": {"subject": "Project"},
        }

    def test_incoming_message_is_stored_and_duplicate_is_ignored(self):
        first = hub._ingest("telegram", self.event())
        duplicate = hub._ingest("telegram", self.event())
        self.assertIsNotNone(first)
        self.assertIsNone(duplicate)
        self.assertEqual(len(hub.inbox()), 1)

    def test_owner_profile_and_contact_notes_are_saved_locally(self):
        hub.save_owner_profile("Darshan", "ECE student. Do not promise availability without checking.", "Short and friendly.")
        profile = hub.owner_profile()
        self.assertEqual(profile["owner_name"], "Darshan")
        self.assertIn("ECE student", profile["profile_text"])

        hub.update_contact("telegram", "contact-7", "Ravi", "Project teammate", "We are working on the drone project.")
        contact = hub.list_contacts()[0]
        self.assertEqual(contact["relationship"], "Project teammate")

    def test_new_incoming_message_only_creates_draft_and_never_sends(self):
        async def fake_draft(message_id):
            return hub._save_draft(message_id, "Yes, let's discuss it.", "Based on known context.", 0.9, [], "pending_approval")

        sender = AsyncMock(return_value={"id": "sent"})
        with patch.object(hub, "draft_reply", side_effect=fake_draft):
            with patch.object(hub.providers, "send_text", sender):
                received = asyncio.run(hub.receive_message("telegram", self.event()))
                self.assertTrue(received["received"])
                self.assertEqual(received["status"], "pending_approval")
                self.assertEqual(sender.await_count, 0)
        self.assertEqual(len(hub.pending_drafts()), 1)

    def test_draft_generation_is_disabled_for_cloud_models_without_opt_in(self):
        message_id = hub._ingest("telegram", self.event())
        with patch.dict("os.environ", {"AI_PROVIDER": "openai", "MESSAGING_DATA_TO_CLOUD": "false"}):
            result = asyncio.run(hub.draft_reply(message_id))
        self.assertEqual(result["status"], "needs_owner_input")
        self.assertEqual(hub.pending_drafts()[0]["reply_text"], "")

    def test_approve_and_send_requires_saved_pending_draft(self):
        message_id = hub._ingest("telegram", self.event())
        draft = hub._save_draft(message_id, "Yes, tomorrow works.", "Draft", 0.9, [], "pending_approval")
        sender = AsyncMock(return_value={"message_id": "provider-99"})
        with patch.object(hub.providers, "send_text", sender):
            result = asyncio.run(hub.approve_and_send(draft["draft_id"]))
        self.assertEqual(result["status"], "sent")
        self.assertEqual(sender.await_count, 1)
        self.assertEqual(sender.await_args.args[0], "telegram")
        self.assertEqual([item["direction"] for item in hub.inbox()], ["outbound", "inbound"])

    def test_slack_approved_reply_targets_original_channel(self):
        event = self.event("slack-1")
        event["conversation_id"] = "C-project"
        event["contact_id"] = "U-teammate"
        event["metadata"] = {"thread_ts": "1710000000.000100"}
        message_id = hub._ingest("slack", event)
        draft = hub._save_draft(message_id, "Thanks, I will review it.", "Draft", 0.9, [], "pending_approval")
        sender = AsyncMock(return_value={"ok": True, "ts": "1710000000.000200"})
        with patch.object(hub.providers, "send_text", sender):
            asyncio.run(hub.approve_and_send(draft["draft_id"]))
        self.assertEqual(sender.await_args.args[0], "slack")
        self.assertEqual(sender.await_args.args[1], "C-project")
        self.assertEqual(sender.await_args.args[3]["thread_ts"], "1710000000.000100")

    def test_matrix_approved_reply_targets_original_room(self):
        event = self.event("matrix-1")
        event["conversation_id"] = "!project:example.org"
        event["contact_id"] = "@teammate:example.org"
        message_id = hub._ingest("matrix", event)
        draft = hub._save_draft(message_id, "I will reply here.", "Draft", 0.9, [], "pending_approval")
        sender = AsyncMock(return_value={"event_id": "$reply-event"})
        with patch.object(hub.providers, "send_text", sender):
            asyncio.run(hub.approve_and_send(draft["draft_id"]))
        self.assertEqual(sender.await_args.args[0], "matrix")
        self.assertEqual(sender.await_args.args[1], "!project:example.org")

    def test_outlook_approved_reply_includes_original_provider_message_id(self):
        event = self.event("outlook-message-123")
        message_id = hub._ingest("outlook", event)
        draft = hub._save_draft(message_id, "Thanks for the update.", "Draft", 0.9, [], "pending_approval")
        sender = AsyncMock(return_value={"id": "outlook-reply-456"})
        with patch.object(hub.providers, "send_text", sender):
            asyncio.run(hub.approve_and_send(draft["draft_id"]))
        self.assertEqual(sender.await_args.args[0], "outlook")
        self.assertEqual(sender.await_args.args[3]["provider_message_id"], "outlook-message-123")

    def test_needs_owner_input_cannot_be_sent_until_edited(self):
        message_id = hub._ingest("telegram", self.event())
        draft = hub._save_draft(message_id, "", "Owner input required", 0.2, ["Check your calendar."], "needs_owner_input")
        sender = AsyncMock(return_value={"message_id": "should-not-send"})
        with patch.object(hub.providers, "send_text", sender):
            with self.assertRaisesRegex(ValueError, "Only a complete"):
                asyncio.run(hub.approve_and_send(draft["draft_id"]))
        self.assertEqual(sender.await_count, 0)
        hub.edit_draft(draft["draft_id"], "I will check my calendar and confirm.")
        with patch.object(hub.providers, "send_text", sender):
            result = asyncio.run(hub.approve_and_send(draft["draft_id"]))
        self.assertEqual(result["status"], "sent")

    def test_rejected_draft_cannot_be_sent(self):
        message_id = hub._ingest("telegram", self.event())
        draft = hub._save_draft(message_id, "Maybe tomorrow.", "Draft", 0.7, [], "pending_approval")
        hub.reject_draft(draft["draft_id"])
        sender = AsyncMock(return_value={"message_id": "not-sent"})
        with patch.object(hub.providers, "send_text", sender):
            with self.assertRaisesRegex(ValueError, "Only a complete"):
                asyncio.run(hub.approve_and_send(draft["draft_id"]))
        self.assertEqual(sender.await_count, 0)

    def test_status_never_exposes_provider_secrets(self):
        with patch.dict("os.environ", {"TELEGRAM_BOT_TOKEN": "secret-token", "TELEGRAM_WEBHOOK_SECRET": "webhook-secret"}):
            value = json.dumps(hub.status())
        self.assertNotIn("secret-token", value)
        self.assertNotIn("webhook-secret", value)


if __name__ == "__main__":
    unittest.main()

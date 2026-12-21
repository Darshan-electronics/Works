import base64
import hashlib
import hmac
import json
import time
import unittest
from unittest.mock import patch

from app.adapters import messaging


class MessagingProviderAdapterTests(unittest.TestCase):
    def test_telegram_message_normalizes_to_common_event(self):
        events = messaging.normalize_webhook("telegram", {
            "update_id": 8,
            "message": {
                "message_id": 42,
                "from": {"id": 123, "first_name": "Asha", "username": "asha"},
                "chat": {"id": 123, "type": "private"},
                "text": "Are we meeting tomorrow?",
            },
        })
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["contact_id"], "123")
        self.assertEqual(events[0]["body"], "Are we meeting tomorrow?")

    def test_telegram_bot_messages_are_ignored(self):
        events = messaging.normalize_webhook("telegram", {
            "message": {
                "message_id": 43,
                "from": {"id": 456, "is_bot": True},
                "chat": {"id": 456},
                "text": "bot message",
            }
        })
        self.assertEqual(events, [])

    def test_whatsapp_business_webhook_normalizes_contact_and_text(self):
        events = messaging.normalize_webhook("whatsapp", {
            "entry": [{
                "changes": [{
                    "value": {
                        "metadata": {"phone_number_id": "phone-1"},
                        "contacts": [{"wa_id": "919900000001", "profile": {"name": "Ravi"}}],
                        "messages": [{
                            "id": "wamid.abc",
                            "from": "919900000001",
                            "type": "text",
                            "text": {"body": "Please call me."},
                        }],
                    }
                }]
            }]
        })
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["contact_name"], "Ravi")
        self.assertEqual(events[0]["body"], "Please call me.")

    def test_meta_echo_messages_are_ignored(self):
        events = messaging.normalize_webhook("instagram", {
            "entry": [{
                "id": "page-1",
                "messaging": [{
                    "sender": {"id": "page-1"},
                    "recipient": {"id": "contact-1"},
                    "message": {"mid": "m1", "text": "our own reply", "is_echo": True},
                }]
            }]
        })
        self.assertEqual(events, [])

    def test_slack_bot_and_subtype_messages_are_ignored(self):
        for event in (
            {"type": "message", "bot_id": "B1", "channel": "C1", "user": "U1", "text": "bot"},
            {"type": "message", "subtype": "message_changed", "channel": "C1", "user": "U1", "text": "edited"},
        ):
            self.assertEqual(messaging.normalize_webhook("slack", {"type": "event_callback", "event": event}), [])

    def test_generic_webhook_normalizes_expected_fields(self):
        events = messaging.normalize_webhook("webhook", {
            "message": {
                "id": "msg-1",
                "conversation_id": "thread-1",
                "sender_id": "contact-1",
                "sender_name": "Mira",
                "text": "Hello JARVIS",
            }
        })
        self.assertEqual(events[0]["conversation_id"], "thread-1")
        self.assertEqual(events[0]["contact_name"], "Mira")

    def test_meta_signature_requires_correct_app_secret(self):
        raw = b'{"object":"whatsapp_business_account"}'
        with patch.dict("os.environ", {"META_APP_SECRET": "test-secret"}):
            good = "sha256=" + hmac.new(b"test-secret", raw, hashlib.sha256).hexdigest()
            self.assertTrue(messaging.verify_meta_signature(raw, good))
            self.assertFalse(messaging.verify_meta_signature(raw, "sha256=invalid"))

    def test_telegram_webhook_secret_uses_constant_value_match(self):
        with patch.dict("os.environ", {"TELEGRAM_WEBHOOK_SECRET": "top-secret"}):
            self.assertTrue(messaging.verify_telegram_secret("top-secret"))
            self.assertFalse(messaging.verify_telegram_secret("wrong"))

    def test_line_signature_verification(self):
        raw = b'{"events":[]}'
        secret = "line-test-secret"
        with patch.dict("os.environ", {"LINE_CHANNEL_SECRET": secret}):
            signature = base64.b64encode(hmac.new(secret.encode(), raw, hashlib.sha256).digest()).decode()
            self.assertTrue(messaging.verify_line_signature(raw, signature))
            self.assertFalse(messaging.verify_line_signature(raw, "bad"))

    def test_slack_signature_rejects_old_timestamp(self):
        raw = b'{"type":"event_callback"}'
        secret = "slack-test-secret"
        timestamp = str(int(time.time()) - 600)
        base = b"v0:" + timestamp.encode() + b":" + raw
        signature = "v0=" + hmac.new(secret.encode(), base, hashlib.sha256).hexdigest()
        with patch.dict("os.environ", {"SLACK_SIGNING_SECRET": secret}):
            self.assertFalse(messaging.verify_slack_signature(raw, timestamp, signature))

    def test_personal_whatsapp_opens_prefilled_chat_without_claiming_to_send(self):
        import asyncio
        import webbrowser
        with patch.object(webbrowser, "open", return_value=True) as open_chat:
            result = asyncio.run(messaging.send_text("whatsapp_personal", "919876543210", "OK, see you."))
        self.assertTrue(result["handed_off"])
        self.assertIn("wa.me/919876543210", result["url"])
        self.assertIn("OK%2C+see+you.", result["url"])
        self.assertEqual(open_chat.call_args.args[0], result["url"])

    def test_personal_whatsapp_rejects_invalid_phone_number(self):
        import asyncio
        with self.assertRaisesRegex(ValueError, "international format"):
            asyncio.run(messaging.send_text("whatsapp_personal", "Ram", "OK"))

    def test_matrix_sender_uses_put_and_encodes_room_id(self):
        async def fake_put(url, headers, body):
            return {"event_id": "$sent"}
        with patch.dict("os.environ", {
            "MATRIX_HOMESERVER": "https://matrix.example.org",
            "MATRIX_ACCESS_TOKEN": "matrix-access",
        }):
            with patch.object(messaging, "_put_json", side_effect=fake_put) as put:
                import asyncio
                result = asyncio.run(messaging.send_text("matrix", "!room/one:example.org", "hello"))
        self.assertEqual(result["event_id"], "$sent")
        self.assertIn("%2F", put.await_args.args[0])
        self.assertEqual(put.await_args.args[2]["body"], "hello")


if __name__ == "__main__":
    unittest.main()

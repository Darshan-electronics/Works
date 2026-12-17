import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from app import ai


class AIProviderTests(unittest.TestCase):
    def test_ollama_is_the_default_provider(self):
        with patch.dict("os.environ", {}, clear=True):
            with patch.object(ai, "_ollama_chat", new=AsyncMock(return_value="local")) as local:
                self.assertEqual(asyncio.run(ai.chat([])), "local")
                local.assert_awaited_once()

    def test_openai_compatible_provider_requires_configuration(self):
        with patch.dict("os.environ", {"AI_PROVIDER": "openai_compatible"}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "incomplete"):
                asyncio.run(ai.chat([]))

    def test_unknown_provider_has_actionable_error(self):
        with patch.dict("os.environ", {"AI_PROVIDER": "not-a-provider"}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "Unsupported AI_PROVIDER"):
                asyncio.run(ai.chat([]))

    def test_message_content_accepts_string(self):
        payload = {"choices": [{"message": {"content": "hello"}}]}
        self.assertEqual(ai._message_content(payload), "hello")

    def test_message_content_accepts_text_blocks(self):
        payload = {
            "choices": [
                {"message": {"content": [{"type": "text", "text": "hello"}, {"text": " world"}]}}
            ]
        }
        self.assertEqual(ai._message_content(payload), "hello world")

    def test_message_content_rejects_invalid_payload(self):
        with self.assertRaises(RuntimeError):
            ai._message_content({})


if __name__ == "__main__":
    unittest.main()

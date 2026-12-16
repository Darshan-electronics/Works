import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from app import ai


class VisionAdapterTests(unittest.TestCase):
    def test_ollama_messages_receive_base64_images(self):
        messages = [{
            "role": "user",
            "content": "What is shown?",
            "images": [{"mime_type": "image/png", "data_base64": "UE5H"}],
        }]
        result = ai._ollama_messages(messages)
        self.assertEqual(result[0]["images"], ["UE5H"])
        self.assertNotIn("mime_type", result[0])

    def test_openai_compatible_messages_receive_data_urls(self):
        messages = [{
            "role": "user",
            "content": "Read this diagram",
            "images": [{"mime_type": "image/jpeg", "data_base64": "/9j/"}],
        }]
        result = ai._openai_compatible_messages(messages)
        self.assertEqual(result[0]["content"][0], {
            "type": "text", "text": "Read this diagram"
        })
        image_part = result[0]["content"][1]
        self.assertEqual(image_part["type"], "image_url")
        self.assertEqual(
            image_part["image_url"]["url"],
            "data:image/jpeg;base64,/9j/",
        )

    def test_non_image_messages_remain_unchanged(self):
        messages = [{"role": "user", "content": "Hello"}]
        self.assertEqual(ai._ollama_messages(messages), messages)
        self.assertEqual(ai._openai_compatible_messages(messages), messages)

    def test_answer_includes_images_on_user_message(self):
        image = {"mime_type": "image/png", "data_base64": "UE5H"}
        with patch.object(ai, "chat", new=AsyncMock(return_value="A circuit board.")) as mocked:
            result = asyncio.run(ai.answer("What is this?", {}, images=[image]))
        self.assertEqual(result, "A circuit board.")
        sent = mocked.await_args.args[0]
        self.assertEqual(sent[1]["images"], [image])

    def test_vision_status_reads_ollama_capabilities(self):
        class FakeResponse:
            def raise_for_status(self):
                return None
            def json(self):
                return {"capabilities": ["completion", "vision", "tools"]}

        class FakeClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return False
            async def post(self, *args, **kwargs):
                return FakeResponse()

        async def run():
            with patch("app.ai.httpx.AsyncClient", FakeClient):
                with patch("app.ai._ollama_model", return_value="qwen3.5:2b"):
                    with patch.dict("os.environ", {"AI_PROVIDER": "ollama"}, clear=True):
                        return await ai.get_vision_status()

        result = asyncio.run(run())
        self.assertTrue(result["vision_supported"])
        self.assertEqual(result["model"], "qwen3.5:2b")


if __name__ == "__main__":
    unittest.main()

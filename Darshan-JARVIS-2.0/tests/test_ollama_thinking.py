import os
import unittest
from unittest.mock import patch

from app import ai


class FakeResponse:
    def raise_for_status(self):
        return None

    def json(self):
        return {"message": {"content": "JARVIS RESPONSE OK"}}


class FakeAsyncClient:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.request_url = None
        self.request_payload = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def post(self, url, json):
        self.request_url = url
        self.request_payload = json
        return FakeResponse()


class OllamaThinkingTests(unittest.IsolatedAsyncioTestCase):
    async def test_chat_disables_separate_thinking_channel(self):
        fake_client = FakeAsyncClient()
        with patch.dict(os.environ, {
            "OLLAMA_BASE_URL": "http://127.0.0.1:11434",
            "OLLAMA_MODEL": "qwen3.5:2b",
            "OLLAMA_NUM_CTX": "1024",
            "OLLAMA_NUM_PREDICT": "128",
        }, clear=False):
            with patch.object(ai, "_resource_guard"):
                with patch.object(ai.httpx, "AsyncClient", return_value=fake_client):
                    answer = await ai._ollama_chat(
                        [{"role": "user", "content": "Say hello"}],
                        0.2,
                    )

        self.assertEqual(answer, "JARVIS RESPONSE OK")
        self.assertEqual(fake_client.request_url, "http://127.0.0.1:11434/api/chat")
        self.assertIs(fake_client.request_payload["think"], False)


if __name__ == "__main__":
    unittest.main()

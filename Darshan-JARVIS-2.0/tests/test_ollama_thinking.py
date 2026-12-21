import os
import unittest
from unittest.mock import patch

from app import ai


class FakeResponse:
    def __init__(self, payload=None):
        self.payload = payload or {"message": {"content": "JARVIS RESPONSE OK"}}

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class FakeAsyncClient:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.request_url = None
        self.request_payload = None
        self.requests = []
        self.responses = []

    def queue_responses(self, *responses):
        self.responses.extend(responses)

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def post(self, url, json):
        self.request_url = url
        self.request_payload = json
        self.requests.append({"url": url, "json": json})
        if self.responses:
            return FakeResponse(self.responses.pop(0))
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
        self.assertEqual(
            fake_client.request_payload["tools"][0]["function"]["name"],
            "get_current_time",
        )

    async def test_chat_can_disable_tools_for_internal_json_tasks(self):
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
                        [{"role": "user", "content": "Return one JSON object."}],
                        0.0,
                        enable_tools=False,
                    )

        self.assertEqual(answer, "JARVIS RESPONSE OK")
        self.assertEqual(fake_client.request_payload["tools"], [])

    async def test_chat_executes_local_time_tool_and_returns_final_answer(self):
        fake_client = FakeAsyncClient()
        fake_client.queue_responses(
            {
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "function": {
                                "name": "get_current_time",
                                "arguments": {},
                            }
                        }
                    ],
                }
            },
            {"message": {"role": "assistant", "content": "It is 10:51 AM."}},
        )

        with patch.dict(os.environ, {
            "OLLAMA_BASE_URL": "http://127.0.0.1:11434",
            "OLLAMA_MODEL": "qwen3.5:2b",
            "OLLAMA_NUM_CTX": "1024",
            "OLLAMA_NUM_PREDICT": "128",
        }, clear=False):
            with patch.object(ai, "_resource_guard"):
                with patch.object(ai, "get_current_time", return_value="10:51 AM on Monday, 21 December 2026 IST (UTC+0530)") as clock:
                    with patch.object(ai.httpx, "AsyncClient", return_value=fake_client):
                        answer = await ai._ollama_chat(
                            [{"role": "user", "content": "What time is it?"}],
                            0.2,
                        )

        self.assertEqual(answer, "It is 10:51 AM.")
        self.assertEqual(len(fake_client.requests), 2)
        self.assertEqual(fake_client.requests[0]["json"]["tools"][0]["function"]["name"], "get_current_time")
        follow_up_messages = fake_client.requests[1]["json"]["messages"]
        self.assertEqual(follow_up_messages[-2]["role"], "assistant")
        self.assertEqual(follow_up_messages[-1]["role"], "tool")
        self.assertEqual(follow_up_messages[-1]["tool_name"], "get_current_time")
        self.assertIn("10:51 AM", follow_up_messages[-1]["content"])
        clock.assert_called_once_with()

    async def test_chat_exposes_and_executes_mcp_date_diff_tool(self):
        fake_client = FakeAsyncClient()
        fake_client.queue_responses(
            {
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "function": {
                                "name": "mcp_time__date_diff",
                                "arguments": {
                                    "start_date": "2026-12-01",
                                    "end_date": "2026-12-21",
                                },
                            }
                        }
                    ],
                }
            },
            {"message": {"role": "assistant", "content": "There are 20 days between those dates."}},
        )

        with patch.dict(os.environ, {
            "OLLAMA_BASE_URL": "http://127.0.0.1:11434",
            "OLLAMA_MODEL": "qwen3.5:2b",
            "OLLAMA_NUM_CTX": "1024",
            "OLLAMA_NUM_PREDICT": "128",
        }, clear=False):
            with patch.object(ai, "_resource_guard"):
                with patch.object(ai.httpx, "AsyncClient", return_value=fake_client):
                    answer = await ai._ollama_chat(
                        [{"role": "user", "content": "How many days between December 1 and December 21, 2026?"}],
                        0.2,
                    )

        self.assertEqual(answer, "There are 20 days between those dates.")
        offered_tools = fake_client.requests[0]["json"]["tools"]
        mcp_tool = next(
            item for item in offered_tools
            if item["function"]["name"] == "mcp_time__date_diff"
        )
        self.assertIn("start_date", mcp_tool["function"]["parameters"]["properties"])
        follow_up = fake_client.requests[1]["json"]["messages"]
        self.assertEqual(follow_up[-1]["role"], "tool")
        self.assertEqual(follow_up[-1]["tool_name"], "mcp_time__date_diff")
        self.assertIn("20 day(s)", follow_up[-1]["content"])

    async def test_unknown_tool_is_not_executed(self):
        name, result = ai._execute_ollama_tool_call({
            "function": {"name": "open_shell", "arguments": {}}
        })
        self.assertEqual(name, "open_shell")
        self.assertIn("not available", result)

if __name__ == "__main__":
    unittest.main()

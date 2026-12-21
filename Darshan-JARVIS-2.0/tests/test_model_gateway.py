import unittest
from unittest.mock import AsyncMock, patch

from app.modules.model_gateway import (
    ModelRoutingError, normalize_tool_plan, parse_json_object, route_tool_request,
)

CATALOG = [
    {"name": "ask_ai", "arguments": {"question": "string"}},
    {"name": "web_research", "arguments": {"query": "string"}},
]

class ModelGatewayTests(unittest.IsolatedAsyncioTestCase):
    def test_parses_json_inside_markdown_fence(self):
        raw = "```" + "json\n" + '{"tool":"ask_ai","arguments":{"question":"hello"},"reason":"answer"}' + "\n```"
        result = parse_json_object(raw)
        self.assertEqual(result["tool"], "ask_ai")

    def test_normalizes_legacy_aliases(self):
        result = normalize_tool_plan(
            '{"tool":"research","arguments":{"query":"latest VLSI"},"reason":"search"}',
            {"ask_ai", "web_research"},
        )
        self.assertEqual(result["tool"], "web_research")

    def test_rejects_unknown_tool(self):
        with self.assertRaisesRegex(ValueError, "unknown tool"):
            normalize_tool_plan(
                '{"tool":"run_shell","arguments":{"command":"rm -rf /"}}',
                {"ask_ai", "web_research"},
            )

    async def test_retries_invalid_tool_plan_once(self):
        model = AsyncMock(side_effect=[
            '{"tool":"invented_tool","arguments":{},"reason":"bad"}',
            '{"tool":"ask_ai","arguments":{"question":"explain MOSFET"},"reason":"answer"}',
        ])
        with patch("app.ai.chat", model):
            result = await route_tool_request("Explain MOSFET", CATALOG)
        self.assertEqual(result["tool"], "ask_ai")
        self.assertEqual(model.await_count, 2)
        self.assertIs(model.await_args_list[0].kwargs["enable_tools"], False)
        self.assertIn("invented_tool", model.await_args_list[1].args[0][-1]["content"])

    async def test_fails_closed_after_invalid_repair(self):
        model = AsyncMock(return_value='{"tool":"unknown","arguments":{},"reason":"bad"}')
        with patch("app.ai.chat", model):
            with self.assertRaisesRegex(ModelRoutingError, "No action was executed"):
                await route_tool_request("do something", CATALOG)
        self.assertEqual(model.await_count, 2)

if __name__ == "__main__":
    unittest.main()

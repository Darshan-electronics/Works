import unittest

from mcp import Client

from app.mcp_servers.time_server import mcp


class MCPTimeServerTests(unittest.IsolatedAsyncioTestCase):
    async def test_server_lists_expected_time_tools(self):
        async with Client(mcp) as client:
            listed = await client.list_tools()

        names = {tool.name for tool in listed.tools}
        self.assertTrue({
            "current_time",
            "current_date",
            "date_diff",
            "time_in_timezone",
            "date_after",
        }.issubset(names))

    async def test_date_diff_returns_signed_day_difference(self):
        async with Client(mcp) as client:
            result = await client.call_tool(
                "date_diff",
                {"start_date": "2026-12-01", "end_date": "2026-12-21"},
            )

        self.assertFalse(result.is_error)
        output = "\\n".join(
            block.text for block in result.content if hasattr(block, "text")
        )
        self.assertIn("20 day(s)", output)
        self.assertIn("Signed difference (end minus start): 20 days", output)

    async def test_date_after_supports_negative_offsets(self):
        async with Client(mcp) as client:
            result = await client.call_tool(
                "date_after",
                {"start_date": "2026-12-21", "days": -7},
            )

        self.assertFalse(result.is_error)
        output = "\\n".join(
            block.text for block in result.content if hasattr(block, "text")
        )
        self.assertIn("2026-12-14", output)


if __name__ == "__main__":
    unittest.main()

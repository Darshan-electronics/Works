import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from app.services.web_research import normalize_results, search_web, search_with_fallback


class WebResearchTests(unittest.TestCase):
    def test_normalize_results(self):
        result = normalize_results(
            {
                "results": [
                    {"title": "A", "url": "https://example.com", "content": "Snippet"},
                    {"title": None, "url": None, "content": None},
                    "not-an-object",
                ]
            }
        )
        self.assertEqual(result[0], {
            "title": "A", "url": "https://example.com", "content": "Snippet"
        })
        self.assertEqual(result[1], {"title": "", "url": "", "content": ""})
        self.assertEqual(len(result), 2)

    def test_limit_is_respected(self):
        payload = {"results": [{"title": str(i)} for i in range(10)]}
        self.assertEqual(len(normalize_results(payload, limit=3)), 3)

    def test_invalid_payload_is_empty(self):
        self.assertEqual(normalize_results(None), [])
        self.assertEqual(normalize_results({"items": []}), [])

    def test_empty_query_does_not_make_network_request(self):
        self.assertEqual(asyncio.run(search_web(" ", "http://127.0.0.1:8081")), [])

    def test_search_fallback_uses_second_provider_when_first_is_empty(self):
        async def fake_search(_query, url):
            return [{"title": "found", "url": url, "content": "ok"}] if "second" in url else []

        with patch(
            "app.services.web_research.search_web",
            new=AsyncMock(side_effect=fake_search),
        ) as mocked:
            result = asyncio.run(
                search_with_fallback("test", ["http://first", "http://second"])
            )
        self.assertEqual(result[0]["title"], "found")
        self.assertEqual(mocked.await_count, 2)

    def test_ddgs_fallback_is_used_when_no_searxng_endpoint_exists(self):
        expected = [{"title": "DDGS", "url": "https://example.com", "content": "snippet"}]
        with patch("app.services.web_research._ddgs_search_sync", return_value=expected):
            result = asyncio.run(search_with_fallback("test", []))
        self.assertEqual(result, expected)

    def test_brave_provider_is_tried_before_keyless_ddgs(self):
        expected = [{"title": "Brave", "url": "https://example.com", "content": "snippet"}]
        with patch("app.services.web_research._brave_search_sync", return_value=expected):
            with patch("app.services.web_research._ddgs_search_sync") as ddgs:
                result = asyncio.run(search_with_fallback("test", []))
        self.assertEqual(result, expected)
        ddgs.assert_not_called()


if __name__ == "__main__":
    unittest.main()

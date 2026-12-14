import asyncio
import unittest

from app.services.web_research import normalize_results, search_web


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


if __name__ == "__main__":
    unittest.main()

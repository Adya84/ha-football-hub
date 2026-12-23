"""Regression tests for dual-source football news (no HA instance required)."""
import asyncio
import importlib.util
from pathlib import Path
import unittest

module_path = Path(__file__).resolve().parents[1] / "custom_components" / "football_hub" / "api" / "news.py"
if not module_path.exists():
    module_path = Path(__file__).with_name("news.py")
spec = importlib.util.spec_from_file_location("football_hub_news", module_path)
news = importlib.util.module_from_spec(spec)
spec.loader.exec_module(news)

RSS = b'''<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/"><channel>
<item><title>Football story</title><link>https://www.livescore.com/en/news/football/example/</link><pubDate>Wed, 23 Dec 2026 07:00:17 GMT</pubDate><media:thumbnail url="https://images-news.livescore.com/example.jpg"/></item>
<item><title>Darts story</title><link>https://www.livescore.com/en/news/darts/example/</link><pubDate>Wed, 23 Dec 2026 08:00:17 GMT</pubDate></item>
</channel></rss>'''

FM = {"id": 12, "title": "Other football story", "url": "https://example.com/news/12", "published": "2026-12-23T09:00:00Z", "image": None, "source": "Example"}


class NewsTests(unittest.TestCase):
    def test_football_only_metadata(self):
        articles = news.parse_ls_news(RSS)
        self.assertEqual(len(articles), 1)
        item = articles[0]
        self.assertEqual(item["published"], "2026-12-23T07:00:17+00:00")
        self.assertTrue(item["image"].startswith("https://"))
        self.assertEqual(item["source"], "LiveScore")

    def test_empty_invalid_and_entity_xml(self):
        for raw in (b"<html/>", b"<rss><channel/></rss>", b"<!DOCTYPE rss><rss/>"):
            with self.assertRaises(ValueError):
                news.parse_ls_news(raw)

    def test_merge_sorted_deduplicated(self):
        ls = news.parse_ls_news(RSS)
        duplicate = {**FM, "url": FM["url"] + "?utm_source=test"}
        duplicate_title = {**ls[0], "url": "https://example.com/duplicate", "title": "Football story!"}
        items = news.merge_news([FM, duplicate], ls + [duplicate_title])
        self.assertEqual([x["title"] for x in items], [FM["title"], ls[0]["title"]])
        self.assertEqual(len(news.merge_news([{**FM, "url": "javascript:alert(1)"}])), 0)


class CacheTests(unittest.IsolatedAsyncioTestCase):
    async def test_source_failure_and_recovery(self):
        calls = {"fm": 0, "ls": 0}
        fail = {"fm": False, "ls": True}

        async def fm():
            calls["fm"] += 1
            if fail["fm"]:
                raise TimeoutError()
            return [FM]

        async def ls():
            calls["ls"] += 1
            if fail["ls"]:
                raise TimeoutError()
            return news.parse_ls_news(RSS)

        combined = news.CombinedNews(None, fm)
        combined._fetch_ls = ls
        self.assertEqual(len(await combined.get()), 1)
        self.assertEqual(len(await combined.get()), 1)
        self.assertEqual(calls, {"fm": 1, "ls": 1})
        fail.update(fm=True, ls=False)
        combined._retry_at.clear()
        self.assertEqual(len(await combined.get()), 2)
        self.assertEqual(calls, {"fm": 2, "ls": 2})

    async def test_ls_works_if_fm_fails(self):
        async def fm():
            raise TimeoutError()
        async def ls():
            return news.parse_ls_news(RSS)
        combined = news.CombinedNews(None, fm)
        combined._fetch_ls = ls
        self.assertEqual((await combined.get())[0]["source"], "LiveScore")


if __name__ == "__main__":
    unittest.main()

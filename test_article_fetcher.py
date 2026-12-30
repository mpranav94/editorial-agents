import unittest
from unittest.mock import patch

import requests

import article_fetcher as fetcher

HOME = "https://tomtunguz.com/"


def rss(*links):
    items = "".join(
        f"<item><title>Example</title><link>{link}</link>"
        "<description>&lt;b&gt;Excerpt&lt;/b&gt;</description></item>"
        for link in links
    )
    return f'<rss version="2.0"><channel>{items}</channel></rss>'.encode()


class FeedTests(unittest.TestCase):
    def test_loader(self):
        sources = fetcher.load_sources()
        self.assertIsInstance(sources, list)
        self.assertEqual(len(sources), 21)
        feeds = [s["feed_url"] for s in sources if s["url"] == HOME]
        self.assertEqual(feeds, [HOME + "index.xml"])

    @patch("article_fetcher.download")
    def test_feed(self, get):
        link = HOME + "example/"
        get.return_value = (rss(link, link + "?utm_source=test",
                                "https://example.org/").decode(), link)
        rows, status, errors = fetcher.collect(fetcher.load_sources()[1])
        self.assertFalse(errors)
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]["published"])
        self.assertEqual(rows[0]["summary"], "Excerpt")
        self.assertEqual(rows[0]["content_type"], "summary")

    def test_bad_feeds(self):
        for data, message in [(b"<rss>", "Invalid"), (rss(), "Empty")]:
            with self.assertRaisesRegex(ValueError, message):
                list(fetcher.feed_items(data, {}))

    @patch("article_fetcher.download")
    def test_failure_isolation(self, get):
        source = fetcher.load_sources()[1]
        get.side_effect = [requests.Timeout("timeout"), (rss(HOME).decode(), HOME)]
        self.assertEqual(fetcher.collect(source)[1]["status"], "failed")
        self.assertEqual(fetcher.collect(source)[1]["count"], 1)

    @patch("article_fetcher.read", return_value={})
    def test_redirect(self, read):
        from unittest.mock import Mock
        session = Mock()
        session.get.return_value.headers = {"Location": "https://example.org"}
        with self.assertRaisesRegex(ValueError, "Blocked"):
            fetcher.download(session, HOME, fetcher.load_sources()[1])
        self.assertEqual(session.get.call_count, 1)
        self.assertFalse(session.get.call_args.kwargs["allow_redirects"])

    @patch("article_fetcher.download")
    def test_unconfigured(self, get):
        fetcher.collect(dict(name="Test", url=HOME))
        get.assert_not_called()

    @patch("article_fetcher.download")
    def test_cap_and_merge(self, get):
        links = [HOME + str(i) for i in range(7)]
        get.return_value = rss(*links).decode(), HOME
        rows = fetcher.collect(fetcher.load_sources()[1])[0]
        self.assertEqual(len(rows), 2)
        old = dict(rows[0], content="existing text", content_type="full text")
        merged = fetcher.merge([old] + rows)
        self.assertEqual(len(merged), 2)
        self.assertEqual(merged[0]["content"], "existing text")

    @patch("article_fetcher.download")
    def test_page_excerpt(self, get):
        page = "<article>" + "word " * 100 + "Subscribe to continue</article>"
        get.side_effect = [('<a href="/a">Title</a>', HOME),
                           (page, HOME + "a")]
        source = dict(name="Test", method="web", url=HOME,
                      links="a", body="article")
        rows = fetcher.collect(source)[0]
        self.assertEqual(rows[0]["content_type"], "summary")

    @patch("article_fetcher.download")
    def test_newest_distinct(self, get):
        links = [HOME + n for n in ("old", "new", "new#ref", "second")]
        data = rss(*links).decode()
        for day in (1, 4, 3, 2):
            data = data.replace("<item>", f"<item ><pubDate>2026-12-0{day}</pubDate>", 1)
        get.return_value = data, HOME
        rows = fetcher.collect(fetcher.load_sources()[1])[0]
        self.assertEqual([r["link"] for r in rows], [links[1], links[3]])

    def test_overlap(self):
        row = dict(source="A", link=HOME + "post/", content=None)
        other = dict(row, source="B", link=HOME + "post?utm_medium=test")
        result = fetcher.merge([row, other])
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["sources"], ["A", "B"])

    @patch("article_fetcher.download")
    def test_listing_survives_timeout(self, get):
        get.side_effect = [('<a href="/post">Title</a>', HOME),
                           requests.Timeout("timeout")]
        source = dict(name="Test", method="web", url=HOME,
                      links="a", body="article")
        rows, status, errors = fetcher.collect(source)
        self.assertEqual(status["status"], "partial")
        self.assertEqual(rows[0]["content_type"], "metadata")
        self.assertIn("timeout", errors[0])

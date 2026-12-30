import re
from urllib.parse import urljoin

import feedparser
from bs4 import BeautifulSoup
from dateutil.parser import parse


def clean(node):
    if not node:
        return None
    return " ".join(node.get_text(" ", strip=True).split()) or None


def plain(value):
    return clean(BeautifulSoup(value or "", "html.parser"))


def date(value):
    if value:
        try:
            return parse(value, fuzzy=False).isoformat()
        except (ValueError, OverflowError):
            return value


def feed_items(data, source):
    feed = feedparser.parse(data)
    if feed.bozo or not feed.version:
        raise ValueError("Invalid feed")
    if not feed.entries:
        raise ValueError("Empty feed")
    for entry in feed.entries:
        body = plain(entry.get("content", [{}])[0].get("value"))
        yield dict(link=entry.get("link"), title=plain(entry.get("title")),
                   author=entry.get("author") or source.get("author"),
                   published=date(entry.get("published")),
                   summary=plain(entry.get("summary")), content=body)


def web_items(data, source, url):
    soup = BeautifulSoup(data, "html.parser")
    for a in soup.select(source["links"]):
        link = urljoin(url, a["href"])
        if link.rstrip("/") != url.rstrip("/"):
            yield dict(link=link, title=clean(a), author=None, published=None,
                       summary=None, content=None)


def enrich(item, data, source):
    soup = BeautifulSoup(data, "html.parser")

    def meta(key):
        tags = soup.select(f'meta[property="{key}"], meta[name="{key}"]')
        return ", ".join(t["content"] for t in tags if t.get("content")) or None

    heading = clean(soup.h1)
    if source.get("method") == "web":
        item["title"] = heading or meta("og:title") or item["title"]
    header = soup.h1.parent.parent if soup.h1 else soup
    authors = header.select(source.get("byline", "[rel=author]"))
    if not authors and "byline" in source:
        authors = soup.select(source["byline"])
    names = dict.fromkeys(clean(a) for a in authors if clean(a))
    item["author"] = (item["author"] or ", ".join(names)
                      or meta("article:author") or meta("author"))
    item["summary"] = item["summary"] or meta("og:description") or meta("description")
    stamp = meta("article:published_time")
    if source.get("posted_header") and heading:
        info = clean(soup.h1.parent).partition(heading)[2]
        author, marker, posted = info.partition("Posted")
        if marker:
            stamp = stamp or posted.strip()
            item["author"] = item["author"] or author.strip() or None
    if not stamp and soup.time:
        stamp = soup.time.get("datetime")
    if re.search(r"/ai/\d{4}-\d\d-\d\d$", item["link"]):
        stamp = item["link"][-10:]
    item["published"] = item["published"] or date(stamp)
    node = soup.select_one(source["body"])
    if node:
        for tag in node.select("nav, script, style, form, aside, [hidden]"):
            tag.decompose()
        item["content"] = clean(node)


def classify(item, source):
    body = item["content"] or ""
    truncated = re.search(
        r"read more\s*$|subscribe to (read|continue|unlock)|"
        r"paid subscribers only|upgrade to paid to|continue reading.{0,40}$",
        body, re.I)
    if source.get("excerpts_only") or truncated or len(body.split()) < 50:
        if body and not item["summary"]:
            item["summary"] = body
        item["content"] = None
    item["content_type"] = ("full text" if item["content"] else
                            "summary" if item["summary"] else "metadata")

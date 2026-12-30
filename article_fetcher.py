import hashlib
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit

import requests
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

from extraction import classify, enrich, feed_items, web_items
from source_loader import load_sources
from storage import merge, normalized, read, save


def allowed(url, source):
    try:
        p = urlsplit(url)
        origins = [source["url"], source.get("feed_url", source["url"])]
        return (p.scheme == "https" and not p.username and not p.password
                and p.netloc in {urlsplit(x).netloc for x in origins})
    except ValueError:
        return False


def download(session, url, source):
    for _ in range(5):
        if not allowed(url, source):
            raise ValueError("Blocked off-site destination")
        key = "cache/http/" + hashlib.sha256(url.encode()).hexdigest() + ".json"
        cached = read(key, {})
        listing = source.get("listing_url", source["url"])
        is_index = url in (listing, source.get("feed_url"))
        if not is_index and time.time() - cached.get("time", 0) < 900:
            return cached["text"], url
        r = session.get(url, timeout=(5, 18), allow_redirects=False,
                        headers=cached.get("headers", {}))
        if r.is_redirect:
            url = urljoin(url, r.headers["Location"])
            continue
        if r.status_code == 304 and cached:
            cached["time"] = time.time()
            save(key, cached)
            return cached["text"], url
        r.raise_for_status()
        headers = {}
        for name, condition in [("ETag", "If-None-Match"),
                                ("Last-Modified", "If-Modified-Since")]:
            if name in r.headers:
                headers[condition] = r.headers[name]
        text = r.content.decode("utf-8-sig", errors="replace")
        save(key, dict(time=time.time(), headers=headers, text=text))
        return text, url
    raise ValueError("Too many redirects")


def newest(entries):
    # Keep publisher order when dates are incomplete or incomparable.
    entries = list(entries)
    try:
        return sorted(entries, key=published_time, reverse=True)
    except (TypeError, ValueError):
        return entries


def published_time(item):
    stamp = datetime.fromisoformat(item["published"])
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp


def collect(source):
    rows, errors = [], []
    method = source.get("method", "rss")
    status = dict(source=source["name"], method=method, note=source.get("note"))
    if method == "restricted":
        return rows, dict(status, status="restricted", count=0, full=0,
                          reason=source["reason"]), [source["reason"]]
    try:
        with requests.Session() as session:
            retry = Retry(total=2, backoff_factor=0.5,
                          status_forcelist=[500, 502, 503, 504],
                          respect_retry_after_header=False)
            session.mount("https://", HTTPAdapter(max_retries=retry))
            url = source.get("feed_url")
            if method == "web":
                url = source.get("listing_url", source["url"])
            if not url:
                raise ValueError("No feed configured")
            data, url = download(session, url, source)
            if method == "web":
                entries = web_items(data, source, url)
            else:
                entries = newest(feed_items(data.encode(), source))
            seen = set()
            for item in entries:
                if len(errors) >= 3:
                    break
                link = item["link"]
                if not link or not allowed(link, source) or normalized(link) in seen:
                    continue
                if source.get("body"):
                    try:
                        page, final = download(session, link, source)
                        enrich(item, page, source)
                    except Exception as exc:
                        errors.append(f"{link}: {exc}")
                if not item["title"]:
                    continue
                seen.add(normalized(link))
                classify(item, source)
                rows.append(dict(item, source=source["name"],
                                 retrieved_at=datetime.now(timezone.utc).isoformat()))
                if len(rows) == 2:
                    break
            if not rows:
                errors.append("No eligible articles")
    except Exception as exc:
        errors.append(str(exc))
    state = "failed" if not rows else "partial" if errors else "ok"
    if source.get("note") and rows:
        state = "warning"
    return rows, dict(status, status=state, count=len(rows),
                      full=sum(bool(r["content"]) for r in rows)), errors


def main():
    start = time.monotonic()
    rows, statuses, errors = [], [], {}
    with ThreadPoolExecutor(5) as pool:
        for batch, status, issues in pool.map(collect, load_sources()):
            rows.extend(batch)
            statuses.append(status)
            if issues:
                errors[status["source"]] = issues
            print(status["source"], len(batch), status["full"], issues[:1], flush=True)
    articles = merge(rows)
    save("articles.json", articles)
    save("errors.json", errors)
    words = sum(len((a["content"] or a["summary"] or a["title"]).split())
                for a in articles)
    stats = dict(before=len(rows), after=len(articles), stored=len(articles),
                 words=words, estimated_tokens=round(words * 4 / 3),
                 seconds=round(time.monotonic() - start, 2))
    save("status.json", dict(stats=stats, sources=statuses))
    print(stats)


if __name__ == "__main__":
    main()

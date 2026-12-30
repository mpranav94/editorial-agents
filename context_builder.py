"""Build the Researcher's input entirely from local files."""
import hashlib
import json
import math
import re
from collections import Counter
from datetime import UTC, datetime, timedelta

from article_fetcher import allowed
from extraction import feed_items, plain
from source_loader import load_sources
from storage import normalized, read, save

MAX_EXCERPT_WORDS = 100
MAX_ARTICLE_AGE_HOURS = 48


def article_id(row):
    url = normalized(row["link"])
    return hashlib.sha256(url.encode()).hexdigest()[:24]


def local_articles(snapshot):
    # Prefer the enriched snapshot over duplicate copies in cached feeds.
    articles = {article_id(row): dict(row) for row in snapshot}
    for source in load_sources():
        url = source.get("feed_url")
        if not url:
            continue
        key = hashlib.sha256(url.encode()).hexdigest()
        cache = read(f"cache/http/{key}.json", {})
        if not cache:
            continue
        for item in feed_items(cache["text"].encode(), source):
            if not item["title"] or not allowed(item["link"], source):
                continue
            name = source["name"]
            row = articles.setdefault(article_id(item), dict(item, source=name))
            names = row.get("sources", [row["source"]])
            if name not in names:
                row["sources"] = names + [name]
    return articles


def get_original(identifier):
    snapshot = read("articles.json", [])
    for row in snapshot:
        if article_id(row) == identifier:
            return row
    return local_articles(snapshot)[identifier]


def publication_time(value):
    if not value:
        return None, "missing"
    if not isinstance(value, str):
        return None, "invalid"
    try:
        stamp = datetime.fromisoformat(value)
        if stamp.tzinfo is None or value.endswith(("-00:00", "-0000")):
            return None, "ambiguous"
        if not re.match(r"^\d{4}-\d\d-\d\d[T ]\d\d:\d\d", value):
            return None, "invalid"
        return stamp.astimezone(UTC), None
    except (ValueError, OverflowError):
        return None, "invalid"


def compact(row, stamp):
    text = plain(row.get("summary")) or plain(row.get("content")) or ""
    return {
        "id": article_id(row),
        "source": row["source"],
        "title": row["title"],
        "published": stamp.isoformat(),
        "link": row["link"],
        "excerpt": " ".join(text.split()[:MAX_EXCERPT_WORDS]),
    }


def select(rows, now, require_body=False):
    cutoff = now - timedelta(hours=MAX_ARTICLE_AGE_HOURS)
    fresh, rejected = [], []
    old = future = 0
    for row in rows:
        stamp, reason = publication_time(row.get("published"))
        if reason:
            rejected.append(dict(source=row["source"], link=row["link"],
                                 published=row.get("published"), reason=reason))
        elif stamp < cutoff:
            old += 1
        elif stamp > now:
            future += 1
        else:
            fresh.append((stamp, row))

    fresh_count = len(fresh)
    if require_body:
        fresh = [(stamp, row) for stamp, row in fresh
                 if (row.get("content") or "").strip()]
    counts = Counter()
    result = []
    for stamp, row in sorted(fresh, key=lambda pair: pair[0], reverse=True):
        names = row.get("sources", [row["source"]])
        eligible = [name for name in names if counts[name] < 2]
        if not eligible:
            continue
        counts.update(eligible)
        # A shared URL uses one record, but counts for both publications.
        result.append(compact(dict(row, source=eligible[0]), stamp))

    report = dict(total=len(rows), old=old, future=future,
                  date_exclusions=rejected, fresh=fresh_count,
                  excluded_without_body=fresh_count - len(fresh),
                  over_limit=len(fresh) - len(result), selected=len(result),
                  publications=dict(counts))
    return result, report


def metrics(rows):
    payload = json.dumps(rows, ensure_ascii=False, separators=(",", ":"))
    words = missing = no_body = 0
    for row in rows:
        text = row.get("excerpt") or row.get("content") or row.get("summary") or ""
        words += len(text.split())
        missing += not text.strip()
        no_body += not row.get("content")
    stats = dict(articles=len(rows), words=words, missing=missing,
                 estimated_tokens=math.ceil(len(payload) / 4) if rows else 0)
    if rows and "excerpt" not in rows[0]:
        stats["without_body"] = no_body
    return stats


def main(require_body=False):
    now = datetime.now(UTC)
    snapshot = read("articles.json", None)
    if snapshot is None:
        raise FileNotFoundError("Expected data/articles.json")
    articles = local_articles(snapshot)
    result, report = select(articles.values(), now, require_body)
    originals = [articles[item["id"]] for item in result]
    report.update(executed=now.isoformat(), snapshot=select(snapshot, now)[1],
                  original=metrics(snapshot), selected_original=metrics(originals),
                  reduced=metrics(result))
    for key in ("original", "selected_original"):
        before = report[key]["estimated_tokens"]
        after = report["reduced"]["estimated_tokens"]
        report[key]["reduction_percent"] = round(100 * (1 - after / before), 2) if before else None
    save("researcher_input.json", result)
    save("context_report.json", report)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

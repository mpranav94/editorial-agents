import unittest
from datetime import UTC, datetime
from unittest.mock import patch

import context_builder as builder

NOW = datetime(2026, 12, 30, 18, tzinfo=UTC)


def example(number, published):
    return dict(source="Test", title="Title", published=published,
                link=f"https://example.org/{number}", summary="A summary",
                content="Full text")


class ContextTests(unittest.TestCase):
    def test_boundary_and_offsets(self):
        rows = [example(1, "2026-12-28T13:00:00-05:00"),
                example(2, "2026-12-28T23:29:59+05:30"),
                example(3, "2026-12-30T18:00:00Z"),
                example(4, "2026-12-30T18:00:01Z")]
        result, report = builder.select(rows, NOW)
        self.assertEqual(report["old"], 1)
        self.assertEqual(report["future"], 1)
        self.assertEqual(len(result), 2)
        self.assertEqual(result[1]["published"], "2026-12-28T18:00:00+00:00")

    def test_unusable_dates(self):
        dates = [None, "bad", "2026-12-30", "2026-12-30T12:00:00",
                 "2026-12-30T12:00:00-00:00"]
        rows = [example(i, date) for i, date in enumerate(dates)]
        result, report = builder.select(rows, NOW)
        self.assertFalse(result)
        reasons = [r["reason"] for r in report["date_exclusions"]]
        self.assertEqual(reasons, ["missing", "invalid"] + ["ambiguous"] * 3)

    def test_filter_before_cap(self):
        rows = [example(i, f"2026-12-30T{i:02}:00:00Z") for i in (20, 1, 3, 2)]
        rows.append(dict(rows[1], source="Other", link="https://example.org/b"))
        result, report = builder.select(rows, NOW)
        self.assertEqual(report["publications"], {"Test": 2, "Other": 1})
        self.assertEqual(result[0]["id"], builder.article_id(rows[2]))
        self.assertEqual(result[1]["id"], builder.article_id(rows[3]))

    def test_excerpt(self):
        row = example(1, NOW.isoformat())
        row["summary"] = "<b>Use</b>   this\n summary"
        self.assertEqual(builder.compact(row, NOW)["excerpt"], "Use this summary")
        row.update(summary="<br>", content="<p>word </p>" * 110)
        self.assertEqual(builder.compact(row, NOW)["excerpt"].split(), ["word"] * 100)
        row["content"] = None
        self.assertEqual(builder.compact(row, NOW)["excerpt"], "")

    def test_shared_article(self):
        row = example(1, NOW.isoformat())
        row["sources"] = ["Test", "Other"]
        result, report = builder.select([row], NOW)
        self.assertEqual(len(result), 1)
        self.assertEqual(report["publications"], {"Test": 1, "Other": 1})

    def test_lookup(self):
        row = example(1, NOW.isoformat())
        with patch.object(builder, "read", return_value=[row]):
            record = builder.compact(row, NOW)
            self.assertEqual(builder.get_original(record["id"]), row)
            self.assertEqual(set(record), {"id", "source", "title", "published",
                                           "link", "excerpt"})

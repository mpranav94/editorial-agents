"""Run the six stages once. Each agent can make one live request."""
import os
import sys
import time
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
if __name__ == "__main__" and Path(sys.prefix) != VENV and (VENV / "bin/python").exists():
    os.execv(str(VENV / "bin/python"), [str(VENV / "bin/python"), str(ROOT / "main.py"), *sys.argv[1:]])

import article_fetcher
import context_builder
import curator
import editor
import researcher
import storage
import writer

RUNS = ROOT / "runs"
METRICS = {
    "Researcher": ("research_output.json", "research_unvalidated.json"),
    "Curator": ("curator_output.json", "curator_unvalidated.json"),
    "Writer": ("writer_run.json",),
    "Editor": ("editor_feedback.json", "editor_unvalidated.json"),
}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def retrieve(report):
    article_fetcher.main()
    rows = storage.read("articles.json", [])
    report["articles_retrieved"] = len(rows)
    require(rows, "No articles retrieved. See errors.json")
    require(all(r["title"] and r["link"] and r["source"] for r in rows),
            "Missing article metadata")
    status = storage.read("status.json", {})
    require(status["stats"]["stored"] == len(rows), "Retrieval count mismatch")
    report["sources_with_articles"] = sum(s["count"] > 0 for s in status["sources"])


def prepare(report):
    context_builder.main(require_body=True)
    rows = storage.read("researcher_input.json", [])
    report["eligible_articles"] = len(rows)
    require(rows, "No fresh articles with full text. See context_report.json")
    eligible = researcher.eligible_articles(datetime.now(timezone.utc))
    require(len(eligible) == len(rows), "Invalid, duplicate or expired context records")


def research(report):
    researcher.run(live=True)
    topics = storage.read("research_output.json", {}).get("topics", [])
    report["articles_shortlisted"] = len(topics)
    require(topics, "Researcher returned no topics")
    ids = {r["id"] for r in storage.read("researcher_input.json", [])}
    require(all(t["article_id"] in ids for t in topics), "Unknown shortlisted source")


def curate(report):
    curator.run(live=True)
    choice = storage.read("curator_output.json", {})
    require(choice.get("selected_topic") and choice.get("source_ids"),
            "Curator returned no selection")
    topics = storage.read("research_output.json", {})["topics"]
    require(any(t["article_id"] == choice["selected_article_id"]
                and t["headline"] == choice["selected_topic"] for t in topics),
            "Selection does not match shortlist")
    report["topic_selected"] = choice["selected_topic"]
    report["source_ids"] = choice["source_ids"]


def markdown(name):
    text = (storage.DATA / name).read_text(encoding="utf-8").strip()
    require(text.startswith("# ") and "\n" in text and text.split("\n", 1)[1].strip(),
            f"Missing headline or body in {name}")
    return text


def write(report):
    writer.run(live=True)
    draft = markdown("writer_output.md")
    report["draft_words"] = len(draft.split())


def edit(report):
    editor.run(live=True)
    article = markdown("editor_output.md")
    feedback = storage.read("editor_feedback.json", {})
    fields = {key: feedback[key] for key in editor.Revision.model_fields if key != "article"}
    editor.Revision.model_validate(dict(article=article, **fields))
    report["final_article_words"] = len(article.split())
    report["human_review"] = feedback["unresolved_concerns"]


def record_usage(name, stage):
    for filename in METRICS[name]:
        data = storage.read(filename, {})
        if data:
            stats = data if name == "Writer" else data["run"]
            stage["usage"] = stats
            require(stats.get("finish_reason") in (None, "stop"), "Incomplete model response")
            return
    raise ValueError("Agent did not produce run metadata")


def checkpoint(report, started):
    costs = [stage.get("usage", {}).get("cost_usd")
             for name, stage in report["stages"].items() if name in METRICS]
    known = round(sum(cost for cost in costs if cost is not None), 10)
    report["known_cost_usd"] = known
    report["total_cost_usd"] = None if None in costs else known
    report["total_seconds"] = round(time.perf_counter() - started, 3)
    storage.save("execution_report.json", report)


def run():
    started = time.perf_counter()
    now = datetime.now(timezone.utc)
    folder = RUNS / now.strftime("%Y%m%dT%H%M%S_%fZ")
    folder.mkdir(parents=True, exist_ok=False)
    print(f"Run folder: {folder}", flush=True)
    report = dict(started_at=now.isoformat(), status="running", stages={})
    steps = [("Retrieval", retrieve), ("Context", prepare), ("Researcher", research),
             ("Curator", curate), ("Writer", write), ("Editor", edit)]
    previous = storage.DATA
    storage.DATA = folder
    try:
        for number, (name, action) in enumerate(steps, 1):
            print(f"[{number}/{len(steps)}] {name} starting", flush=True)
            stage = report["stages"][name] = {"status": "running"}
            checkpoint(report, started)
            start = time.perf_counter()
            try:
                with (folder / "progress.log").open("a", encoding="utf-8") as log:
                    with redirect_stdout(log):
                        print(f"--- {name} ---")
                        action(report)
                if name in METRICS:
                    record_usage(name, stage)
                stage["status"] = "completed"
            except (Exception, SystemExit, KeyboardInterrupt) as exc:
                if name in METRICS and "usage" not in stage:
                    try:
                        record_usage(name, stage)
                    except (ValueError, KeyError, OSError):
                        pass
                reason = str(exc) or type(exc).__name__
                key = os.getenv("OPENROUTER_API_KEY")
                if key:
                    reason = reason.replace(key, "[redacted]")
                stage.update(status="failed", error=reason[:500])
                report.update(status="failed", failed_stage=name)
                print(f"{name} failed: {stage['error']}", flush=True)
            stage["seconds"] = round(time.perf_counter() - start, 3)
            checkpoint(report, started)
            if stage["status"] == "failed":
                break
            print(f"{name} completed in {stage['seconds']}s", flush=True)
        else:
            report["status"] = "completed"
            checkpoint(report, started)
        print(f"Report: {folder / 'execution_report.json'}", flush=True)
        return report
    finally:
        storage.DATA = previous


if __name__ == "__main__":
    sys.exit(0 if run()["status"] == "completed" else 1)

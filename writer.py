"""Draft from saved editorial decisions. The default preview is offline."""
import argparse
import json
import time
from pathlib import Path

from langchain.agents import create_agent

from article_fetcher import allowed
from context_builder import get_original
from model_config import get_model
from source_loader import load_sources
import storage
from storage import read, save
from writing_history import get_previous_articles


def build_input():
    decision = read("curator_output.json", {})
    ids = decision.get("source_ids")
    if not ids:
        raise ValueError("No selected sources in curator_output.json")
    topics = {t["article_id"]: t for t in read("research_output.json", {})["topics"]}
    approved = load_sources()
    sources = []
    for key in dict.fromkeys(ids):
        article = get_original(key)
        if key not in topics or topics[key]["supporting_url"] != article["link"]:
            raise ValueError(f"Research source mismatch for {key}")
        if not any(s["name"] in article.get("sources", [article["source"]])
                   and allowed(article["link"], s) for s in approved):
            raise ValueError(f"Unapproved source for {key}")
        if not (article.get("content") or "").strip():
            raise ValueError(f"No local article body for {key}")
        sources.append(dict(article, article_id=key))

    brief = {k: v for k, v in decision.items() if k not in ("run", "rejected_candidates")}
    return dict(curator=brief, research=[topics[k] for k in dict.fromkeys(ids)],
                sources=sources, previous_articles=get_previous_articles())


def run(live=False):
    instructions = Path(__file__).with_name("writer_prompt.md").read_text(encoding="utf-8")
    payload = build_input()
    prompt = json.dumps(payload, ensure_ascii=False)
    if not live:
        print(instructions, prompt, sep="\n")
        return

    model = get_model()
    writer = create_agent(model=model, tools=[], system_prompt=instructions)
    start = time.perf_counter()
    response = writer.invoke({"messages": [{"role": "user", "content": prompt}]})
    seconds = time.perf_counter() - start
    message = response["messages"][-1]
    usage = message.usage_metadata or {}
    stats = dict(model=model.model, input_tokens=usage.get("input_tokens"),
                 output_tokens=usage.get("output_tokens"), seconds=round(seconds, 3),
                 cost_usd=message.response_metadata.get("cost"),
                 finish_reason=message.response_metadata.get("finish_reason"))
    save("writer_run.json", stats)
    print(json.dumps(stats))
    draft = message.content
    if not isinstance(draft, str) or not draft.strip():
        raise ValueError("Empty or non-text Writer response")
    target = storage.DATA / "writer_output.md"
    temp = target.with_suffix(".tmp")
    temp.write_text(draft, encoding="utf-8")
    temp.replace(target)
    print(draft)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="Make one paid Writer request")
    run(parser.parse_args().live)

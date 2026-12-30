"""Edit the saved draft. Preview offline unless --live is explicitly supplied."""
import argparse
import json
import re
import time
from pathlib import Path

from langchain.agents import create_agent
from pydantic import BaseModel, ConfigDict

from model_config import get_model
import storage
from storage import save
from writer import build_input


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid", str_min_length=1, str_strip_whitespace=True)
    issue: str
    change: str
    reason: str


class Revision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_min_length=1, str_strip_whitespace=True)
    factual_accuracy: Change
    logical_consistency: Change
    structure: Change
    writing_style: Change
    editorial_quality: Change
    unresolved_concerns: list[str]
    article: str


def prepare_input():
    draft = (storage.DATA / "writer_output.md").read_text(encoding="utf-8")
    if not draft.strip():
        raise ValueError("Writer draft is empty")
    # Reuse the Writer's source lookup without invoking any earlier agent.
    context = build_input()
    return dict(draft=draft, curator=context["curator"], sources=context["sources"],
                previous_articles=context["previous_articles"])


def check_links(article, sources):
    urls = {source["link"] for source in sources}
    body, heading, references = article.partition("\n## References")
    warnings = []
    if not article.startswith("# ") or not heading:
        warnings.append("Check the headline and references heading.")
    if not any(f"]({url})" in body for url in urls):
        warnings.append("Check missing inline citation.")
    for url in urls:
        if f"]({url})" not in references:
            warnings.append(f"Check missing reference for {url}")
    for link in re.findall(r"\]\(([^)]+)\)", article):
        if link not in urls:
            warnings.append(f"Verify unexpected link {link}")
    return warnings


def run(live=False):
    path = Path(__file__).with_name("editor_prompt.md")
    instructions = path.read_text(encoding="utf-8")
    data = prepare_input()
    prompt = json.dumps(data, ensure_ascii=False)
    if not live:
        print(instructions, prompt, sep="\n")
        return

    model = get_model(Revision.model_json_schema(), max_tokens=4000)
    editor = create_agent(model=model, tools=[], system_prompt=instructions)
    start = time.perf_counter()
    response = editor.invoke({"messages": [{"role": "user", "content": prompt}]})
    seconds = time.perf_counter() - start
    message = response["messages"][-1]
    usage = message.usage_metadata or {}
    stats = dict(model=model.model, input_tokens=usage.get("input_tokens"),
                 output_tokens=usage.get("output_tokens"), seconds=round(seconds, 3),
                 cost_usd=message.response_metadata.get("cost"),
                 finish_reason=message.response_metadata.get("finish_reason"))
    print(json.dumps(stats))
    try:
        revision = Revision.model_validate_json(message.content)
    except ValueError:
        save("editor_unvalidated.json", dict(run=stats, response=message.content))
        raise
    feedback = revision.model_dump(exclude={"article"})
    feedback["run"] = stats
    feedback["unresolved_concerns"].extend(check_links(revision.article, data["sources"]))
    target = storage.DATA / "editor_output.md"
    temp = target.with_suffix(".tmp")
    temp.write_text(revision.article + "\n", encoding="utf-8")
    save("editor_feedback.json", feedback)
    temp.replace(target)
    print(revision.article)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="Make one paid Editor request")
    run(parser.parse_args().live)

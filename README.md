# Editorial Agents

A multi-agent AI system that discovers relevant developments across technology and business publications, evaluates editorial opportunities against previous writing, and produces evidence-backed articles for human review.

**One measured run** · 35 unique articles → 12 eligible articles → 5 research topics → 1 edited draft · 90.945 seconds · $0.0137212 in model charges

## Problem Statement

Choosing what to write requires more than finding recent headlines. An author needs to identify a useful question, check whether previous posts already answered it, and trace the resulting argument back to evidence. Reviewing every article in full also makes model input expensive.

## Product Overview

One command runs two preparation stages and four specialized agents. The workflow saves the shortlist, selection rationale, first draft, revision and review notes separately. A human can inspect why a topic won, compare both drafts and follow the citations before deciding whether to publish. The system has no publishing step.

## System Architecture

```mermaid
flowchart TD
    Sources["Approved feeds and web pages"] --> Fetch["Retrieve and deduplicate"]
    Fetch --> Store["Local article collection"]
    Store --> Context["Filter by date and prepare excerpts"]
    Context --> Researcher["Researcher"]
    Researcher -->|Up to five topics| Curator["Curator"]
    History["Published Markdown posts"] --> Curator
    Curator -->|One editorial brief| Writer["Writer"]
    Store -->|Selected source text| Writer
    History --> Writer
    Writer -->|First draft| Editor["Editor"]
    Curator --> Editor
    Store --> Editor
    History --> Editor
    Editor --> Article["Revised Markdown"]
    Editor --> Feedback["Review notes and unresolved questions"]
    Article --> Review["Human review"]
    Feedback --> Review
```

[main.py](main.py) runs the stages sequentially, validates their outputs and updates a JSON report after each stage. Each execution starts in an empty timestamped directory. A critical failure stops the workflow and leaves completed files available for inspection.

## Agent Responsibilities

| Agent | Decision | Output |
| --- | --- | --- |
| [Researcher](researcher.py) | Which excerpts support a useful research question? | Up to five topics, implications and evidence gaps |
| [Curator](curator.py) | Which topic adds the most to the author's existing work? | One brief, supporting passages and reasons for rejecting alternatives |
| [Writer](writer.py) | How can the selected evidence support an original argument? | First draft in Markdown with references |
| [Editor](editor.py) | What needs correction or clarification? | Revised article and structured feedback on evidence, logic, structure, style and editorial quality |

## Data Retrieval and Context Engineering

- [sources.json](sources.json) lists 21 approved source pages. The configuration includes 13 RSS or Atom feeds, five web listings and three restricted sources that retrieval skips. Redirect destinations are checked against approved hosts.
- Retrieval takes up to two entries per supported source and merges normalized URLs, retaining shared attribution. A failure at one publication can leave other sources usable.
- [Context preparation](context_builder.py) also checks locally cached feed entries. It converts timestamps to UTC, rejects ambiguous or future dates and applies a 48-hour window before the final two-per-publication limit.
- The orchestrated run requires available article bodies. The Researcher receives excerpts of up to 100 words, preferring a summary. URL-derived IDs let the Writer and Editor load selected source text later.
- The Curator selects passage IDs from prior posts. Python copies the corresponding quotations from the original Markdown.

## Technology Stack

Python 3.12, LangChain, GPT-4.1 Mini through OpenRouter, Pydantic, Requests, feedparser, Beautiful Soup, python-dateutil, PyYAML and python-dotenv. Python's unittest framework covers offline behavior. JSON and Markdown provide local storage.

## Architectural Decisions and Trade-offs

| Decision | Benefit | Trade-off |
| --- | --- | --- |
| Sequential Python orchestration | Each stage is independently executable and inspectable | A new run starts from retrieval, with no automatic resume |
| Compact research context | Limits the amount of text sent for topic discovery | Brief excerpts can hide important qualifications |
| Structured responses and local ID checks | Rejects malformed decisions and unknown source IDs | Schema checks cannot establish factual accuracy |
| Separate run directories | Prevents stale results from entering a new run | Repeated runs consume disk space and fetch sources again |

## Token Consumption, Cost and Latency

One completed GPT-4.1 Mini workflow on December 30, 2026 returned 35 unique articles from 18 publications. Twelve qualified for research. Five topics produced one 896-word edited draft. The table uses recorded OpenRouter usage and elapsed stage time.

| Agent | Input tokens | Output tokens | Cost (USD) | Seconds |
| --- | ---: | ---: | ---: | ---: |
| Researcher | 2,283 | 848 | $0.0022700 | 21.874 |
| Curator | 3,455 | 555 | $0.0022700 | 7.408 |
| Writer | 3,970 | 1,286 | $0.0036456 | 23.361 |
| Editor | 5,447 | 2,098 | $0.0055356 | 33.930 |
| **Four agents** | **15,155** | **4,787** | **$0.0137212** | **86.573** |

End-to-end time was **90.945 seconds**, including 2.619 seconds for retrieval, 1.746 seconds for context preparation and orchestration overhead. This is a single observation. Pricing, source availability, input length and response latency can change.

## Getting Started

### Install and test offline

Use Python 3.12 and [uv](https://docs.astral.sh/uv/) on macOS or Linux.

```bash
git clone https://github.com/mpranav94/editorial-agents.git
cd editorial-agents
uv venv --python 3.12
source .venv/bin/activate
uv pip install -r requirements.txt
python -m unittest -q
```

The offline tests use mock responses and temporary files. They require no API key or personal blog.

### Configure a live run

Copy the template once on a fresh checkout.

```bash
cp .env.example .env
```

Set `OPENROUTER_API_KEY` in the ignored `.env` file to your own OpenRouter key. Set `WEBSITE_REPO` to a local directory containing `src/content/blog/`. The default is `~/personal-website`. An empty blog directory works if you have no prior writing. For example, set `WEBSITE_REPO=./website` and run `mkdir -p website/src/content/blog`.

For writing history, place Markdown files in that blog directory with YAML frontmatter like this example.

```markdown
---
title: Measuring the cost of a completed task
description: A practical way to compare automation costs.
pubDate: 2026-01-15
tags: [AI, Economics]
draft: false
---

Article body goes here.
```

**Privacy and cost.** Review the directory before running. A missing draft flag counts as published. The workflow reads the files locally and includes published post text, selected source material and drafts in model requests through OpenRouter. Only include material you are authorized to share. A complete run makes four paid model calls.

```bash
python main.py
```

Open `runs/<UTC timestamp>/execution_report.json` for stage status, usage and cost. Review `editor_output.md` alongside `editor_feedback.json`. If no eligible articles remain, the workflow stops before requesting research.

The standalone commands `python article_fetcher.py` and `python context_builder.py` populate `data/`. Each agent script previews its input by default and accepts `--live` for a paid call when its prerequisite files exist. Standalone commands use a separate workspace from orchestrated runs.

## Project Structure

```text
main.py                         Workflow, validation and reporting
sources.json, source_loader.py  Approved source configuration
article_fetcher.py, extraction.py  Retrieval and text extraction
storage.py, context_builder.py  Local records and context selection
model_config.py                 Shared model settings
writing_history.py              Read-only Markdown loader
researcher.py, curator.py       Topic discovery and selection
writer.py, editor.py            Drafting and editorial review
writer_prompt.md, editor_prompt.md  Writing and review instructions
test_*.py                       Offline tests
data/, runs/                    Generated locally and excluded from Git
```

## Current Limitations

- Feed availability, website layout changes and heuristic full-text detection affect coverage.
- The Editor checks supplied evidence without independently retrieving underlying studies. For example, spending with returning vendors can be mistaken for company-level revenue retention. Human verification remains essential.
- Long writing histories increase input size. The workflow currently sends all published posts to the Curator, Writer and Editor.

## Future Improvements

- Compare models, including local Ollama models, on factual accuracy, editorial usefulness and cost.
- Evaluate weighted topic scoring and selective context retrieval.
- Explore incremental retrieval, scheduling and persistent storage.
- Investigate source discovery with explicit approval and on-demand article lookup through agent tools.

import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from langchain_core.messages import AIMessage

import main
import storage


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("main.RUNS", root / "runs"))
        self.enterContext(patch("storage.DATA", root / "old"))
        self.enterContext(patch("builtins.print"))
        self.link = "https://tomtunguz.com/post/"
        row = dict(source="Tomasz Tunguz", title="Title", link=self.link,
                   published=datetime.now(UTC).isoformat(), summary="Text",
                   content="Full body")
        self.key = main.context_builder.article_id(row)

        def retrieve():
            storage.save("articles.json", [row])
            storage.save("status.json", dict(stats=dict(stored=1), sources=[dict(count=1)]))

        self.retrieve = self.enterContext(patch("article_fetcher.main", side_effect=retrieve))
        self.agents = []
        for module in (main.researcher, main.curator, main.writer, main.editor):
            model = self.enterContext(patch.object(module, "get_model"))
            model.return_value.model = "offline"
            agent = self.enterContext(patch.object(module, "create_agent"))
            self.agents.append(agent.return_value.invoke)
        for mod in (main.writer, main.curator):
            self.enterContext(patch.object(mod, "get_previous_articles", return_value=[]))

    def test_full_run(self):
        topic = dict.fromkeys(main.researcher.Topic.model_fields, "topic")
        topic["article_id"] = self.key
        choice = dict.fromkeys(main.curator.Decision.model_fields, "choice")
        choice.update(selected_article_id=self.key, supporting_passages=[],
                      rejected_candidates=[], additional_research=["Check sample"])
        article = f"# Title\n\n[Source]({self.link})\n\n## References\n[Title]({self.link})"
        change = dict(issue="Issue", change="Change", reason="Reason")
        revision = dict.fromkeys(main.editor.Revision.model_fields, change)
        revision.update(article=article, unresolved_concerns=[])
        responses = [dict(topics=[topic]), choice, article, revision]
        for invoke, data in zip(self.agents, responses):
            msg = AIMessage(content=data if isinstance(data, str) else json.dumps(data),
                            response_metadata={"cost": 0.01},
                            usage_metadata=dict(input_tokens=10, output_tokens=5, total_tokens=15))
            invoke.return_value = {"messages": [msg]}
        result = main.run()
        self.assertEqual(result["status"], "completed", result)
        self.assertEqual(result["total_cost_usd"], 0.04)
        self.assertEqual(result["final_article_words"], len(article.split()))
        for invoke in self.agents:
            invoke.assert_called_once()
        folder = next(main.RUNS.iterdir())
        self.assertEqual(json.loads((folder / "execution_report.json").read_text()), result)
        self.assertEqual((folder / "editor_output.md").read_text().strip(), article)

    def test_no_stale_fallback(self):
        storage.save("articles.json", [{"title": "old"}])
        self.retrieve.side_effect = lambda: None
        for _ in range(2):
            self.assertEqual(main.run()["failed_stage"], "Retrieval")
        self.assertEqual(len(list(main.RUNS.iterdir())), 2)
        self.assertEqual(storage.read("articles.json", []), [{"title": "old"}])
        for invoke in self.agents:
            invoke.assert_not_called()

    def test_invalid_shortlist_stops_and_keeps_usage(self):
        msg = AIMessage(content="{}", response_metadata={"cost": 0.01})
        self.agents[0].return_value = {"messages": [msg]}
        result = main.run()
        self.assertEqual(result["failed_stage"], "Researcher")
        self.assertEqual(result["total_cost_usd"], 0.01)
        self.assertTrue(next(main.RUNS.iterdir()).joinpath("articles.json").exists())
        self.agents[0].assert_called_once()
        self.agents[1].assert_not_called()

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from langchain_core.messages import AIMessage

import curator as c


class CuratorTests(unittest.TestCase):
    def test_history(self):
        with tempfile.TemporaryDirectory() as folder:
            blog = Path(folder) / "src/content/blog"
            blog.mkdir(parents=True)
            header = "\n---\ntitle: Post\npubDate: 2026-12-10\ndescription: Test\n"
            body = "First paragraph\n\n---\nLast paragraph"
            for name, flag in [("draft", "draft: true\n"), ("public", "draft: false\n"),
                               ("default", "")]:
                (blog / f"{name}.md").write_text(header + flag + "---\n" + body)
            with patch.dict("os.environ", WEBSITE_REPO=folder):
                rows = c.get_previous_articles()
            self.assertEqual([r["slug"] for r in rows], ["default", "public"])
            self.assertEqual(rows[0]["content"], body)
            self.assertEqual(rows[0]["pubDate"], "2026-12-10")

    def setUp(self):
        self.topics = {i: dict(article_id=i, source="Publisher", headline=i,
                               supporting_url="https://example.org/" + i)
                       for i in ("a", "b")}
        self.history = [dict(slug="post", content="Exact quote here.")]
        self.result = dict(selected_article_id="a", proposed_headline="Headline",
                           central_question="Why?", editorial_angle="Angle",
                           why_selected="Reason", connection_to_previous_writing="New",
                           supporting_passages=["P1"],
                           rejected_candidates=[dict(article_id="b", reason="Overlap")],
                           additional_research=["Check costs"])

    def test_invalid_decisions(self):
        for change in (dict(selected_article_id="other"), dict(rejected_candidates=[]),
                       dict(rejected_candidates=self.result["rejected_candidates"] * 2),
                       dict(supporting_passages=["P99"]),
                       dict(additional_research=[])):
            with self.assertRaises(ValueError):
                c.validate_decision(json.dumps(self.result | change),
                                    self.topics, c.index_passages(self.history)[1])

    @patch("builtins.print")
    @patch("curator.save")
    @patch("curator.create_agent")
    @patch("curator.get_model")
    def test_run(self, model, agent, save, output):
        model.return_value.model = "test"
        message = AIMessage(content=json.dumps(self.result))
        agent.return_value.invoke.return_value = {"messages": [message]}
        with patch("curator.read", return_value={"topics": list(self.topics.values())}), \
             patch("curator.get_previous_articles", return_value=self.history):
            c.run()
            model.assert_not_called()
            c.run(True)
        agent.return_value.invoke.assert_called_once()
        prompt = agent.return_value.invoke.call_args.args[0]["messages"][0]["content"]
        post = json.loads(prompt)["previous_articles"][0]
        self.assertEqual("".join(post["content"].values()), self.history[0]["content"])
        path, result = save.call_args.args
        self.assertEqual(result["supporting_quotes"][0]["quote"], "Exact quote here.")
        self.assertEqual(path, "curator_output.json")
        self.assertEqual(result["source_ids"], ["a"])
        self.assertEqual(result["supporting_url"], "https://example.org/a")

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from langchain_core.messages import AIMessage

import writer


class WriterTests(unittest.TestCase):
    def setUp(self):
        self.article = dict(source="Tomasz Tunguz", link="https://tomtunguz.com/post/",
                            content="Body " * 500)
        self.topic = dict(article_id="a", supporting_url=self.article["link"])
        self.inputs = {"research_output.json": {"topics": [self.topic]},
                       "curator_output.json": {"source_ids": ["a"]}}
        self.enterContext(patch("writer.read", side_effect=self.inputs.get))
        self.enterContext(patch("writer.get_original", return_value=self.article))
        self.enterContext(patch("writer.get_previous_articles",
                                return_value=[{"content": "Style example"}]))
        self.model = self.enterContext(patch("writer.get_model"))
        self.model.return_value.model = "test"
        self.output = self.enterContext(patch("builtins.print"))

    def test_preview(self):
        writer.run()
        self.model.assert_not_called()
        data = json.loads(self.output.call_args.args[1])
        self.assertEqual(data["sources"][0]["content"], self.article["content"])
        self.assertEqual(data["previous_articles"][0]["content"], "Style example")

    def test_missing_body(self):
        self.article["content"] = None
        with self.assertRaises(ValueError):
            writer.run(True)
        self.model.assert_not_called()

    def test_mismatch(self):
        self.topic["supporting_url"] = "https://example.org/"
        with self.assertRaises(ValueError):
            writer.run(True)
        self.model.assert_not_called()

    @patch("writer.save")
    @patch("writer.create_agent")
    def test_one_call_and_exact_output(self, agent, save):
        text = "# Title\n\nDraft.\n\n## References\n"
        agent.return_value.invoke.return_value = {"messages": [AIMessage(content=text)]}
        with tempfile.TemporaryDirectory() as folder, patch("storage.DATA", Path(folder)):
            writer.run(True)
            self.assertEqual((Path(folder) / "writer_output.md").read_text(), text)
        agent.return_value.invoke.assert_called_once()

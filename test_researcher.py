import json
import unittest
from datetime import UTC, datetime
from unittest.mock import patch

from langchain_core.messages import AIMessage

import researcher as r


class ResearchTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(title="Example", source="Tomasz Tunguz",
                        link="https://tomtunguz.com/example/",
                        published=datetime.now(UTC).isoformat(), excerpt="Evidence")
        self.key = r.article_id(self.row)
        self.row["id"] = self.key
        self.topic = dict.fromkeys(r.Topic.model_fields, "Test")
        self.topic["article_id"] = self.key

    def test_invalid_results(self):
        for topics in ([dict(self.topic, article_id="unknown")],
                       [self.topic] * 2, [self.topic] * 6,
                       [dict(self.topic, headline=" ")], [{}]):
            with self.assertRaises(ValueError):
                r.validate_topics(json.dumps(dict(topics=topics)), {self.key: self.row})

    @patch("researcher.get_model")
    @patch("builtins.print")
    def test_dry_run_and_ineligible(self, output, model):
        with patch("researcher.read", return_value=[self.row]):
            r.run()
            self.assertIn("Evidence", output.call_args.args[1])
        for rows in ([], [dict(self.row, published="2020-01-01T12:00:00Z")],
                     [dict(self.row, excerpt="")], [dict(self.row, source="Unknown")]):
            with patch("researcher.read", return_value=rows):
                r.run(live=True)
        model.assert_not_called()

    @patch("builtins.print")
    @patch("researcher.save")
    @patch("researcher.create_agent")
    @patch("researcher.get_model")
    def test_one_request(self, model, agent, save, output):
        model.return_value.model = "test"
        msg = AIMessage(content=json.dumps(dict(topics=[self.topic])),
                        usage_metadata=dict(input_tokens=2, output_tokens=1,
                                            total_tokens=3))
        agent.return_value.invoke.return_value = {"messages": [msg]}
        with patch("researcher.read", return_value=[self.row]):
            r.run(live=True)
        agent.return_value.invoke.assert_called_once()
        path, result = save.call_args.args
        self.assertEqual(path, "research_output.json")
        self.assertEqual(result["topics"][0]["supporting_url"], self.row["link"])
        self.assertEqual(result["run"]["input_tokens"], 2)

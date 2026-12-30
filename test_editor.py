import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from langchain_core.messages import AIMessage

import editor


class EditorTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("storage.DATA", root))
        self.draft = root / "writer_output.md"
        self.draft.write_text("First draft")
        self.sources = [{"link": "https://example.org/", "content": "Evidence"}]
        data = dict(curator={"central_question": "Why?"}, sources=self.sources,
                    previous_articles=[{"content": "Voice"}])
        self.enterContext(patch("editor.build_input", return_value=data))
        self.model = self.enterContext(patch("editor.get_model"))
        self.model.return_value.model = "test"
        self.agent = self.enterContext(patch("editor.create_agent")).return_value
        self.output = self.enterContext(patch("builtins.print"))

    def test_preview(self):
        editor.run()
        self.model.assert_not_called()
        data = json.loads(self.output.call_args.args[1])
        self.assertEqual(data["draft"], "First draft")
        self.assertEqual(data["sources"], self.sources)
        self.assertEqual(data["previous_articles"][0]["content"], "Voice")
        self.assertEqual(data["curator"]["central_question"], "Why?")

    def test_empty_draft(self):
        self.draft.write_text("")
        with self.assertRaises(ValueError):
            editor.run(True)
        self.model.assert_not_called()

    def test_link_warnings(self):
        warnings = editor.check_links("# Title\n[unverified](https://other.org)", self.sources)
        self.assertTrue(any("unexpected" in item for item in warnings))
        self.assertTrue(any("missing reference" in item for item in warnings))

    def test_invalid_response(self):
        self.agent.invoke.return_value = {"messages": [AIMessage(content="{}")]}
        with self.assertRaises(ValueError):
            editor.run(True)
        self.assertFalse((editor.storage.DATA / "editor_output.md").exists())

    def test_single_request_and_separate_files(self):
        link = "[Source](https://example.org/)"
        article = f"# Title\n\nBody {link}\n\n## References\n\n{link}"
        change = dict(issue="Issue", change="Correction", reason="Evidence")
        result = dict.fromkeys(editor.Revision.model_fields, change)
        result.update(article=article, unresolved_concerns=["Check sample"])
        message = AIMessage(content=json.dumps(result),
                            usage_metadata=dict(input_tokens=10, output_tokens=8,
                                                total_tokens=18))
        self.agent.invoke.return_value = {"messages": [message]}
        editor.run(True)
        self.agent.invoke.assert_called_once()
        self.assertEqual(self.draft.read_text(), "First draft")
        self.assertEqual((editor.storage.DATA / "editor_output.md").read_text(), article + "\n")
        feedback = json.loads((editor.storage.DATA / "editor_feedback.json").read_text())
        self.assertNotIn("article", feedback)
        self.assertEqual(feedback["unresolved_concerns"], ["Check sample"])
        self.assertEqual(feedback["run"]["input_tokens"], 10)

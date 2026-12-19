import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

import app
import baseline
import evaluate


class LocalSearchTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(app, "DATA_ROOT", root))
        self.enterContext(patch.object(app, "DATA_DIR", root))
        self.client = Mock()
        self.client.interactions.create.return_value = Obj(
            status="completed", output_text="OK"
        )
        self.schedule = root / "123.md"
        self.schedule.write_text(
            "# Creating Schedules\n\nArticle URL: https://example.org\n\n"
            + "Some additional instructions. " * 400
            + "Time zones depend on the player's local clock."
        )
        (root / "456.md").write_text(
            "# Pair a screen\n\nEnter the pairing code to add a device."
        )

    def test_vietnamese_queries(self):
        rank = app.get_bm25_rank()
        self.assertIn("123", rank("Tạo lịch phát cho các ngày trong tuần"))
        self.assertIn("456", rank("Làm sao thêm thiết bị mới?"))

    def test_long_article_includes_matching_passage_and_source(self):
        app.request_local_bm25(self.client, "demo", "Time zones?", [])
        prompt = self.client.interactions.create.call_args.kwargs["input"][-1][
            "content"
        ][0]["text"]
        self.assertIn("local clock", prompt)
        self.assertIn("Article URL: https://example.org", prompt)

    def test_same_file_count_does_not_leave_stale_index(self):
        self.assertEqual(app.get_bm25_rank()("clock"), ["123"])
        self.schedule.write_text("# Different\n\nNew entry only.")
        self.assertEqual(app.get_bm25_rank()("clock"), [])

    def test_empty_match_asks_for_clarification_without_model(self):
        result = app.request_local_bm25(self.client, "demo", "Thiếu dữ kiện xyzzy", [])
        self.assertEqual(result["retrieved_ids"], [])
        self.assertIn("?", result["answer"])
        self.client.interactions.create.assert_not_called()

    def test_changed_topic_does_not_drag_in_previous_article(self):
        history = [{"role": "user", "content": "How to pair a device with a code?"}]
        result = app.request_local_bm25(
            self.client, "demo", "How do I adjust time zones?", history
        )
        self.assertEqual(result["retrieved_ids"], ["123"])

    def test_empty_document_baseline(self):
        self.schedule.write_text("the")
        self.assertEqual(baseline.index({"123": self.schedule})("anything"), [])


class ReplyTests(unittest.TestCase):
    def test_unknown_and_unretrieved_urls_removed_before_rendering(self):
        answer = (
            "Read this.\nArticle URL: javascript:void(0)\n"
            f"Article URL: {evaluate.PREFIX}2\nArticle URL: {evaluate.PREFIX}1"
        )
        catalog = {i: {"url": evaluate.PREFIX + i} for i in ("1", "2")}
        result = app.inspect_reply(answer, ["1"], catalog)
        self.assertEqual([c["article_id"] for c in result["citations"]], ["1"])
        self.assertNotIn("javascript:", str(result))
        self.assertIn("citation_not_retrieved", result["guardrails"]["issues"])

    def test_top_five_only(self):
        aid = "6"
        url = evaluate.PREFIX + aid
        result = app.inspect_reply(
            f"Hi\nArticle URL: {url}", list("123456"), {aid: {"url": url}}
        )
        self.assertEqual(result["citations"], [])
        self.assertIn("citation_not_retrieved", result["guardrails"]["issues"])

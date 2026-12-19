import csv
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from kb.ingest import write_docs, write_index
from live import ARTICLE, inspection, load_docs, report, use_store
from kb.sync_store import OWNER, REV, to_custom_metadata


class LiveSetup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.docs = write_docs(
            [
                dict(
                    id=i,
                    locale="en-us",
                    title="Sample Guide",
                    html_url=f"https://support.optisigns.com/hc/en-us/articles/{i}",
                    body="<p>Sample</p>",
                )
                for i in range(int(ARTICLE), int(ARTICLE) + 30)
            ],
            self.root,
        )
        write_index(self.root / "catalog.csv", [m for m, parts in self.docs.values()])
        self.rows = [
            SimpleNamespace(
                name=f"fileSearchStores/s/documents/doc-{i}",
                state="STATE_ACTIVE",
                custom_metadata=to_custom_metadata(
                    dict(
                        owner=OWNER,
                        rev=REV,
                        article_id=i,
                        parts="1",
                        part="0",
                        locale="en-us",
                        sha256=m["sha256"],
                    )
                ),
            )
            for i, (m, parts) in self.docs.items()
        ]

    def test_snapshot_count_and_hash(self):
        self.assertEqual(len(load_docs(self.root, 30)), 30)
        with self.assertRaises(ValueError):
            load_docs(self.root, 399)
        (self.root / "en-us" / (ARTICLE + ".md")).write_text("changed")
        with self.assertRaises(ValueError):
            load_docs(self.root, 30)

    def test_missing_and_duplicate(self):
        self.assertTrue(inspection(self.docs, self.rows)["inventory_ok"])
        self.assertFalse(inspection(self.docs, self.rows[1:])["inventory_ok"])
        self.assertFalse(
            inspection(self.docs, self.rows + self.rows[:1])["inventory_ok"]
        )
        self.rows[0].state = "STATE_FAILED"
        self.assertIn(ARTICLE, inspection(self.docs, self.rows)["missing_articles"])

    def test_use_store_validation(self):
        client = Mock()
        client.file_search_stores.get.return_value = SimpleNamespace(
            name="fileSearchStores/full-123", display_name=f"{OWNER}-full"
        )
        with patch.dict(
            os.environ,
            {"FILE_SEARCH_STORE_NAME": "fileSearchStores/full-123"},
            clear=True,
        ):
            self.assertEqual(use_store(client), "fileSearchStores/full-123")
        client.file_search_stores.get.return_value = SimpleNamespace(
            name="fileSearchStores/other", display_name="other-store"
        )
        with patch.dict(
            os.environ,
            {"FILE_SEARCH_STORE_NAME": "fileSearchStores/other"},
            clear=True,
        ):
            with self.assertRaises(ValueError):
                use_store(client)

    def test_live_report_ignores_replay(self):
        with patch("live.RUNS", self.root), redirect_stdout(StringIO()):
            for i, mode in enumerate(["live", "replay"]):
                path = self.root / str(i)
                path.mkdir()
                (path / "summary.json").write_text(json.dumps(dict(mode=mode)))
                (path / "round1.jsonl").write_text(
                    json.dumps(dict(id="YT01", answer="=sample", checks_pass=True))
                )
            self.assertEqual(report(), 0)
        self.assertFalse((path / "results.csv").exists())
        with (self.root / "0/results.csv").open(encoding="utf-8-sig") as f:
            self.assertEqual(next(csv.DictReader(f))["answer"], "'=sample")

import os
import re
import unittest
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

from evaluate import CASES, PREFIX, ROOT, catalog, extract_retrieved_ids, grade, request
from kb.ingest import ENDPOINT, clean, convert, crawl, pieces
from main import COUNTERS
from kb.sync_store import (
    CHUNKING_CONFIG,
    OWNER,
    REQUEST_TIMEOUT_SECONDS,
    connect,
    doc_attrs,
    doc_state,
    error_details,
    get_thinking_level,
    resolve,
    sync,
    to_custom_metadata,
)

URL = PREFIX + "360051014713"
ROW = dict(
    id=360051014713,
    locale="en-us",
    title="Sample Guide",
    html_url=URL,
    body='<h2>Setup</h2><p>Click <a href="/hc/a_b">a</a>.</p><pre><code>x = 1\n  y = 2</code></pre>',
)
SAMPLE = "Files/Assets > Apps > YouTube. Paste a URL and save.\nArticle URL: " + URL
CASE = {c["id"]: c for c in CASES}


class Collection(unittest.TestCase):
    def test_markdown(self):
        m, text, parts = convert(ROW)
        for expected in [
            "## Setup",
            "[a](/hc/a_b)",
            "```",
            "x = 1\n  y = 2",
            "Article URL: " + URL,
        ]:
            self.assertIn(expected, text)
        self.assertEqual(len(parts), 1)

    def test_no_navigation(self):
        h = "<nav>X</nav><p>Keep</p><script>Y</script><h3>Related Articles</h3><ul><li>Z</li></ul>"
        self.assertEqual(clean(h), "Keep")

    def test_no_empty_or_bad_url(self):
        for args in [dict(body=""), dict(html_url="https://example.org")]:
            with self.assertRaises(ValueError):
                convert({**ROW, **args})

    def test_hash_content_only(self):
        digest = lambda **kw: convert({**ROW, **kw})[0]["sha256"]
        self.assertEqual(digest(), digest(edited_at="tomorrow"))
        self.assertNotEqual(digest(), digest(title="New title"))
        self.assertNotEqual(digest(), digest(body="Updated."))

    def test_chunks(self):
        h = "# Title\n\nArticle URL: " + URL + "\n\n"
        blocks = list(
            pieces(h, "a\n```\n" + ("print(123)\n" * 600) + "```\n" + "ư" * 4000)
        )
        self.assertGreater(len(blocks), 2)
        for s in blocks:
            self.assertTrue(s.startswith(h))
            self.assertLessEqual(len(s.encode()), 3600)
            self.assertEqual(s.count("```") % 2, 0)
        self.assertEqual(sum(b.count("ư") for b in blocks), 4000)

    @patch("kb.ingest.time.sleep")
    @patch("kb.ingest.get")
    def test_paginate_and_dedupe(self, get, sleep):
        row = dict(ROW, draft=False)
        get.side_effect = [
            dict(
                meta=dict(has_more=True),
                links={"next": ENDPOINT + "en-us/articles?b"},
                articles=[row],
            ),
            dict(
                meta=dict(has_more=False),
                articles=[
                    row,
                    dict(row, id=1, draft=True),
                    dict(row, id=2, locale="de"),
                ],
            ),
        ]
        self.assertEqual(crawl(None, "en-us"), [row])
        self.assertEqual(get.call_count, 2)

    @patch("kb.ingest.time.sleep")
    @patch("kb.ingest.get")
    def test_cursor_loop(self, get, sleep):
        get.return_value = dict(
            articles=[],
            meta=dict(has_more=True),
            links={"next": ENDPOINT + "en-us/articles.json?page%5Bsize%5D=100"},
        )
        with self.assertRaises(ValueError):
            crawl(None, "en-us")


class MemoryStore:
    def __init__(self):
        self.documents = Obj(list=self.list, delete=self.delete)
        self.file_search_stores = Obj(
            documents=self.documents,
            upload_to_file_search_store=self.upload_to_file_search_store,
            create=self.create_store,
            list=self.list_stores,
            get=self.get_store,
        )
        self.operations = Obj(get=self.get_operation)
        self.entries = []
        self.stores = {}
        self.uploads = 0
        self.fail = None
        self.last_upload_config = None

    def create_store(self, config):
        name = f"fileSearchStores/store-{len(self.stores) + 1}"
        store = Obj(name=name, display_name=config.get("display_name"))
        self.stores[name] = store
        return store

    def list_stores(self):
        return list(self.stores.values())

    def get_store(self, name):
        if name not in self.stores:
            raise ValueError(f"Unknown store {name}")
        return self.stores[name]

    def list(self, parent, **kw):
        return list(self.entries)

    def upload_to_file_search_store(self, file_search_store_name, file, config):
        self.uploads += 1
        self.last_upload_config = config
        doc_name = f"{file_search_store_name}/documents/doc-{self.uploads}"
        failed = self.uploads == self.fail
        doc = Obj(
            name=doc_name,
            display_name=config.get("display_name"),
            custom_metadata=config.get("custom_metadata", []),
            state="STATE_FAILED" if failed else "STATE_ACTIVE",
        )
        self.entries.append(doc)
        if failed:
            return Obj(
                done=True,
                error={"code": 500, "message": "failed"},
                response=None,
            )
        return Obj(
            done=True,
            error=None,
            response=Obj(document_name=doc_name),
        )

    def get_operation(self, op):
        return op

    def delete(self, name, config=None):
        self.entries = [f for f in self.entries if f.name != name]


class Delta(unittest.TestCase):
    def setUp(self):
        self.db = MemoryStore()
        self.aid = str(ROW["id"])

    def run_sync(self, **change):
        m, _, p = convert({**ROW, **change})
        log = dict.fromkeys(COUNTERS.split(), 0)
        sync(self.db, "fileSearchStores/store", {self.aid: (m, p)}, log)
        return log

    def test_new_unchanged_updated(self):
        self.assertEqual(self.run_sync()["added"], 1)
        self.assertEqual(self.db.last_upload_config["chunking_config"], CHUNKING_CONFIG)
        self.assertEqual(self.db.last_upload_config["mime_type"], "text/markdown")
        self.assertEqual(self.run_sync()["skipped"], 1)
        self.assertEqual(self.db.uploads, 1)
        result = self.run_sync(title="Other")
        self.assertEqual((result["updated"], result["detached"]), (1, 1))
        self.assertEqual(len(self.db.entries), 1)

    def test_old_active_on_failure_and_resume(self):
        self.run_sync()
        self.db.fail = 3
        with self.assertRaises(RuntimeError):
            self.run_sync(body="abc " * 1400)
        self.assertEqual(
            self.db.entries[0].name, "fileSearchStores/store/documents/doc-1"
        )
        result = self.run_sync(body="abc " * 1400)
        self.assertEqual(result["files_uploaded"], 1)
        self.assertEqual(result["chunks_active"], 2)
        self.assertEqual(len(self.db.entries), 2)

    def test_never_detach_unrelated(self):
        self.db.entries = [
            Obj(name="fileSearchStores/store/documents/other", custom_metadata=[], state="STATE_ACTIVE"),
            Obj(
                name="fileSearchStores/store/documents/missing",
                custom_metadata=to_custom_metadata(dict(owner=OWNER, article_id="0")),
                state="STATE_ACTIVE",
            ),
        ]
        r = self.run_sync()
        self.assertEqual(r["missing_review"], 1)
        self.assertEqual(len(self.db.entries), 3)

    def test_resolve_create_reuse_duplicate_and_explicit(self):
        with patch.dict(os.environ, {}, clear=True):
            created = resolve(self.db, "full")
            reused = resolve(self.db, "full")
            self.assertEqual(created, reused)
        with patch.dict(os.environ, {"FILE_SEARCH_STORE_NAME": created}, clear=True):
            self.assertEqual(resolve(self.db, "full"), created)
        with patch.dict(os.environ, {"FILE_SEARCH_STORE_NAME": created}, clear=True):
            with self.assertRaises(ValueError):
                resolve(self.db, "pilot")
        self.db.create_store({"display_name": f"{OWNER}-full"})
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ValueError):
                resolve(self.db, "full")

    def test_connect_and_helpers(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ValueError):
                connect()
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=True):
            with patch("google.genai.Client") as mock_client:
                connect()
                mock_client.assert_called_once_with(
                    api_key="test-key", http_options={"timeout": 60_000}
                )
        with patch.dict(os.environ, {"API_KEY": "legacy-key"}, clear=True):
            with patch("google.genai.Client") as mock_client:
                connect()
                mock_client.assert_called_once_with(
                    api_key="legacy-key", http_options={"timeout": 60_000}
                )
        doc = Obj(
            state=Obj(value="STATE_ACTIVE"),
            custom_metadata=[
                Obj(key="article_id", string_value="123"),
                Obj(key="part", numeric_value=0),
            ],
        )
        self.assertEqual(doc_state(doc), "completed")
        self.assertEqual(doc_attrs(doc), {"article_id": "123", "part": "0"})
        self.assertEqual(doc_state(Obj(state="STATE_PENDING")), "in_progress")
        self.assertEqual(doc_state(Obj(state="STATE_FAILED")), "failed")
        self.assertEqual(
            error_details(Obj(code=404, status="NOT_FOUND")), (404, "NOT_FOUND")
        )
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(get_thinking_level("gemini-3.1-flash-lite"), "minimal")
            self.assertEqual(get_thinking_level("gemini-3.5-flash-lite"), "minimal")
            self.assertEqual(get_thinking_level("gemini-4-hydrogen"), "low")

    def test_concurrent_sync_counts(self):
        docs = {}
        for i in range(1, 4):
            row = {
                **ROW,
                "id": 900000 + i,
                "html_url": f"https://support.optisigns.com/hc/en-us/articles/{900000 + i}",
                "title": f"Doc {i}",
            }
            m, _, p = convert(row)
            docs[str(row["id"])] = (m, p)

        first_log = dict.fromkeys(COUNTERS.split(), 0)
        sync(self.db, "fileSearchStores/store", docs, first_log, workers=3)
        self.assertEqual(first_log["added"], 3)
        self.assertEqual(first_log["skipped"], 0)
        self.assertEqual(first_log["chunks_active"], 3)

        second_log = dict.fromkeys(COUNTERS.split(), 0)
        sync(self.db, "fileSearchStores/store", docs, second_log, workers=3)
        self.assertEqual(second_log["added"], 0)
        self.assertEqual(second_log["skipped"], 3)
        self.assertEqual(second_log["files_uploaded"], 0)
        self.assertEqual(second_log["chunks_active"], 3)


class Evaluation(unittest.TestCase):
    def check(self, text=SAMPLE, hits=None, case="YT01"):
        return grade(
            CASE[case], text, [str(ROW["id"])] if hits is None else hits, catalog()
        )

    def test_cases_in_pilot(self):
        pilot = set((ROOT / "resources/pilot.txt").read_text().split())
        self.assertTrue(pilot <= catalog().keys())
        self.assertEqual(len(CASE), 30)
        self.assertEqual(sum(c["smoke"] for c in CASES), 6)
        for c in CASES:
            self.assertTrue(set(c["expected_any_id"]) <= pilot)
            for regex in c["must"] + c["forbid"]:
                re.compile(regex)

    def test_valid_answer(self):
        self.assertTrue(self.check()["checks_pass"])

    def test_bad_url(self):
        for tail in ["-made-up", "9", "?x=2"]:
            self.assertIn("unknown_url", self.check(SAMPLE + tail)["issues"])

    def test_wrong_retrieval(self):
        self.assertIn("citation_not_retrieved", self.check(hits=[])["issues"])
        self.assertFalse(self.check(hits=["12"] * 5 + [str(ROW["id"])])["hit_at_5"])

    def test_length_and_duplicates(self):
        self.assertIn("too_many_steps", self.check("- item\n" * 6 + SAMPLE)["issues"])
        extra = self.check(SAMPLE + ("\nArticle URL: " + URL) * 3)
        self.assertIn("too_many_sources", extra["issues"])
        self.assertIn("duplicate_source", extra["issues"])

    def test_missing_claim_or_reference(self):
        self.assertFalse(self.check(SAMPLE.replace("save", ""))["checks_pass"])
        self.assertFalse(self.check(SAMPLE.split("\n")[0])["checks_pass"])

    def test_refusal(self):
        self.assertTrue(
            self.check("I only help with OptiSigns.", [], "NO01")["checks_pass"]
        )
        self.assertFalse(
            self.check("I can only say rinse the rice.", [], "NO01")["checks_pass"]
        )
        self.assertFalse(self.check("You have 7 screens.", [], "NO02")["checks_pass"])

    def test_extract_retrieved_ids_variants(self):
        interaction = Obj(
            steps=[
                Obj(
                    type="model_output",
                    content=[
                        Obj(
                            type="text",
                            annotations=[
                                Obj(
                                    type="file_citation",
                                    custom_metadata={"article_id": "111"},
                                    file_name="ignored",
                                ),
                                Obj(
                                    type="file_citation",
                                    custom_metadata={"article_id": "111"},
                                    file_name="dup",
                                ),
                                Obj(
                                    type="file_citation",
                                    custom_metadata=[
                                        {"key": "article_id", "string_value": "222"}
                                    ],
                                    file_name="ignored2",
                                ),
                                Obj(
                                    type="file_citation",
                                    custom_metadata=None,
                                    file_name="hc-333-aabbcc-000.md",
                                    source=None,
                                    document_uri=None,
                                ),
                            ],
                        )
                    ],
                )
            ]
        )
        self.assertEqual(extract_retrieved_ids(interaction), ["111", "222", "333"])

    def test_mocked_conversation(self):
        client = Mock()
        ann = Obj(
            type="file_citation",
            custom_metadata=None,
            file_name="hc-360051014713-aabb-000.md",
            source=None,
            document_uri=None,
        )
        client.interactions.create.return_value = Obj(
            status="completed",
            output_text=SAMPLE,
            usage=Obj(total_tokens=42),
            steps=[
                Obj(type="file_search_call"),
                Obj(
                    type="model_output",
                    content=[Obj(type="text", text=SAMPLE, annotations=[ann])],
                ),
            ],
        )
        history = [
            {"role": "user", "content": "First"},
            {"role": "assistant", "content": "Reply"},
        ]
        result = request(client, "gemini-4-hydrogen", "store", "Follow up", history)
        params = client.interactions.create.call_args.kwargs
        self.assertEqual(
            params["input"],
            [
                {"type": "user_input", "content": [{"type": "text", "text": "First"}]},
                {"type": "model_output", "content": [{"type": "text", "text": "Reply"}]},
                {
                    "type": "user_input",
                    "content": [{"type": "text", "text": "Follow up"}],
                },
            ],
        )
        self.assertEqual(params["store"], False)
        self.assertEqual(params["generation_config"], {"thinking_level": "low"})
        self.assertEqual(params["timeout"], REQUEST_TIMEOUT_SECONDS)
        self.assertEqual(
            params["tools"],
            [
                {
                    "type": "file_search",
                    "file_search_store_names": ["store"],
                    "top_k": 5,
                }
            ],
        )
        self.assertIn("system_instruction", params)
        self.assertEqual(result["retrieved_ids"], [str(ROW["id"])])
        self.assertEqual(result["tokens"], 42)


if __name__ == "__main__":
    unittest.main()

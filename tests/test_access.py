import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

import app
from kb import knowledge

ADMIN = {"Authorization": "Bearer test-admin"}
READER = {"Authorization": "Bearer test-reader"}


class WorkspaceAccessTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.enterContext(patch.object(app, "DATA_ROOT", root))
        self.enterContext(patch.object(app, "DATA_DIR", root / "en-us"))
        self.enterContext(patch.object(app, "RUNS_DIR", root / "runs"))
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "GEMINI_API_KEY": "fake-api-key",
                    "FILE_SEARCH_STORE_NAME": "fileSearchStores/hidden",
                    "HARBOR_ADMIN_TOKEN": "test-admin",
                },
                clear=True,
            )
        )
        self.client = TestClient(app.app)
        self.private = knowledge.add_custom_text(
            "Private", "private-note", data_root=root
        )["id"]
        self.model = Mock()
        self.enterContext(patch.object(app, "connect", return_value=self.model))
        self.model.interactions.create.return_value = Obj(
            status="completed", output_text="Hello", steps=[]
        )

    def test_admin_required_for_writes_and_custom_reads(self):
        sid = self.private
        routes = [
            ("PUT", "/api/assistant", {"name": "Changed"}),
            ("POST", "/api/knowledge/urls", {"urls": ["http://localhost/"]}),
            ("POST", "/api/knowledge/text", {"title": "x", "content": "y"}),
            ("GET", "/api/knowledge/custom", None),
            ("GET", f"/api/knowledge/custom/{sid}", None),
            ("GET", f"/api/articles/{sid}", None),
            ("POST", f"/api/knowledge/custom/{sid}/sync", None),
            ("DELETE", f"/api/knowledge/custom/{sid}", None),
        ]
        for method, path, data in routes:
            with self.subTest(path=path, method=method):
                response = self.client.request(method, path, json=data)
                self.assertIn(response.status_code, (401, 403))
        self.assertEqual(self.model.mock_calls, [])
        self.assertEqual(len(knowledge.load_custom_sources(app.DATA_ROOT)), 1)

    def test_no_default_token_and_no_secret_in_status(self):
        guest = self.client.get("/api/status")
        self.assertNotIn("hidden", guest.text)
        self.assertEqual(guest.json()["custom_count"], 0)
        self.assertEqual(
            self.client.get("/api/status", headers=ADMIN).json()["role"], "admin"
        )
        self.assertEqual(
            self.client.get("/api/status", headers=READER).status_code, 401
        )
        del os.environ["HARBOR_ADMIN_TOKEN"]
        for headers in [ADMIN, {}, {"Authorization": "Bearer "}]:
            res = self.client.put(
                "/api/assistant", headers=headers, json={"name": "Oops"}
            )
            self.assertIn(res.status_code, (401, 403))
        self.assertFalse(knowledge.has_custom_assistant_config(app.DATA_ROOT))

    def test_optional_reader_token_locks_chat_without_granting_admin(self):
        os.environ["HARBOR_CHAT_TOKEN"] = "test-reader"
        payload = {"question": "private", "mode": "local_bm25_gemini"}
        self.assertEqual(self.client.post("/api/chat", json=payload).status_code, 401)
        self.assertEqual(
            self.client.put(
                "/api/assistant", headers=READER, json={"reset": True}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(
                f"/api/articles/{self.private}", headers=READER
            ).status_code,
            200,
        )
        self.assertIn(
            self.private,
            self.client.post("/api/chat", headers=READER, json=payload).json()[
                "retrieved_ids"
            ],
        )

    def test_public_chat_excludes_private_data_in_both_indexes(self):
        app.DATA_DIR.mkdir()
        (app.DATA_DIR / "123.md").write_text("# Public\nPublic support")
        payload = {"question": "private support", "mode": "local_bm25_gemini"}
        self.assertIn(
            self.private,
            self.client.post("/api/chat", headers=ADMIN, json=payload).json()[
                "retrieved_ids"
            ],
        )
        self.assertNotIn(
            self.private,
            self.client.post("/api/chat", json=payload).json()["retrieved_ids"],
        )
        self.assertNotIn("private-note", str(self.model.interactions.create.call_args))
        self.client.post("/api/chat", json={"question": "private"})
        tool = self.model.interactions.create.call_args.kwargs["tools"][0]
        self.assertEqual(tool["metadata_filter"], 'locale="en-us"')

    def test_body_size_limit(self):
        data = b'{"question":"' + b"x" * 1_100_000 + b'"}'
        for content in (data, iter([data[:500000], data[500000:]])):
            response = self.client.post(
                "/api/chat",
                content=content,
                headers={"Content-Type": "application/json"},
            )
            self.assertEqual(response.status_code, 413)

    def test_cloud_errors_are_not_returned_to_browser(self):
        secret = "credential-that-must-stay-on-server"
        with patch.object(
            knowledge, "sync_custom_source_to_store", side_effect=RuntimeError(secret)
        ):
            res = self.client.post(
                "/api/knowledge/text",
                headers=ADMIN,
                json={
                    "title": "Private",
                    "content": "version 2",
                    "sync_to_store": True,
                },
            )
            self.assertEqual(res.status_code, 200)
            self.assertIn("sync_warning", res.json()["item"])
            self.assertNotIn(secret, res.text)
        with patch.object(
            knowledge, "delete_custom_source", side_effect=RuntimeError(secret)
        ):
            res = self.client.delete(
                f"/api/knowledge/custom/{self.private}", headers=ADMIN
            )
            self.assertEqual(res.status_code, 502)
            self.assertNotIn(secret, res.text)
        with patch.object(
            knowledge, "add_custom_url", side_effect=RuntimeError(secret)
        ):
            res = self.client.post(
                "/api/knowledge/urls",
                headers=ADMIN,
                json={"urls": ["https://docs.example"]},
            )
            self.assertFalse(res.json()["results"][0]["ok"])
            self.assertNotIn(secret, res.text)

    def test_rate_limit_expires_and_cannot_be_reset_with_an_http_header(self):
        from collections import OrderedDict

        from web import web_security

        with (
            patch.object(web_security, "_CHAT_TIMES", OrderedDict()),
            patch.object(web_security, "CHAT_PER_MINUTE", 1),
        ):
            data = {"question": "What is a playlist?"}
            self.assertEqual(self.client.post("/api/chat", json=data).status_code, 200)
            resp = self.client.post(
                "/api/chat", json=data, headers={"X-Forwarded-For": "203.0.113.5"}
            )
            self.assertEqual(resp.status_code, 429)
            self.assertIn("retry-after", resp.headers)
            web_security._CHAT_TIMES["testclient"][0] -= 61
            self.assertEqual(self.client.post("/api/chat", json=data).status_code, 200)

    def test_public_chat_rejects_unexpected_private_store_hit(self):
        with patch.object(
            app.evaluate,
            "request",
            return_value={
                "answer": "private-note",
                "retrieved_ids": [self.private],
                "latency_ms": 1,
                "tokens": 2,
            },
        ):
            response = self.client.post("/api/chat", json={"question": "help"})
            self.assertEqual(response.status_code, 502)
            self.assertNotIn("private-note", response.text)

    def test_auto_mode_includes_new_local_notes(self):
        note = self.client.post(
            "/api/chat", headers=ADMIN, json={"question": "private note"}
        ).json()
        self.assertEqual(note["mode"], "local_bm25_gemini")
        base = self.client.post(
            "/api/chat", headers=ADMIN, json={"question": "YouTube"}
        ).json()
        self.assertEqual(base["mode"], "file_search_store")

    def test_oversized_text_does_not_silently_truncate(self):
        res = self.client.post(
            "/api/knowledge/text",
            headers=ADMIN,
            json={"title": "big", "content": "x" * 120001},
        )
        self.assertIn(res.status_code, (400, 422))
        self.assertEqual(len(knowledge.load_custom_sources(app.DATA_ROOT)), 1)

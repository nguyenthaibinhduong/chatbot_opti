import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

import app as web_app
import knowledge


class WebAppTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(web_app.app)

    def test_index_and_healthz(self):
        health = self.client.get("/healthz")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json(), {"ok": True})

        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn("Trợ lý OptiCare AI", home.text)
        self.assertIn("Kho kiến thức", home.text)
        self.assertIn('id="lang-vi"', home.text)
        self.assertIn('id="lang-en"', home.text)
        self.assertIn('id="edit-assistant-btn"', home.text)
        self.assertIn("styles.css?v=5", home.text)
        self.assertIn('<meta name="color-scheme" content="light dark">', home.text)

        css = self.client.get("/static/styles.css")
        self.assertEqual(css.status_code, 200)
        self.assertIn("[hidden]", css.text)
        self.assertIn("display: none !important;", css.text)

    def test_unconfigured_status_and_503_chat(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(
            web_app, "RUNS_DIR", Path("/nonexistent-runs-dir")
        ):
            status = self.client.get("/api/status")
            self.assertEqual(status.status_code, 200)
            body = status.json()
            self.assertFalse(body["has_api_key"])
            self.assertEqual(body["active_mode"], "unconfigured")

            chat = self.client.post(
                "/api/chat", json={"question": "How do I add a YouTube video?"}
            )
            self.assertEqual(chat.status_code, 503)

    def test_status_modes_and_no_secret_leak(self):
        secret = "AIza-super-secret-value-123"
        with patch.dict(os.environ, {"GEMINI_API_KEY": secret}, clear=True), patch.object(
            web_app, "RUNS_DIR", Path("/nonexistent-runs-dir")
        ):
            resp = self.client.get("/api/status")
            self.assertEqual(resp.status_code, 200)
            self.assertNotIn(secret, resp.text)
            data = resp.json()
            self.assertTrue(data["has_api_key"])
            if data["local_articles"] > 0:
                self.assertEqual(data["active_mode"], "local_bm25_gemini")

        with patch.dict(
            os.environ,
            {
                "GEMINI_API_KEY": secret,
                "FILE_SEARCH_STORE_NAME": "fileSearchStores/demo-123",
            },
            clear=True,
        ):
            resp = self.client.get("/api/status")
            self.assertEqual(resp.status_code, 200)
            self.assertNotIn(secret, resp.text)
            data = resp.json()
            self.assertEqual(data["active_mode"], "file_search_store")
            self.assertIn("file_search_store", data["available_modes"])
            self.assertIn("gemini-3.1-flash-lite", data["available_models"])

    def test_chat_model_override_and_validation(self):
        if not (web_app.DATA_DIR / "360051014713.md").is_file():
            self.skipTest("Local data/en-us articles not present")
        mock_client = Mock()
        mock_client.interactions.create.return_value = Obj(
            status="completed",
            output_text=(
                "- Open Files/Assets > Apps > YouTube and Save.\n"
                "Article URL: https://support.optisigns.com/hc/en-us/articles/360051014713"
            ),
            usage=Obj(total_tokens=150),
        )
        with patch.dict(
            os.environ,
            {"GEMINI_API_KEY": "secret-key", "GEMINI_MODEL": "gemini-3.1-flash-lite"},
            clear=True,
        ), patch.object(
            web_app, "RUNS_DIR", Path("/nonexistent-runs-dir")
        ), patch.object(
            web_app, "connect", return_value=mock_client
        ):
            ok_res = self.client.post(
                "/api/chat",
                json={
                    "question": "How do I add a YouTube video?",
                    "model": "gemini-3.5-flash-lite",
                },
            )
            self.assertEqual(ok_res.status_code, 200)
            self.assertEqual(ok_res.json()["model"], "gemini-3.5-flash-lite")
            self.assertEqual(
                mock_client.interactions.create.call_args.kwargs["model"],
                "gemini-3.5-flash-lite",
            )

            bad_res = self.client.post(
                "/api/chat",
                json={
                    "question": "How do I add a YouTube video?",
                    "model": "unknown-model",
                },
            )
            self.assertEqual(bad_res.status_code, 400)

    def test_chat_file_search_store_mode(self):
        answer = (
            "- Open Files/Assets -> Apps -> YouTube.\n"
            "- Paste the URL and click Save.\n"
            "Article URL: https://support.optisigns.com/hc/en-us/articles/360051014713"
        )
        with patch.dict(
            os.environ,
            {
                "GEMINI_API_KEY": "secret-key",
                "FILE_SEARCH_STORE_NAME": "fileSearchStores/demo-123",
                "GEMINI_MODEL": "gemini-4-hydrogen",
            },
            clear=True,
        ), patch.object(web_app, "connect", return_value=Mock()), patch.object(
            web_app.evaluate,
            "request",
            return_value={
                "answer": answer,
                "retrieved_ids": ["360051014713"],
                "latency_ms": 320,
                "tokens": 180,
            },
        ):
            resp = self.client.post(
                "/api/chat",
                json={
                    "question": "How do I add a YouTube video?",
                    "history": [],
                    "mode": "file_search_store",
                },
            )
            self.assertEqual(resp.status_code, 200)
            payload = resp.json()
            self.assertEqual(payload["mode"], "file_search_store")
            self.assertTrue(payload["guardrails"]["passed"])
            self.assertEqual(payload["citations"][0]["article_id"], "360051014713")
            self.assertEqual(payload["tokens"], 180)

    def test_chat_local_bm25_mode(self):
        if not (web_app.DATA_DIR / "360051014713.md").is_file():
            self.skipTest("Local data/en-us articles not present")
        mock_client = Mock()
        mock_client.interactions.create.return_value = Obj(
            status="completed",
            output_text=(
                "- Go to Files/Assets > Apps > YouTube.\n"
                "- Paste the video URL and click Save.\n"
                "Article URL: https://support.optisigns.com/hc/en-us/articles/360051014713"
            ),
            usage=Obj(total_tokens=210),
        )
        with patch.dict(
            os.environ,
            {"GEMINI_API_KEY": "secret-key", "GEMINI_MODEL": "gemini-4-hydrogen"},
            clear=True,
        ), patch.object(
            web_app, "RUNS_DIR", Path("/nonexistent-runs-dir")
        ), patch.object(
            web_app, "connect", return_value=mock_client
        ):
            resp = self.client.post(
                "/api/chat",
                json={
                    "question": "How do I add a YouTube video?",
                    "history": [{"role": "user", "content": "Hi"}],
                    "mode": "local_bm25_gemini",
                },
            )
            self.assertEqual(resp.status_code, 200)
            payload = resp.json()
            self.assertEqual(payload["mode"], "local_bm25_gemini")
            self.assertIn("360051014713", payload["retrieved_ids"])
            self.assertTrue(payload["guardrails"]["passed"])
            kwargs = mock_client.interactions.create.call_args.kwargs
            self.assertEqual(kwargs["store"], False)
            self.assertIn("<retrieved_docs>", kwargs["input"][-1]["content"][0]["text"])
            self.assertIn("exact same language", kwargs["system_instruction"])

    def test_guardrail_violations_detected(self):
        catalog = web_app.load_catalog_records()
        bad_answer = (
            "- 1\n- 2\n- 3\n- 4\n- 5\n- 6\n"
            "See https://example.com/bad\n"
            "Article URL: https://support.optisigns.com/hc/en-us/articles/360051014713\n"
            "Article URL: https://support.optisigns.com/hc/en-us/articles/999999999999"
        )
        result = web_app.inspect_reply(bad_answer, [], catalog)
        issues = set(result["guardrails"]["issues"])
        self.assertFalse(result["guardrails"]["passed"])
        self.assertIn("too_many_steps", issues)
        self.assertIn("url_outside_source_line", issues)
        self.assertIn("unknown_url", issues)
        self.assertIn("citation_not_retrieved", issues)

    def test_articles_search_and_detail(self):
        res = self.client.get("/api/articles", params={"q": "360051014713", "limit": 5})
        self.assertEqual(res.status_code, 200)
        items = res.json()["items"]
        self.assertTrue(any(item["article_id"] == "360051014713" for item in items))

        detail = self.client.get("/api/articles/360051014713")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["article_id"], "360051014713")

        bad_id = self.client.get("/api/articles/not-a-number")
        self.assertEqual(bad_id.status_code, 400)

        missing = self.client.get("/api/articles/999999999999999")
        self.assertEqual(missing.status_code, 404)

    def test_load_local_env_preserves_existing(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text(
                "# comment\nGEMINI_API_KEY='from-file'\nGEMINI_MODEL=gemini-4-hydrogen\n",
                encoding="utf8",
            )
            with patch.dict(os.environ, {"GEMINI_API_KEY": "from-shell"}, clear=True):
                web_app.load_local_env(env_file)
                self.assertEqual(os.environ["GEMINI_API_KEY"], "from-shell")
                self.assertEqual(os.environ["GEMINI_MODEL"], "gemini-4-hydrogen")

    def test_assistant_customization_and_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.object(web_app, "DATA_ROOT", root), patch.object(
                knowledge, "DATA_ROOT", root
            ):
                initial = self.client.get("/api/assistant")
                self.assertEqual(initial.status_code, 200)
                self.assertEqual(initial.json()["name"], "Trợ lý OptiCare AI")
                self.assertFalse(initial.json()["is_custom"])
                self.assertEqual(knowledge.DEFAULT_ASSISTANT_BY_LANG["en"]["name"], "OptiCare AI")

                updated = self.client.put(
                    "/api/assistant",
                    json={
                        "name": "Trợ lý Minh Tâm",
                        "tagline": "CSKH 24/7",
                        "description": "Hỗ trợ cài đặt và bảo hành.",
                        "greeting": "Chào bạn!",
                    },
                )
                self.assertEqual(updated.status_code, 200)
                self.assertEqual(updated.json()["name"], "Trợ lý Minh Tâm")
                self.assertTrue(updated.json()["is_custom"])
                self.assertEqual(
                    self.client.get("/api/assistant").json()["tagline"], "CSKH 24/7"
                )

                reset = self.client.put("/api/assistant", json={"reset": True})
                self.assertEqual(reset.status_code, 200)
                self.assertEqual(reset.json()["name"], "Trợ lý OptiCare AI")
                self.assertFalse(reset.json()["is_custom"])

    def test_ssrf_url_validation_blocks_private_targets(self):
        for bad in [
            "ftp://example.com/a.txt",
            "http://localhost:8000/secret",
            "http://127.0.0.1/admin",
            "http://169.254.169.254/latest/meta-data",
        ]:
            with self.assertRaises(ValueError):
                knowledge.validate_public_url(bad)

    def test_custom_url_text_ingest_chat_sync_and_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "en-us").mkdir(parents=True)
            fake_url = "https://example.org/docs/holiday-promo"
            with patch.object(web_app, "DATA_ROOT", root), patch.object(
                web_app, "DATA_DIR", root / "en-us"
            ), patch.object(knowledge, "DATA_ROOT", root), patch.object(
                knowledge,
                "fetch_url_markdown",
                return_value=(
                    fake_url,
                    "Holiday Promo Guide",
                    "Use code WINTER2026 for 20% off annual plans.",
                ),
            ):
                res_url = self.client.post(
                    "/api/knowledge/urls",
                    json={"urls": [fake_url], "sync_to_store": False},
                )
                self.assertEqual(res_url.status_code, 200)
                payload = res_url.json()
                self.assertEqual(payload["added_count"], 1)
                sid = payload["results"][0]["item"]["id"]
                self.assertTrue(sid.startswith("c_"))

                # Preview via both endpoints works
                prev1 = self.client.get(f"/api/knowledge/custom/{sid}")
                self.assertEqual(prev1.status_code, 200)
                self.assertIn("WINTER2026", prev1.json()["content"])
                prev2 = self.client.get(f"/api/articles/{sid}")
                self.assertEqual(prev2.status_code, 200)

                # Text / file ingest works too
                res_txt = self.client.post(
                    "/api/knowledge/text",
                    json={
                        "title": "guide.html",
                        "content": "<h1>Warranty Policy</h1><p>24 months support.</p>",
                        "source_type": "file",
                    },
                )
                self.assertEqual(res_txt.status_code, 200)
                self.assertEqual(res_txt.json()["item"]["title"], "Warranty Policy")

                # Chat uses BM25 over newly ingested URL & accepts custom URL citation
                mock_client = Mock()
                mock_client.interactions.create.return_value = Obj(
                    status="completed",
                    output_text=(
                        "- Apply code **WINTER2026** for 20% off.\n"
                        f"Article URL: {fake_url}"
                    ),
                    usage=Obj(total_tokens=95),
                )
                mock_client.file_search_stores.upload_to_file_search_store.return_value = Obj(
                    done=True,
                    error=None,
                    response=Obj(document_name="fileSearchStores/s1/documents/d1"),
                )
                with patch.dict(
                    os.environ,
                    {
                        "GEMINI_API_KEY": "secret-key",
                        "FILE_SEARCH_STORE_NAME": "fileSearchStores/s1",
                        "GEMINI_MODEL": "gemini-3.1-flash-lite",
                    },
                    clear=True,
                ), patch.object(web_app, "connect", return_value=mock_client):
                    chat = self.client.post(
                        "/api/chat",
                        json={
                            "question": "What is the Holiday Promo WINTER2026 code?",
                            "mode": "local_bm25_gemini",
                        },
                    )
                    self.assertEqual(chat.status_code, 200)
                    chat_data = chat.json()
                    self.assertIn(sid, chat_data["retrieved_ids"])
                    self.assertTrue(chat_data["guardrails"]["passed"])
                    self.assertEqual(chat_data["citations"][0]["url"], fake_url)

                    sync_res = self.client.post(f"/api/knowledge/custom/{sid}/sync")
                    self.assertEqual(sync_res.status_code, 200)
                    self.assertTrue(sync_res.json()["item"]["synced_to_store"])

                    del_res = self.client.delete(f"/api/knowledge/custom/{sid}")
                    self.assertEqual(del_res.status_code, 200)
                    mock_client.file_search_stores.documents.delete.assert_called_once()
                    self.assertEqual(
                        self.client.get(f"/api/knowledge/custom/{sid}").status_code, 404
                    )


if __name__ == "__main__":
    unittest.main()

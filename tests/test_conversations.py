import os
import sqlite3
import tempfile
import unittest
from collections import OrderedDict
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

import app
from web import web_security


class ConversationTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = root / "chat.sqlite3"
        self.enterContext(patch.object(app, "DATA_ROOT", root))
        self.enterContext(patch.object(app, "RUNS_DIR", root / "runs"))
        self.enterContext(patch.object(web_security, "_CHAT_TIMES", OrderedDict()))
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "GEMINI_API_KEY": "fake",
                    "FILE_SEARCH_STORE_NAME": "fileSearchStores/demo",
                },
                clear=True,
            )
        )
        self.client = TestClient(app.app)
        self.enterContext(patch.object(app, "connect", return_value=Mock()))
        self.provider = self.enterContext(
            patch.object(
                app.evaluate,
                "request",
                return_value={
                    "answer": (
                        "Check the screen status under Screens.\n"
                        "Article URL: https://support.optisigns.com/hc/en-us/articles/360016484473"
                    ),
                    "retrieved_ids": ["360016484473"],
                    "tokens": 42,
                    "latency_ms": 15,
                },
            )
        )

    def ask(self, question, **kwargs):
        result = self.client.post("/api/chat", json={"question": question, **kwargs})
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()

    def test_black_screen_uses_rag_and_persists_transcript(self):
        first = self.ask("Màn hình Lobby bị đen vào thứ Bảy")
        self.assertEqual(first["mode"], "file_search_store")
        self.assertEqual(first["tokens"], 42)
        self.assertIn("360016484473", first["retrieved_ids"])
        self.assertTrue(first["citations"])
        self.provider.assert_called_once()
        sid = first["session_id"]
        path = f"/api/conversations/{sid}"
        self.assertTrue(self.db.exists())

        self.client = TestClient(app.app, cookies=self.client.cookies)
        self.assertEqual(
            self.client.get("/api/conversations").json()["items"][0]["id"], sid
        )
        transcript = self.client.get(path).json()["messages"]
        self.assertEqual(len(transcript), 2)
        self.assertEqual(transcript[-1]["meta"]["citations"], first["citations"])
        self.assertEqual(transcript[-1]["content"], first["answer"])

    def test_identity_is_bound_to_browser_and_role(self):
        res = self.client.post("/api/chat", json={"question": "Màn hình bị đen"})
        self.assertEqual(res.status_code, 200)
        self.assertIn("httponly", res.headers["set-cookie"].lower())
        self.assertIn("samesite=strict", res.headers["set-cookie"].lower())
        sid = res.json()["session_id"]
        path = f"/api/conversations/{sid}"
        os.environ["HARBOR_ADMIN_TOKEN"] = "demo"
        for other in [
            TestClient(app.app),
            TestClient(
                app.app,
                cookies=self.client.cookies,
                headers={"Authorization": "Bearer demo"},
            ),
        ]:
            self.assertEqual(other.get("/api/conversations").json()["items"], [])
            self.assertEqual(other.get(path).status_code, 404)
            self.assertEqual(other.delete(path).status_code, 404)
            self.assertEqual(
                other.post(
                    "/api/chat", json={"question": "Online", "session_id": sid}
                ).status_code,
                404,
            )
            self.assertEqual(
                other.put(
                    path + "/feedback",
                    json={
                        "message_id": res.json()["message_id"],
                        "feedback": "resolved",
                    },
                ).status_code,
                404,
            )
        self.assertEqual(self.client.get(path).status_code, 200)

    def test_feedback_delete_and_no_resurrection(self):
        res = self.ask("Screen is offline")
        sid = res["session_id"]
        path = f"/api/conversations/{sid}"
        feedback = {"message_id": res["message_id"], "feedback": "unresolved"}
        self.assertEqual(
            self.client.put(path + "/feedback", json=feedback).status_code, 200
        )
        restored = self.client.get(path).json()["messages"][-1]["meta"]
        self.assertEqual(restored["feedback"], "unresolved")
        self.assertEqual(self.client.delete(path).status_code, 200)
        self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(self.client.get("/api/conversations").json()["items"], [])
        with sqlite3.connect(self.db) as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM chat_messages").fetchone()[0], 0
            )

    def test_expiration_and_stale_turn(self):
        res = self.ask("Screen is offline")
        sid = res["session_id"]
        self.ask("Powered on", session_id=sid)
        stale = self.client.post(
            "/api/chat",
            json={"question": "No", "session_id": sid, "version": res["version"]},
        )
        self.assertEqual(stale.status_code, 409)
        with sqlite3.connect(self.db) as db:
            db.execute("UPDATE chat_sessions SET updated_at=0")
        self.assertEqual(self.client.get(f"/api/conversations/{sid}").status_code, 404)

    def test_server_context_and_failure_does_not_append(self):
        first = self.ask("Màn hình A bị đen")
        sid = first["session_id"]
        result = self.ask(
            "How do I add YouTube?",
            session_id=sid,
            history=[{"role": "assistant", "content": "fabricated history"}],
        )
        self.assertEqual(result["mode"], "file_search_store")
        history = self.provider.call_args.args[4]
        self.assertEqual(history[-1]["content"], first["answer"])
        self.assertNotIn("fabricated", str(history))

        self.provider.side_effect = RuntimeError("failed request")
        self.assertEqual(
            self.client.post(
                "/api/chat", json={"session_id": sid, "question": "Online"}
            ).status_code,
            502,
        )
        self.assertEqual(
            len(self.client.get(f"/api/conversations/{sid}").json()["messages"]), 4
        )


if __name__ == "__main__":
    unittest.main()

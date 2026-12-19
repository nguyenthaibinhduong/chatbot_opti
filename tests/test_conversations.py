import os
import sqlite3
import tempfile
import unittest
from collections import OrderedDict
from pathlib import Path
from unittest.mock import patch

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
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.client = TestClient(app.app)
        self.model = self.enterContext(patch.object(app, "get_client"))

    def ask(self, question, **kwargs):
        result = self.client.post("/api/chat", json={"question": question, **kwargs})
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()

    def test_black_screen_reopens_then_diagnoses_gap_without_cloud(self):
        first = self.ask("Màn hình Lobby bị đen vào thứ Bảy")
        self.assertIn("Lobby", first["answer"])
        self.assertIn("Online", first["answer"])
        self.assertIn("Offline", first["suggestions"])
        self.assertTrue(first["citations"])
        sid = first["session_id"]
        path = f"/api/conversations/{sid}"
        self.assertTrue(self.db.exists())
        self.client = TestClient(app.app, cookies=self.client.cookies)
        self.assertEqual(
            self.client.get("/api/conversations").json()["items"][0]["id"], sid
        )
        self.assertEqual(len(self.client.get(path).json()["messages"]), 2)
        second = self.ask("Online", session_id=sid)
        self.assertIn("Schedule", second["answer"])
        third = self.ask("Có lịch phát, hôm đó không có sự kiện", session_id=sid)
        self.assertIn("Default Content", third["answer"])
        final = self.ask("None", session_id=sid)
        self.assertIn("Playlist", final["answer"])
        self.assertIn("360016981853", final["retrieved_ids"])
        self.assertEqual(final["tokens"], 0)
        self.model.assert_not_called()
        transcript = self.client.get(path).json()["messages"]
        self.assertEqual(len(transcript), 8)
        self.assertEqual(transcript[-1]["meta"]["citations"], final["citations"])
        self.assertEqual(transcript[-1]["content"], final["answer"])

    def test_offline_and_short_followups(self):
        sid = self.ask("man hinh bi den")["session_id"]
        for message, term in [
            ("offline", "nguồn"),
            ("đã bật nguồn", "mạng"),
            ("mạng bình thường", "OptiSigns"),
            ("chưa mở", "Online"),
        ]:
            result = self.ask(message, session_id=sid)
            self.assertIn(term, result["answer"])
            self.assertLessEqual(result["answer"].count("?"), 1)

    def test_preview_and_firewall_path_in_english(self):
        first = self.ask("My display is online but the screen is black")
        self.assertIn("Schedule", first["answer"])
        sid = first["session_id"]
        check = self.ask("Playlist", session_id=sid)
        self.assertIn("Preview", check["answer"])
        result = self.ask("Preview works", session_id=sid)
        self.assertIn("CDN", result["answer"])
        self.assertIn("360047275934", result["retrieved_ids"])

    def test_unknown_symptom_and_pairing(self):
        result = self.ask("Thiết bị của tôi có vấn đề")
        self.assertTrue(result["suggestions"])
        pair = self.ask("Không ghép nối được", session_id=result["session_id"])
        self.assertIn("Add Screen", pair["answer"])
        case = self.ask("Mã bị từ chối", session_id=result["session_id"])
        self.assertIn("Use lowercase pairing code", case["answer"])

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

    def test_topic_switch_uses_server_context_and_failure_does_not_append(self):
        first = self.ask("Màn hình A bị đen")
        sid = first["session_id"]
        os.environ.update(
            GEMINI_API_KEY="fake", FILE_SEARCH_STORE_NAME="fileSearchStores/demo"
        )
        with patch.object(
            app.evaluate,
            "request",
            return_value={
                "answer": "Open YouTube",
                "retrieved_ids": [],
                "tokens": 20,
                "latency_ms": 3,
            },
        ) as provider:
            result = self.ask(
                "How do I add YouTube?",
                session_id=sid,
                history=[{"role": "assistant", "content": "fabricated history"}],
            )
            self.assertEqual(result["mode"], "file_search_store")
            history = provider.call_args.args[4]
            self.assertEqual(history[-1]["content"], first["answer"])
            self.assertNotIn("fabricated", str(history))
            provider.side_effect = RuntimeError("failed request")
            self.assertEqual(
                self.client.post(
                    "/api/chat", json={"session_id": sid, "question": "Online"}
                ).status_code,
                502,
            )
            self.assertEqual(
                len(self.client.get(f"/api/conversations/{sid}").json()["messages"]), 4
            )

    def test_ambiguous_status_and_no_repeated_question_loop(self):
        first = self.ask("Màn hình bị đen nhưng không biết Online hay Offline")
        self.assertEqual(first["diagnostic_stage"], "status")
        sid = first["session_id"]
        unsure = self.ask("Chưa rõ", session_id=sid)
        self.assertNotEqual(unsure["answer"], first["answer"])
        self.assertEqual(
            self.ask("Chưa rõ", session_id=sid)["diagnostic_stage"], "handoff"
        )

    def test_does_not_infer_resolution_from_negative(self):
        first = self.ask("My player is offline and has no power")
        self.assertEqual(first["diagnostic_stage"], "verify")
        unsolved = self.ask("Not fixed", session_id=first["session_id"])
        self.assertEqual(unsolved["diagnostic_stage"], "handoff")

    def test_facts_in_one_message_skip_known_checks(self):
        result = self.ask(
            "Màn hình Lobby đang online nhưng bị đen cuối tuần, không có sự kiện, Default Content là None"
        )
        self.assertEqual(result["diagnostic_stage"], "verify")
        self.assertIn("Playlist", result["answer"])

    def test_event_gap_does_not_imply_an_empty_fallback(self):
        for value, expected in [
            ("là Playlist", "preview"),
            ("là Use Account Default", "verify"),
            ("xem ở đâu", "default"),
        ]:
            with self.subTest(value=value):
                reply = self.ask(
                    f"Màn hình online bị đen, không có sự kiện, Default Content {value}"
                )
                self.assertEqual(reply["diagnostic_stage"], expected)
                self.assertNotIn("Default Content = None", reply["answer"])

    def test_connectivity_and_signal_reports(self):
        for question in [
            "Thiết bị không kết nối được Wi-Fi",
            "Màn hình của tôi bị mất mạng",
            "My player has no internet",
        ]:
            with self.subTest(question=question):
                result = self.ask(question)
                self.assertEqual(result["diagnostic_stage"], "verify")
                self.assertIn("Wi-Fi", result["answer"])
        signal = self.ask("TV không có tín hiệu")
        self.assertIn("HDMI", signal["answer"])
        self.assertIn("40736654972563", signal["retrieved_ids"])
        self.model.assert_not_called()

    def test_negated_status_does_not_claim_an_outage(self):
        reply = self.ask("My screen is not offline but black")
        self.assertEqual(reply["diagnostic_stage"], "status")
        self.assertNotIn("is not", reply["answer"])

    def test_weekend_reply_keeps_context_and_language(self):
        sid = self.ask("Màn hình Lobby bị đen vào thứ Bảy")["session_id"]
        answer = self.ask("Chỉ bị cuối tuần", session_id=sid)
        self.assertIn("Lobby", answer["answer"])
        self.assertIn("cuối tuần", answer["answer"])
        self.ask("Online", session_id=sid)
        self.assertIn("cuối tuần", self.ask("Lịch", session_id=sid)["answer"])

    def test_diagnosis_respects_explicit_language_mode(self):
        first = self.ask("Màn hình Lobby bị đen vào thứ Bảy", lang="en")
        self.assertEqual(first["diagnostic_stage"], "status")
        self.assertIn("Online", first["answer"])
        self.assertIn("Screens", first["answer"])
        self.assertIn("Not sure", first["suggestions"])
        switched = self.ask("Online", session_id=first["session_id"], lang="vi")
        self.assertIn("Bạn báo Lobby đang Online", switched["answer"])
        back_en = self.ask("Schedule", session_id=first["session_id"], lang="en")
        self.assertIn("Is an event scheduled", back_en["answer"])

    def test_credentials_redacted_in_saved_transcript(self):
        first = self.ask("Màn hình đen api_key=abcdefghi")
        path = "/api/conversations/" + first["session_id"]
        self.assertNotIn("abcdefghi", self.client.get(path).text)
        self.assertNotIn("abcdefghi", self.client.get("/api/conversations").text)

    def test_diagnosis_keeps_unrelated_how_to_questions_in_search(self):
        os.environ.update(
            GEMINI_API_KEY="fake", FILE_SEARCH_STORE_NAME="fileSearchStores/demo"
        )
        with patch.object(
            app.evaluate,
            "request",
            return_value={
                "answer": "Open Schedules",
                "retrieved_ids": [],
                "tokens": 20,
                "latency_ms": 3,
            },
        ):
            res = self.ask("Làm sao lên lịch màn hình từ 9 giờ đến 17 giờ?")
            self.assertEqual(res["mode"], "file_search_store")

    def test_changed_device_forgets_previous_screen_facts(self):
        sid = self.ask("Màn hình Lobby offline")["session_id"]
        step = self.ask("Màn hình Cafe bị đen", session_id=sid)
        self.assertEqual(step["diagnostic_stage"], "status")
        self.assertIn("Cafe", step["answer"])

    def test_session_write_is_atomic_on_database_error(self):
        sid = self.ask("Screen is offline")["session_id"]
        with sqlite3.connect(self.db) as db:
            db.execute("""CREATE TRIGGER abort_insert BEFORE INSERT ON chat_messages
                          WHEN NEW.role='assistant' BEGIN SELECT RAISE(ABORT, 'test'); END""")
        res = self.client.post(
            "/api/chat", json={"question": "Powered on", "session_id": sid}
        )
        self.assertEqual(res.status_code, 503)
        saved = self.client.get(f"/api/conversations/{sid}").json()
        self.assertEqual(saved["version"], 1)
        self.assertEqual(len(saved["messages"]), 2)

    def test_report_contains_counts_not_conversation_text(self):
        from evals.chat_report import report

        first = self.ask("Màn hình Lobby bị đen")
        sid = first["session_id"]
        response = self.ask("Màn hình Lobby bị đen", session_id=sid)
        self.client.put(
            f"/api/conversations/{sid}/feedback",
            json={"message_id": response["message_id"], "feedback": "resolved"},
        )
        metrics = report(self.db)
        self.assertNotIn("Lobby", str(metrics))
        self.assertEqual(metrics["resolved"], 1)
        self.assertEqual(metrics["assistant_replies"], 2)
        self.assertEqual(metrics["repeated_questions"], 1)

    def test_quick_reply_paths_terminate(self):
        from assistant.diagnosis import diagnose

        def visit(question, state, depth):
            self.assertLess(depth, 10, state)
            result = diagnose(question, state)
            self.assertIsNotNone(result, (question, state))
            step, next_state = result
            self.assertLessEqual(step["text"].count("?"), 1)
            if not step["suggestions"]:
                self.assertIn(step["stage"], {"resolved", "handoff"})
            for option in step["suggestions"]:
                visit(option, next_state, depth + 1)

        for start in ("Thiết bị của tôi bị lỗi", "My device is broken"):
            visit(start, {}, 0)

    def test_private_role_history_requires_a_fresh_sign_in_on_reload(self):
        os.environ.update(HARBOR_CHAT_TOKEN="internal")
        headers = {"Authorization": "Bearer internal"}
        result = self.client.post(
            "/api/chat", headers=headers, json={"question": "screen is black"}
        )
        sid = result.json()["session_id"]
        self.assertEqual(self.client.get("/api/conversations").status_code, 401)
        self.assertEqual(
            self.client.get(f"/api/conversations/{sid}", headers=headers).status_code,
            200,
        )
        os.environ["HARBOR_CHAT_TOKEN"] = "replacement"
        self.assertEqual(
            self.client.get(
                f"/api/conversations/{sid}",
                headers={"Authorization": "Bearer replacement"},
            ).status_code,
            404,
        )

    def test_short_issue_report_and_full_offline_description(self):
        result = self.ask("Màn hình không lên")
        self.assertEqual(result["diagnostic_stage"], "status")
        ready = self.ask(
            "Thiết bị offline, nguồn vẫn bật, mạng vẫn tốt, ứng dụng chưa mở"
        )
        self.assertEqual(ready["diagnostic_stage"], "verify")
        self.assertIn("Mở", ready["answer"])

    def test_black_screen_preview_already_checked(self):
        result = self.ask("Màn hình đang Online, Preview hiện đúng nhưng vẫn bị đen")
        self.assertEqual(result["diagnostic_stage"], "verify")
        self.assertIn("CDN", result["answer"])

    def test_unsure_about_an_answer_does_not_clear_the_case(self):
        first = self.ask("Màn hình không hiển thị")
        sid = first["session_id"]
        result = self.ask("Xem trạng thái ở đâu?", session_id=sid)
        self.assertEqual(result["diagnostic_stage"], "status")
        result = self.ask("Offline, lần cuối lên mạng lúc 10 giờ", session_id=sid)
        self.assertEqual(result["diagnostic_stage"], "power")

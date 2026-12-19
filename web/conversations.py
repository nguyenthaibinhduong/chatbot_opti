"""Browser-scoped chat transcripts. No credentials or provider payloads in SQLite."""

import hashlib
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path

from fastapi import HTTPException, Request, Response

SCHEMA = """
CREATE TABLE IF NOT EXISTS chat_sessions (
    id TEXT PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL,
    created_at REAL NOT NULL, updated_at REAL NOT NULL, version INTEGER NOT NULL,
    diagnosis TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_by_owner ON chat_sessions(owner, updated_at DESC);
CREATE INDEX IF NOT EXISTS sessions_by_age ON chat_sessions(updated_at);
CREATE TABLE IF NOT EXISTS chat_messages (
    id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES chat_sessions(id) ON DELETE CASCADE,
    position INTEGER NOT NULL, created_at REAL NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('user','assistant')),
    content TEXT NOT NULL, metadata TEXT, feedback TEXT CHECK(feedback IN ('resolved','unresolved')),
    UNIQUE (session_id, position)
);
"""
NOT_FOUND = "Conversation not found"
STALE = "This conversation changed. Reload it before continuing."


def retention_days():
    try:
        return max(1, min(365, int(os.getenv("HARBOR_HISTORY_DAYS") or "30")))
    except ValueError:
        return 30


def browser_owner(request: Request, response: Response, role: str) -> str:
    """A role token is shared, so never use it alone to identify a chat owner."""
    secure = request.url.scheme == "https"
    name = "__Host-harbor_chat" if secure else "harbor_chat"
    token = request.cookies.get(name, "")
    if not re.fullmatch(r"[a-f0-9]{64}", token):
        token = secrets.token_hex(32)
    response.set_cookie(
        name,
        token,
        httponly=True,
        secure=secure,
        samesite="strict",
        max_age=retention_days() * 86400,
        path="/",
    )
    token_name = {"admin": "HARBOR_ADMIN_TOKEN", "reader": "HARBOR_CHAT_TOKEN"}.get(
        role
    )
    scope = os.getenv(token_name, "") if token_name else ""
    return hashlib.sha256(f"{role}\0{scope}\0{token}".encode()).hexdigest()


def redact(text):
    return re.sub(
        r"(?i)\b(bearer\s+|(?:password|mật khẩu|api[_ -]?key|token)\s*[:=]\s*)[^\s,;]+",
        r"\1[redacted]",
        text,
    )


class ChatStore:
    def __init__(self, root: Path, owner: str):
        self.path = root / "chat.sqlite3"
        self.owner = owner

    @contextmanager
    def connection(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if not self.path.exists():
                self.path.touch(mode=0o600, exist_ok=True)
            with closing(sqlite3.connect(self.path, timeout=5)) as db:
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA foreign_keys = ON")
                db.executescript(SCHEMA)
                with db:
                    db.execute(
                        "DELETE FROM chat_sessions WHERE updated_at < ?",
                        (time.time() - retention_days() * 86400,),
                    )
                with db:
                    yield db
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(503, "Conversation storage unavailable") from exc

    def recent(self, offset):
        with self.connection() as db:
            rows = db.execute(
                """SELECT id, title, updated_at, version FROM chat_sessions
                   WHERE owner=? ORDER BY updated_at DESC, id LIMIT 51 OFFSET ?""",
                (self.owner, offset),
            ).fetchall()
        return {
            "items": [dict(row) for row in rows[:50]],
            "has_more": len(rows) > 50,
            "retention_days": retention_days(),
        }

    def load(self, sid, *, context_only=False):
        with self.connection() as db:
            db.execute("BEGIN")
            session = db.execute(
                "SELECT id, title, version, diagnosis FROM chat_sessions WHERE id=? AND owner=?",
                (sid, self.owner),
            ).fetchone()
            if not session:
                raise HTTPException(404, NOT_FOUND)
            rows = db.execute(
                """SELECT role, content, id, metadata, feedback, created_at FROM chat_messages
                   WHERE session_id=? ORDER BY position DESC LIMIT ?""",
                (sid, 8 if context_only else -1),
            ).fetchall()
        messages = []
        for row in reversed(rows):
            msg = {"role": row["role"], "content": row["content"]}
            if not context_only:
                msg["created_at"] = row["created_at"]
                if row["role"] == "assistant":
                    msg["meta"] = {
                        **json.loads(row["metadata"]),
                        "message_id": row["id"],
                        "feedback": row["feedback"],
                    }
            messages.append(msg)
        result = {
            "id": sid,
            "title": session["title"],
            "version": session["version"],
            "messages": messages,
        }
        if context_only:
            result["diagnosis"] = json.loads(session["diagnosis"])
            if rows and rows[0]["feedback"] == "resolved":
                result["diagnosis"] = {}
        return result

    def append(self, sid, version, question, reply, diagnosis):
        # The model call finishes before this short transaction. Only one reply
        # may extend a given version, even if the session is open in two tabs.
        now = time.time()
        mid = secrets.token_hex(16)
        state = json.dumps(diagnosis, ensure_ascii=False)
        metadata = {k: v for k, v in reply.items() if k != "answer"}
        with self.connection() as db:
            if sid is None:
                sid = secrets.token_hex(16)
                db.execute(
                    """INSERT INTO chat_sessions(id,owner,title,created_at,updated_at,version,diagnosis)
                       VALUES(?,?,?,?,?,1,?)""",
                    (sid, self.owner, " ".join(question.split())[:90], now, now, state),
                )
            else:
                changed = db.execute(
                    """UPDATE chat_sessions SET updated_at=?,version=version+1,diagnosis=?
                       WHERE id=? AND owner=? AND version=?""",
                    (now, state, sid, self.owner, version),
                )
                if not changed.rowcount:
                    raise HTTPException(409, STALE)
            db.executemany(
                """INSERT INTO chat_messages(id,session_id,position,created_at,role,content,metadata)
                   VALUES(?,?,?,?,?,?,?)""",
                [
                    (
                        secrets.token_hex(16),
                        sid,
                        2 * version,
                        now,
                        "user",
                        question,
                        None,
                    ),
                    (
                        mid,
                        sid,
                        2 * version + 1,
                        now,
                        "assistant",
                        reply["answer"],
                        json.dumps(metadata, ensure_ascii=False),
                    ),
                ],
            )
        return {**reply, "session_id": sid, "message_id": mid, "version": version + 1}

    def feedback(self, sid, mid, value):
        with self.connection() as db:
            updated = db.execute(
                """UPDATE chat_messages SET feedback=? WHERE id=? AND role='assistant'
                   AND session_id IN (SELECT id FROM chat_sessions WHERE id=? AND owner=?)""",
                (value, mid, sid, self.owner),
            )
            if not updated.rowcount:
                raise HTTPException(404, NOT_FOUND)
        return {"feedback": value}

    def delete(self, sid):
        with self.connection() as db:
            deleted = db.execute(
                "DELETE FROM chat_sessions WHERE id=? AND owner=?", (sid, self.owner)
            )
            if not deleted.rowcount:
                raise HTTPException(404, NOT_FOUND)
        return {"deleted": True}

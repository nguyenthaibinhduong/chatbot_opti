"""Aggregate the local workspace's feedback and latency without printing chat text."""

import json
import math
import sqlite3
import time
from collections import Counter
from contextlib import closing
from pathlib import Path

from web.conversations import retention_days


def report(path: Path):
    cutoff = time.time() - retention_days() * 86400
    feedback = Counter()
    latencies = []
    repeats = 0
    sessions = 0
    session_id = None
    seen = set()
    resolved_at = []
    tokens = 0
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute(
            """SELECT session_id, position, role, content, metadata, feedback
               FROM chat_messages JOIN chat_sessions ON session_id=chat_sessions.id
               WHERE chat_sessions.updated_at >= ? ORDER BY session_id, position""",
            (cutoff,),
        )
        for sid, position, role, content, metadata, rating in rows:
            if sid != session_id:
                sessions += 1
                session_id = sid
                seen.clear()
            if role == "user":
                text = " ".join(content.casefold().split())
                repeats += int(text in seen)
                seen.add(text)
                continue
            info = json.loads(metadata)
            latencies.append(info["latency_ms"])
            tokens += info.get("tokens") or 0
            if rating:
                feedback[rating] += 1
                if rating == "resolved":
                    resolved_at.append((position + 1) // 2)
    rated = sum(feedback.values())
    return {
        "sessions": sessions,
        "assistant_replies": len(latencies),
        "repeated_questions": repeats,
        "resolved": feedback["resolved"],
        "unresolved": feedback["unresolved"],
        "resolved_share_of_rated_replies": round(feedback["resolved"] / rated, 3)
        if rated
        else None,
        "mean_turn_at_resolved_feedback": round(sum(resolved_at) / len(resolved_at), 2)
        if resolved_at
        else None,
        "reply_latency_p95_ms": sorted(latencies)[math.ceil(len(latencies) * 0.95) - 1]
        if latencies
        else None,
        "recorded_tokens": tokens,
    }


if __name__ == "__main__":
    database = Path(__file__).resolve().parents[1] / "data" / "chat.sqlite3"
    if not database.exists():
        raise SystemExit("No local chat database yet.")
    print(json.dumps(report(database), indent=2))

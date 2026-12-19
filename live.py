"""Operate a dedicated full English knowledge base from the checked local snapshot."""

import argparse
import csv
import hashlib
import json
import os
import re
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from evaluate import extract_retrieved_ids
from kb.ingest import pieces
from main import COUNTERS
from kb.sync_store import (
    OWNER,
    REV,
    connect,
    doc_attrs,
    doc_state,
    error_details,
    get_api_key,
    get_model,
    get_store_name,
    resolve,
    store_display_name,
    sync,
)

RUNS = Path("runs")
STORE = RUNS / "store.txt"
QUESTION = "How do I add a YouTube video?"
ARTICLE = "360051014713"


def load_docs(base=Path("data"), expect=None):
    docs = {}
    with (base / "catalog.csv").open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if row["locale"] != "en-us":
                continue
            aid = row["article_id"]
            if not re.fullmatch("[0-9]+", aid) or aid in docs:
                raise ValueError("Missing or duplicate article ID")
            path = base / "en-us" / (aid + ".md")
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != row["sha256"]:
                raise ValueError(f"Local file changed: {aid}. Run collection again.")
            title, sep, tail = raw.decode("utf8").partition("\n\n")
            url, sep2, body = tail.partition("\n\n")
            if not (
                title.startswith("# ")
                and sep
                and sep2
                and body.strip()
                and url == "Article URL: " + row["url"]
                and row["url"].startswith(
                    "https://support.optisigns.com/hc/en-us/articles/" + aid
                )
            ):
                raise ValueError(f"Bad source metadata: {aid}")
            parts = list(pieces(title + sep + url + sep2, body.strip()))
            if len(parts) != int(row["prepared_chunks"]):
                raise ValueError(f"Chunk count mismatch: {aid}")
            docs[aid] = (row, parts)
    if expect is not None and len(docs) != expect:
        raise ValueError(
            f"Found {len(docs)} articles, expected {expect}. Review catalog before continuing."
        )
    if ARTICLE not in docs or len(docs) < 30:
        raise ValueError("Missing YouTube article or too few articles.")
    return docs


def use_store(client):
    target = get_store_name() or (
        STORE.read_text().strip() if STORE.exists() else ""
    )
    if not target:
        raise ValueError("Run python live.py create first.")
    obj = client.file_search_stores.get(name=target)
    if getattr(obj, "display_name", None) != store_display_name("full"):
        raise ValueError("Wrong store. Use the full store created with live.py create.")
    return obj.name


def inspection(docs, entries):
    want = {
        (aid, meta["sha256"], str(n), str(len(parts)))
        for aid, (meta, parts) in docs.items()
        for n in range(len(parts))
    }
    seen = Counter()
    statuses = Counter()
    foreign = 0
    for f in entries:
        a = doc_attrs(f)
        state = doc_state(f)
        statuses[state] += 1
        if a.get("owner") != OWNER or a.get("locale") != "en-us" or a.get("rev") != REV:
            foreign += 1
        elif state == "completed":
            seen[
                (a.get("article_id"), a.get("sha256"), a.get("part"), a.get("parts"))
            ] += 1
    matched = want.intersection(seen)
    missing = sorted({v[0] for v in want - matched})
    return dict(
        expected_articles=len(docs),
        complete_articles=len(docs) - len(missing),
        expected_parts=len(want),
        matching_parts=len(matched),
        missing_articles=missing,
        statuses=dict(statuses),
        unmanaged_entries=foreign,
        unexpected_entries=sum(statuses.values()) - len(matched),
        inventory_ok=matched == want and sum(statuses.values()) == len(want),
    )


def report():
    for path in sorted(RUNS.glob("*/summary.json"), reverse=True):
        data = json.loads(path.read_text())
        if data.get("mode") != "live":
            continue
        print(path)
        print(json.dumps(data, indent=2, ensure_ascii=False))
        columns = [
            "round",
            "id",
            "question",
            "answer",
            "checks_pass",
            "issues",
            "retrieved_ids",
            "cited",
            "hit_at_5",
            "latency_ms",
            "tokens",
            "review",
        ]
        with (path.parent / "results.csv").open(
            "w", encoding="utf-8-sig", newline=""
        ) as f:
            w = csv.writer(f)
            w.writerow(columns)
            for rows in sorted(path.parent.glob("round*.jsonl")):
                for line in rows.read_text(encoding="utf8").splitlines():
                    r = json.loads(line)
                    if not r["checks_pass"]:
                        print(r["id"], r["issues"])
                    fields = []
                    for col in columns:
                        v = r.get(col, "")
                        if isinstance(v, list):
                            v = " | ".join(map(str, v))
                        if isinstance(v, str) and v.lstrip().startswith(
                            ("=", "+", "-", "@")
                        ):
                            v = "'" + v
                        fields.append(v)
                    w.writerow(fields)
        print(path.parent / "results.csv")
        return 0
    raise ValueError(
        "No completed live run. Use evaluate.py --live --suite smoke first."
    )


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action", choices=["check", "create", "upload", "verify", "report"]
    )
    parser.add_argument("--expect", type=int, help="Optional strict count, e.g. 399")
    args = parser.parse_args()
    RUNS.mkdir(exist_ok=True)
    if args.action == "report":
        return report()
    docs = load_docs(expect=args.expect)
    n = sum(len(p) for _, p in docs.values())
    print(
        f"Local data checked: {len(docs)} en-us articles, {n} upload parts.", flush=True
    )
    if args.action == "check":
        return 0
    if not get_api_key():
        raise ValueError(
            "GEMINI_API_KEY is missing. Set it in this terminal before continuing."
        )
    client = connect()
    if args.action == "create":
        store = resolve(client, "full")
        STORE.write_text(store + "\n")
        print(f"Full store ready: {store} (saved to runs/store.txt)")
        return 0
    store = use_store(client)
    print(f"Full store: {store}", flush=True)
    if args.action == "upload":
        info = dict.fromkeys(COUNTERS.split(), 0)
        info.update(
            corpus="full",
            articles_selected=len(docs),
            chunks_prepared=n,
            started_utc=datetime.now(UTC).isoformat(),
            status="failed",
        )
        try:
            sync(
                client,
                store,
                docs,
                info,
                progress=True,
                workers=int(os.getenv("SYNC_WORKERS", "6")),
            )
            if info["chunks_active"] != n:
                raise RuntimeError("Incomplete upload. Repeat the same command.")
            info["status"] = "completed"
        finally:
            info["finished_utc"] = datetime.now(UTC).isoformat()
            (RUNS / "upload.json").write_text(json.dumps(info, indent=2) + "\n")
            print(json.dumps(info, indent=2))
        return 0
    stats = inspection(
        docs, client.file_search_stores.documents.list(parent=store)
    )
    if stats["inventory_ok"]:
        probe = client.interactions.create(
            model=get_model(),
            input=QUESTION,
            store=False,
            tools=[
                {
                    "type": "file_search",
                    "file_search_store_names": [store],
                    "top_k": 5,
                }
            ],
        )
        ids = extract_retrieved_ids(probe)
        stats.update(youtube_in_top5=ARTICLE in ids[:5], retrieved_article_ids=ids)
    (RUNS / "verification.json").write_text(json.dumps(stats, indent=2) + "\n")
    print(json.dumps(stats, indent=2))
    return 0 if stats["inventory_ok"] and stats.get("youtube_in_top5") else 1


if __name__ == "__main__":
    try:
        code = run()
    except (ValueError, FileNotFoundError, RuntimeError) as exc:
        print(type(exc).__name__, str(exc))
        code = 2
    except Exception as exc:
        # Omit response bodies, request headers, and key material.
        http_status, api_code = error_details(exc)
        print(
            type(exc).__name__,
            "HTTP",
            http_status,
            "code",
            api_code,
            "request",
            getattr(exc, "request_id", None),
        )
        code = 2
    raise SystemExit(code)

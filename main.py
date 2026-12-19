"""Local collection by default. Remote indexing requires --sync and GEMINI_API_KEY."""

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from kb.ingest import ENDPOINT, crawl, get, session, write_docs, write_index
from kb.sync_store import connect, get_api_key, resolve, sync

ROOT = Path(__file__).resolve().parent
COUNTERS = "added updated skipped files_uploaded chunks_completed chunks_active detached missing_review"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--sync",
        action="store_true",
        help="Upload selected English documents to Gemini File Search Store",
    )
    parser.add_argument(
        "--all-locales", action="store_true", help="Collect every public locale locally"
    )
    parser.add_argument(
        "--corpus", choices=["pilot", "full"], default=os.getenv("CORPUS", "full")
    )
    args = parser.parse_args()
    if args.corpus not in ("pilot", "full"):
        parser.error("Invalid CORPUS")
    if args.sync and (args.all_locales or not get_api_key()):
        parser.error("Sync requires GEMINI_API_KEY and English-only mode")
    log = dict.fromkeys(COUNTERS.split(), 0)
    log.update(
        started_utc=datetime.now(UTC).isoformat(),
        corpus=args.corpus,
        sync=args.sync,
        collected={},
        status="failed",
    )
    Path("runs").mkdir(exist_ok=True)
    try:
        client = session()
        langs = (
            get(client, ENDPOINT + "locales.json")["locales"]
            if args.all_locales
            else ["en-us"]
        )
        metadata, english = [], {}
        for locale in langs:
            docs = write_docs(crawl(client, locale), "data")
            log["collected"][locale] = len(docs)
            print(json.dumps({"locale": locale, "articles": len(docs)}), flush=True)
            metadata.extend(m for m, _ in docs.values())
            if locale == "en-us":
                english = docs
        write_index("data/catalog.csv", metadata)
        pilot = (ROOT / "resources/pilot.txt").read_text().split()
        chosen = {k: english[k] for k in pilot} if args.corpus == "pilot" else english
        if len(chosen) < 30 or "360051014713" not in chosen:
            raise RuntimeError("Missing required articles")
        log.update(
            articles_selected=len(chosen),
            chunks_prepared=sum(len(parts) for m, parts in chosen.values()),
        )
        if args.sync:
            provider = connect()
            store = resolve(provider, args.corpus)
            Path("runs/store.txt").write_text(store + "\n")
            print(
                f"Using dedicated store {store}. Keep this ID for AI Studio and evaluation."
            )
            sync(provider, store, chosen, log, workers=int(os.getenv("SYNC_WORKERS", "6")))
            if log["chunks_prepared"] != log["chunks_active"]:
                raise RuntimeError("Incomplete sync")
        log["status"] = "completed" if args.sync else "local_only"
        return 0
    except Exception as exc:
        log["error_type"] = type(exc).__name__
        print(
            "Failed:",
            type(exc).__name__,
            "Check connectivity, credentials and input.",
            file=sys.stderr,
        )
        if os.getenv("DEBUG_LOCAL") == "1":
            raise
        return 1
    finally:
        log["finished_utc"] = datetime.now(UTC).isoformat()
        Path("runs/last-run.json").write_text(json.dumps(log, indent=2) + "\n")
        print(json.dumps(log), flush=True)


if __name__ == "__main__":
    raise SystemExit(main())

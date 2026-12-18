"""Single writer for a dedicated English Gemini File Search Store. Reuse successful parts after retries."""

import concurrent.futures
import os
import tempfile
import threading
import time
from collections import defaultdict
from pathlib import Path

OWNER = "harbor-notes-v1"
# Bump the owner or revision after changing the split/cleaning policy.
REV = "bytes3600_v1"
DEFAULT_MODEL = "gemini-3.1-flash-lite"
REQUEST_TIMEOUT_SECONDS = 30.0
CHUNKING_CONFIG = {
    "white_space_config": {
        "max_tokens_per_chunk": 512,
        "max_overlap_tokens": 0,
    }
}
POLL_INTERVAL_SECONDS = 0.5
MAX_WAIT_SECONDS = 180
TRANSIENT_STATUSES = {429, 500, 502, 503, 504}


def get_api_key():
    return os.getenv("GEMINI_API_KEY") or os.getenv("API_KEY") or ""


def get_model():
    return os.getenv("GEMINI_MODEL") or DEFAULT_MODEL


def get_thinking_level(model: str) -> str:
    override = os.getenv("GEMINI_THINKING_LEVEL", "").strip().lower()
    if override:
        return override
    lowered = (model or "").lower()
    if "flash-lite" in lowered or "3.6-flash" in lowered:
        return "minimal"
    return "low"


def get_store_name():
    return os.getenv("FILE_SEARCH_STORE_NAME") or os.getenv("VECTOR_STORE_ID") or ""


def store_display_name(mode):
    return f"{OWNER}-{mode}"


def to_custom_metadata(attrs):
    return [{"key": str(k), "string_value": str(v)} for k, v in attrs.items()]


def doc_attrs(doc):
    raw = (
        doc.get("custom_metadata")
        if isinstance(doc, dict)
        else getattr(doc, "custom_metadata", None)
    )
    if not raw:
        return {}
    if isinstance(raw, dict):
        return {str(k): str(v) for k, v in raw.items() if v is not None}
    attrs = {}
    for item in raw:
        if isinstance(item, dict):
            key = item.get("key")
            val = item.get("string_value")
            if val is None:
                val = item.get("stringValue")
            if val is None:
                val = item.get("numeric_value")
            if val is None:
                val = item.get("numericValue")
            if val is None:
                val = item.get("string_list_value") or item.get("stringListValue")
        else:
            key = getattr(item, "key", None)
            val = getattr(item, "string_value", None)
            if val is None:
                val = getattr(item, "numeric_value", None)
            if val is None:
                val = getattr(item, "string_list_value", None)
        if key is not None and val is not None:
            attrs[str(key)] = str(val)
    return attrs


def doc_state(doc):
    raw = doc.get("state") if isinstance(doc, dict) else getattr(doc, "state", None)
    if hasattr(raw, "value"):
        raw = raw.value
    if raw in ("STATE_ACTIVE", "completed"):
        return "completed"
    if raw in ("STATE_PENDING", "STATE_UNSPECIFIED", "in_progress"):
        return "in_progress"
    if raw in ("STATE_FAILED", "failed"):
        return "failed"
    return str(raw or "unknown")


def error_details(exc):
    status_code = getattr(exc, "status_code", None)
    code = getattr(exc, "code", None)
    status = getattr(exc, "status", None)
    if status_code is not None:
        return status_code, (code if code is not None else status)
    if isinstance(code, int):
        return code, status
    return None, (code if code is not None else status)


def connect():
    api_key = get_api_key()
    if not api_key:
        raise ValueError(
            "GEMINI_API_KEY is missing. Set it in this terminal before continuing."
        )
    from google import genai

    return genai.Client(api_key=api_key, http_options={"timeout": 60_000})


def resolve(client, mode):
    store_name = get_store_name()
    expected_name = store_display_name(mode)
    if store_name:
        store = client.file_search_stores.get(name=store_name)
        if getattr(store, "display_name", None) != expected_name:
            raise ValueError(
                "Use the dedicated store created by this script for the same corpus"
            )
        return store.name
    matches = [
        s
        for s in client.file_search_stores.list()
        if getattr(s, "display_name", None) == expected_name
    ]
    if len(matches) > 1:
        raise ValueError("Multiple stores. Set FILE_SEARCH_STORE_NAME explicitly.")
    if matches:
        return matches[0].name
    return client.file_search_stores.create(
        config={"display_name": expected_name}
    ).name


def _with_transient_retry(fn):
    for attempt in range(3):
        try:
            return fn()
        except Exception as exc:
            status_code, _ = error_details(exc)
            if attempt == 2 or status_code not in TRANSIENT_STATUSES:
                raise
            time.sleep((2, 4, 8)[attempt])


def _poll_operation(client, op, aid, num):
    deadline = time.monotonic() + MAX_WAIT_SECONDS
    while not getattr(op, "done", False):
        if time.monotonic() >= deadline:
            raise RuntimeError(f"Indexing timed out for {aid} part {num}")
        time.sleep(POLL_INTERVAL_SECONDS)
        op = _with_transient_retry(lambda: client.operations.get(op))
    err = getattr(op, "error", None)
    if err:
        raise RuntimeError(f"Indexing failed for {aid} part {num}")
    resp = getattr(op, "response", None)
    if isinstance(resp, dict):
        doc_name = resp.get("document_name") or resp.get("documentName")
    else:
        doc_name = getattr(resp, "document_name", None)
    if not doc_name:
        raise RuntimeError(f"Missing document_name for {aid} part {num}")
    return doc_name


def _sync_one_article(client, store_id, aid, meta, units, prior):
    if any(doc_state(f) == "in_progress" for f in prior):
        raise RuntimeError(f"{aid} still indexing. Retry later.")
    docs_api = client.file_search_stores.documents
    keep = set()
    was_published = any(doc_state(f) == "completed" for f in prior)
    changed = False
    files_uploaded = 0
    chunks_completed = 0
    detached = 0

    for num, unit in enumerate(units):
        attrs = {
            "owner": OWNER,
            "article_id": aid,
            "part": str(num),
            "locale": "en-us",
            "rev": REV,
            "sha256": meta["sha256"],
            "parts": str(len(units)),
        }
        match = next(
            (
                f
                for f in prior
                if doc_state(f) == "completed"
                and all(doc_attrs(f).get(k) == v for k, v in attrs.items())
            ),
            None,
        )
        if match:
            keep.add(match.name)
            continue
        changed = True
        name = f"hc-{aid}-{meta['sha256'][:12]}-{num:03}.md"
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir) / name
            tmp_path.write_text(unit, encoding="utf8")
            op = _with_transient_retry(
                lambda p=tmp_path, n=name, a=attrs: client.file_search_stores.upload_to_file_search_store(
                    file_search_store_name=store_id,
                    file=str(p),
                    config={
                        "display_name": n,
                        "mime_type": "text/markdown",
                        "custom_metadata": to_custom_metadata(a),
                        "chunking_config": CHUNKING_CONFIG,
                    },
                )
            )
        files_uploaded += 1
        doc_name = _poll_operation(client, op, aid, num)
        keep.add(doc_name)
        chunks_completed += 1

    # Delete only obsolete entries belonging to this app, after every new part succeeds.
    for f in prior:
        if f.name not in keep:
            docs_api.delete(name=f.name, config={"force": True})
            detached += 1

    outcome = "skipped" if not changed else ("updated" if was_published else "added")
    return outcome, files_uploaded, chunks_completed, detached, len(keep)


def sync(client, store_id, docs, counts, progress=False, workers=1):
    docs_api = client.file_search_stores.documents
    known = defaultdict(list)
    for f in docs_api.list(parent=store_id):
        a = doc_attrs(f)
        if a.get("owner") == OWNER and "article_id" in a:
            known[a["article_id"]].append(f)
    counts["missing_review"] = len(set(known) - set(docs))

    if workers <= 1:
        for ix, (aid, (meta, units)) in enumerate(docs.items(), 1):
            outcome, uploaded, completed, detached, active = _sync_one_article(
                client, store_id, aid, meta, units, known.get(aid, [])
            )
            counts["files_uploaded"] += uploaded
            counts["chunks_completed"] += completed
            counts["detached"] += detached
            counts["chunks_active"] += active
            counts[outcome] += 1
            if progress and (ix == 1 or ix % 5 == 0 or ix == len(docs)):
                print(
                    f"Articles {ix}/{len(docs)} | ready parts {counts['chunks_active']} | newly uploaded {counts['files_uploaded']}",
                    flush=True,
                )
        return

    for aid in docs:
        if any(doc_state(f) == "in_progress" for f in known.get(aid, [])):
            raise RuntimeError(f"{aid} still indexing. Retry later.")

    thread_local = threading.local()
    uses_sdk = hasattr(client, "_api_client")

    def worker_client():
        if not uses_sdk:
            return client
        c = getattr(thread_local, "client", None)
        if c is None:
            c = connect()
            thread_local.client = c
        return c

    def task(item):
        aid, (meta, units) = item
        return _sync_one_article(
            worker_client(), store_id, aid, meta, units, known.get(aid, [])
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(task, item) for item in docs.items()]
        for done, fut in enumerate(concurrent.futures.as_completed(futs), 1):
            outcome, uploaded, completed, detached, active = fut.result()
            counts["files_uploaded"] += uploaded
            counts["chunks_completed"] += completed
            counts["detached"] += detached
            counts["chunks_active"] += active
            counts[outcome] += 1
            if progress and (done == 1 or done % 10 == 0 or done == len(docs)):
                print(
                    f"Articles {done}/{len(docs)} | ready parts {counts['chunks_active']} | newly uploaded {counts['files_uploaded']}",
                    flush=True,
                )

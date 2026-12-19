"""Run deterministic checks on saved replies or opt in to a live Gemini Interactions API run."""

import argparse
import csv
import hashlib
import json
import re
import time
from datetime import UTC, datetime
from pathlib import Path

from kb.sync_store import (
    CUSTOM_ID_PATTERN,
    REQUEST_TIMEOUT_SECONDS,
    connect,
    error_details,
    get_api_key,
    get_model,
    get_store_name,
    get_thinking_level,
)

ROOT = Path(__file__).resolve().parent
PROMPT = (ROOT / "resources/prompt.txt").read_text(encoding="utf8").strip()
CASES = json.loads((ROOT / "evals/cases.json").read_text(encoding="utf8"))
PREFIX = "https://support.optisigns.com/hc/en-us/articles/"
URL = re.compile(r"https?://[^\s<>\]]+", re.IGNORECASE)
BULLET = re.compile(r"^\s*(?:[-*+•]|[0-9]+[.)])\s+", re.MULTILINE)


def catalog():
    path = Path("data/catalog.csv")
    if not path.exists():
        path = ROOT / "resources/catalog-en-us.csv"
    with path.open(encoding="utf-8-sig") as f:
        return {
            r["article_id"]: r["url"]
            for r in csv.DictReader(f)
            if r["locale"] == "en-us"
        }


def grade(case, text, hits, sources):
    hits = hits[:5]
    issues, cited = [], []
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    refs = [l for l in lines if l.startswith("Article URL:")]
    content = "\n".join(l for l in lines if l not in refs)
    if not content.strip():
        issues.append("empty")
    if len(BULLET.findall(content)) > 5:
        issues.append("too_many_steps")
    if len(refs) > 3:
        issues.append("too_many_sources")
    if URL.search(content):
        issues.append("url_outside_source_line")
    for ref in refs:
        raw = ref.removeprefix("Article URL:").strip()
        m = re.fullmatch(re.escape(PREFIX) + r"(\d+)(?:-[^\s]+)?", raw)
        if not m or m[1] not in sources or raw not in (sources[m[1]], PREFIX + m[1]):
            issues.append("unknown_url")
            continue
        cited.append(m[1])
    if len(cited) != len(set(cited)):
        issues.append("duplicate_source")
    if set(cited) - set(hits):
        issues.append("citation_not_retrieved")
    expected = set(case["expected_any_id"])
    if expected and not expected.intersection(hits):
        issues.append("retrieval_miss")
    if expected and not expected.intersection(cited):
        issues.append("missing_expected_citation")
    if case["id"] in ("NO01", "NO04", "NO05") and refs:
        issues.append("unexpected_citation")
    for pattern in case["must"]:
        if not re.search(pattern, content, re.IGNORECASE):
            issues.append("missing:" + pattern)
    for pattern in case["forbid"]:
        if re.search(pattern, content, re.IGNORECASE):
            issues.append("forbidden:" + pattern)
    return {
        "checks_pass": not issues,
        "issues": issues,
        "cited": cited,
        "hit_at_5": bool(expected.intersection(hits[:5])) if expected else None,
    }


def _field(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _article_id_from_metadata(meta):
    if not meta:
        return None
    if isinstance(meta, dict):
        val = meta.get("article_id")
        return str(val) if val is not None else None
    if isinstance(meta, list):
        for item in meta:
            key = _field(item, "key")
            if key == "article_id":
                val = _field(item, "string_value")
                if val is None:
                    val = _field(item, "stringValue")
                if val is None:
                    val = _field(item, "numeric_value")
                if val is not None:
                    return str(val)
    return None


def _collect_citation_ids(annotations, hits, seen):
    for ann in annotations or []:
        if _field(ann, "type") != "file_citation":
            continue
        aid = _article_id_from_metadata(_field(ann, "custom_metadata"))
        if not aid:
            for key in ("file_name", "source", "document_uri"):
                val = _field(ann, key) or ""
                m = re.search(rf"hc-({CUSTOM_ID_PATTERN}|\d+)-", str(val))
                if m:
                    aid = m[1]
                    break
        aid_str = str(aid or "unknown")
        if aid_str not in seen:
            seen.add(aid_str)
            hits.append(aid_str)


def extract_retrieved_ids(interaction):
    hits = []
    seen = set()
    for step in _field(interaction, "steps", []) or []:
        if _field(step, "type") != "model_output":
            continue
        for block in _field(step, "content", []) or []:
            _collect_citation_ids(_field(block, "annotations"), hits, seen)
    return hits


def _build_steps(question, history):
    steps = [
        {
            "type": "model_output" if msg["role"] == "assistant" else "user_input",
            "content": [{"type": "text", "text": msg["content"]}],
        }
        for msg in history
    ]
    steps.append(
        {"type": "user_input", "content": [{"type": "text", "text": question}]}
    )
    return steps


def _file_search_tool(store, metadata_filter=None):
    return {
        "type": "file_search",
        "file_search_store_names": [store],
        "top_k": 5,
        **({"metadata_filter": metadata_filter} if metadata_filter else {}),
    }


def request(
    client,
    model,
    store,
    question,
    history,
    system_instruction=None,
    metadata_filter=None,
):
    start = time.perf_counter()
    result = client.interactions.create(
        model=model,
        system_instruction=system_instruction or PROMPT,
        input=_build_steps(question, history),
        store=False,
        generation_config={"thinking_level": get_thinking_level(model)},
        timeout=REQUEST_TIMEOUT_SECONDS,
        tools=[_file_search_tool(store, metadata_filter)],
    )
    if _field(result, "status") != "completed":
        raise RuntimeError("Response incomplete")
    hits = extract_retrieved_ids(result)
    usage = _field(result, "usage")
    tokens = _field(usage, "total_tokens") if usage is not None else None
    return {
        "answer": _field(result, "output_text") or "",
        "retrieved_ids": hits,
        "latency_ms": round((time.perf_counter() - start) * 1000),
        "tokens": tokens,
    }


def stream_request(
    client,
    model,
    store,
    question,
    history,
    system_instruction=None,
    metadata_filter=None,
):
    """Stream Gemini file_search interaction events, emitting status, text deltas, and final metadata."""
    start = time.perf_counter()
    stream = client.interactions.create(
        model=model,
        system_instruction=system_instruction or PROMPT,
        input=_build_steps(question, history),
        store=False,
        stream=True,
        generation_config={"thinking_level": get_thinking_level(model)},
        timeout=REQUEST_TIMEOUT_SECONDS,
        tools=[_file_search_tool(store, metadata_filter)],
    )
    parts, hits, seen = [], [], set()
    completed = False
    writing = False
    tokens = None
    for event in stream:
        et = _field(event, "event_type")
        if et == "step.delta":
            delta = _field(event, "delta")
            dt = _field(delta, "type")
            if dt == "file_search_call":
                yield ("status", "searching")
            elif dt == "text_annotation_delta":
                _collect_citation_ids(_field(delta, "annotations"), hits, seen)
            elif dt == "text":
                chunk = _field(delta, "text") or ""
                if chunk:
                    if not writing:
                        writing = True
                        yield ("status", "writing")
                    parts.append(chunk)
                    yield ("delta", chunk)
        elif et == "error":
            raise RuntimeError("Stream error")
        elif et == "interaction.completed":
            interaction = _field(event, "interaction")
            if _field(interaction, "status") != "completed":
                raise RuntimeError("Response incomplete")
            usage = _field(interaction, "usage")
            tokens = _field(usage, "total_tokens") if usage is not None else None
            completed = True
    if not completed:
        raise RuntimeError("Response incomplete")
    yield (
        "result",
        {
            "answer": "".join(parts),
            "retrieved_ids": hits,
            "latency_ms": round((time.perf_counter() - start) * 1000),
            "tokens": tokens,
        },
    )


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--live",
        action="store_true",
        help="Send test prompts to Gemini Interactions API, incurs usage",
    )
    mode.add_argument(
        "--replay", type=Path, help="JSONL with id, answer, retrieved_ids"
    )
    parser.add_argument("--suite", choices=["smoke", "full"], default="smoke")
    parser.add_argument("--repeat", type=int, choices=range(1, 6), default=1)
    args = parser.parse_args()
    sources = catalog()
    cases = [c for c in CASES if args.suite == "full" or c["smoke"]]
    if args.live:
        model = get_model()
        store = get_store_name()
        if not store and Path("runs/store.txt").exists():
            store = Path("runs/store.txt").read_text().strip()
        if not (store and model and get_api_key()):
            parser.error("Set GEMINI_API_KEY, GEMINI_MODEL and FILE_SEARCH_STORE_NAME")
        client = connect()
    else:
        if args.repeat != 1:
            parser.error("Replay one recorded round at a time")
        model = "offline-replay"
        recorded = {
            s["id"]: s
            for s in (
                json.loads(l) for l in args.replay.read_text().splitlines() if l.strip()
            )
        }
    now = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    out = Path("runs") / now
    out.mkdir(parents=True)
    results = []
    for trial in range(args.repeat):
        history = {}
        with (out / f"round{trial + 1}.jsonl").open("w", encoding="utf8") as output:
            for case in cases:
                key = case["id"]
                try:
                    context = history[case["after"]] if case["after"] else []
                    if args.live:
                        row = request(client, model, store, case["question"], context)
                    else:
                        row = {k: recorded[key][k] for k in ["answer", "retrieved_ids"]}
                    assessment = grade(
                        case, row["answer"], row["retrieved_ids"], sources
                    )
                    history[key] = context + [
                        {"role": "user", "content": case["question"]},
                        {"role": "assistant", "content": row["answer"]},
                    ]
                except Exception as exc:  # noqa: BLE001 - record each failed case and finish the suite
                    http_status, api_code = error_details(exc)
                    row = {
                        "answer": "",
                        "retrieved_ids": [],
                        "http_status": http_status,
                        "api_code": api_code,
                    }
                    assessment = {
                        "checks_pass": False,
                        "issues": ["error:" + type(exc).__name__],
                        "hit_at_5": False if case["expected_any_id"] else None,
                    }
                row.update(
                    id=key,
                    question=case["question"],
                    round=trial + 1,
                    review=case["review"],
                    **assessment,
                )
                print(
                    key,
                    "PASS" if row["checks_pass"] else "CHECK",
                    row["issues"],
                    row.get("api_code") or row.get("http_status") or "",
                    flush=True,
                )
                output.write(json.dumps(row, ensure_ascii=False) + "\n")
                output.flush()
                results.append(row)
    hits = [r["hit_at_5"] for r in results if r["hit_at_5"] is not None]
    checks = sum(r["checks_pass"] for r in results)
    report = {
        "mode": "live" if args.live else "replay",
        "suite": args.suite,
        "model": model,
        "prompt_sha256": hashlib.sha256(PROMPT.encode()).hexdigest(),
        "total": len(results),
        "checks_pass": checks,
        "hit_at_5_count": sum(hits),
        "retrieval_cases": len(hits),
        "errors": sum(
            any(s.startswith("error:") for s in r["issues"]) for r in results
        ),
        "tokens": sum(r.get("tokens") or 0 for r in results) if args.live else None,
    }
    (out / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
    print(out, report)
    return int(checks != len(results))


if __name__ == "__main__":
    raise SystemExit(main())

"""Web server for the OptiCare AI customer-support & knowledge-management workspace."""

import csv
import json
import os
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import baseline
import evaluate
import knowledge
from sync_store import (
    REQUEST_TIMEOUT_SECONDS,
    connect,
    error_details,
    get_api_key,
    get_model,
    get_store_name,
    get_thinking_level,
)

ROOT = Path(__file__).resolve().parent
DATA_ROOT = ROOT / "data"
DATA_DIR = DATA_ROOT / "en-us"
RUNS_DIR = ROOT / "runs"
STATIC_DIR = ROOT / "static"
MODEL_OPTIONS = [
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash-lite",
    "gemini-4-hydrogen",
]

_BM25_CACHE: dict[str, object] = {"sig": None, "rank": None}
_CATALOG_CACHE: dict[str, object] = {"sig": None, "records": {}}
_CLIENT_CACHE: dict[str, object] = {"key": None, "connect_fn": None, "client": None}


def load_local_env(path: Path | None = None) -> None:
    """Populate os.environ from .env without overriding existing environment variables."""
    env_path = path or (ROOT / ".env")
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if not key:
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        os.environ.setdefault(key, value)


def load_catalog_records(base: Path | None = None) -> dict[str, dict]:
    root = base or ROOT
    path = root / "data" / "catalog.csv"
    if not path.exists():
        path = root / "resources" / "catalog-en-us.csv"
    if not path.exists():
        return {}
    sig = None
    if base is None:
        st = path.stat()
        sig = (str(path), st.st_mtime_ns, st.st_size)
        if _CATALOG_CACHE["sig"] == sig:
            return _CATALOG_CACHE["records"]
    records: dict[str, dict] = {}
    with path.open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if row.get("locale") != "en-us":
                continue
            aid = str(row["article_id"])
            title = row.get("title", "")
            if title.startswith("'") and len(title) > 1 and title[1] in "=+-@":
                title = title[1:]
            records[aid] = {
                "article_id": aid,
                "title": title,
                "url": row.get("url", ""),
                "edited_at": row.get("edited_at", ""),
                "prepared_chunks": int(row.get("prepared_chunks") or 0),
                "has_local": (root / "data" / "en-us" / f"{aid}.md").is_file(),
                "source_type": "helpcenter",
            }
    if base is None and sig is not None:
        _CATALOG_CACHE["sig"] = sig
        _CATALOG_CACHE["records"] = records
    return records


def load_all_knowledge_records() -> dict[str, dict]:
    records = dict(load_catalog_records())
    for item in knowledge.load_custom_sources(DATA_ROOT):
        records[item["id"]] = {
            "article_id": item["id"],
            "title": item["title"],
            "url": item.get("url", ""),
            "edited_at": item.get("created_at", ""),
            "prepared_chunks": int(item.get("prepared_chunks") or 0),
            "has_local": True,
            "source_type": item.get("source_type", "custom"),
        }
    return records


def get_client():
    key = get_api_key()
    if (
        _CLIENT_CACHE["client"] is None
        or _CLIENT_CACHE["key"] != key
        or _CLIENT_CACHE["connect_fn"] is not connect
    ):
        _CLIENT_CACHE["client"] = connect()
        _CLIENT_CACHE["key"] = key
        _CLIENT_CACHE["connect_fn"] = connect
    return _CLIENT_CACHE["client"]


def get_bm25_rank():
    base_files = sorted(DATA_DIR.glob("*.md")) if DATA_DIR.is_dir() else []
    custom_dir = DATA_ROOT / "custom"
    custom_files = sorted(custom_dir.glob("*.md")) if custom_dir.is_dir() else []
    all_files = base_files + custom_files
    if not all_files:
        return None
    sig = (
        str(DATA_DIR),
        str(custom_dir),
        len(base_files),
        tuple((p.name, p.stat().st_mtime_ns, p.stat().st_size) for p in custom_files),
    )
    if _BM25_CACHE["sig"] != sig or _BM25_CACHE["rank"] is None:
        paths = {p.stem: p for p in all_files}
        _BM25_CACHE["rank"] = baseline.index(paths)
        _BM25_CACHE["sig"] = sig
    return _BM25_CACHE["rank"]


def read_article_preview(article_id: str, max_chars: int = 6000) -> dict | None:
    if re.fullmatch(r"c_[0-9a-f]{10}", article_id):
        return knowledge.read_custom_preview(
            article_id, max_chars=max_chars, data_root=DATA_ROOT
        )
    if not re.fullmatch(r"[0-9]+", article_id):
        raise HTTPException(status_code=400, detail="Invalid article ID")
    records = load_catalog_records()
    meta = records.get(article_id)
    md_path = DATA_DIR / f"{article_id}.md"
    if not meta and not md_path.is_file():
        return None
    content = ""
    truncated = False
    if md_path.is_file():
        raw = md_path.read_text(encoding="utf8")
        if len(raw) > max_chars:
            content = raw[:max_chars].rstrip() + "\n\n... [truncated]"
            truncated = True
        else:
            content = raw
    return {
        "article_id": article_id,
        "title": (meta or {}).get("title") or f"Article {article_id}",
        "url": (meta or {}).get("url") or f"{evaluate.PREFIX}{article_id}",
        "edited_at": (meta or {}).get("edited_at", ""),
        "prepared_chunks": (meta or {}).get("prepared_chunks", 0),
        "has_local": md_path.is_file(),
        "content": content,
        "truncated": truncated,
    }


def _latest_eval_summary() -> dict | None:
    if not RUNS_DIR.is_dir():
        return None
    fallback = None
    for path in sorted(RUNS_DIR.glob("*/summary.json"), reverse=True):
        try:
            data = json.loads(path.read_text(encoding="utf8"))
        except Exception:
            continue
        if data.get("mode") == "live":
            return data
        if fallback is None:
            fallback = data
    return fallback


def _resolve_store_name() -> str:
    store_name = get_store_name()
    store_file = RUNS_DIR / "store.txt"
    if not store_name and store_file.is_file():
        store_name = store_file.read_text(encoding="utf8").strip()
    return store_name


def resolve_runtime_status() -> dict:
    has_api_key = bool(get_api_key())
    model = get_model()
    store_name = _resolve_store_name()
    catalog_records = load_catalog_records()
    custom_sources = knowledge.load_custom_sources(DATA_ROOT)
    local_articles = len(list(DATA_DIR.glob("*.md"))) if DATA_DIR.is_dir() else 0
    total_local_docs = local_articles + len(custom_sources)

    available_modes: list[str] = []
    if has_api_key and store_name:
        available_modes.append("file_search_store")
    if has_api_key and total_local_docs > 0:
        available_modes.append("local_bm25_gemini")

    available_models = list(MODEL_OPTIONS)
    if model and model not in available_models:
        available_models.insert(0, model)

    active_mode = available_modes[0] if available_modes else "unconfigured"
    assistant = knowledge.load_assistant_config(DATA_ROOT)
    return {
        "has_api_key": has_api_key,
        "has_store": bool(store_name and has_api_key),
        "model": model,
        "available_models": available_models,
        "store_name": store_name,
        "corpus": os.getenv("CORPUS", "full"),
        "catalog_count": len(catalog_records),
        "local_articles": local_articles,
        "custom_count": len(custom_sources),
        "available_modes": available_modes,
        "active_mode": active_mode,
        "assistant": assistant,
        "assistant_is_custom": knowledge.has_custom_assistant_config(DATA_ROOT),
        "latest_eval": _latest_eval_summary(),
    }


def build_web_system_instruction(assistant: dict[str, str]) -> str:
    return (
        f"You are {assistant['name']} ({assistant['tagline']}).\n"
        f"Assistant role & scope: {assistant['description']}\n\n"
        "Follow these strict grounding & response rules:\n"
        "• Language: Reply in the exact same language as the customer's latest question "
        "(English for English questions, Vietnamese for Vietnamese questions) unless asked otherwise.\n"
        "• Tone: warm, helpful, factual, concise.\n"
        "• Only answer using the retrieved/uploaded docs (OptiSigns Help Center & user-added knowledge sources).\n"
        "• Max 5 bullet points; else link to the doc.\n"
        '• Cite up to 3 plain-text "Article URL:" lines at the end (only for retrieved docs that actually have a URL).'
    )


def _article_path(aid: str) -> Path:
    if aid.startswith("c_"):
        return DATA_ROOT / "custom" / f"{aid}.md"
    return DATA_DIR / f"{aid}.md"


def request_local_bm25(
    client,
    model: str,
    question: str,
    history: list[dict[str, str]],
    catalog_records: dict[str, dict],
    system_instruction: str | None = None,
) -> dict:
    start = time.perf_counter()
    rank = get_bm25_rank()
    if rank is None:
        raise RuntimeError(
            "Local knowledge base is missing. Run `python main.py --corpus full` or upload a source first."
        )

    last_user = next(
        (m["content"] for m in reversed(history) if m.get("role") == "user"), ""
    )
    search_query = f"{last_user} {question}".strip() if last_user else question
    retrieved_ids = rank(search_query)

    doc_blocks: list[str] = []
    for aid in retrieved_ids:
        md_path = _article_path(aid)
        if not md_path.is_file():
            continue
        text = md_path.read_text(encoding="utf8").strip()
        if len(text) > 3500:
            text = text[:3500].rstrip() + "\n..."
        doc_blocks.append(f'<article id="{aid}">\n{text}\n</article>')

    if doc_blocks:
        docs_section = "\n\n".join(doc_blocks)
        user_payload = (
            "Use ONLY the retrieved knowledge base documents below to answer the user. "
            "If the documents do not answer the question, state your scope/limitations politely without inventing facts or URLs. "
            "Format citations strictly as up to 3 plain-text lines at the end starting with 'Article URL: <exact URL>' "
            "(do not put any URLs or Markdown links like [text](https://...) inside bullet points or prose).\n\n"
            f"<retrieved_docs>\n{docs_section}\n</retrieved_docs>\n\n"
            f"Customer question: {question}"
        )
    else:
        user_payload = (
            "No matching knowledge base articles were retrieved for this question. "
            "Follow your instructions strictly: do not invent facts or Article URLs.\n\n"
            f"Customer question: {question}"
        )

    steps = []
    for msg in history[-8:]:
        step_type = "model_output" if msg["role"] == "assistant" else "user_input"
        steps.append(
            {
                "type": step_type,
                "content": [{"type": "text", "text": msg["content"]}],
            }
        )
    steps.append(
        {"type": "user_input", "content": [{"type": "text", "text": user_payload}]}
    )

    result = client.interactions.create(
        model=model,
        system_instruction=system_instruction or evaluate.PROMPT,
        input=steps,
        store=False,
        generation_config={"thinking_level": get_thinking_level(model)},
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    if getattr(result, "status", None) != "completed":
        raise RuntimeError("Response incomplete")
    usage = getattr(result, "usage", None)
    tokens = getattr(usage, "total_tokens", None) if usage is not None else None
    return {
        "answer": getattr(result, "output_text", None) or "",
        "retrieved_ids": retrieved_ids,
        "latency_ms": round((time.perf_counter() - start) * 1000),
        "tokens": tokens,
    }


def inspect_reply(
    answer: str, retrieved_ids: list[str], catalog_records: dict[str, dict]
) -> dict:
    sources = {aid: rec["url"] for aid, rec in catalog_records.items()}
    custom_by_url = {
        rec["url"]: aid
        for aid, rec in catalog_records.items()
        if str(aid).startswith("c_") and rec.get("url")
    }
    lines = [line.strip() for line in answer.splitlines() if line.strip()]
    refs = [line for line in lines if line.startswith("Article URL:")]
    content = "\n".join(line for line in lines if line not in refs)
    bullet_count = len(evaluate.BULLET.findall(content))

    issues: list[str] = []
    if not content.strip():
        issues.append("empty")
    if bullet_count > 5:
        issues.append("too_many_steps")
    if len(refs) > 3:
        issues.append("too_many_sources")
    if evaluate.URL.search(content):
        issues.append("url_outside_source_line")

    cited: list[str] = []
    citations: list[dict] = []
    retrieved_set = set(retrieved_ids)

    for ref in refs:
        raw = ref.removeprefix("Article URL:").strip()
        m = re.fullmatch(re.escape(evaluate.PREFIX) + r"(\d+)(?:-[^\s]+)?", raw)
        if m and m[1] in sources and raw in (sources[m[1]], evaluate.PREFIX + m[1]):
            aid = m[1]
            valid = True
        elif raw in custom_by_url:
            aid = custom_by_url[raw]
            valid = True
        else:
            aid = m[1] if m else None
            valid = False

        if not valid:
            issues.append("unknown_url")
            citations.append(
                {
                    "article_id": aid,
                    "title": raw,
                    "url": raw,
                    "valid": False,
                    "in_retrieved": False,
                }
            )
            continue

        cited.append(aid)
        rec = catalog_records.get(aid, {})
        citations.append(
            {
                "article_id": aid,
                "title": rec.get("title") or f"Article {aid}",
                "url": rec.get("url") or raw,
                "valid": True,
                "in_retrieved": aid in retrieved_set,
            }
        )

    if len(cited) != len(set(cited)):
        issues.append("duplicate_source")
    if set(cited) - retrieved_set:
        issues.append("citation_not_retrieved")

    cited_set = set(cited)
    retrieved_docs = []
    for aid in retrieved_ids:
        rec = catalog_records.get(aid, {})
        retrieved_docs.append(
            {
                "article_id": aid,
                "title": rec.get("title") or f"Article {aid}",
                "url": rec.get("url") or ("" if str(aid).startswith("c_") else f"{evaluate.PREFIX}{aid}"),
                "cited": aid in cited_set,
                "has_local": bool(rec.get("has_local")),
                "source_type": rec.get("source_type", "helpcenter"),
            }
        )

    return {
        "guardrails": {
            "passed": not issues,
            "bullet_count": bullet_count,
            "citation_count": len(refs),
            "issues": issues,
        },
        "citations": citations,
        "retrieved_docs": retrieved_docs,
    }


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=12000)


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    history: list[ChatTurn] = Field(default_factory=list, max_length=20)
    mode: Literal["auto", "file_search_store", "local_bm25_gemini"] = "auto"
    model: str | None = Field(default=None, max_length=64)


class AssistantUpdateRequest(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    tagline: str | None = Field(default=None, max_length=140)
    description: str | None = Field(default=None, max_length=500)
    greeting: str | None = Field(default=None, max_length=300)
    reset: bool = False


class UrlsIngestRequest(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=10)
    sync_to_store: bool = False


class TextIngestRequest(BaseModel):
    title: str = Field(min_length=1, max_length=180)
    content: str = Field(min_length=1, max_length=150000)
    url: str = Field(default="", max_length=1000)
    source_type: Literal["file", "text"] = "text"
    sync_to_store: bool = False


@asynccontextmanager
async def lifespan(_app: FastAPI):
    load_local_env()
    yield


app = FastAPI(
    title="OptiCare AI — Customer Support & Knowledge Workspace",
    version="2.0.0",
    lifespan=lifespan,
)


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/api/status")
def api_status():
    return resolve_runtime_status()


@app.get("/api/assistant")
def api_get_assistant():
    return {
        **knowledge.load_assistant_config(DATA_ROOT),
        "is_custom": knowledge.has_custom_assistant_config(DATA_ROOT),
    }


@app.put("/api/assistant")
def api_update_assistant(payload: AssistantUpdateRequest):
    if payload.reset:
        data = knowledge.reset_assistant_config(DATA_ROOT)
    else:
        updates = {
            k: v
            for k, v in payload.model_dump(exclude={"reset"}).items()
            if v is not None
        }
        data = knowledge.save_assistant_config(updates, DATA_ROOT)
    return {
        **data,
        "is_custom": knowledge.has_custom_assistant_config(DATA_ROOT),
    }


@app.get("/api/knowledge/custom")
def api_list_custom_knowledge():
    store_name = _resolve_store_name()
    return {
        "items": knowledge.load_custom_sources(DATA_ROOT),
        "has_store": bool(store_name and get_api_key()),
    }


@app.post("/api/knowledge/urls")
def api_ingest_urls(payload: UrlsIngestRequest):
    store_name = _resolve_store_name()
    can_sync = bool(payload.sync_to_store and store_name and get_api_key())
    client = get_client() if can_sync else None

    results = []
    added_count = 0
    for raw_url in payload.urls:
        url = raw_url.strip()
        if not url:
            continue
        try:
            record = knowledge.add_custom_url(url, data_root=DATA_ROOT)
            if can_sync and client is not None:
                try:
                    record = knowledge.sync_custom_source_to_store(
                        record["id"], client, store_name, data_root=DATA_ROOT
                    )
                except Exception as sync_exc:
                    record["sync_warning"] = str(sync_exc)
            added_count += 1
            results.append({"url": url, "ok": True, "item": record})
        except Exception as exc:
            results.append({"url": url, "ok": False, "error": str(exc)})

    if not results:
        raise HTTPException(status_code=400, detail="Vui lòng nhập ít nhất 1 URL hợp lệ.")
    return {"added_count": added_count, "results": results}


@app.post("/api/knowledge/text")
def api_ingest_text(payload: TextIngestRequest):
    try:
        record = knowledge.add_custom_text(
            title=payload.title,
            content=payload.content,
            url=payload.url,
            source_type=payload.source_type,
            data_root=DATA_ROOT,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    store_name = _resolve_store_name()
    if payload.sync_to_store and store_name and get_api_key():
        try:
            record = knowledge.sync_custom_source_to_store(
                record["id"], get_client(), store_name, data_root=DATA_ROOT
            )
        except Exception as sync_exc:
            record["sync_warning"] = str(sync_exc)
    return {"item": record}


@app.get("/api/knowledge/custom/{source_id}")
def api_get_custom_knowledge(source_id: str):
    preview = knowledge.read_custom_preview(source_id, data_root=DATA_ROOT)
    if preview is None:
        raise HTTPException(status_code=404, detail="Custom source not found")
    return preview


@app.post("/api/knowledge/custom/{source_id}/sync")
def api_sync_custom_knowledge(source_id: str):
    if not get_api_key():
        raise HTTPException(
            status_code=503,
            detail="GEMINI_API_KEY chưa được cấu hình trên máy chủ.",
        )
    store_name = _resolve_store_name()
    if not store_name:
        raise HTTPException(
            status_code=400,
            detail="Chưa có FILE_SEARCH_STORE_NAME để đồng bộ.",
        )
    try:
        item = knowledge.sync_custom_source_to_store(
            source_id, get_client(), store_name, data_root=DATA_ROOT
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        http_status, api_code = error_details(exc)
        raise HTTPException(
            status_code=http_status if isinstance(http_status, int) else 502,
            detail=f"Không thể đồng bộ lên File Search Store ({type(exc).__name__} {api_code or ''}).".strip(),
        ) from exc
    return {"item": item}


@app.delete("/api/knowledge/custom/{source_id}")
def api_delete_custom_knowledge(source_id: str):
    store_name = _resolve_store_name()
    client = get_client() if (store_name and get_api_key()) else None
    deleted = knowledge.delete_custom_source(
        source_id, client=client, store_name=store_name, data_root=DATA_ROOT
    )
    if not deleted:
        raise HTTPException(status_code=404, detail="Custom source not found")
    return {"deleted": True, "id": source_id}


@app.get("/api/articles")
def api_articles(
    q: str = Query(default="", max_length=200),
    limit: int = Query(default=25, ge=1, le=100),
):
    records = load_catalog_records()
    query = q.strip()
    if not query:
        items = list(records.values())[:limit]
        return {"total": len(records), "items": items}

    ordered_ids: list[str] = []
    seen: set[str] = set()
    q_lower = query.lower()

    if query in records:
        ordered_ids.append(query)
        seen.add(query)

    for aid, rec in records.items():
        if aid in seen:
            continue
        if q_lower in rec["title"].lower() or q_lower in aid:
            ordered_ids.append(aid)
            seen.add(aid)

    rank = get_bm25_rank()
    if rank is not None:
        for aid in rank(query):
            if aid in records and aid not in seen:
                ordered_ids.append(aid)
                seen.add(aid)

    items = [records[aid] for aid in ordered_ids[:limit]]
    return {"total": len(ordered_ids), "items": items}


@app.get("/api/articles/{article_id}")
def api_article_detail(article_id: str):
    preview = read_article_preview(article_id)
    if preview is None:
        raise HTTPException(status_code=404, detail="Article not found")
    return preview


@app.post("/api/chat")
def api_chat(payload: ChatRequest):
    question = payload.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty")

    status = resolve_runtime_status()
    if not status["has_api_key"]:
        raise HTTPException(
            status_code=503,
            detail="GEMINI_API_KEY is not configured on the server. Add GEMINI_API_KEY to .env or export it in your terminal, then retry.",
        )

    chosen_mode = (
        status["active_mode"] if payload.mode == "auto" else payload.mode
    )
    if chosen_mode not in status["available_modes"]:
        if chosen_mode == "file_search_store":
            raise HTTPException(
                status_code=400,
                detail="File Search Store is not configured yet. Run `python live.py create` and `python live.py upload`, or switch to Local BM25 + Gemini mode.",
            )
        raise HTTPException(
            status_code=400,
            detail="Local knowledge base is missing. Run `python main.py --corpus full` or add custom knowledge first.",
        )

    chosen_model = (payload.model or "").strip() or status["model"]
    if chosen_model not in status["available_models"]:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported model '{chosen_model}'.",
        )

    history = [turn.model_dump() for turn in payload.history[-8:]]
    all_records = load_all_knowledge_records()
    system_instruction = build_web_system_instruction(status["assistant"])

    try:
        client = get_client()
        if chosen_mode == "file_search_store":
            result = evaluate.request(
                client,
                chosen_model,
                status["store_name"],
                question,
                history,
                system_instruction=system_instruction,
            )
        else:
            result = request_local_bm25(
                client,
                chosen_model,
                question,
                history,
                all_records,
                system_instruction=system_instruction,
            )
    except Exception as exc:
        http_status, api_code = error_details(exc)
        mapped_status = (
            http_status
            if isinstance(http_status, int) and 400 <= http_status < 600
            else 502
        )
        detail = f"Gemini API error ({type(exc).__name__}"
        if api_code:
            detail += f": {api_code}"
        detail += "). Check GEMINI_API_KEY, GEMINI_MODEL, quota, or File Search Store."
        raise HTTPException(status_code=mapped_status, detail=detail) from exc

    inspection = inspect_reply(
        result["answer"], result["retrieved_ids"], all_records
    )
    return {
        "answer": result["answer"],
        "retrieved_ids": result["retrieved_ids"],
        "latency_ms": result["latency_ms"],
        "tokens": result["tokens"],
        "model": chosen_model,
        "mode": chosen_mode,
        **inspection,
    }


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")


if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app:app",
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8000")),
        reload=os.getenv("RELOAD", "1") == "1",
    )

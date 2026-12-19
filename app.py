"""Máy chủ web FastAPI cho không gian làm việc CSKH & Kho kiến thức OptiBot."""

import json
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

import httpx
import urllib3
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from google.genai.errors import APIError
from pydantic import BaseModel, Field

from assistant import guardrails, prompts, rag
import evaluate
from kb import catalog, knowledge
from kb.sync_store import connect, get_api_key, get_model
from web import conversations
from web.web_security import (
    WebLimits,
    chat_locked,
    chat_role,
    require_admin,
    workspace_role,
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
CUSTOM_NOT_FOUND = "Custom source not found"
ARTICLE_NOT_FOUND = "Article not found"

_CLIENT_CACHE: dict[str, object] = {"key": None, "connect_fn": None, "client": None}

# Tái xuất các hàm/biểu tượng giữ tương thích ngược với bộ test và script gọi từ module app.
build_web_system_instruction = prompts.build_web_system_instruction
inspect_reply = guardrails.inspect_reply


def load_local_env(path: Path | None = None) -> None:
    catalog.load_local_env(path, root=ROOT)


def load_catalog_records(base: Path | None = None) -> dict[str, dict]:
    return catalog.load_catalog_records(base, root=ROOT)


def load_all_knowledge_records() -> dict[str, dict]:
    return catalog.load_all_knowledge_records(data_root=DATA_ROOT, root=ROOT)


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


def get_bm25_rank(include_custom: bool = False):
    return catalog.get_bm25_rank(
        data_dir=DATA_DIR, data_root=DATA_ROOT, include_custom=include_custom
    )


def request_local_bm25(
    client,
    model: str,
    question: str,
    history: list[dict[str, str]],
    *,
    ranked_ids: list[str] | None = None,
    system_instruction: str | None = None,
    include_custom: bool = False,
    lang: str | None = None,
) -> dict:
    return rag.request_local_bm25(
        client,
        model,
        question,
        history,
        data_dir=DATA_DIR,
        data_root=DATA_ROOT,
        rank_fn=get_bm25_rank,
        ranked_ids=ranked_ids,
        system_instruction=system_instruction,
        include_custom=include_custom,
        lang=lang,
        default_assistant=knowledge.DEFAULT_ASSISTANT,
    )


def _store_context() -> tuple[str, bool]:
    store_name = catalog.resolve_store_name(RUNS_DIR)
    return store_name, bool(store_name and get_api_key())


def _assistant_payload(data: dict[str, str] | None = None) -> dict:
    profile = data if data is not None else knowledge.load_assistant_config(DATA_ROOT)
    return {**profile, "is_custom": knowledge.has_custom_assistant_config(DATA_ROOT)}


def _records_for(include_custom: bool) -> dict[str, dict]:
    return load_all_knowledge_records() if include_custom else load_catalog_records()


def resolve_runtime_status(include_custom: bool = False) -> dict:
    """Tổng hợp trạng thái cấu hình (API key, Store, danh mục, model và hồ sơ trợ lý)."""
    has_api_key = bool(get_api_key())
    model = get_model()
    store_name, _ = _store_context()
    catalog_records = load_catalog_records()
    custom_sources = knowledge.load_custom_sources(DATA_ROOT) if include_custom else []
    local_articles = sum(1 for r in catalog_records.values() if r["has_local"])
    total_local_docs = local_articles + len(custom_sources)

    available_modes: list[str] = []
    if has_api_key and store_name:
        available_modes.append("file_search_store")
    if has_api_key and total_local_docs > 0:
        available_modes.append("local_bm25_gemini")
    active_mode = available_modes[0] if available_modes else "unconfigured"

    available_models = list(MODEL_OPTIONS)
    if model and model not in available_models:
        available_models.insert(0, model)

    return {
        "has_api_key": has_api_key,
        "has_store": bool(store_name),
        "store_name": store_name,
        "model": model,
        "available_models": available_models,
        "local_articles": local_articles,
        "catalog_count": len(catalog_records),
        "custom_count": len(custom_sources),
        "available_modes": available_modes,
        "active_mode": active_mode,
        "assistant": knowledge.load_assistant_config(DATA_ROOT),
        "assistant_is_custom": knowledge.has_custom_assistant_config(DATA_ROOT),
    }


# --- Schema dữ liệu đầu vào (Pydantic) ---
class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=12000)


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    history: list[ChatTurn] = Field(default_factory=list, max_length=20)
    session_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    version: int | None = Field(default=None, ge=0)
    mode: Literal["auto", "file_search_store", "local_bm25_gemini"] = "auto"
    model: str | None = Field(default=None, max_length=120)
    lang: Literal["vi", "en"] | None = None


class AssistantUpdateRequest(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    tagline: str | None = Field(default=None, max_length=140)
    description: str | None = Field(default=None, max_length=500)
    greeting: str | None = Field(default=None, max_length=300)
    reset: bool = False


class UrlsIngestRequest(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=20)
    sync_to_store: bool = False


class TextIngestRequest(BaseModel):
    title: str = Field(min_length=1, max_length=180)
    content: str = Field(min_length=1, max_length=120_000)
    url: str = Field(default="", max_length=2048)
    source_type: Literal["file", "text"] = "text"
    sync_to_store: bool = False


class FeedbackRequest(BaseModel):
    message_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    feedback: Literal["resolved", "unresolved"]


@asynccontextmanager
async def lifespan(_app: FastAPI):
    load_local_env()
    yield


app = FastAPI(
    title="OptiBot — Customer Support & Knowledge Workspace",
    version="2.0.0",
    lifespan=lifespan,
)
app.add_middleware(WebLimits)


# --- Endpoint trạng thái, hồ sơ trợ lý & quản lý nguồn kiến thức tự nạp ---
@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/api/status")
def api_status(role: str = Depends(workspace_role)):
    status = resolve_runtime_status(include_custom=role != "guest")
    status.pop("store_name")
    if role == "admin":
        status["latest_eval"] = catalog.latest_eval_summary(RUNS_DIR)
    return {
        **status,
        "role": role,
        "chat_locked": chat_locked(),
        "retention_days": conversations.retention_days(),
    }


@app.get("/api/assistant")
def api_get_assistant():
    return _assistant_payload()


@app.put("/api/assistant", dependencies=[Depends(require_admin)])
def api_update_assistant(payload: AssistantUpdateRequest):
    if payload.reset:
        data = knowledge.reset_assistant_config(DATA_ROOT)
    else:
        updates = payload.model_dump(exclude={"reset"}, exclude_none=True)
        data = knowledge.save_assistant_config(updates, DATA_ROOT)
    return _assistant_payload(data)


@app.get("/api/knowledge/custom", dependencies=[Depends(require_admin)])
def api_list_custom_knowledge():
    _, has_store = _store_context()
    return {"items": knowledge.load_custom_sources(DATA_ROOT), "has_store": has_store}


def _sync_after_ingest(record: dict, requested: bool) -> dict:
    if not requested:
        return record
    store_name, has_store = _store_context()
    if has_store:
        try:
            return knowledge.sync_custom_source_to_store(
                record["id"], get_client(), store_name, data_root=DATA_ROOT
            )
        except (APIError, httpx.HTTPError, OSError, RuntimeError, ValueError):
            return {
                **record,
                "sync_warning": "Store sync failed. Retry from the knowledge panel.",
            }
    return {**record, "sync_warning": "File Search Store is not configured."}


@app.post("/api/knowledge/urls", dependencies=[Depends(require_admin)])
def api_ingest_urls(payload: UrlsIngestRequest):
    results = []
    added_count = 0
    for raw_url in payload.urls:
        url = raw_url.strip()
        if not url:
            continue
        try:
            record = knowledge.add_custom_url(url, data_root=DATA_ROOT)
            record = _sync_after_ingest(record, payload.sync_to_store)
            added_count += 1
            results.append({"url": url, "ok": True, "item": record})
        except ValueError as exc:
            results.append({"url": url, "ok": False, "error": str(exc)})
        except (urllib3.exceptions.HTTPError, OSError, RuntimeError, LookupError):
            results.append(
                {"url": url, "ok": False, "error": "Không tải được tài liệu."}
            )
    if not results:
        raise HTTPException(
            status_code=400, detail="Vui lòng nhập ít nhất 1 URL hợp lệ."
        )
    return {"added_count": added_count, "results": results}


@app.post("/api/knowledge/text", dependencies=[Depends(require_admin)])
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
    return {"item": _sync_after_ingest(record, payload.sync_to_store)}


@app.get("/api/knowledge/custom/{source_id}", dependencies=[Depends(require_admin)])
def api_get_custom_knowledge(source_id: str):
    preview = knowledge.read_custom_preview(source_id, data_root=DATA_ROOT)
    if preview is None:
        raise HTTPException(status_code=404, detail=CUSTOM_NOT_FOUND)
    return preview


@app.post(
    "/api/knowledge/custom/{source_id}/sync", dependencies=[Depends(require_admin)]
)
def api_sync_custom_knowledge(source_id: str):
    if not get_api_key():
        raise HTTPException(
            status_code=503,
            detail="GEMINI_API_KEY chưa được cấu hình trên máy chủ.",
        )
    store_name, _ = _store_context()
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
        raise HTTPException(status_code=404, detail=CUSTOM_NOT_FOUND) from exc
    except Exception as exc:
        raise HTTPException(502, "Không thể đồng bộ lên File Search Store.") from exc
    return {"item": item}


@app.delete("/api/knowledge/custom/{source_id}", dependencies=[Depends(require_admin)])
def api_delete_custom_knowledge(source_id: str):
    store_name, has_store = _store_context()
    try:
        deleted = knowledge.delete_custom_source(
            source_id,
            client=get_client() if has_store else None,
            store_name=store_name,
            data_root=DATA_ROOT,
        )
    except ValueError as exc:
        raise HTTPException(
            409, "Hãy kiểm tra cấu hình kho đã đồng bộ trước khi xóa."
        ) from exc
    except Exception as exc:
        raise HTTPException(
            502, "Chưa xóa được tài liệu trên Store. Vui lòng thử lại."
        ) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail=CUSTOM_NOT_FOUND)
    return {"deleted": True, "id": source_id}


# --- Endpoint tra cứu danh mục bài viết & lịch sử hội thoại ---
@app.get("/api/articles")
def api_articles(
    q: str = Query(default="", max_length=200),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100_000),
):
    return catalog.search_articles(
        load_catalog_records(), get_bm25_rank(), query=q, limit=limit, offset=offset
    )


@app.get("/api/articles/{article_id}")
def api_article_detail(article_id: str, role: str = Depends(workspace_role)):
    if article_id.startswith("c_") and role == "guest":
        raise HTTPException(403, "Workspace access required")
    preview = catalog.read_article_preview(
        article_id, data_dir=DATA_DIR, data_root=DATA_ROOT, root=ROOT
    )
    if preview is None:
        raise HTTPException(status_code=404, detail=ARTICLE_NOT_FOUND)
    return preview


def chat_store(
    request: Request, response: Response, role: str = Depends(workspace_role)
):
    if role == "guest" and chat_locked():
        raise HTTPException(401, "Chat access required")
    owner = conversations.browser_owner(request, response, role)
    return conversations.ChatStore(DATA_ROOT, owner)


HistoryStore = Annotated[conversations.ChatStore, Depends(chat_store)]


@app.get("/api/conversations")
def list_conversations(store: HistoryStore, offset: int = Query(0, ge=0, le=1_000_000)):
    return store.recent(offset)


@app.get("/api/conversations/{session_id}")
def get_conversation(session_id: str, store: HistoryStore):
    return store.load(session_id)


@app.delete("/api/conversations/{session_id}")
def delete_conversation(session_id: str, store: HistoryStore):
    return store.delete(session_id)


@app.put("/api/conversations/{session_id}/feedback")
def record_feedback(session_id: str, payload: FeedbackRequest, store: HistoryStore):
    return store.feedback(session_id, payload.message_id, payload.feedback)


def stream_local_bm25(
    client,
    model: str,
    question: str,
    history: list[dict[str, str]],
    *,
    ranked_ids: list[str] | None = None,
    system_instruction: str | None = None,
    include_custom: bool = False,
    lang: str | None = None,
):
    return rag.stream_local_bm25(
        client,
        model,
        question,
        history,
        data_dir=DATA_DIR,
        data_root=DATA_ROOT,
        rank_fn=get_bm25_rank,
        ranked_ids=ranked_ids,
        system_instruction=system_instruction,
        include_custom=include_custom,
        lang=lang,
        default_assistant=knowledge.DEFAULT_ASSISTANT,
    )


def _sse(event: str, payload: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _sse_response(events, response: Response) -> StreamingResponse:
    stream = StreamingResponse(
        events,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
    for header, value in response.headers.raw:
        if header.lower() == b"set-cookie":
            stream.headers.append("set-cookie", value.decode("latin-1"))
    return stream


def _prepare_chat_turn(payload: ChatRequest, store: conversations.ChatStore):
    question = conversations.redact(payload.question.strip())
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty")
    version = 0
    if payload.session_id:
        context = store.load(payload.session_id, context_only=True)
        version = context["version"]
        if payload.version is not None and payload.version != version:
            raise HTTPException(409, conversations.STALE)
        history = context["messages"]
    else:
        history = [turn.model_dump() for turn in payload.history[-8:]]
    return question, version, history


@app.post("/api/chat")
def api_chat(payload: ChatRequest, store: HistoryStore, role: str = Depends(chat_role)):
    """Xử lý một lượt hỏi đáp bằng Hybrid RAG + Gemini và lưu vào SQLite."""
    question, version, history = _prepare_chat_turn(payload, store)
    include_custom = role != "guest"
    reply = rag.answer_from_knowledge(
        question=question,
        history=history,
        mode=payload.mode,
        model=payload.model,
        lang=payload.lang,
        role=role,
        status=resolve_runtime_status(include_custom),
        all_records=_records_for(include_custom),
        data_dir=DATA_DIR,
        data_root=DATA_ROOT,
        get_client_fn=get_client,
        rank_fn=get_bm25_rank,
        store_request_fn=evaluate.request,
        local_request_fn=request_local_bm25,
    )
    reply["answer"] = conversations.redact(reply["answer"])
    return store.append(payload.session_id, version, question, reply, {})


@app.post("/api/chat/stream")
def api_chat_stream(
    payload: ChatRequest,
    response: Response,
    store: HistoryStore,
    role: str = Depends(chat_role),
):
    """Stream trạng thái loading và từng dòng câu trả lời Hybrid RAG + Gemini qua SSE."""
    question, version, history = _prepare_chat_turn(payload, store)
    include_custom = role != "guest"
    rag_events = rag.stream_from_knowledge(
        question=question,
        history=history,
        mode=payload.mode,
        model=payload.model,
        lang=payload.lang,
        role=role,
        status=resolve_runtime_status(include_custom),
        all_records=_records_for(include_custom),
        data_dir=DATA_DIR,
        data_root=DATA_ROOT,
        get_client_fn=get_client,
        rank_fn=get_bm25_rank,
        store_stream_fn=evaluate.stream_request,
        local_stream_fn=stream_local_bm25,
        redact_fn=conversations.redact,
    )

    def sse_events():
        try:
            for kind, data in rag_events:
                if kind == "status":
                    yield _sse("status", {"phase": data})
                elif kind == "line":
                    yield _sse("delta", {"text": data})
                elif kind == "final":
                    data["answer"] = conversations.redact(data["answer"])
                    saved = store.append(payload.session_id, version, question, data, {})
                    yield _sse("done", saved)
        except HTTPException as exc:
            yield _sse("error", {"detail": exc.detail, "status_code": exc.status_code})
        except Exception:
            yield _sse(
                "error",
                {"detail": "Gemini request failed. Please retry later.", "status_code": 502},
            )

    return _sse_response(sse_events(), response)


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

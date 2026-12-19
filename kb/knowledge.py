"""Quản lý hồ sơ trợ lý tùy chỉnh, kho nguồn nội bộ (URL/tệp/văn bản) và đồng bộ lên File Search Store."""

import hashlib
import json
import re
import tempfile
import threading
from datetime import UTC, datetime
from functools import wraps
from pathlib import Path

from kb.ingest import pieces
from kb.sync_store import (
    build_md_header,
    error_details,
    format_preview,
    is_custom_id,
    upload_part,
)
from kb.web_fetch import (
    MAX_CONTENT_CHARS,
    clean_general_html,
    fetch_url_markdown,
    validate_public_url,
)

ROOT = Path(__file__).resolve().parent.parent
DATA_ROOT = ROOT / "data"

DEFAULT_ASSISTANT = {
    "name": "OptiBot",
    "tagline": "OptiSigns Support",
    "description": "Hướng dẫn nhanh OptiSigns & tài liệu nội bộ kèm nguồn trích dẫn.",
    "greeting": "Xin chào! Mình là OptiBot. Bạn cần hỗ trợ tính năng hay tài liệu OptiSigns nào?",
}

DEFAULT_ASSISTANT_BY_LANG = {
    "vi": DEFAULT_ASSISTANT,
    "en": {
        "name": "OptiBot",
        "tagline": "OptiSigns Support",
        "description": "Quick, accurate answers for OptiSigns guides and uploaded docs with citations.",
        "greeting": "Hi! I'm OptiBot. How can I help you with OptiSigns today?",
    },
}

# The web deployment uses one worker. Serialize read-modify-write operations and
# replace files atomically so readers never observe half-written JSON or Markdown.
_WRITE_LOCK = threading.Lock()


def _serialized(fn):
    @wraps(fn)
    def write(*args, **kwargs):
        with _WRITE_LOCK:
            return fn(*args, **kwargs)

    return write


def _atomic_write(path: Path, text: str):
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp) / path.name
        staged.write_text(text, encoding="utf8")
        staged.replace(path)


def _paths(data_root: Path | None = None):
    root = data_root or DATA_ROOT
    custom_dir = root / "custom"
    return {
        "root": root,
        "assistant": root / "assistant.json",
        "custom_dir": custom_dir,
        "registry": root / "custom_sources.json",
    }


def _custom_md_path(data_root: Path | None, source_id: str) -> Path:
    return _paths(data_root)["custom_dir"] / f"{source_id}.md"


def _find_source(items: list[dict], source_id: str) -> dict | None:
    return next((it for it in items if it["id"] == source_id), None)


def load_assistant_config(data_root: Path | None = None) -> dict[str, str]:
    p = _paths(data_root)["assistant"]
    if not p.is_file():
        return dict(DEFAULT_ASSISTANT)
    try:
        raw = json.loads(p.read_text(encoding="utf8"))
    except (OSError, ValueError):
        return dict(DEFAULT_ASSISTANT)
    if not isinstance(raw, dict):
        return dict(DEFAULT_ASSISTANT)
    out = dict(DEFAULT_ASSISTANT)
    for k in DEFAULT_ASSISTANT:
        val = str(raw.get(k) or "").strip()
        if val:
            out[k] = val
    return out


@_serialized
def save_assistant_config(
    payload: dict[str, str], data_root: Path | None = None
) -> dict[str, str]:
    p = _paths(data_root)["assistant"]
    p.parent.mkdir(parents=True, exist_ok=True)
    current = load_assistant_config(data_root)
    limits = {"name": 80, "tagline": 140, "description": 500, "greeting": 300}
    updated = {}
    for key, limit in limits.items():
        raw = str(payload.get(key) if key in payload else current[key]).strip()
        updated[key] = (raw or DEFAULT_ASSISTANT[key])[:limit]
    _atomic_write(p, json.dumps(updated, indent=2, ensure_ascii=False) + "\n")
    return updated


@_serialized
def reset_assistant_config(data_root: Path | None = None) -> dict[str, str]:
    p = _paths(data_root)["assistant"]
    if p.is_file():
        p.unlink()
    return dict(DEFAULT_ASSISTANT)


def has_custom_assistant_config(data_root: Path | None = None) -> bool:
    return _paths(data_root)["assistant"].is_file()


def load_custom_sources(data_root: Path | None = None) -> list[dict]:
    paths = _paths(data_root)
    reg = paths["registry"]
    if not reg.is_file():
        return []
    items = json.loads(reg.read_text(encoding="utf8"))
    if not isinstance(items, list) or not all(
        isinstance(item, dict) and is_custom_id(item.get("id")) for item in items
    ):
        raise ValueError("Invalid custom source registry")
    custom_dir = paths["custom_dir"]
    return [
        item for item in items if (custom_dir / f"{item['id']}.md").is_file()
    ]


def _save_custom_sources(items: list[dict], data_root: Path | None = None) -> None:
    paths = _paths(data_root)
    paths["root"].mkdir(parents=True, exist_ok=True)
    _atomic_write(
        paths["registry"], json.dumps(items, indent=2, ensure_ascii=False) + "\n"
    )


@_serialized
def _upsert_custom_source(
    source_id: str,
    title: str,
    url: str,
    body: str,
    source_type: str,
    data_root: Path | None = None,
) -> dict:
    paths = _paths(data_root)
    paths["custom_dir"].mkdir(parents=True, exist_ok=True)
    clean_title = " ".join(title.split())[:180] or source_id
    clean_url = (url or "").strip()
    header = build_md_header(clean_title, clean_url)
    clean_body = body.strip()
    if len(clean_body) > MAX_CONTENT_CHARS:
        raise ValueError("Tài liệu vượt quá giới hạn 120.000 ký tự.")
    if not clean_body:
        raise ValueError("Nội dung tài liệu không được để trống.")
    md = header + clean_body + "\n"
    units = list(pieces(header, clean_body))
    digest = hashlib.sha256(md.encode("utf8")).hexdigest()

    items = load_custom_sources(data_root)
    existing = _find_source(items, source_id) or {}
    unchanged = existing.get("sha256") == digest
    old_docs = list(existing.get("store_doc_names", []))
    pending = existing.get("pending_store_docs", [])
    if not unchanged:
        old_docs.extend(pending)
        pending = []

    record = {
        "id": source_id,
        "article_id": source_id,
        "title": clean_title,
        "url": clean_url,
        "source_type": source_type,
        "created_at": datetime.now(UTC).isoformat(),
        "sha256": digest,
        "markdown_bytes": len(md.encode("utf8")),
        "prepared_chunks": len(units),
        "synced_to_store": unchanged and bool(existing.get("synced_to_store")),
        "store_doc_names": old_docs,
        "pending_store_docs": pending,
        "has_local": True,
    }
    new_items = [record] + [it for it in items if it["id"] != source_id]
    _atomic_write(paths["custom_dir"] / f"{source_id}.md", md)
    _save_custom_sources(new_items, data_root)
    return record


def add_custom_url(url: str, data_root: Path | None = None) -> dict:
    final_url, title, body = fetch_url_markdown(url)
    sid = "c_" + hashlib.sha256(final_url.encode("utf8")).hexdigest()[:10]
    return _upsert_custom_source(
        source_id=sid,
        title=title,
        url=final_url,
        body=body,
        source_type="url",
        data_root=data_root,
    )


def add_custom_text(
    title: str,
    content: str,
    url: str = "",
    source_type: str = "text",
    data_root: Path | None = None,
) -> dict:
    clean_title = " ".join((title or "").split())[:180]
    if not clean_title:
        raise ValueError("Tiêu đề tài liệu không được để trống.")
    clean_url = (url or "").strip()
    if clean_url:
        clean_url = validate_public_url(clean_url)
    raw = (content or "").strip()
    if not raw:
        raise ValueError("Nội dung tài liệu không được để trống.")
    if source_type == "file" and (
        clean_title.lower().endswith((".html", ".htm"))
        or re.search(r"<(html|body|article|div|p|h1)\b", raw[:500], re.IGNORECASE)
    ):
        extracted_title, body = clean_general_html(raw, clean_title)
        if extracted_title and clean_title.lower().endswith((".html", ".htm")):
            clean_title = extracted_title
    else:
        body = raw
    key = f"{source_type}:{clean_url or clean_title.lower()}"
    sid = "c_" + hashlib.sha256(key.encode("utf8")).hexdigest()[:10]
    return _upsert_custom_source(
        source_id=sid,
        title=clean_title,
        url=clean_url,
        body=body,
        source_type=source_type,
        data_root=data_root,
    )


def read_custom_preview(
    source_id: str, max_chars: int = 6000, data_root: Path | None = None
) -> dict | None:
    if not is_custom_id(source_id):
        return None
    meta = _find_source(load_custom_sources(data_root), source_id)
    md_path = _custom_md_path(data_root, source_id)
    if not meta or not md_path.is_file():
        return None
    content, truncated = format_preview(md_path.read_text(encoding="utf8"), max_chars)
    return {**meta, "content": content, "truncated": truncated}


def _check_store(names, client, store_name):
    if names and (
        client is None
        or not store_name
        or any(not name.startswith(f"{store_name}/documents/") for name in names)
    ):
        raise ValueError("Cần kết nối đúng kho đã đồng bộ để xử lý bản cũ.")


def _delete_remote(client, name):
    try:
        client.file_search_stores.documents.delete(name=name, config={"force": True})
    except Exception as exc:
        if error_details(exc)[0] != 404:
            raise


@_serialized
def sync_custom_source_to_store(
    source_id: str,
    client,
    store_name: str,
    data_root: Path | None = None,
) -> dict:
    if not store_name:
        raise ValueError("Chưa cấu hình FILE_SEARCH_STORE_NAME.")
    items = load_custom_sources(data_root)
    record = _find_source(items, source_id)
    md_path = _custom_md_path(data_root, source_id)
    if not record or not md_path.is_file():
        raise FileNotFoundError("Không tìm thấy tài liệu tùy chỉnh.")

    raw = md_path.read_text(encoding="utf8")
    if hashlib.sha256(raw.encode()).hexdigest() != record["sha256"]:
        raise ValueError("Nội dung và danh mục không khớp. Hãy nạp lại tài liệu.")
    header = build_md_header(record["title"], record.get("url", ""))
    units = list(pieces(header, raw.removeprefix(header).strip()))
    old_docs = list(record.get("store_doc_names") or [])
    new_docs = list(record.get("pending_store_docs") or [])
    _check_store(old_docs + new_docs, client, store_name)
    if record.get("synced_to_store"):
        return record

    extra = {"source_url": record["url"][:200]} if record.get("url") else None
    for num, unit in enumerate(units):
        if num < len(new_docs):
            continue
        doc_name = upload_part(
            client,
            store_name,
            source_id,
            record["sha256"],
            num,
            len(units),
            unit,
            locale="custom",
            extra_attrs=extra,
        )
        new_docs.append(doc_name)
        record["pending_store_docs"] = new_docs
        _save_custom_sources(items, data_root)

    for doc_name in old_docs:
        if doc_name not in new_docs:
            _delete_remote(client, doc_name)
    record.update(synced_to_store=True, store_doc_names=new_docs, pending_store_docs=[])
    _save_custom_sources(items, data_root)
    return record


@_serialized
def delete_custom_source(
    source_id: str,
    client=None,
    store_name: str = "",
    data_root: Path | None = None,
) -> bool:
    if not is_custom_id(source_id):
        return False
    items = load_custom_sources(data_root)
    target = _find_source(items, source_id)
    if not target:
        return False

    names = target.get("store_doc_names", []) + target.get("pending_store_docs", [])
    _check_store(names, client, store_name)
    for name in names:
        _delete_remote(client, name)

    md_path = _custom_md_path(data_root, source_id)
    if md_path.is_file():
        md_path.unlink()
    _save_custom_sources([it for it in items if it["id"] != source_id], data_root)
    return True

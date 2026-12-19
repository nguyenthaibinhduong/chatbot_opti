"""Quản lý danh mục tài liệu, cache chỉ mục BM25, xem trước bài viết và phân trang tìm kiếm."""

import csv
import json
import os
import threading
from pathlib import Path

from fastapi import HTTPException

from assistant import retrieval
import evaluate
from kb import knowledge
from kb.sync_store import format_preview, get_store_name, is_custom_id

# Cache bộ xếp hạng BM25 theo (data_dir, data_root, include_custom) và chữ ký mtime/size tệp.
_BM25_CACHE: dict[tuple[Path, Path, bool], tuple] = {}
_INDEX_LOCK = threading.Lock()
# Cache danh mục CSV theo chữ ký tệp để tránh đọc lại đĩa trên mỗi request.
_CATALOG_CACHE: dict[str, object] = {"sig": None, "records": {}}


def load_local_env(path: Path | None = None, *, root: Path) -> None:
    """Nạp biến môi trường từ tệp .env mà không ghi đè các biến đã export sẵn trong shell."""
    env_path = path or (root / ".env")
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
        key, value = key.strip(), value.strip()
        if not key:
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        os.environ.setdefault(key, value)


def load_catalog_records(base: Path | None = None, *, root: Path) -> dict[str, dict]:
    """Đọc danh mục bài viết Help Center (en-us), dùng cache cho workspace mặc định."""
    target_root = base or root
    path = target_root / "data" / "catalog.csv"
    if not path.exists():
        path = target_root / "resources" / "catalog-en-us.csv"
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
                "has_local": (target_root / "data" / "en-us" / f"{aid}.md").is_file(),
                "source_type": "helpcenter",
            }
    if base is None and sig is not None:
        _CATALOG_CACHE["sig"] = sig
        _CATALOG_CACHE["records"] = records
    return records


def load_all_knowledge_records(*, data_root: Path, root: Path) -> dict[str, dict]:
    """Gộp danh mục Help Center chuẩn với các nguồn nội bộ tự nạp (c_*)."""
    records = dict(load_catalog_records(root=root))
    for item in knowledge.load_custom_sources(data_root):
        records[item["id"]] = {
            "article_id": item["id"],
            "title": item["title"],
            "url": item.get("url", ""),
            "edited_at": item.get("created_at", ""),
            "prepared_chunks": int(item.get("prepared_chunks") or 0),
            "has_local": True,
            "source_type": item.get("source_type", "custom"),
            "synced_to_store": bool(item.get("synced_to_store")),
        }
    return records


def get_bm25_rank(*, data_dir: Path, data_root: Path, include_custom: bool = False):
    """Tạo hoặc tái sử dụng bộ xếp hạng BM25 cục bộ; tự làm mới khi tệp Markdown thay đổi."""
    with _INDEX_LOCK:
        files = sorted(p for p in data_dir.glob("*.md") if p.stem.isdigit())
        if include_custom:
            files.extend(
                data_root / "custom" / f"{item['id']}.md"
                for item in knowledge.load_custom_sources(data_root)
            )
        if not files:
            return None
        sig = [(path, path.stat().st_mtime_ns, path.stat().st_size) for path in files]
        cache_key = (data_dir, data_root, include_custom)
        cached = _BM25_CACHE.get(cache_key)
        if not cached or cached[0] != sig:
            cached = (sig, retrieval.index({p.stem: p for p in files}))
            _BM25_CACHE[cache_key] = cached
        return cached[1]


def read_article_preview(
    article_id: str,
    *,
    data_dir: Path,
    data_root: Path,
    root: Path,
    max_chars: int = 6000,
) -> dict | None:
    """Trả về metadata và nội dung Markdown xem trước (cắt gọn theo max_chars) của một bài viết."""
    if is_custom_id(article_id):
        return knowledge.read_custom_preview(
            article_id, max_chars=max_chars, data_root=data_root
        )
    if not article_id.isdigit():
        raise HTTPException(status_code=400, detail="Invalid article ID")
    records = load_catalog_records(root=root)
    meta = records.get(article_id)
    md_path = data_dir / f"{article_id}.md"
    if not meta and not md_path.is_file():
        return None
    content, truncated = (
        format_preview(md_path.read_text(encoding="utf8"), max_chars)
        if md_path.is_file()
        else ("", False)
    )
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


def search_articles(
    records: dict[str, dict],
    rank,
    *,
    query: str,
    limit: int,
    offset: int,
) -> dict:
    """Tìm kiếm (khớp ID → tiêu đề → BM25) và cắt phân trang theo limit/offset."""
    cleaned = query.strip()
    if not cleaned:
        items = list(records.values())[offset : offset + limit]
        return {
            "total": len(records),
            "offset": offset,
            "limit": limit,
            "items": items,
        }

    ordered_ids: list[str] = []
    seen: set[str] = set()
    q_lower = cleaned.lower()

    if cleaned in records:
        ordered_ids.append(cleaned)
        seen.add(cleaned)

    for aid, rec in records.items():
        if aid not in seen and (q_lower in rec["title"].lower() or q_lower in aid):
            ordered_ids.append(aid)
            seen.add(aid)

    if rank is not None:
        for aid in rank(cleaned):
            if aid in records and aid not in seen:
                ordered_ids.append(aid)
                seen.add(aid)

    items = [records[aid] for aid in ordered_ids[offset : offset + limit]]
    return {
        "total": len(ordered_ids),
        "offset": offset,
        "limit": limit,
        "items": items,
    }


def latest_eval_summary(runs_dir: Path) -> dict | None:
    """Lấy bản tóm tắt đánh giá (eval) mới nhất, ưu tiên lần chạy live."""
    if not runs_dir.is_dir():
        return None
    fallback = None
    for path in sorted(runs_dir.glob("*/summary.json"), reverse=True):
        try:
            data = json.loads(path.read_text(encoding="utf8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        if data.get("mode") == "live":
            return data
        if fallback is None:
            fallback = data
    return fallback


def resolve_store_name(runs_dir: Path) -> str:
    """Xác định tên File Search Store từ biến môi trường hoặc tệp runs/store.txt."""
    store_name = get_store_name()
    store_file = runs_dir / "store.txt"
    if not store_name and store_file.is_file():
        store_name = store_file.read_text(encoding="utf8").strip()
    return store_name

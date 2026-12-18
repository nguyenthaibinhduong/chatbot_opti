"""Manage customizable assistant profile and user-uploaded knowledge sources (URLs, files, text)."""

import hashlib
import ipaddress
import json
import re
import socket
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup
from markdownify import markdownify

from ingest import clean as clean_helpcenter_html
from ingest import pieces
from sync_store import (
    CHUNKING_CONFIG,
    OWNER,
    REV,
    _poll_operation,
    to_custom_metadata,
)

ROOT = Path(__file__).resolve().parent
DATA_ROOT = ROOT / "data"

DEFAULT_ASSISTANT = {
    "name": "Trợ lý OptiCare AI",
    "tagline": "OptiSigns Support",
    "description": "Hướng dẫn nhanh OptiSigns & tài liệu nội bộ kèm nguồn trích dẫn.",
    "greeting": "Xin chào! Bạn cần hỗ trợ tính năng hay tài liệu nào?",
}

DEFAULT_ASSISTANT_BY_LANG = {
    "vi": DEFAULT_ASSISTANT,
    "en": {
        "name": "OptiCare AI",
        "tagline": "OptiSigns Support",
        "description": "Quick answers for OptiSigns guides and uploaded docs with citations.",
        "greeting": "Hi! How can I help you with OptiSigns or your docs today?",
    },
}

MAX_DOWNLOAD_BYTES = 2 * 1024 * 1024
MAX_CONTENT_CHARS = 120_000


def _paths(data_root: Path | None = None):
    root = data_root or DATA_ROOT
    custom_dir = root / "custom"
    return {
        "root": root,
        "assistant": root / "assistant.json",
        "custom_dir": custom_dir,
        "registry": root / "custom_sources.json",
    }


def load_assistant_config(data_root: Path | None = None) -> dict[str, str]:
    p = _paths(data_root)["assistant"]
    if not p.is_file():
        return dict(DEFAULT_ASSISTANT)
    try:
        raw = json.loads(p.read_text(encoding="utf8"))
    except Exception:
        return dict(DEFAULT_ASSISTANT)
    out = dict(DEFAULT_ASSISTANT)
    for k in DEFAULT_ASSISTANT:
        val = str(raw.get(k) or "").strip()
        if val:
            out[k] = val
    return out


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
    p.write_text(json.dumps(updated, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
    return updated


def reset_assistant_config(data_root: Path | None = None) -> dict[str, str]:
    p = _paths(data_root)["assistant"]
    if p.is_file():
        p.unlink()
    return dict(DEFAULT_ASSISTANT)


def has_custom_assistant_config(data_root: Path | None = None) -> bool:
    return _paths(data_root)["assistant"].is_file()


def _is_public_ip(ip_str: str) -> bool:
    ip = ipaddress.ip_address(ip_str)
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_public_url(url: str) -> str:
    cleaned = (url or "").strip()
    parts = urlsplit(cleaned)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("URL phải bắt đầu bằng http:// hoặc https:// và có tên miền hợp lệ.")
    host = parts.hostname.lower()
    if host in ("localhost",) or host.endswith((".local", ".internal")):
        raise ValueError("Không cho phép truy cập địa chỉ nội bộ hoặc localhost.")
    try:
        ipaddress.ip_address(host)
        if not _is_public_ip(host):
            raise ValueError("Không cho phép truy cập địa chỉ IP nội bộ.")
        return cleaned
    except ValueError as exc:
        if "Không cho phép" in str(exc):
            raise
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError(f"Không phân giải được tên miền '{host}'.") from exc
    if not infos:
        raise ValueError(f"Không tìm thấy địa chỉ IP cho '{host}'.")
    for info in infos:
        addr = info[4][0]
        if not _is_public_ip(addr):
            raise ValueError("Tên miền trỏ tới địa chỉ IP nội bộ không được phép.")
    return cleaned


def _clean_general_html(html: str, fallback_title: str) -> tuple[str, str]:
    soup = BeautifulSoup(html or "", "html.parser")
    title = ""
    if soup.find("h1"):
        title = " ".join(soup.find("h1").get_text(" ", strip=True).split())
    if not title and soup.find("title"):
        title = " ".join(soup.find("title").get_text(" ", strip=True).split())
    title = title or fallback_title

    for tag in soup.select(
        "script,style,nav,footer,noscript,aside,form,button,svg,.advertisement,.ad-banner"
    ):
        tag.decompose()
    for tag in soup.select("img"):
        alt = (tag.get("alt") or "").strip()
        tag.replace_with(f" {alt} " if alt else " ")
    for frame in soup.select("iframe[src]"):
        link = soup.new_tag("a", href=frame["src"])
        link.string = frame.get("title") or "Video"
        frame.replace_with(link)
    for pre in soup.select("pre"):
        for br in pre.select("br"):
            br.replace_with("\n")
    md = markdownify(
        str(soup),
        heading_style="ATX",
        bullets="-",
        escape_underscores=False,
        escape_asterisks=False,
        escape_misc=False,
    ).strip()
    md = re.sub(r"\n{3,}", "\n\n", md)
    return title, md


def fetch_url_markdown(url: str) -> tuple[str, str, str]:
    """Fetch a public HTTP(S) URL safely (redirect-validated) and convert it to Markdown."""
    current = validate_public_url(url)
    sess = requests.Session()
    sess.headers["User-Agent"] = "OptiCareKnowledgeBot/1.0 (+public-docs)"

    response = None
    for _ in range(6):
        res = sess.get(current, timeout=(8, 25), allow_redirects=False, stream=True)
        if res.is_redirect or res.status_code in (301, 302, 303, 307, 308):
            loc = res.headers.get("location")
            res.close()
            if not loc:
                raise ValueError("Chuyển hướng HTTP không hợp lệ.")
            current = validate_public_url(urljoin(current, loc))
            continue
        response = res
        break
    if response is None:
        raise ValueError("Quá nhiều lần chuyển hướng (redirect).")

    try:
        if response.status_code != 200:
            raise ValueError(f"Máy chủ trả về HTTP {response.status_code}.")
        ctype = (response.headers.get("content-type") or "").lower()
        if ctype and not any(
            ok in ctype
            for ok in ("text/html", "text/plain", "text/markdown", "application/xhtml")
        ):
            raise ValueError(f"Định dạng nội dung '{ctype}' chưa được hỗ trợ.")

        chunks = []
        total = 0
        for chunk in response.iter_content(chunk_size=65536):
            if not chunk:
                continue
            total += len(chunk)
            if total > MAX_DOWNLOAD_BYTES:
                raise ValueError("Trang web vượt quá giới hạn dung lượng 2 MB.")
            chunks.append(chunk)
        encoding = response.encoding or response.apparent_encoding or "utf-8"
        raw_text = b"".join(chunks).decode(encoding, errors="replace")
    finally:
        response.close()

    fallback_title = urlsplit(current).path.strip("/").split("/")[-1] or urlsplit(current).netloc
    if "text/plain" in ctype or "text/markdown" in ctype:
        body = raw_text.strip()
        title = fallback_title
    elif "support.optisigns.com" in (urlsplit(current).hostname or ""):
        soup = BeautifulSoup(raw_text, "html.parser")
        h1 = soup.find("h1")
        title_tag = soup.find("title")
        title = (
            " ".join(h1.get_text(" ", strip=True).split())
            if h1
            else (" ".join(title_tag.get_text(" ", strip=True).split()) if title_tag else fallback_title)
        )
        article_body = (
            soup.select_one(".article-body")
            or soup.select_one("article")
            or soup.select_one("main")
            or soup
        )
        body = clean_helpcenter_html(str(article_body))
    else:
        title, body = _clean_general_html(raw_text, fallback_title)

    if not body.strip():
        raise ValueError("Không trích xuất được nội dung văn bản từ URL này.")
    if len(body) > MAX_CONTENT_CHARS:
        body = body[:MAX_CONTENT_CHARS].rstrip() + "\n..."
    return current, title[:180], body


def load_custom_sources(data_root: Path | None = None) -> list[dict]:
    paths = _paths(data_root)
    reg = paths["registry"]
    if not reg.is_file():
        return []
    try:
        items = json.loads(reg.read_text(encoding="utf8"))
    except Exception:
        return []
    if not isinstance(items, list):
        return []
    custom_dir = paths["custom_dir"]
    result = []
    for item in items:
        sid = str(item.get("id") or "")
        if not sid or not (custom_dir / f"{sid}.md").is_file():
            continue
        result.append(item)
    return result


def _save_custom_sources(items: list[dict], data_root: Path | None = None) -> None:
    paths = _paths(data_root)
    paths["root"].mkdir(parents=True, exist_ok=True)
    paths["registry"].write_text(
        json.dumps(items, indent=2, ensure_ascii=False) + "\n",
        encoding="utf8",
    )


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
    source_line = f"Article URL: {clean_url}\n\n" if clean_url else ""
    header = f"# {clean_title}\n\n{source_line}"
    clean_body = body.strip()[:MAX_CONTENT_CHARS]
    if not clean_body:
        raise ValueError("Nội dung tài liệu không được để trống.")
    md = header + clean_body + "\n"
    units = list(pieces(header, clean_body))
    digest = hashlib.sha256(md.encode("utf8")).hexdigest()

    (paths["custom_dir"] / f"{source_id}.md").write_text(md, encoding="utf8")

    items = load_custom_sources(data_root)
    existing = next((it for it in items if it["id"] == source_id), None)
    keep_store = bool(existing and existing.get("sha256") == digest and existing.get("synced_to_store"))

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
        "synced_to_store": keep_store,
        "store_doc_names": existing.get("store_doc_names", []) if keep_store else [],
        "has_local": True,
    }
    new_items = [record] + [it for it in items if it["id"] != source_id]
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
        extracted_title, body = _clean_general_html(raw, clean_title)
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
    if not re.fullmatch(r"c_[0-9a-f]{10}", source_id):
        return None
    items = load_custom_sources(data_root)
    meta = next((it for it in items if it["id"] == source_id), None)
    md_path = _paths(data_root)["custom_dir"] / f"{source_id}.md"
    if not meta or not md_path.is_file():
        return None
    raw = md_path.read_text(encoding="utf8")
    truncated = len(raw) > max_chars
    content = (raw[:max_chars].rstrip() + "\n\n... [truncated]") if truncated else raw
    return {**meta, "content": content, "truncated": truncated}


def sync_custom_source_to_store(
    source_id: str,
    client,
    store_name: str,
    data_root: Path | None = None,
) -> dict:
    if not store_name:
        raise ValueError("Chưa cấu hình FILE_SEARCH_STORE_NAME.")
    items = load_custom_sources(data_root)
    record = next((it for it in items if it["id"] == source_id), None)
    md_path = _paths(data_root)["custom_dir"] / f"{source_id}.md"
    if not record or not md_path.is_file():
        raise FileNotFoundError("Không tìm thấy tài liệu tùy chỉnh.")

    raw = md_path.read_text(encoding="utf8")
    parts = raw.split("\n\n", 2)
    if len(parts) == 3 and parts[1].startswith("Article URL:"):
        header = parts[0] + "\n\n" + parts[1] + "\n\n"
        body = parts[2].strip()
    elif len(parts) >= 2:
        header = parts[0] + "\n\n"
        body = "\n\n".join(parts[1:]).strip()
    else:
        header = f"# {record['title']}\n\n"
        body = raw.strip()

    units = list(pieces(header, body))
    old_docs = list(record.get("store_doc_names") or [])
    new_docs: list[str] = []

    for num, unit in enumerate(units):
        attrs = {
            "owner": OWNER,
            "article_id": source_id,
            "part": str(num),
            "locale": "custom",
            "rev": REV,
            "sha256": record["sha256"],
            "parts": str(len(units)),
        }
        if record.get("url"):
            attrs["source_url"] = record["url"][:200]
        fname = f"hc-{source_id}-{record['sha256'][:12]}-{num:03}.md"
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir) / fname
            tmp_path.write_text(unit, encoding="utf8")
            op = client.file_search_stores.upload_to_file_search_store(
                file_search_store_name=store_name,
                file=str(tmp_path),
                config={
                    "display_name": fname,
                    "mime_type": "text/markdown",
                    "custom_metadata": to_custom_metadata(attrs),
                    "chunking_config": CHUNKING_CONFIG,
                },
            )
        doc_name = _poll_operation(client, op, source_id, num)
        new_docs.append(doc_name)

    for doc_name in old_docs:
        if doc_name not in new_docs:
            try:
                client.file_search_stores.documents.delete(
                    name=doc_name, config={"force": True}
                )
            except Exception:
                pass

    updated_items = []
    updated_record = {
        **record,
        "synced_to_store": True,
        "store_doc_names": new_docs,
    }
    for it in items:
        updated_items.append(updated_record if it["id"] == source_id else it)
    _save_custom_sources(updated_items, data_root)
    return updated_record


def delete_custom_source(
    source_id: str,
    client=None,
    store_name: str = "",
    data_root: Path | None = None,
) -> bool:
    if not re.fullmatch(r"c_[0-9a-f]{10}", source_id):
        return False
    paths = _paths(data_root)
    items = load_custom_sources(data_root)
    target = next((it for it in items if it["id"] == source_id), None)
    if not target:
        return False

    if client is not None and store_name:
        for doc_name in target.get("store_doc_names") or []:
            try:
                client.file_search_stores.documents.delete(
                    name=doc_name, config={"force": True}
                )
            except Exception:
                pass

    md_path = paths["custom_dir"] / f"{source_id}.md"
    if md_path.is_file():
        md_path.unlink()
    _save_custom_sources([it for it in items if it["id"] != source_id], data_root)
    return True

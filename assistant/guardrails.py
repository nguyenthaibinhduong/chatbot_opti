"""Kiểm định câu trả lời (guardrails), xác thực trích dẫn và làm sạch URL inline."""

import html
import re

from assistant import retrieval
import evaluate

# Biểu thức chính quy dùng để gỡ URL inline trong thân bài mà không ảnh hưởng dòng Article URL.
_MARKDOWN_LINK = re.compile(r"\[([^\]]+)\]\(\s*https?://[^)\s]+\s*\)", re.IGNORECASE)
_ANGLE_URL = re.compile(r"<\s*https?://[^>\s]+\s*>", re.IGNORECASE)
_BARE_URL = re.compile(
    r"\(\s*https?://[^\s)]+\s*\)|https?://[^\s<>\]]+", re.IGNORECASE
)


def sanitize_body_urls(text: str) -> str:
    """Loại bỏ URL http(s) inline trong thân bài, giữ nguyên các dòng Article URL đã xác thực."""
    lines: list[str] = []
    for line in text.splitlines():
        if line.startswith("Article URL:"):
            lines.append(line)
            continue
        cleaned = _MARKDOWN_LINK.sub(r"\1", line)
        cleaned = _ANGLE_URL.sub("", cleaned)
        cleaned = _BARE_URL.sub("", cleaned)
        cleaned = re.sub(r"[ \t]{2,}", " ", cleaned).strip()
        if cleaned:
            lines.append(cleaned)
    return "\n".join(lines).strip()


def inspect_reply(
    answer: str, retrieved_ids: list[str], catalog_records: dict[str, dict]
) -> dict:
    """Kiểm tra định dạng câu trả lời và đối chiếu trích dẫn với top-5 tài liệu đã truy xuất.

    Mọi URL không nằm trong catalog hoặc nằm ngoài top-5 đều bị loại khỏi `citations`
    và ghi nhận vào `guardrails.issues` để hiển thị cảnh báo Review trên giao diện.
    """
    top_ids = retrieved_ids[:5]
    by_url: dict[str, str] = {}
    for aid, rec in catalog_records.items():
        url = rec.get("url", "")
        if not url.startswith(("https://", "http://")):
            continue
        if url not in by_url or aid in top_ids:
            by_url[url] = aid
        if aid.isdigit():
            by_url[evaluate.PREFIX + aid] = aid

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
    retrieved_set = set(top_ids)

    for ref in refs:
        raw = ref.removeprefix("Article URL:").strip()
        aid = by_url.get(raw) or by_url.get(html.unescape(raw))
        if not aid:
            issues.append("unknown_url")
            continue
        if aid not in retrieved_set:
            issues.append("citation_not_retrieved")
            continue
        if aid in cited:
            issues.append("duplicate_source")
            continue
        if len(citations) >= 3:
            continue
        cited.append(aid)
        rec = catalog_records[aid]
        citations.append(
            {
                "article_id": aid,
                "title": rec.get("title") or f"Article {aid}",
                "url": rec["url"],
                "valid": True,
                "in_retrieved": True,
            }
        )

    cited_set = set(cited)
    retrieved_docs = []
    for aid in top_ids:
        rec = catalog_records.get(aid, {})
        retrieved_docs.append(
            {
                "article_id": aid,
                "title": rec.get("title") or f"Article {aid}",
                "url": rec.get("url")
                or ("" if str(aid).startswith("c_") else f"{evaluate.PREFIX}{aid}"),
                "cited": aid in cited_set,
                "has_local": bool(rec.get("has_local")),
                "source_type": rec.get("source_type", "helpcenter"),
            }
        )

    safe_answer = "\n".join(
        [content, *(f"Article URL: {cite['url']}" for cite in citations)]
    )
    return {
        "answer": safe_answer,
        "guardrails": {
            "passed": not issues,
            "bullet_count": bullet_count,
            "citation_count": len(refs),
            "issues": issues,
        },
        "citations": citations,
        "retrieved_docs": retrieved_docs,
    }


def _apply_clarify(
    inspection: dict,
    question: str,
    lang: str | None,
    assistant: dict[str, str] | None = None,
) -> dict:
    """Thay thế câu trả lời bằng thông báo phạm vi trợ lý khi không có nguồn hoặc nội dung rỗng."""
    inspection["answer"] = retrieval.clarify(question, lang=lang, assistant=assistant)
    inspection["citations"] = []
    for doc in inspection["retrieved_docs"]:
        doc["cited"] = False
    return inspection


def finalize_reply(
    answer: str,
    retrieved_ids: list[str],
    catalog_records: dict[str, dict],
    *,
    question: str,
    lang: str | None = None,
    assistant: dict[str, str] | None = None,
) -> dict:
    """Hậu kiểm câu trả lời từ LLM: lột URL inline lạ và chỉ fallback khi nội dung rỗng.

    Giữ nguyên câu trả lời hội thoại tự nhiên (chào hỏi, xác nhận, câu chưa rõ hoặc từ chối
    ngoài phạm vi) khi không có nguồn trích dẫn — đồng thời đảm bảo `citations` rỗng và mọi
    URL lạ đều bị gỡ bỏ trước khi hiển thị.
    """
    inspection = inspect_reply(answer, retrieved_ids, catalog_records)
    issues = inspection["guardrails"]["issues"]
    if "empty" in issues:
        return _apply_clarify(inspection, question, lang, assistant=assistant)
    if "url_outside_source_line" in issues:
        sanitized = sanitize_body_urls(inspection["answer"])
        body_only = "\n".join(
            line for line in sanitized.splitlines() if not line.startswith("Article URL:")
        ).strip()
        if not body_only:
            return _apply_clarify(inspection, question, lang, assistant=assistant)
        inspection["answer"] = sanitized
    return inspection

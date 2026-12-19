"""Bilingual local search for the web app. Keep the original BM25 baseline for comparison."""

import re
import unicodedata

import baseline

# Retain the original words for user-uploaded Vietnamese documents.
ALIASES = {
    "màn hình": "screen",
    "màn hình đen": "black screen",
    "bị đen": "black",
    "thiết bị": "device player",
    "thêm thiết bị": "add pair screen",
    "thêm màn hình": "add pair screen",
    "ghép nối": "pair screen",
    "mã ghép": "pairing code add screen",
    "mã kết nối": "pairing code add screen",
    "pairing code": "add screen",
    "lịch phát": "schedule",
    "lập lịch": "schedule",
    "lên lịch": "schedule",
    "ngày trong tuần": "weekdays repeating",
    "múi giờ": "time zones",
    "nội dung mặc định": "default content",
    "danh sách phát": "playlist",
    "trạng thái": "status",
    "ngoại tuyến": "offline",
    "mất kết nối": "offline",
    "trực tuyến": "online",
    "tải lên": "upload",
    "hình ảnh": "image",
    "thời lượng": "duration",
    "gán": "assign",
    "xem trước": "preview",
    "khôi phục": "restore",
    "thùng rác": "trash",
    "đã xóa": "deleted",
    "tường lửa": "firewall",
    "định dạng": "format",
    "thay thế": "replace asset",
}
INFLECTIONS = {
    "screens": "screen",
    "players": "player",
    "devices": "device",
    "schedules": "schedule",
    "scheduled": "schedule",
    "scheduling": "schedule",
    "playlists": "playlist",
    "assets": "asset",
    "zones": "zone",
    "videos": "video",
    "images": "image",
    "files": "file",
    "events": "event",
    "pairing": "pair",
    "paired": "pair",
    "codes": "code",
    "uploaded": "upload",
}
FOLLOW_UP = re.compile(
    r"\b(it|that|those|these|this|same|then|what about|how about|vừa nói|ở trên|"
    r"lúc nãy|thế còn|vậy|thì sao|nó|đó|ấy)\b",
    re.IGNORECASE,
)


def assistant_identity(assistant=None):
    """Lấy tên trợ lý và tên lĩnh vực tài liệu gọn từ hồ sơ trợ lý hiện tại."""
    name = ((assistant or {}).get("name") or "").strip() or "OptiBot"
    tagline = ((assistant or {}).get("tagline") or "").strip()
    domain = re.sub(r"\s+support$", "", tagline, flags=re.IGNORECASE).strip()
    return name, domain or tagline or "OptiSigns"


def clarify(question, lang=None, assistant=None):
    name, domain = assistant_identity(assistant)
    is_vi = lang == "vi" or (
        lang != "en" and bool(re.search(r"[À-ỹ]", unicodedata.normalize("NFC", question)))
    )
    if is_vi:
        return (
            f"Mình là {name}, trợ lý tài liệu của {domain}. "
            "Mình chỉ có thể hỗ trợ các câu hỏi thuộc lĩnh vực này. "
            "Bạn cần tìm hiểu tính năng hoặc tài liệu nào?"
        )
    return (
        f"I'm {name}, the documentation assistant for {domain}. "
        "I can only help with questions in this domain. "
        "Which feature or topic can I help you with?"
    )


def search_query(question, history):
    if FOLLOW_UP.search(question):
        previous = next(
            (m["content"] for m in reversed(history) if m["role"] == "user"), ""
        )
        if previous:
            return previous + " " + question
    return question


def terms(text):
    return [
        INFLECTIONS.get(w, w)
        for w in baseline.terms(unicodedata.normalize("NFC", text))
    ]


def expand(query):
    text = " " + " ".join(baseline.terms(unicodedata.normalize("NFC", query))) + " "
    return query + " " + " ".join(en for vi, en in ALIASES.items() if f" {vi} " in text)


def index(paths):
    rank = baseline.index(paths, tokenize=terms, title_boost=1.0)
    return lambda query: rank(expand(query))


def excerpt(text, query, limit=3500):
    """Keep the title/source and the best overlapping passage, even near the end."""
    if len(text) <= limit:
        return text
    title, _, body = text.partition("\n\n")
    if body.startswith("Article URL: "):
        url, _, body = body.partition("\n\n")
        title += "\n\n" + url
    header = title[: limit // 2] + "\n\n"
    size = limit - len(header)
    words = set(terms(expand(query)))
    windows = (body[i : i + size] for i in range(0, len(body), size // 2))

    def relevance(window):
        matches = [word for word in terms(window) if word in words]
        return len(set(matches)), len(matches)

    return header + max(windows, key=relevance, default="")

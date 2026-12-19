"""Tải trang web công khai chống SSRF (ghim IP, xác thực TLS/SNI) và chuyển HTML sang Markdown."""

import ipaddress
import re
import socket
from email.message import Message
from urllib.parse import urljoin, urlsplit

import urllib3
from bs4 import BeautifulSoup
from markdownify import markdownify

from kb.ingest import clean as clean_helpcenter_html

MAX_DOWNLOAD_BYTES = 2 * 1024 * 1024
MAX_CONTENT_CHARS = 120_000


def _is_public_ip(ip_str: str) -> bool:
    ip = ipaddress.ip_address(ip_str)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


def _resolve_public_url(url: str) -> tuple[str, str, str]:
    """Kiểm tra cú pháp URL, phân giải DNS và bảo đảm mọi địa chỉ IP đều là IP công khai."""
    cleaned = (url or "").strip()
    if len(cleaned) > 2048 or re.search(r"[\s\\\x00-\x1f\x7f]", cleaned):
        raise ValueError("URL quá dài hoặc chứa ký tự không hợp lệ.")
    parts = urlsplit(cleaned)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(
            "URL phải bắt đầu bằng http:// hoặc https:// và có tên miền hợp lệ."
        )
    if parts.username is not None or parts.port == 0 or "%" in parts.hostname:
        raise ValueError("URL chứa thông tin đăng nhập hoặc địa chỉ không hợp lệ.")
    host = parts.hostname.encode("idna").decode("ascii").lower().rstrip(".")
    if not host or host == "localhost" or host.endswith((".local", ".internal")):
        raise ValueError("Không cho phép truy cập địa chỉ nội bộ hoặc localhost.")
    try:
        addresses = [str(ipaddress.ip_address(host))]
    except ValueError:
        if not re.fullmatch(r"[a-z0-9.-]+", host):
            raise ValueError("Tên miền không hợp lệ.") from None
        try:
            infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise ValueError("Không phân giải được tên miền.") from exc
        addresses = [info[4][0] for info in infos]
    if not addresses or not all(_is_public_ip(ip) for ip in addresses):
        raise ValueError("Chỉ cho phép địa chỉ IP công khai.")
    return cleaned, host, addresses[0]


def validate_public_url(url: str) -> str:
    return _resolve_public_url(url)[0]


def _extract_title(soup: BeautifulSoup, fallback: str) -> str:
    for tag_name in ("h1", "title"):
        tag = soup.find(tag_name)
        if tag:
            text = " ".join(tag.get_text(" ", strip=True).split())
            if text:
                return text
    return fallback


def clean_general_html(raw_html: str, fallback_title: str) -> tuple[str, str]:
    soup = BeautifulSoup(raw_html or "", "html.parser")
    title = _extract_title(soup, fallback_title)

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
    return title, re.sub(r"\n{3,}", "\n\n", md)


def _download_page(url: str) -> tuple[str, str, str]:
    """Tải nội dung URL qua kết nối ghim IP đã kiểm định, kiểm tra lại từng bước chuyển hướng."""
    current = url
    for _ in range(6):
        current, host, address = _resolve_public_url(current)
        parts = urlsplit(current)
        https = parts.scheme == "https"
        port = parts.port or (443 if https else 80)
        authority = f"[{host}]" if ":" in host else host
        if parts.port:
            authority += f":{port}"
        target = (parts.path or "/") + ("?" + parts.query if parts.query else "")
        # Pin the validated IP while preserving DNS name for SNI and TLS verification.
        pool = (
            urllib3.HTTPSConnectionPool(
                address, port=port, server_hostname=host, assert_hostname=host
            )
            if https
            else urllib3.HTTPConnectionPool(address, port=port)
        )
        with pool:
            response = pool.urlopen(
                "GET",
                target,
                redirect=False,
                retries=False,
                preload_content=False,
                timeout=urllib3.Timeout(connect=8, read=25),
                headers={
                    "Host": authority,
                    "User-Agent": "OptiBotKnowledgeFetcher/1.0",
                    "Accept-Encoding": "identity",
                },
            )
            try:
                if response.status in (301, 302, 303, 307, 308):
                    location = response.headers.get("location")
                    if not location:
                        raise ValueError("Chuyển hướng HTTP không hợp lệ.")
                    current = urljoin(current, location)
                    continue
                if response.status != 200:
                    raise ValueError(f"Máy chủ trả về HTTP {response.status}.")
                headers = Message()
                headers["Content-Type"] = (
                    response.headers.get("content-type") or "text/html"
                )
                ctype = headers.get_content_type()
                if ctype not in (
                    "text/html",
                    "text/plain",
                    "text/markdown",
                    "application/xhtml+xml",
                ):
                    raise ValueError("Định dạng nội dung chưa được hỗ trợ.")
                if (
                    response.headers.get("content-encoding", "identity").lower()
                    != "identity"
                ):
                    raise ValueError("Nguồn tài liệu phải trả về văn bản không nén.")
                data = response.read(MAX_DOWNLOAD_BYTES + 1, decode_content=False)
                if len(data) > MAX_DOWNLOAD_BYTES:
                    raise ValueError("Trang web vượt quá giới hạn dung lượng 2 MB.")
                encoding = headers.get_content_charset() or "utf-8"
                return current, ctype, data.decode(encoding, errors="replace")
            finally:
                response.close()
    raise ValueError("Quá nhiều lần chuyển hướng (redirect).")


def fetch_url_markdown(url: str) -> tuple[str, str, str]:
    """Tải URL công khai HTTP(S), làm sạch HTML và trả về (url_cuối, tiêu_đề, markdown)."""
    current, ctype, raw_text = _download_page(url)
    fallback_title = (
        urlsplit(current).path.strip("/").split("/")[-1] or urlsplit(current).netloc
    )
    if "text/plain" in ctype or "text/markdown" in ctype:
        title, body = fallback_title, raw_text.strip()
    elif urlsplit(current).hostname == "support.optisigns.com":
        soup = BeautifulSoup(raw_text, "html.parser")
        title = _extract_title(soup, fallback_title)
        article_body = (
            soup.select_one(".article-body")
            or soup.select_one("article")
            or soup.select_one("main")
            or soup
        )
        body = clean_helpcenter_html(str(article_body))
    else:
        title, body = clean_general_html(raw_text, fallback_title)

    if not body.strip():
        raise ValueError("Không trích xuất được nội dung văn bản từ URL này.")
    if len(body) > MAX_CONTENT_CHARS:
        raise ValueError("Trang web vượt quá giới hạn 120.000 ký tự.")
    return current, title[:180], body

"""Read public articles, produce deterministic Markdown, and prepare index units."""

import csv
import hashlib
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

import requests
from bs4 import BeautifulSoup
from markdownify import markdownify
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

SITE = "https://support.optisigns.com"
ENDPOINT = SITE + "/api/v2/help_center/"
FIELDS = [
    "locale",
    "article_id",
    "title",
    "url",
    "edited_at",
    "sha256",
    "markdown_bytes",
    "prepared_chunks",
    "code_blocks",
    "relative_links",
]


def session():
    client = requests.Session()
    retry = Retry(
        total=4,
        backoff_factor=1,
        respect_retry_after_header=True,
        allowed_methods={"GET"},
        status_forcelist=(429, 500, 502, 503, 504),
    )
    client.mount("https://", HTTPAdapter(max_retries=retry))
    client.headers["User-Agent"] = "HelpCenterIndex/1.0 (public documentation)"
    return client


def get(client, url):
    res = client.get(url, timeout=(10, 55), allow_redirects=False)
    if res.status_code != 200:
        raise RuntimeError(f"Zendesk HTTP {res.status_code}")
    return res.json()


def crawl(client, locale):
    if not re.fullmatch("[a-z]{2}(?:-[a-z]{2})?", locale):
        raise ValueError("Invalid locale")
    base = ENDPOINT + locale + "/articles"
    url = base + ".json?page%5Bsize%5D=100"
    seen = set()
    rows = {}
    while True:
        if url in seen or not url.startswith((base + "?", base + ".json?")):
            raise ValueError("Invalid or repeated pagination link")
        seen.add(url)
        page = get(client, url)
        for row in page["articles"]:
            if row.get("draft") or row["locale"] != locale:
                continue
            rows[str(int(row["id"]))] = row
        if page["meta"]["has_more"] is False:
            break
        url = page["links"]["next"]
        time.sleep(0.5)
    if not rows:
        raise RuntimeError("No accessible articles")
    return list(rows.values())


def clean(html):
    soup = BeautifulSoup(html or "", "html.parser")
    for tag in soup.select(
        "script,style,nav,footer,noscript,.advertisement,.ad-banner"
    ):
        tag.decompose()
    for tag in soup.select("h2,h3,h4,h5"):
        label = tag.get_text(" ", strip=True).lower().replace("’", "'")
        if label in (
            "that's all!",
            "that's all",
            "related articles",
            "related articles:",
        ):
            for sibling in list(tag.next_siblings):
                sibling.extract()
            tag.decompose()
            break
    # Retain section anchors and useful relative links, drop tracking-heavy images.
    for tag in soup.select("img"):
        tag.replace_with(" " + (tag.get("alt") or "").strip() + " ")
    for frame in soup.select("iframe[src]"):
        link = soup.new_tag("a", href=frame["src"])
        link.string = frame.get("title") or "Video"
        frame.replace_with(link)
    for p in soup.select("p"):
        if (
            p.get_text(" ", strip=True)
            .lower()
            .startswith(
                (
                    "optisigns is the leader in",
                    "if you have any additional questions, concerns or any feedback",
                )
            )
        ):
            p.decompose()
    for tag in soup.select("pre"):
        for br in tag.select("br"):
            br.replace_with("\n")
    return markdownify(
        str(soup),
        heading_style="ATX",
        bullets="-",
        escape_underscores=False,
        escape_asterisks=False,
        escape_misc=False,
    ).strip()


def pieces(header, body, ceiling=3600):
    """Bound upload units in UTF-8 bytes. Preserve the full original in data/.
    Prefer line boundaries. Close and reopen long fenced code in upload copies.
    """
    if len(header.encode()) > ceiling - 256:
        raise ValueError("Header too large")
    lines, fence = [], False
    size = len(header.encode())
    for line in body.splitlines(keepends=True):
        while line:
            free = ceiling - size - 8
            encoded = line.encode()
            if len(encoded) > free and lines and size > len(header.encode()) + 5:
                yield (
                    header + "".join(lines).rstrip() + ("\n```" if fence else "") + "\n"
                )
                lines = ["```\n"] if fence else []
                size = len(header.encode()) + (4 if fence else 0)
                continue
            part = encoded[:free].decode("utf8", errors="ignore")
            if len(part) < len(line) and " " in part:
                part = part[: part.rfind(" ") + 1]
            if not part:
                raise ValueError("Could not split line")
            if part.lstrip().startswith("```"):
                fence = not fence
            lines.append(part)
            size += len(part.encode())
            line = line[len(part) :]
    if "".join(lines).strip():
        yield header + "".join(lines).rstrip() + ("\n```" if fence else "") + "\n"


def convert(row):
    locale, aid = row["locale"], str(int(row["id"]))
    url = row["html_url"]
    if urlsplit(url).hostname != "support.optisigns.com" or not url.startswith(
        f"{SITE}/hc/{locale}/articles/{aid}"
    ):
        raise ValueError(f"Unexpected URL for {aid}")
    title = " ".join(row["title"].split())
    body = clean(row["body"])
    if not body:
        raise ValueError(f"No text in {locale}/{aid}")
    header = f"# {title}\n\nArticle URL: {url}\n\n"
    md = header + body + "\n"
    units = list(pieces(header, body))
    digest = hashlib.sha256(md.encode()).hexdigest()
    meta = dict(
        locale=locale,
        article_id=aid,
        title=title,
        url=url,
        edited_at=row.get("edited_at") or row.get("updated_at", ""),
        sha256=digest,
        markdown_bytes=len(md.encode()),
        prepared_chunks=len(units),
        code_blocks=body.count("```") // 2,
        relative_links=len(re.findall(r"\]\((?:/|\.\.?/|#)", body)),
    )
    return meta, md, units


def write_docs(rows, root):
    docs = {}
    for row in rows:
        meta, md, units = convert(row)
        directory = Path(root) / meta["locale"]
        directory.mkdir(parents=True, exist_ok=True)
        (directory / (meta["article_id"] + ".md")).write_text(md, encoding="utf8")
        docs[meta["article_id"]] = (meta, units)
    return docs


def write_index(path, metadata):
    with Path(path).open("w", newline="", encoding="utf-8-sig") as out:
        writer = csv.DictWriter(out, fieldnames=FIELDS)
        writer.writeheader()
        for m in metadata:
            writer.writerow(
                {
                    k: (
                        "'" + v
                        if isinstance(v, str) and v.startswith(("=", "+", "-", "@"))
                        else v
                    )
                    for k, v in m.items()
                }
            )

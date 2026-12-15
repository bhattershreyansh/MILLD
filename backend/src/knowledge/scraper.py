"""Standalone website scraper with SSRF protection, section discovery, and content extraction."""

from __future__ import annotations

import asyncio
import concurrent.futures
import hashlib
import ipaddress
import logging
import re
import socket
import time
import xml.etree.ElementTree as ET
from collections import deque
from dataclasses import dataclass, field
from typing import Callable
from urllib.parse import parse_qsl, urldefrag, urlencode, urljoin, urlparse, urlunparse
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import (
    BeautifulSoup,
    CData,
    Comment,
    Declaration,
    Doctype,
    NavigableString,
    ProcessingInstruction,
    Tag,
)

try:
    from crawl4ai import AsyncWebCrawler, BrowserConfig, CacheMode, CrawlerRunConfig
except ImportError:
    AsyncWebCrawler = None  # type: ignore[assignment]

LOG = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# URL rules & SSRF guards
# ---------------------------------------------------------------------------

PAGINATION_KEYS = {"page", "p", "offset", "cursor", "start"}

SKIP_SUFFIXES = {
    ".7z", ".apk", ".avi", ".bmp", ".css", ".csv", ".dmg", ".doc", ".docx",
    ".eot", ".exe", ".flv", ".gif", ".gz", ".ico", ".jpeg", ".jpg", ".js",
    ".json", ".mkv", ".mov", ".mp3", ".mp4", ".ogg", ".otf", ".pdf", ".png",
    ".ppt", ".pptx", ".rar", ".rss", ".atom", ".feed", ".svg", ".tar", ".tgz",
    ".tif", ".tiff", ".ttf", ".txt", ".wav", ".webm", ".webp", ".woff", ".woff2",
    ".xls", ".xlsx", ".xml", ".zip",
}

NON_PAGE_PREFIXES = ("/api/", "/_next/", "/_nuxt/", "/wp-json/", "/graphql", "/cdn-cgi/")

IGNORED_PATH_RE = re.compile(
    r"/(?:cart|checkout|my-account|account|users|login|register|registration|"
    r"signin|signup|admin|wp-admin|wp-json|wp-includes|cdn-cgi|search|wishlist|"
    r"feed|password|social-login|auth)(?:/|$)",
    re.IGNORECASE,
)

_HOSTNAME_RE = re.compile(
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*"
)

_USER_AGENT = (
    "MilldKnowledgeBot/1.0"
)


class UnsafeUrlError(ValueError):
    """Raised when a URL is malformed, private, or points to a disallowed destination."""


def canonical_url(url: str) -> str:
    """Return a normalized, comparable URL keeping only pagination query params."""
    cleaned = urldefrag(str(url or "").strip())[0]
    parsed = urlparse(cleaned)
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower().rstrip(".")
    if not scheme or not host:
        raise UnsafeUrlError(f"Not an absolute URL: {url!r}")

    port = parsed.port
    netloc = host
    if port and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
        netloc = f"{host}:{port}"

    path = re.sub(r"/{2,}", "/", parsed.path or "/")
    if path != "/":
        path = path.rstrip("/")

    query = urlencode(
        sorted(
            (k, v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=False)
            if k.lower() in PAGINATION_KEYS
        )
    )
    return urlunparse((scheme, netloc, path, "", query, ""))


def try_canonical(url: str, base: str | None = None) -> str | None:
    """Canonicalize ``url`` (optionally resolved against ``base``), or return None."""
    try:
        target = urljoin(base, url) if base else url
        return canonical_url(target)
    except (UnsafeUrlError, ValueError):
        return None


def same_site(url: str, root_url: str) -> bool:
    """Return True when ``url`` shares the same registrable host (ignoring ``www.``)."""
    host = (urlparse(url).hostname or "").lower().rstrip(".")
    parsed_root = urlparse(root_url).hostname
    root = (parsed_root if parsed_root else root_url).lower().rstrip(".")
    bare_host = host[4:] if host.startswith("www.") else host
    bare_root = root[4:] if root.startswith("www.") else root
    return bool(bare_host) and bare_host == bare_root


def section_of(url: str) -> str:
    """Return the canonical section key for a URL.

    - ``"Homepage"`` for root paths (``/`` or empty)
    - ``"Company & Info"`` for single-segment paths (e.g. ``/about``, ``/faq``)
    - ``"/<first-seg>/"`` for multi-segment paths (e.g. ``/products/atta`` -> ``"/products/"``)
    """
    try:
        segments = [s for s in urlparse(url).path.split("/") if s]
        if not segments:
            return "Homepage"
        if len(segments) == 1:
            return "Company & Info"
        return f"/{segments[0]}/"
    except Exception:
        return "Homepage"


def is_content_url(url: str, root_url: str) -> bool:
    """Return True when ``url`` is on the same site and looks like a crawlable HTML page."""
    try:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"}:
            return False
        if not same_site(url, root_url):
            return False
        path = parsed.path.lower()
        if path.startswith(NON_PAGE_PREFIXES):
            return False
        if any(path.endswith(suffix) for suffix in SKIP_SUFFIXES):
            return False
        if IGNORED_PATH_RE.search(path):
            return False
        return True
    except Exception:
        return False


def _resolve_host(host: str, port: int) -> set[str]:
    return {row[4][0] for row in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}


def assert_public_host(url: str) -> None:
    """Raise ``UnsafeUrlError`` unless all DNS records for ``url`` are globally routable."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise UnsafeUrlError("Only http and https URLs are allowed")
    if parsed.username or parsed.password:
        raise UnsafeUrlError("Website URLs cannot contain credentials")
    if parsed.port and parsed.port not in {80, 443}:
        raise UnsafeUrlError("Only standard HTTP (80) and HTTPS (443) ports are allowed")

    host = (parsed.hostname or "").lower().rstrip(".")
    if not host or not _HOSTNAME_RE.fullmatch(host):
        raise UnsafeUrlError("Enter a valid public http or https website URL")
    if host in {"localhost", "localhost.localdomain"} or host.endswith((".local", ".internal", ".localhost")):
        raise UnsafeUrlError("Private network websites are not allowed")

    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        addresses = _resolve_host(host, port)
    except socket.gaierror as exc:
        raise UnsafeUrlError(f"Hostname could not be resolved: {host}") from exc
    if not addresses:
        raise UnsafeUrlError(f"Hostname could not be resolved: {host}")

    for address in addresses:
        ip_obj = ipaddress.ip_address(address)
        if not ip_obj.is_global:
            raise UnsafeUrlError(f"Refusing to crawl non-public address for {host}")


def validate_public_url(url: str) -> str:
    """Validate and canonicalize a user-supplied public website URL."""
    text = str(url or "").strip()
    if text and "://" not in text:
        text = f"https://{text}"
    assert_public_host(text)
    return canonical_url(text)


# ---------------------------------------------------------------------------
# Public data models
# ---------------------------------------------------------------------------

@dataclass
class ScrapedPage:
    """A single crawled page ready for chunking and indexing."""

    url: str
    title: str
    text: str
    section: str = ""


@dataclass
class SectionInfo:
    """Summary of discovered URLs grouped by website section for user selection."""

    section: str
    label: str
    count: int
    samples: list[str] = field(default_factory=list)
    urls: list[str] = field(default_factory=list)


@dataclass
class ScanResult:
    """Pre-scan result listing website sections and discovered URLs."""

    url: str
    domain: str
    total_pages: int
    sections: list[SectionInfo] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


@dataclass
class CrawlResult:
    """Detailed result of a website crawl."""

    pages: list[ScrapedPage] = field(default_factory=list)
    attempted: int = 0
    skipped: int = 0
    errors: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Safe HTTP fetching with redirect validation & robots.txt
# ---------------------------------------------------------------------------

async def _safe_get(
    client: httpx.AsyncClient,
    url: str,
    *,
    root_url: str | None = None,
    max_redirects: int = 5,
    timeout: float = 15.0,
) -> httpx.Response:
    """Fetch ``url`` while validating every redirect hop against SSRF rules."""
    current = url
    for _ in range(max_redirects + 1):
        assert_public_host(current)
        if root_url is not None and not same_site(current, root_url):
            raise UnsafeUrlError(f"Redirect left allowed domain: {current}")

        resp = await client.get(current, timeout=timeout, follow_redirects=False)
        if resp.status_code in {301, 302, 303, 307, 308}:
            location = resp.headers.get("location")
            if not location:
                return resp
            current = urljoin(current, location)
            continue
        return resp

    raise UnsafeUrlError(f"Too many redirects for {url}")


async def _load_robots(
    client: httpx.AsyncClient,
    origin: str,
    root_url: str,
) -> tuple[RobotFileParser | None, list[str]]:
    """Fetch and parse ``/robots.txt``; return (parser, sitemap_urls)."""
    robots_url = f"{origin}/robots.txt"
    sitemaps: list[str] = []
    try:
        resp = await _safe_get(client, robots_url, root_url=root_url, timeout=8.0)
        if resp.status_code != 200 or not resp.text:
            return None, sitemaps

        lines = resp.text.splitlines()
        for line in lines:
            if line.lower().startswith("sitemap:"):
                sm = line.split(":", 1)[1].strip()
                if sm and sm not in sitemaps:
                    sitemaps.append(sm)

        parser = RobotFileParser()
        parser.parse(lines)
        return parser, sitemaps
    except Exception:
        return None, sitemaps


def _can_fetch(robots: RobotFileParser | None, url: str) -> bool:
    if robots is None:
        return True
    try:
        return robots.can_fetch(_USER_AGENT, url)
    except Exception:
        return True


async def _fetch_sitemap_urls(
    client: httpx.AsyncClient,
    origin: str,
    root_url: str,
    extra_sitemaps: list[str],
    robots: RobotFileParser | None,
) -> set[str]:
    """Discover same-site content URLs from XML sitemaps."""
    candidates = list(extra_sitemaps)
    for default_path in ("/sitemap.xml", "/sitemap_index.xml", "/wp-sitemap.xml"):
        sm = f"{origin}{default_path}"
        if sm not in candidates:
            candidates.append(sm)

    found: set[str] = set()
    visited: set[str] = set()
    queue = deque(candidates)

    while queue and len(visited) < 25:
        sm_url = queue.popleft()
        if sm_url in visited:
            continue
        try:
            resp = await _safe_get(client, sm_url, root_url=root_url, timeout=10.0)
            if resp.status_code != 200 or "<" not in resp.text:
                continue
            visited.add(sm_url)

            root = ET.fromstring(resp.content)
            for elem in root.iter():
                if "}" in elem.tag:
                    elem.tag = elem.tag.split("}", 1)[1]

            for sitemap in root.findall(".//sitemap"):
                loc = sitemap.find("loc")
                if loc is not None and loc.text:
                    sub = loc.text.strip()
                    if sub not in visited and sub not in queue and same_site(sub, root_url):
                        queue.append(sub)

            for url_elem in root.findall(".//url"):
                loc = url_elem.find("loc")
                if loc is not None and loc.text:
                    norm = try_canonical(loc.text.strip())
                    if norm and is_content_url(norm, root_url) and _can_fetch(robots, norm):
                        found.add(norm)
        except Exception:
            continue

    return found


# ---------------------------------------------------------------------------
# HTML content extraction (clean prose, headings, lists, tables)
# ---------------------------------------------------------------------------

_NON_TEXT_STRINGS = (Comment, CData, Declaration, Doctype, ProcessingInstruction)
_NEVER_CONTENT_TAGS = {
    "script", "style", "noscript", "template", "svg", "canvas", "iframe",
    "link", "meta", "select", "option", "button", "input", "textarea", "dialog", "head",
}
_NOISE_ATTR_RE = re.compile(
    r"(^|[\s_-])(modal|popup|pop-up|cookie|consent|gdpr|offcanvas|toast|snackbar|"
    r"sr-only|visually-hidden|slick-cloned|swiper-slide-duplicate|cloned)($|[\s_-])",
    re.IGNORECASE,
)
_HIDDEN_STYLE_RE = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden", re.IGNORECASE)
_HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
_BLOCK_TEXT_TAGS = {"p", "li", "dd", "dt", "blockquote", "pre", "figcaption", "summary", "address"}
_INLINE_TAGS = {
    "a", "span", "b", "strong", "em", "i", "u", "small", "mark", "sup", "sub",
    "br", "font", "code", "abbr", "time", "cite", "q", "s", "del", "ins", "big",
    "wbr", "img", "label",
}
_STRUCTURAL = {
    "p", "ul", "ol", "li", "table", "h1", "h2", "h3", "h4", "h5", "h6",
    "section", "article", "form", "dl", "blockquote", "pre", "header",
    "footer", "nav", "aside", "main", "figure", "details",
}
_STRUCTURAL_OR_DIV = _STRUCTURAL | {"div"}
_CONTAINER_TAGS = {
    "div", "section", "article", "main", "ul", "ol", "dl", "form", "details",
    "figure", "header", "footer", "nav", "aside", "body",
}
_CHROME_TAGS = {"header", "footer", "nav"}
_CHROME_ROLE_RE = re.compile(r"^(banner|navigation|contentinfo)$", re.IGNORECASE)
_SENTENCE_RE = re.compile(r"[.!?\u0964](\s|$)")


def _clean_text(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()
    return re.sub(r"\s+([.,;:!?])", r"\1", cleaned)


def _is_noise(el: Tag) -> bool:
    if el.name in _NEVER_CONTENT_TAGS:
        return True
    if el.has_attr("hidden") or (el.get("aria-hidden") == "true" and el.name in ("div", "section")):
        return True
    if _HIDDEN_STYLE_RE.search(el.get("style") or ""):
        return True
    if el.name == "a" and (el.get("href") or "").strip().lower().startswith("javascript:"):
        return True
    attrs = f"{' '.join(el.get('class') or [])} {el.get('id') or ''}"
    return bool(_NOISE_ATTR_RE.search(attrs))


def _is_chrome(el: Tag) -> bool:
    return el.name in _CHROME_TAGS or bool(_CHROME_ROLE_RE.match(el.get("role") or ""))


def _text_stats(el: Tag) -> tuple[int, int, int]:
    total = len(_clean_text(el.get_text(" ", strip=True)))
    link_chars = n_links = 0
    for a in el.find_all("a"):
        t = _clean_text(a.get_text(" ", strip=True))
        if t:
            link_chars += len(t)
            n_links += 1
    return total, link_chars, n_links


def _has_structural(el: Tag, include_div: bool = False) -> bool:
    return el.find(_STRUCTURAL_OR_DIV if include_div else _STRUCTURAL) is not None


def _find_prose_ancestors(body: Tag) -> set[int]:
    """Mark ancestor IDs of elements containing genuine prose so nav-filtering keeps them."""
    marked: set[int] = set()
    for el in body.find_all(True):
        if el.name in _NEVER_CONTENT_TAGS or _has_structural(el, include_div=True):
            continue
        text = _clean_text(el.get_text(" ", strip=True))
        tokens = text.split()
        words = len(tokens)
        if words < 15 or el.find(["input", "select", "textarea"]):
            continue
        numeric = sum(1 for t in tokens if re.fullmatch(r"[\(\[]?[\d.,]+[\)\]]?", t))
        if numeric / words > 0.3:
            continue
        if not (_SENTENCE_RE.search(text) or words >= 40):
            continue
        total, link_chars, _ = _text_stats(el)
        if total and link_chars / total >= 0.25:
            continue
        marked.add(id(el))
        for anc in el.parents:
            if isinstance(anc, Tag):
                marked.add(id(anc))
    return marked


def _inline_text(el: Tag, base_url: str = "") -> str:
    if not isinstance(el, Tag):
        return _clean_text(str(el))
    parts: list[str] = []

    def _walk(node: Tag | NavigableString) -> None:
        if isinstance(node, _NON_TEXT_STRINGS):
            return
        if isinstance(node, NavigableString):
            if str(node):
                parts.append(str(node))
            return
        if not isinstance(node, Tag) or _is_noise(node):
            return
        if node.name == "br":
            parts.append(" ")
            return
        if node.name == "img":
            alt = _clean_text(node.get("alt") or node.get("title") or "")
            if alt:
                parts.append(alt)
            return
        if node.name == "a":
            href = (node.get("href") or "").strip()
            a_parts: list[str] = []
            for child in node.descendants:
                if isinstance(child, NavigableString) and not isinstance(child, _NON_TEXT_STRINGS):
                    a_parts.append(str(child))
                elif isinstance(child, Tag) and child.name == "img":
                    alt = _clean_text(child.get("alt") or child.get("title") or "")
                    if alt:
                        a_parts.append(alt)
            a_text = _clean_text(" ".join(a_parts))
            if href and not href.lower().startswith(("javascript:", "mailto:", "tel:", "#")):
                full_url = urljoin(base_url, href) if base_url else href
                parts.append(f"[{a_text}]({full_url})" if a_text else full_url)
            elif a_text:
                parts.append(a_text)
            return
        for child in node.children:
            _walk(child)  # type: ignore[arg-type]

    for child in el.children:
        _walk(child)  # type: ignore[arg-type]
    return _clean_text(" ".join(parts))


def _render_table(tbl: Tag, base_url: str = "") -> str:
    rows: list[list[str]] = []
    for tr in tbl.find_all("tr"):
        cells = [_clean_text(_inline_text(c, base_url=base_url)) for c in tr.find_all(["th", "td"])]
        if any(cells):
            rows.append(cells)
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    out = ["| " + " | ".join(rows[0]) + " |", "| " + " | ".join(["---"] * width) + " |"]
    out += ["| " + " | ".join(r) + " |" for r in rows[1:]]
    return "\n".join(out)


class _ContentWalker:
    """Walks HTML DOM to extract clean content blocks while dropping nav/cookie noise."""

    def __init__(self, prose_ids: set[int], base_url: str = "") -> None:
        self.prose_ids = prose_ids
        self.base_url = base_url
        self.blocks: list[tuple[str, str, int]] = []  # (kind, text, level)
        self.salvage = 0

    def _emit(self, kind: str, text: str, level: int = 0) -> None:
        if len(text) < 2:
            return
        if self.salvage and kind != "table" and len(text.split()) < 3:
            return
        self.blocks.append((kind, text, level))

    def walk(self, el: Tag, in_chrome: bool) -> None:
        run: list[Tag | NavigableString] = []

        def flush() -> None:
            if not run:
                return
            texts: list[str] = []
            link_chars = 0
            for item in run:
                if isinstance(item, Tag):
                    t = _inline_text(item, base_url=self.base_url)
                    if item.name == "a":
                        link_chars += len(t)
                    else:
                        link_chars += sum(
                            len(_clean_text(a.get_text(" ", strip=True))) for a in item.find_all("a")
                        )
                else:
                    t = _clean_text(str(item))
                if t:
                    texts.append(t)
            run.clear()
            text = _clean_text(" ".join(texts))
            if len(text) < 2:
                return
            if link_chars / max(len(text), 1) > 0.9 and len(text) < 60:
                return
            if not in_chrome:
                self._emit("text", text)

        for child in el.children:
            if isinstance(child, NavigableString):
                if not isinstance(child, _NON_TEXT_STRINGS):
                    run.append(child)
                continue
            if not isinstance(child, Tag) or _is_noise(child):
                continue
            if child.name in _INLINE_TAGS and not _has_structural(child, include_div=True):
                run.append(child)
                continue
            flush()
            self.visit(child, in_chrome)
        flush()

    def visit(self, el: Tag, in_chrome: bool) -> None:
        chrome_here = in_chrome or _is_chrome(el)

        if el.name == "table":
            md = _render_table(el, base_url=self.base_url)
            if md and not chrome_here:
                self._emit("table", md)
            return

        if el.name in _HEADING_TAGS:
            t = _inline_text(el, base_url=self.base_url)
            total, link_chars, _ = _text_stats(el)
            if t and not chrome_here and not (total and link_chars / total > 0.9 and len(t) < 60):
                self._emit("heading", t, level=int(el.name[1]))
            return

        if el.name in _CONTAINER_TAGS and id(el) not in self.prose_ids:
            if len(el.find_all(["input", "select", "label"])) >= 6:
                return
            total, link_chars, n_links = _text_stats(el)
            if n_links >= 4 and total and link_chars / total >= 0.55:
                self.salvage += 1
                self.walk(el, chrome_here)
                self.salvage -= 1
                return

        if el.name in _BLOCK_TEXT_TAGS:
            if _has_structural(el):
                self.walk(el, chrome_here)
                return
            text = _inline_text(el, base_url=self.base_url)
            total, link_chars, _ = _text_stats(el)
            if text and not chrome_here and not (total and link_chars / total > 0.9 and len(text) < 60):
                self._emit("text", text)
            return

        if el.name == "dl":
            items = [_clean_text(n.get_text(" ", strip=True)) for n in el.find_all(["dt", "dd"])]
            joined = " ".join(i for i in items if i)
            if joined and not chrome_here:
                self._emit("list", joined)
            return

        if not _has_structural(el):
            text = _inline_text(el, base_url=self.base_url)
            if text and len(text) <= 300:
                total, link_chars, _ = _text_stats(el)
                if not chrome_here and not (total and link_chars / total > 0.9 and len(text) < 60):
                    self._emit("text", text)
                return

        self.walk(el, chrome_here)


def extract_links_from_html(html: str, page_url: str, root_url: str) -> list[str]:
    """Extract canonical same-site content links from raw HTML."""
    seen: set[str] = set()
    links: list[str] = []
    soup = BeautifulSoup(html or "", "lxml")
    for a in soup.find_all("a", href=True):
        raw = str(a["href"] or "").strip()
        if not raw or raw.lower().startswith(("javascript:", "mailto:", "tel:", "#")):
            continue
        norm = try_canonical(raw, base=page_url)
        if norm and norm not in seen and is_content_url(norm, root_url):
            seen.add(norm)
            links.append(norm)
    return links


def extract_page_content(html: str, url: str) -> tuple[str, str, list[str]]:
    """Extract ``(title, clean_markdown_text, same_dom_links)`` from HTML."""
    soup = BeautifulSoup(html or "", "lxml")
    h1 = soup.find("h1")
    title = _clean_text(h1.get_text(" ", strip=True)) if h1 else ""
    if not title and soup.title:
        title = _clean_text(soup.title.get_text())

    body = soup.body or soup
    prose_ids = _find_prose_ancestors(body)
    walker = _ContentWalker(prose_ids, base_url=url)
    walker.walk(body, False)

    seen_keys: set[str] = set()
    lines: list[str] = []
    for kind, text, level in walker.blocks:
        key = hashlib.md5(_clean_text(text).lower().encode()).hexdigest()[:16]
        if key in seen_keys:
            continue
        seen_keys.add(key)
        if kind == "heading":
            lines.append(f"{'#' * max(1, min(level, 6))} {text}")
        else:
            lines.append(text)

    raw_links = [
        str(a["href"]).strip()
        for a in soup.find_all("a", href=True)
        if str(a["href"]).strip()
        and not str(a["href"]).strip().lower().startswith(("javascript:", "mailto:", "tel:", "#"))
    ]
    return title, "\n\n".join(lines).strip(), raw_links


# ---------------------------------------------------------------------------
# Section pre-scan (page selection support)
# ---------------------------------------------------------------------------

def _section_label(sec_name: str) -> str:
    if sec_name.startswith("/") and sec_name.endswith("/"):
        raw = sec_name.strip("/").replace("-", " ").replace("_", " ").title()
        return f"{raw} ({sec_name})"
    return sec_name


async def scan_website_sections_async(
    url: str,
    *,
    respect_robots: bool = True,
    max_scan_urls: int = 1000,
    max_scan_seconds: float = 20.0,
    max_scan_depth: int = 4,
) -> ScanResult:
    """Discover URLs on ``url`` and group them by section so users can select what to crawl."""
    safe_start = validate_public_url(url)
    parsed = urlparse(safe_start)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    domain = (parsed.hostname or "").lower()

    found_urls: dict[str, int] = {}
    visited: set[str] = set()
    queue: deque[tuple[str, int]] = deque()
    errors: list[str] = []
    start_time = time.time()

    def _note(u: str, depth: int) -> None:
        if len(found_urls) >= max_scan_urls:
            return
        if u not in found_urls or depth < found_urls[u]:
            found_urls[u] = depth

    headers = {"User-Agent": _USER_AGENT, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8"}
    async with httpx.AsyncClient(headers=headers) as client:
        robots, sm_hints = (
            await _load_robots(client, origin, safe_start) if respect_robots else (None, [])
        )
        sitemap_urls = await _fetch_sitemap_urls(client, origin, safe_start, sm_hints, robots)

        _note(safe_start, 0)
        queue.append((safe_start, 0))
        for sm_u in sorted(sitemap_urls):
            if len(found_urls) >= max_scan_urls:
                break
            d = 0 if sm_u == safe_start else 1
            _note(sm_u, d)
            queue.append((sm_u, d))

        sem = asyncio.Semaphore(6)

        async def _discover(page_url: str) -> list[str]:
            async with sem:
                try:
                    resp = await _safe_get(client, page_url, root_url=safe_start, timeout=8.0)
                    ctype = (resp.headers.get("content-type") or "").lower()
                    if resp.status_code != 200 or "html" not in ctype:
                        return []
                    return extract_links_from_html(resp.text, str(resp.url), safe_start)
                except Exception as exc:
                    errors.append(f"{page_url}: {exc}")
                    return []

        while queue and len(found_urls) < max_scan_urls:
            if time.time() - start_time > max_scan_seconds:
                break
            batch: list[tuple[str, int]] = []
            while queue and len(batch) < 10 and len(found_urls) < max_scan_urls:
                u, d = queue.popleft()
                if u in visited or not _can_fetch(robots, u):
                    continue
                visited.add(u)
                batch.append((u, d))

            if not batch:
                break

            results = await asyncio.gather(*[_discover(u) for u, _ in batch], return_exceptions=True)
            for (_, parent_depth), links in zip(batch, results):
                if not isinstance(links, list):
                    continue
                next_depth = parent_depth + 1
                for child in links:
                    if not _can_fetch(robots, child):
                        continue
                    is_new = child not in found_urls
                    _note(child, next_depth)
                    if next_depth <= max_scan_depth and (is_new or child not in visited):
                        queue.append((child, next_depth))

    grouped: dict[str, list[str]] = {}
    for u in sorted(found_urls):
        grouped.setdefault(section_of(u), []).append(u)

    sections = [
        SectionInfo(
            section=sec_name,
            label=_section_label(sec_name),
            count=len(urls),
            samples=urls[:5],
            urls=urls,
        )
        for sec_name, urls in sorted(grouped.items(), key=lambda item: -len(item[1]))
    ]

    return ScanResult(
        url=safe_start,
        domain=domain,
        total_pages=len(found_urls),
        sections=sections,
        errors=errors[:20],
    )


def scan_website_sections(
    url: str,
    *,
    respect_robots: bool = True,
    max_scan_urls: int = 1000,
    max_scan_seconds: float = 20.0,
    max_scan_depth: int = 4,
) -> ScanResult:
    """Synchronous wrapper for :func:`scan_website_sections_async`."""
    return _run_async(
        scan_website_sections_async(
            url,
            respect_robots=respect_robots,
            max_scan_urls=max_scan_urls,
            max_scan_seconds=max_scan_seconds,
            max_scan_depth=max_scan_depth,
        )
    )


# ---------------------------------------------------------------------------
# Website crawling
# ---------------------------------------------------------------------------

async def _fetch_with_crawl4ai(url: str) -> str | None:
    if AsyncWebCrawler is None:
        return None
    browser_cfg = BrowserConfig(headless=True, verbose=False, user_agent=_USER_AGENT)
    crawl_cfg = CrawlerRunConfig(
        cache_mode=CacheMode.BYPASS,
        wait_until="domcontentloaded",
        page_timeout=25000,
        delay_before_return_html=2.0,
        remove_overlay_elements=True,
    )
    async with AsyncWebCrawler(config=browser_cfg) as crawler:
        res = await crawler.arun(url=url, config=crawl_cfg)
        if res and res.success:
            return res.html or ""
    return None


async def crawl_website_detailed_async(
    url: str,
    *,
    target_urls: list[str] | None = None,
    allowed_sections: list[str] | None = None,
    max_pages: int = 60,
    max_depth: int = 4,
    respect_robots: bool = True,
    timeout_seconds: float = 15.0,
    delay_seconds: float = 0.1,
    render_javascript: bool = False,
    on_progress: Callable[[int, int, str], None] | None = None,
) -> CrawlResult:
    """Crawl ``url`` (or selected ``target_urls`` / ``allowed_sections``) and extract clean pages."""
    safe_start = validate_public_url(url)
    parsed = urlparse(safe_start)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    allowed_sec_set = set(allowed_sections) if allowed_sections is not None else None

    queue: deque[tuple[str, int]] = deque()
    targeted_mode = False

    if target_urls:
        targeted_mode = True
        seen_targets: set[str] = set()
        for raw_u in target_urls:
            norm = try_canonical(raw_u)
            if not norm or norm in seen_targets:
                continue
            if not is_content_url(norm, safe_start):
                continue
            if allowed_sec_set is not None and section_of(norm) not in allowed_sec_set:
                continue
            seen_targets.add(norm)
            queue.append((norm, 0))
        effective_max_pages = min(max_pages, len(seen_targets)) if max_pages > 0 else len(seen_targets)
    else:
        queue.append((safe_start, 0))
        effective_max_pages = max(1, max_pages)

    pages: list[ScrapedPage] = []
    visited: set[str] = set()
    queued = {item[0] for item in queue}
    indexed_urls: set[str] = set()
    indexed_text: set[str] = set()
    errors: list[str] = []
    attempted = 0
    blocked = 0
    max_attempted = max(20, effective_max_pages * 3)
    start_time = time.time()
    max_wall_seconds = 600.0

    headers = {"User-Agent": _USER_AGENT, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8"}
    async with httpx.AsyncClient(headers=headers) as client:
        robots, _ = await _load_robots(client, origin, safe_start) if respect_robots else (None, [])

        while queue and len(pages) < effective_max_pages and attempted < max_attempted:
            if time.time() - start_time > max_wall_seconds:
                LOG.warning("Crawl reached wall-time limit; returning partial results.")
                break

            current_url, depth = queue.popleft()
            if current_url in visited:
                continue
            visited.add(current_url)

            if not _can_fetch(robots, current_url):
                blocked += 1
                continue

            attempted += 1
            html = ""
            final_url = current_url
            try:
                if render_javascript and AsyncWebCrawler is not None:
                    assert_public_host(current_url)
                    html = (await _fetch_with_crawl4ai(current_url)) or ""
                else:
                    resp = await _safe_get(
                        client,
                        current_url,
                        root_url=safe_start,
                        timeout=timeout_seconds,
                    )
                    ctype = (resp.headers.get("content-type") or "").lower()
                    if resp.status_code != 200:
                        errors.append(f"Website returned HTTP {resp.status_code}.")
                        continue
                    if "html" not in ctype:
                        errors.append("Website response was not HTML.")
                        continue
                    final_url = try_canonical(str(resp.url)) or current_url
                    html = resp.text
            except Exception as exc:
                errors.append(f"Page request failed ({type(exc).__name__}).")
                continue

            title, text, raw_links = extract_page_content(html, final_url)
            selected = allowed_sec_set is None or section_of(final_url) in allowed_sec_set
            if selected and len(text.split()) < 15:
                errors.append("An eligible HTML page contained too little readable text.")
            if (
                selected and len(text.split()) >= 15
                and final_url not in indexed_urls and text not in indexed_text
            ):
                indexed_urls.add(final_url)
                indexed_text.add(text)
                pages.append(
                    ScrapedPage(
                        url=final_url,
                        title=title or final_url,
                        text=text,
                        section=section_of(final_url),
                    )
                )
                if callable(on_progress):
                    try:
                        on_progress(len(pages), effective_max_pages, final_url)
                    except Exception:
                        LOG.debug("on_progress callback failed", exc_info=True)

            if not targeted_mode and depth < max_depth:
                for raw_link in raw_links:
                    norm_link = try_canonical(raw_link, base=final_url)
                    if (
                        norm_link
                        and norm_link not in queued
                        and is_content_url(norm_link, safe_start)
                        and _can_fetch(robots, norm_link)
                    ):
                        queued.add(norm_link)
                        item = (norm_link, depth + 1)
                        if allowed_sec_set is not None and section_of(norm_link) in allowed_sec_set:
                            queue.appendleft(item)
                        else:
                            queue.append(item)

            if delay_seconds > 0 and queue:
                await asyncio.sleep(delay_seconds)

    if not pages:
        if blocked:
            errors.append("Some crawl URLs were blocked by robots.txt.")
        if allowed_sec_set is not None:
            errors.append("No readable pages matched the selected sections.")
        if not attempted and not blocked:
            errors.append("No eligible URLs were queued.")

    return CrawlResult(
        pages=pages,
        attempted=attempted,
        skipped=max(0, attempted - len(pages)),
        errors=errors,
    )


def crawl_website_detailed(
    url: str,
    *,
    target_urls: list[str] | None = None,
    allowed_sections: list[str] | None = None,
    max_pages: int = 60,
    max_depth: int = 4,
    respect_robots: bool = True,
    timeout_seconds: float = 15.0,
    delay_seconds: float = 0.1,
    render_javascript: bool = False,
    on_progress: Callable[[int, int, str], None] | None = None,
) -> CrawlResult:
    """Synchronous wrapper for :func:`crawl_website_detailed_async`."""
    return _run_async(
        crawl_website_detailed_async(
            url,
            target_urls=target_urls,
            allowed_sections=allowed_sections,
            max_pages=max_pages,
            max_depth=max_depth,
            respect_robots=respect_robots,
            timeout_seconds=timeout_seconds,
            delay_seconds=delay_seconds,
            render_javascript=render_javascript,
            on_progress=on_progress,
        )
    )


async def crawl_website_async(
    url: str,
    *,
    target_urls: list[str] | None = None,
    allowed_sections: list[str] | None = None,
    max_pages: int = 60,
    max_depth: int = 4,
    respect_robots: bool = True,
    timeout_seconds: float = 15.0,
    delay_seconds: float = 0.1,
    render_javascript: bool = False,
) -> list[ScrapedPage]:
    """Crawl ``url`` and return a list of :class:`ScrapedPage` objects."""
    result = await crawl_website_detailed_async(
        url,
        target_urls=target_urls,
        allowed_sections=allowed_sections,
        max_pages=max_pages,
        max_depth=max_depth,
        respect_robots=respect_robots,
        timeout_seconds=timeout_seconds,
        delay_seconds=delay_seconds,
        render_javascript=render_javascript,
    )
    return result.pages


def crawl_website(
    url: str,
    *,
    target_urls: list[str] | None = None,
    allowed_sections: list[str] | None = None,
    max_pages: int = 60,
    max_depth: int = 4,
    respect_robots: bool = True,
    timeout_seconds: float = 15.0,
    delay_seconds: float = 0.1,
    render_javascript: bool = False,
) -> list[ScrapedPage]:
    """Synchronous entry point: crawl ``url`` and return ``list[ScrapedPage]``."""
    return _run_async(
        crawl_website_async(
            url,
            target_urls=target_urls,
            allowed_sections=allowed_sections,
            max_pages=max_pages,
            max_depth=max_depth,
            respect_robots=respect_robots,
            timeout_seconds=timeout_seconds,
            delay_seconds=delay_seconds,
            render_javascript=render_javascript,
        )
    )


def _run_async(coro):
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    if loop and loop.is_running():
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            return executor.submit(asyncio.run, coro).result()
    return asyncio.run(coro)

"""Unit tests for the standalone website scraper."""

from __future__ import annotations

from unittest.mock import patch

import httpx
import pytest

from src.knowledge.scraper import (
    UnsafeUrlError,
    canonical_url,
    crawl_website,
    extract_page_content,
    is_content_url,
    same_site,
    scan_website_sections,
    section_of,
    validate_public_url,
)


def _mock_public_dns(host: str, port: int) -> set[str]:
    return {"93.184.216.34"}


def test_url_canonicalization_and_sections():
    assert canonical_url("https://WWW.MILLD.IN/products/atta/?utm_source=x&page=2#top") == (
        "https://www.milld.in/products/atta?page=2"
    )
    assert same_site("https://www.milld.in/about", "https://milld.in")
    assert not same_site("https://evil.com/about", "https://milld.in")

    assert section_of("https://milld.in/") == "Homepage"
    assert section_of("https://milld.in/about") == "Company & Info"
    assert section_of("https://milld.in/products/high-protein-atta") == "/products/"

    assert is_content_url("https://milld.in/products/atta", "https://milld.in")
    assert not is_content_url("https://milld.in/cart", "https://milld.in")
    assert not is_content_url("https://milld.in/logo.png", "https://milld.in")
    assert not is_content_url("https://other.com/products", "https://milld.in")


def test_ssrf_validation_blocks_private_and_invalid_urls():
    with pytest.raises(UnsafeUrlError):
        validate_public_url("http://localhost:8000/admin")
    with pytest.raises(UnsafeUrlError):
        validate_public_url("http://127.0.0.1/secret")
    with pytest.raises(UnsafeUrlError):
        validate_public_url("http://169.254.169.254/latest/meta-data/")
    with pytest.raises(UnsafeUrlError):
        validate_public_url("https://user:pass@milld.in/")
    with pytest.raises(UnsafeUrlError):
        validate_public_url("https://milld.in:8443/")
    with pytest.raises(UnsafeUrlError):
        validate_public_url("https://internal.local/")

    with patch("src.knowledge.scraper._resolve_host", side_effect=_mock_public_dns):
        assert validate_public_url("milld.in") == "https://milld.in/"


def test_extract_page_content_removes_noise_and_keeps_tables():
    html = """
    <html>
      <head><title>MILLD High Protein Atta | Shop</title><script>var x = 1;</script></head>
      <body>
        <header><nav><a href="/">Home</a><a href="/cart">Cart</a><a href="/faq">FAQ</a><a href="/shop">Shop</a></nav></header>
        <div class="cookie-consent">Accept all cookies</div>
        <main>
          <h1>MILLD High Protein Atta</h1>
          <p>Our high-protein chakki atta delivers 24g protein per 100g with zero maida and authentic taste.</p>
          <p>Our high-protein chakki atta delivers 24g protein per 100g with zero maida and authentic taste.</p>
          <table>
            <tr><th>Nutrient</th><th>Per 100g</th></tr>
            <tr><td>Protein</td><td>24g</td></tr>
          </table>
        </main>
        <footer>Copyright 2026 MILLD</footer>
      </body>
    </html>
    """
    title, text, _ = extract_page_content(html, "https://milld.in/products/atta")
    assert title == "MILLD High Protein Atta"
    assert "24g protein per 100g" in text
    assert "| Nutrient | Per 100g |" in text
    assert "Accept all cookies" not in text
    assert "Copyright 2026 MILLD" not in text
    # Duplicate paragraph should appear only once
    assert text.count("24g protein per 100g") == 1


def test_scan_and_selective_crawl_with_mocked_transport():
    pages = {
        "https://milld.in/robots.txt": (
            200,
            "text/plain",
            "User-agent: *\nDisallow: /private/\nSitemap: https://milld.in/sitemap.xml\n",
        ),
        "https://milld.in/sitemap.xml": (
            200,
            "application/xml",
            """<?xml version="1.0" encoding="UTF-8"?>
            <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
              <url><loc>https://milld.in/</loc></url>
              <url><loc>https://milld.in/faq</loc></url>
              <url><loc>https://milld.in/products/atta</loc></url>
              <url><loc>https://milld.in/blog/recipe-1</loc></url>
              <url><loc>https://milld.in/private/secret</loc></url>
            </urlset>""",
        ),
        "https://milld.in/": (
            200,
            "text/html",
            "<html><body><h1>MILLD Home</h1><p>Welcome to MILLD high protein atta crafted for everyday Indian rotis and nutrition.</p>"
            "<a href='/faq'>FAQ</a><a href='/products/atta'>Atta</a><a href='/blog/recipe-1'>Blog</a></body></html>",
        ),
        "https://milld.in/faq": (
            200,
            "text/html",
            "<html><body><h1>FAQ</h1><p>Orders ship within 24 hours across India and arrive in 3 to 5 business days.</p></body></html>",
        ),
        "https://milld.in/products/atta": (
            200,
            "text/html",
            "<html><body><h1>High Protein Atta</h1><p>Made from whole wheat and plant protein isolate for soft rotis with 24g protein.</p></body></html>",
        ),
        "https://milld.in/blog/recipe-1": (
            200,
            "text/html",
            "<html><body><h1>Roti Recipe</h1><p>Knead the dough with warm water and rest for twenty minutes before rolling.</p></body></html>",
        ),
    }

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url in pages:
            status, ctype, body = pages[url]
            return httpx.Response(status, headers={"content-type": ctype}, text=body)
        return httpx.Response(404, text="Not found")

    transport = httpx.MockTransport(handler)
    orig_async_client = httpx.AsyncClient

    def make_client(*args, **kwargs):
        kwargs["transport"] = transport
        return orig_async_client(*args, **kwargs)

    with (
        patch("src.knowledge.scraper._resolve_host", side_effect=_mock_public_dns),
        patch("src.knowledge.scraper.httpx.AsyncClient", side_effect=make_client),
    ):
        scan = scan_website_sections("https://milld.in")
        section_names = {s.section for s in scan.sections}
        assert "Homepage" in section_names
        assert "Company & Info" in section_names
        assert "/products/" in section_names
        assert "/blog/" in section_names
        assert "/private/" not in section_names

        # Selective crawl: only Company & Info and /products/ (skip /blog/)
        selected_urls = [
            u
            for sec in scan.sections
            if sec.section in {"Company & Info", "/products/"}
            for u in sec.urls
        ]
        scraped = crawl_website(
            "https://milld.in",
            target_urls=selected_urls,
            delay_seconds=0.0,
        )
        scraped_urls = {p.url for p in scraped}
        assert scraped_urls == {"https://milld.in/faq", "https://milld.in/products/atta"}
        assert all(len(p.text.split()) >= 15 for p in scraped)

        # A filtered sync needs homepage links even when the homepage is excluded.
        section_pages = crawl_website(
            "https://milld.in",
            allowed_sections=["/products/"],
            delay_seconds=0.0,
        )
        assert [page.url for page in section_pages] == ["https://milld.in/products/atta"]


def test_redirect_to_private_ip_is_blocked():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "http://127.0.0.1/admin"})

    transport = httpx.MockTransport(handler)
    orig_async_client = httpx.AsyncClient

    def make_client(*args, **kwargs):
        kwargs["transport"] = transport
        return orig_async_client(*args, **kwargs)

    with (
        patch("src.knowledge.scraper._resolve_host", side_effect=_mock_public_dns),
        patch("src.knowledge.scraper.httpx.AsyncClient", side_effect=make_client),
    ):
        pages = crawl_website("https://milld.in", delay_seconds=0.0)
        assert pages == []

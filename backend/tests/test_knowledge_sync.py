"""A failed API resync preserves the last usable index."""

import asyncio
from time import monotonic, sleep

from fastapi.testclient import TestClient

from src.config import Config
from src.db import main as database
from src.knowledge import ingestion
from src.knowledge.scraper import CrawlResult, ScrapedPage
from src import main as application
from test_db import _make_test_session


def test_failed_resync_preserves_index(monkeypatch, tmp_path):
    engine, session_maker = asyncio.run(_make_test_session(tmp_path))
    monkeypatch.setattr(Config, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "async_session_maker", session_maker)
    monkeypatch.setattr(application, "async_session_maker", session_maker)
    monkeypatch.setattr(ingestion, "async_session_maker", session_maker)
    website = "https://milld.com/"
    product = website + "products/atta"
    attempts = iter([
        CrawlResult(pages=[ScrapedPage(product, "Atta", "Synthetic product information.")]),
        CrawlResult(errors=["Website returned HTTP 429."]),
    ])
    indexed = []
    deleted = []

    async def crawl(*args, **kwargs):
        return next(attempts)

    async def active_index():
        async with session_maker() as session:
            return (await ingestion._get_or_create_kb_config(session)).active_index

    def await_status(client, expected, auth):
        deadline = monotonic() + 5
        while monotonic() < deadline:
            response = client.get("/api/knowledge/status", auth=auth).json()
            if response["status"] == expected:
                return response
            sleep(0.02)
        raise AssertionError(f"Sync did not reach {expected}: {response}")

    monkeypatch.setattr(Config, "ADMIN_PASSWORD", "test-password")
    monkeypatch.setattr(Config, "MILLD_WEBSITE_URL", website)
    monkeypatch.setattr("src.api.knowledge.validate_public_url", lambda url: url)
    monkeypatch.setattr(ingestion, "crawl_website_detailed_async", crawl)
    monkeypatch.setattr(ingestion, "_index_to_chroma", lambda *args: indexed.append(args[-1]))
    monkeypatch.setattr(ingestion, "_delete_collection_safe", deleted.append)

    auth = (Config.ADMIN_USERNAME, Config.ADMIN_PASSWORD)
    with TestClient(application.app) as client:
        assert client.get("/api/knowledge/status").status_code == 401
        assert client.get("/api/knowledge/pages").status_code == 401
        assert client.get("/api/knowledge/pages", auth=auth).status_code == 404
        assert client.post("/api/knowledge/sync", auth=auth, json={"website_url": website}).status_code == 202
        ready = await_status(client, "ready", auth)
        assert ready["page_count"] == ready["chunk_count"] == 1
        expected_pages = [{"url": product, "title": "Atta", "text": "Synthetic product information."}]
        assert client.get("/api/knowledge/pages", auth=auth).json() == expected_pages
        assert client.post("/api/knowledge/sync", auth=auth, json={"website_url": website}).status_code == 202
        failed = await_status(client, "failed", auth)
        assert "HTTP 429" in failed["last_error"]
        assert failed["last_synced_at"] == ready["last_synced_at"]
        assert failed["page_count"] == 1
        assert client.get("/api/knowledge/pages", auth=auth).json() == expected_pages
        assert indexed[0] == client.portal.call(active_index)
        assert indexed[0] not in deleted
        client.portal.call(engine.dispose)

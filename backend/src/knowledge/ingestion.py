"""Simple knowledge base ingestion: crawl, chunk, embed, and swap Chroma index safely."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from uuid import uuid4

import chromadb
from langchain_openai import OpenAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from openai import AuthenticationError, RateLimitError
from sqlmodel import select

from src.config import Config
from src.db.main import async_session_maker
from src.db.models import KnowledgeConfig
from src.knowledge.preview import remove_preview, save_preview
from src.knowledge.scraper import UnsafeUrlError, crawl_website_detailed_async

LOG = logging.getLogger(__name__)

_sync_lock = asyncio.Lock()


class KnowledgeSyncError(RuntimeError):
    """Safe failure message for the admin dashboard."""


class SyncAlreadyRunningError(RuntimeError):
    """Raised when a knowledge sync is already in progress."""


def _get_chroma_client() -> chromadb.PersistentClient:
    chroma_dir = Config.data_path / "chroma"
    chroma_dir.mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(path=str(chroma_dir))


def _get_embeddings() -> OpenAIEmbeddings:
    if not Config.OPENAI_API_KEY:
        raise KnowledgeSyncError("OPENAI_API_KEY is not configured.")
    return OpenAIEmbeddings(
        model=Config.OPENAI_EMBEDDING_MODEL,
        api_key=Config.OPENAI_API_KEY,
    )


def _split_pages(pages) -> tuple[list[str], list[dict], list[str]]:
    """Split scraped pages into ~1000-char chunks with 150-char overlap."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=150,
    )
    texts: list[str] = []
    metadatas: list[dict] = []
    ids: list[str] = []

    for page in pages:
        chunks = splitter.split_text(page.text)
        for idx, chunk in enumerate(chunks):
            cleaned = chunk.strip()
            if not cleaned:
                continue
            texts.append(cleaned)
            metadatas.append(
                {
                    "url": page.url,
                    "title": page.title,
                    "section": page.section,
                    "chunk_index": idx,
                }
            )
            ids.append(f"{uuid4().hex}")

    return texts, metadatas, ids


def _index_to_chroma(texts: list[str], metadatas: list[dict], ids: list[str], collection_name: str) -> None:
    """Embed chunks and write them into a fresh Chroma collection (sync, run in thread)."""
    embeddings = _get_embeddings()
    client = _get_chroma_client()
    collection = client.create_collection(name=collection_name)

    batch_size = 64
    for start in range(0, len(texts), batch_size):
        batch_texts = texts[start : start + batch_size]
        batch_metas = metadatas[start : start + batch_size]
        batch_ids = ids[start : start + batch_size]
        vectors = embeddings.embed_documents(batch_texts)
        collection.add(
            ids=batch_ids,
            documents=batch_texts,
            metadatas=batch_metas,
            embeddings=vectors,
        )


def _delete_collection_safe(collection_name: str) -> None:
    if not collection_name:
        return
    try:
        client = _get_chroma_client()
        client.delete_collection(name=collection_name)
    except Exception:
        LOG.debug("Could not delete old Chroma collection %s", collection_name, exc_info=True)


def _delete_preview_safe(index: str) -> None:
    try:
        remove_preview(index)
    except OSError:
        LOG.warning("Could not remove an obsolete crawl preview")


async def _get_or_create_kb_config(session) -> KnowledgeConfig:
    kb = (await session.exec(select(KnowledgeConfig).limit(1))).first()
    if kb is None:
        kb = KnowledgeConfig(website_url=Config.MILLD_WEBSITE_URL, status="idle")
        session.add(kb)
        await session.commit()
        await session.refresh(kb)
    return kb


async def sync_knowledge_base(
    website_url: str | None = None,
    *,
    target_urls: list[str] | None = None,
    allowed_sections: list[str] | None = None,
    max_pages: int = 60,
) -> KnowledgeConfig:
    """Crawl, chunk, embed, and atomically swap the active Chroma index."""
    if _sync_lock.locked():
        raise SyncAlreadyRunningError("Knowledge base sync is already running.")

    async with _sync_lock:
        async with async_session_maker() as session:
            kb = await _get_or_create_kb_config(session)

            target_site = (website_url or kb.website_url or Config.MILLD_WEBSITE_URL).strip()
            if not target_site:
                raise ValueError("Website URL is required to sync the knowledge base.")

            old_index = kb.active_index
            kb.website_url = target_site
            kb.status = "running"
            kb.last_error = None
            session.add(kb)
            await session.commit()
            await session.refresh(kb)

        new_index = f"milld_kb_{uuid4().hex[:12]}"
        try:
            crawl_result = await crawl_website_detailed_async(
                target_site,
                target_urls=target_urls,
                allowed_sections=allowed_sections,
                max_pages=max_pages,
            )
            if not crawl_result.pages:
                details = " ".join(dict.fromkeys(crawl_result.errors))
                raise KnowledgeSyncError(
                    f"No readable pages were extracted. {details}".strip()
                )

            texts, metadatas, ids = _split_pages(crawl_result.pages)
            if not texts:
                raise KnowledgeSyncError("No text chunks were produced from the crawled pages.")

            await asyncio.to_thread(save_preview, new_index, crawl_result.pages)
            await asyncio.to_thread(_index_to_chroma, texts, metadatas, ids, new_index)

            async with async_session_maker() as session:
                kb = await _get_or_create_kb_config(session)
                kb.active_index = new_index
                kb.status = "ready"
                kb.page_count = len(crawl_result.pages)
                kb.chunk_count = len(texts)
                kb.last_synced_at = datetime.now(timezone.utc)
                kb.last_error = None
                session.add(kb)
                await session.commit()

            if old_index and old_index != new_index:
                await asyncio.to_thread(_delete_collection_safe, old_index)
                await asyncio.to_thread(_delete_preview_safe, old_index)

            return kb

        except Exception as exc:
            await asyncio.to_thread(_delete_collection_safe, new_index)
            await asyncio.to_thread(_delete_preview_safe, new_index)
            if isinstance(exc, (KnowledgeSyncError, UnsafeUrlError)):
                safe_error = str(exc)[:500]
            elif isinstance(exc, RateLimitError):
                if exc.code in {"insufficient_quota", "credit_balance_exhausted"}:
                    safe_error = "OpenAI embedding credits or quota are exhausted. Check the API project’s billing and limits."
                else:
                    safe_error = "OpenAI rate-limited the embedding request. Check the API project’s limits and retry."
            elif isinstance(exc, AuthenticationError):
                safe_error = "OpenAI rejected the configured API key."
            else:
                LOG.warning("Knowledge sync failed (%s)", type(exc).__name__)
                safe_error = "Knowledge sync failed. Check OpenAI configuration and local index storage."
            async with async_session_maker() as session:
                kb = await _get_or_create_kb_config(session)
                kb.status = "failed"
                kb.last_error = safe_error
                session.add(kb)
                await session.commit()
                await session.refresh(kb)
            raise

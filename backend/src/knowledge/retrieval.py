"""Simple retrieval helper querying the active Chroma collection."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

import chromadb
from langchain_openai import OpenAIEmbeddings
from sqlmodel import select

from src.config import Config
from src.db.main import async_session_maker
from src.db.models import KnowledgeConfig


@dataclass
class RetrievedChunk:
    text: str
    url: str
    title: str
    section: str = ""
    distance: float | None = None


def _query_chroma_sync(query: str, collection_name: str, top_k: int) -> list[RetrievedChunk]:
    if not collection_name or not Config.OPENAI_API_KEY:
        return []

    chroma_dir = Config.data_path / "chroma"
    if not chroma_dir.exists():
        return []

    client = chromadb.PersistentClient(path=str(chroma_dir))
    try:
        collection = client.get_collection(name=collection_name)
    except Exception:
        return []

    embeddings = OpenAIEmbeddings(
        model=Config.OPENAI_EMBEDDING_MODEL,
        api_key=Config.OPENAI_API_KEY,
    )
    query_vector = embeddings.embed_query(query)
    results = collection.query(
        query_embeddings=[query_vector],
        n_results=top_k,
        include=["documents", "metadatas", "distances"],
    )

    docs = (results.get("documents") or [[]])[0]
    metas = (results.get("metadatas") or [[]])[0]
    dists = (results.get("distances") or [[]])[0]

    chunks: list[RetrievedChunk] = []
    for doc, meta, dist in zip(docs, metas, dists):
        meta = meta or {}
        chunks.append(
            RetrievedChunk(
                text=doc,
                url=str(meta.get("url") or ""),
                title=str(meta.get("title") or ""),
                section=str(meta.get("section") or ""),
                distance=float(dist) if dist is not None else None,
            )
        )
    return chunks


async def retrieve_async(query: str, top_k: int = 4) -> list[RetrievedChunk]:
    """Retrieve the top-k relevant chunks from the active knowledge base index."""
    cleaned = query.strip()
    if not cleaned:
        return []

    async with async_session_maker() as session:
        kb = (await session.exec(select(KnowledgeConfig).limit(1))).first()
        active_index = kb.active_index if kb else ""

    if not active_index:
        return []

    return await asyncio.to_thread(_query_chroma_sync, cleaned, active_index, top_k)


def retrieve(query: str, top_k: int = 4) -> list[RetrievedChunk]:
    """Synchronous wrapper for :func:`retrieve_async`."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    if loop and loop.is_running():
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            return executor.submit(asyncio.run, retrieve_async(query, top_k=top_k)).result()
    return asyncio.run(retrieve_async(query, top_k=top_k))

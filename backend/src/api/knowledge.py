"""Admin endpoints for knowledge base status, section scanning, and syncing."""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.config import Config
from src.db.main import get_session
from src.db.models import KnowledgeConfig
from src.dependencies import require_admin
from src.knowledge.ingestion import _sync_lock, sync_knowledge_base
from src.knowledge.preview import read_preview
from src.knowledge.scraper import (
    UnsafeUrlError,
    same_site,
    scan_website_sections_async,
    validate_public_url,
)
from src.schemas import (
    KnowledgePage,
    KnowledgeScanRequest,
    KnowledgeScanResponse,
    KnowledgeStatusResponse,
    KnowledgeSyncRequest,
    SectionSummary,
)

router = APIRouter(
    prefix="/knowledge",
    tags=["knowledge"],
    dependencies=[Depends(require_admin)],
)

LOG = logging.getLogger(__name__)
_background_sync_tasks: set[asyncio.Task] = set()
_start_lock = asyncio.Lock()


def _finish_sync(task: asyncio.Task) -> None:
    _background_sync_tasks.discard(task)
    if task.cancelled():
        return
    error = task.exception()
    if error is not None:
        LOG.warning("Background knowledge sync failed (%s)", type(error).__name__)


async def _approved_website(raw_url: str) -> str:
    if not Config.MILLD_WEBSITE_URL.strip():
        raise HTTPException(status_code=400, detail="Configure MILLD_WEBSITE_URL on the server first.")
    approved = Config.MILLD_WEBSITE_URL.strip()
    if "://" not in approved:
        approved = f"https://{approved}"
    try:
        if not same_site(raw_url if "://" in raw_url else f"https://{raw_url}", approved):
            raise UnsafeUrlError("Use the official domain configured in MILLD_WEBSITE_URL.")
        return await asyncio.to_thread(validate_public_url, raw_url)
    except (UnsafeUrlError, ValueError) as exc:
        detail = str(exc) if isinstance(exc, UnsafeUrlError) else "Enter a valid website URL."
        raise HTTPException(status_code=400, detail=detail) from exc


async def _get_or_create_kb(session: AsyncSession) -> KnowledgeConfig:
    kb = (await session.exec(select(KnowledgeConfig).limit(1))).first()
    if kb is None:
        kb = KnowledgeConfig(website_url=Config.MILLD_WEBSITE_URL, status="idle")
        session.add(kb)
        await session.commit()
        await session.refresh(kb)
    return kb


def _to_status_response(kb: KnowledgeConfig) -> KnowledgeStatusResponse:
    return KnowledgeStatusResponse(
        website_url=kb.website_url,
        status=kb.status,
        page_count=kb.page_count,
        chunk_count=kb.chunk_count,
        last_synced_at=kb.last_synced_at,
        last_error=kb.last_error,
    )


@router.get("/status", response_model=KnowledgeStatusResponse)
async def get_knowledge_status(
    session: AsyncSession = Depends(get_session),
) -> KnowledgeStatusResponse:
    kb = await _get_or_create_kb(session)
    return _to_status_response(kb)


@router.get("/pages", response_model=list[KnowledgePage])
async def get_scraped_pages(
    session: AsyncSession = Depends(get_session),
) -> list[KnowledgePage]:
    kb = await _get_or_create_kb(session)
    if kb.active_index:
        try:
            pages = await asyncio.to_thread(read_preview, kb.active_index)
            return [KnowledgePage.model_validate(page) for page in pages]
        except FileNotFoundError:
            pass
    raise HTTPException(status_code=404, detail="Run a successful knowledge sync to view scraped pages.")


@router.post("/scan", response_model=KnowledgeScanResponse)
async def scan_knowledge_sections(
    payload: KnowledgeScanRequest | None = None,
    session: AsyncSession = Depends(get_session),
) -> KnowledgeScanResponse:
    kb = await _get_or_create_kb(session)
    raw_url = (payload.website_url if payload and payload.website_url else kb.website_url) or Config.MILLD_WEBSITE_URL
    if not raw_url.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Website URL is required.",
        )
    safe_url = await _approved_website(raw_url)

    scan = await scan_website_sections_async(safe_url)
    return KnowledgeScanResponse(
        url=scan.url,
        domain=scan.domain,
        total_pages=scan.total_pages,
        sections=[
            SectionSummary(
                section=s.section,
                label=s.label,
                count=s.count,
                samples=s.samples,
                urls=s.urls,
            )
            for s in scan.sections
        ],
        errors=scan.errors,
    )


@router.post(
    "/sync",
    response_model=KnowledgeStatusResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def start_knowledge_sync(
    payload: KnowledgeSyncRequest | None = None,
    session: AsyncSession = Depends(get_session),
) -> KnowledgeStatusResponse:
    kb = await _get_or_create_kb(session)
    if _sync_lock.locked() or _background_sync_tasks or kb.status == "running":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A knowledge base sync is already in progress.",
        )

    raw_url = (payload.website_url if payload and payload.website_url else kb.website_url) or Config.MILLD_WEBSITE_URL
    if not raw_url.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Website URL is required.",
        )

    safe_url = await _approved_website(raw_url)

    async with _start_lock:
        await session.refresh(kb)
        if _sync_lock.locked() or _background_sync_tasks or kb.status == "running":
            raise HTTPException(status_code=409, detail="A knowledge base sync is already in progress.")

        kb.website_url = safe_url
        kb.status = "running"
        kb.last_error = None
        session.add(kb)
        await session.commit()

        task = asyncio.create_task(
            sync_knowledge_base(
                safe_url,
                target_urls=payload.target_urls if payload else None,
                allowed_sections=payload.allowed_sections if payload else None,
            )
        )
        _background_sync_tasks.add(task)
        task.add_done_callback(_finish_sync)
        return _to_status_response(kb)

"""Complaint registration, deterministic owner routing, and idempotency service."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import timezone

from gspread.exceptions import APIError

from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.db.models import (
    VALID_COMPLAINT_CATEGORIES,
    Complaint,
    Employee,
    RoutingRule,
)
from src.services.google_sheets import (
    SheetsUnavailableError,
    append_complaint_row,
    update_complaint_details,
)


LOG = logging.getLogger(__name__)
_details_update_lock = asyncio.Lock()


@dataclass
class ComplaintResult:
    success: bool
    complaint_id: str | None
    category: str
    owner: str | None
    status: str  # "registered" | "failed" | "duplicate"
    error: str | None = None


async def resolve_owner(session: AsyncSession, category: str) -> Employee:
    """Look up the active employee assigned to ``category``."""
    if category not in VALID_COMPLAINT_CATEGORIES:
        raise ValueError(f"Invalid complaint category: {category}")

    rule = (
        await session.exec(select(RoutingRule).where(RoutingRule.category == category))
    ).first()
    if rule is None:
        raise RuntimeError(f"No routing rule configured for category '{category}'.")

    owner = (
        await session.exec(select(Employee).where(Employee.id == rule.employee_id))
    ).first()
    if owner is None or not owner.is_active:
        raise RuntimeError(f"Assigned owner for '{category}' is missing or inactive.")
    return owner


async def register_complaint(
    session: AsyncSession,
    *,
    conversation_id: str,
    idempotency_key: str,
    category: str,
    description: str,
    customer_name: str | None = None,
    order_id: str | None = None,
) -> ComplaintResult:
    """Persist a complaint locally, resolve its owner, and log it to Google Sheets."""
    if category not in VALID_COMPLAINT_CATEGORIES:
        return ComplaintResult(
            success=False,
            complaint_id=None,
            category=category,
            owner=None,
            status="failed",
            error=f"Invalid complaint category: {category}",
        )

    existing = (
        await session.exec(
            select(Complaint).where(Complaint.idempotency_key == idempotency_key)
        )
    ).first()
    if existing is not None:
        if existing.sheet_status == "registered":
            return ComplaintResult(
                success=True,
                complaint_id=existing.id,
                category=existing.category,
                owner=existing.owner_name,
                status="registered",
            )
        # Retry sheet delivery for a previously pending/failed idempotent record.
        owner = (
            await session.exec(select(Employee).where(Employee.id == existing.owner_id))
        ).first()
        owner_email = owner.email if owner else None
        return await _deliver_to_sheets(session, existing, owner_email=owner_email)

    try:
        owner = await resolve_owner(session, category)
    except Exception as exc:
        return ComplaintResult(
            success=False,
            complaint_id=None,
            category=category,
            owner=None,
            status="failed",
            error=str(exc),
        )

    assert owner.id is not None
    complaint = Complaint(
        conversation_id=conversation_id,
        category=category,
        description=description.strip(),
        customer_name=customer_name.strip() if customer_name else None,
        order_id=order_id.strip() if order_id else None,
        owner_id=owner.id,
        owner_name=owner.name,
        idempotency_key=idempotency_key,
        sheet_status="pending",
    )
    session.add(complaint)
    await session.commit()
    await session.refresh(complaint)

    return await _deliver_to_sheets(session, complaint, owner_email=owner.email)


async def _deliver_to_sheets(
    session: AsyncSession,
    complaint: Complaint,
    *,
    owner_email: str | None,
) -> ComplaintResult:
    created_at = complaint.created_at
    if created_at.tzinfo is None:
        # SQLite can return a naive datetime for a timestamp stored in UTC.
        created_at = created_at.replace(tzinfo=timezone.utc)
    try:
        await append_complaint_row(
            complaint_id=complaint.id,
            created_at_display=created_at.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
            conversation_id=complaint.conversation_id,
            customer_name=complaint.customer_name,
            order_id=complaint.order_id,
            description=complaint.description,
            category=complaint.category,
            owner_name=complaint.owner_name,
            owner_email=owner_email,
        )
        complaint.sheet_status = "registered"
        session.add(complaint)
        await session.commit()
        return ComplaintResult(
            success=True,
            complaint_id=complaint.id,
            category=complaint.category,
            owner=complaint.owner_name,
            status="registered",
        )
    except SheetsUnavailableError as exc:
        complaint.sheet_status = "failed"
        session.add(complaint)
        await session.commit()
        return ComplaintResult(
            success=False,
            complaint_id=complaint.id,
            category=complaint.category,
            owner=complaint.owner_name,
            status="failed",
            error=str(exc),
        )
    except Exception as exc:
        if isinstance(exc, APIError):
            LOG.warning("Google Sheets complaint delivery received HTTP %s", exc.response.status_code)
        else:
            LOG.warning("Google Sheets complaint delivery failed (%s)", type(exc).__name__)
        complaint.sheet_status = "failed"
        session.add(complaint)
        await session.commit()
        return ComplaintResult(
            success=False,
            complaint_id=complaint.id,
            category=complaint.category,
            owner=complaint.owner_name,
            status="failed",
            error="Complaint could not be logged to Google Sheets.",
        )

async def save_complaint_details(
    session: AsyncSession,
    *,
    conversation_id: str,
    complaint_id: str,
    customer_name: str | None,
    order_id: str | None,
) -> list[str] | None:
    customer_name = (customer_name or "").strip() or None
    order_id = (order_id or "").strip() or None
    if not customer_name and not order_id:
        return None

    async with _details_update_lock:
        result = await session.exec(
            select(Complaint).where(
                Complaint.id == complaint_id,
                Complaint.conversation_id == conversation_id,
                Complaint.sheet_status == "registered",
            )
        )
        complaint = result.first()
        if complaint is None:
            return None
        try:
            await update_complaint_details(complaint.id, conversation_id, customer_name, order_id)
            if customer_name is not None:
                complaint.customer_name = customer_name
            if order_id is not None:
                complaint.order_id = order_id
            await session.commit()
        except Exception as exc:
            await session.rollback()
            LOG.warning("Complaint details could not be confirmed (%s)", type(exc).__name__)
            return None
        return [
            field for field in ("customer_name", "order_id") if not getattr(complaint, field)
        ]

"""Public health and customer chat endpoints."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.agent import run_customer_agent
from src.db.main import get_session
from src.db.models import Complaint, Conversation, Message
from src.schemas import (
    ChatComplaint,
    ChatRequest,
    ChatResponse,
    ChatSource,
    HealthResponse,
)

LOG = logging.getLogger(__name__)

router = APIRouter(tags=["public"])


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(status="ok")


@router.post("/chat", response_model=ChatResponse)
async def chat(
    payload: ChatRequest,
    session: AsyncSession = Depends(get_session),
) -> ChatResponse:
    user_text = payload.message.strip()
    if not user_text:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Message cannot be empty.",
        )

    if payload.conversation_id:
        conversation = (
            await session.exec(
                select(Conversation).where(Conversation.id == payload.conversation_id)
            )
        ).first()
        if conversation is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Conversation not found.",
            )
    else:
        conversation = Conversation()
        session.add(conversation)
        await session.commit()
        await session.refresh(conversation)

    history = list(
        (
            await session.exec(
                select(Message)
                .where(Message.conversation_id == conversation.id)
                .order_by(Message.id)  # type: ignore[arg-type]
            )
        ).all()
    )
    existing_complaints = list(
        (
            await session.exec(
                select(Complaint)
                .where(Complaint.conversation_id == conversation.id)
                .order_by(Complaint.created_at)  # type: ignore[arg-type]
            )
        ).all()
    )

    session.add(
        Message(
            conversation_id=conversation.id,
            role="user",
            content=user_text,
        )
    )
    await session.commit()

    try:
        turn = await run_customer_agent(
            session,
            conversation_id=conversation.id,
            client_message_id=payload.client_message_id,
            user_message=user_text,
            history=history,
            existing_complaints=existing_complaints,
        )
    except Exception as exc:
        LOG.warning("Agent execution failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Customer support assistant is temporarily unavailable.",
        ) from exc

    session.add(
        Message(
            conversation_id=conversation.id,
            role="assistant",
            content=turn.message,
        )
    )
    await session.commit()

    return ChatResponse(
        conversation_id=conversation.id,
        message=turn.message,
        sources=[ChatSource(url=s["url"], title=s["title"]) for s in turn.sources],
        complaints=[
            ChatComplaint(id=c["id"], category=c["category"], status=c["status"])
            for c in turn.complaints
        ],
    )

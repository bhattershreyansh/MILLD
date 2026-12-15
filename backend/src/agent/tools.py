"""Request-scoped LangChain tools for knowledge retrieval and complaint registration."""

from __future__ import annotations

import json
from typing import Annotated, Literal

from langchain_core.tools import tool
from pydantic import BaseModel, Field
from sqlmodel.ext.asyncio.session import AsyncSession

from src.knowledge.retrieval import retrieve_async
from src.services.complaints import register_complaint as register_complaint_service
from src.services.complaints import save_complaint_details


class ComplaintInput(BaseModel):
    category: Literal["quality", "torn_packet", "late_delivery", "other"] = Field(
        description="Complaint category: quality, torn_packet, late_delivery, or other."
    )
    description: str = Field(
        description="Concise summary of the customer's actual complaint."
    )
    customer_name: str | None = Field(
        default=None,
        description="Customer name if provided in the conversation.",
    )
    order_id: str | None = Field(
        default=None,
        description="Order ID if provided in the conversation.",
    )


def build_agent_tools(
    session: AsyncSession,
    *,
    conversation_id: str,
    client_message_id: str,
    sources_out: list[dict[str, str]],
    complaints_out: list[dict[str, str]],
) -> list:
    """Create tools bound to the current request's DB session and idempotency context."""
    seen_urls: set[str] = set()

    @tool
    async def search_knowledge_base(query: str) -> str:
        """Search the official MILLD website knowledge base for product, nutrition, shipping, or policy facts."""
        chunks = await retrieve_async(query, top_k=4)
        if not chunks:
            return "No relevant information found in the MILLD knowledge base."

        formatted: list[str] = []
        for idx, chunk in enumerate(chunks, start=1):
            if chunk.url and chunk.url not in seen_urls:
                seen_urls.add(chunk.url)
                sources_out.append({"url": chunk.url, "title": chunk.title or chunk.url})
            formatted.append(
                f"[{idx}] Title: {chunk.title}\nSource: {chunk.url}\nContent:\n{chunk.text}"
            )
        return "\n\n---\n\n".join(formatted)

    @tool(args_schema=ComplaintInput)
    async def register_complaint(
        category: Literal["quality", "torn_packet", "late_delivery", "other"],
        description: str,
        customer_name: str | None = None,
        order_id: str | None = None,
    ) -> str:
        """Register an actual customer complaint and log it to Google Sheets."""
        idempotency_key = f"{conversation_id}:{client_message_id}:{category}"
        result = await register_complaint_service(
            session,
            conversation_id=conversation_id,
            idempotency_key=idempotency_key,
            category=category,
            description=description,
            customer_name=customer_name,
            order_id=order_id,
        )
        if result.complaint_id:
            complaints_out.append(
                {
                    "id": result.complaint_id,
                    "category": result.category,
                    "status": result.status,
                }
            )
        return json.dumps(
            {
                "success": result.success,
                "complaint_id": result.complaint_id,
                "category": result.category,
                "owner": result.owner,
                "status": result.status,
                "error": result.error,
            }
        )

    @tool
    async def add_complaint_details(
        complaint_id: str,
        customer_name: Annotated[str | None, Field(max_length=200)] = None,
        order_id: Annotated[str | None, Field(max_length=200)] = None,
    ) -> str:
        """Save customer-provided details on a registered ticket in this conversation."""
        missing_details = await save_complaint_details(
            session,
            conversation_id=conversation_id,
            complaint_id=complaint_id,
            customer_name=customer_name,
            order_id=order_id,
        )
        return json.dumps({
            "success": missing_details is not None,
            "status": "updated" if missing_details is not None else "unconfirmed",
            "missing_details": missing_details,
        })

    return [search_knowledge_base, register_complaint, add_complaint_details]

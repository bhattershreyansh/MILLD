"""Single LangChain ReAct-style agent with native structured tool calling."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

from langchain.agents import create_agent
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_openai import ChatOpenAI
from sqlmodel.ext.asyncio.session import AsyncSession

from src.agent.prompts import SYSTEM_PROMPT
from src.agent.tools import build_agent_tools
from src.config import Config
from src.db.models import Complaint, Message


@dataclass
class AgentTurnResult:
    message: str
    sources: list[dict[str, str]] = field(default_factory=list)
    complaints: list[dict[str, str]] = field(default_factory=list)


def _extract_final_text(messages: list[BaseMessage]) -> str:
    for msg in reversed(messages):
        if isinstance(msg, AIMessage):
            content = msg.content
            if isinstance(content, str):
                return content.strip()
            if isinstance(content, list):
                parts = [
                    str(block.get("text", ""))
                    for block in content
                    if isinstance(block, dict) and block.get("type") == "text"
                ]
                joined = "".join(parts).strip()
                if joined:
                    return joined
    return "I'm sorry, I couldn't generate a response right now. Please try again."


async def run_customer_agent(
    session: AsyncSession,
    *,
    conversation_id: str,
    client_message_id: str,
    user_message: str,
    history: list[Message] | None = None,
    existing_complaints: list[Complaint] | None = None,
) -> AgentTurnResult:
    """Execute one customer turn using LangChain's native tool-calling agent."""
    if not Config.OPENAI_API_KEY:
        raise RuntimeError("OPENAI_API_KEY is not configured.")

    sources_out: list[dict[str, str]] = []
    complaints_out: list[dict[str, str]] = []

    tools = build_agent_tools(
        session,
        conversation_id=conversation_id,
        client_message_id=client_message_id,
        sources_out=sources_out,
        complaints_out=complaints_out,
    )

    system_prompt = SYSTEM_PROMPT
    if existing_complaints:
        summary = ", ".join(
            f"{c.id} ({c.category}, status={c.sheet_status}, "
            f"name on file={bool(c.customer_name)}, order ID on file={bool(c.order_id)})"
            for c in existing_complaints
        )
        system_prompt += (
            f"\n\nExisting complaints already logged in this conversation: {summary}. "
            "Do not register a duplicate ticket for the same issue."
        )

    llm = ChatOpenAI(
        model=Config.OPENAI_CHAT_MODEL,
        api_key=Config.OPENAI_API_KEY,
        timeout=45.0,
    )

    agent = create_agent(
        model=llm,
        tools=tools,
        system_prompt=system_prompt,
    )

    lc_messages: list[BaseMessage] = []
    for msg in (history or [])[-12:]:
        if msg.role == "user":
            lc_messages.append(HumanMessage(content=msg.content))
        elif msg.role == "assistant":
            lc_messages.append(AIMessage(content=msg.content))
    lc_messages.append(HumanMessage(content=user_message))

    result = await asyncio.wait_for(
        agent.ainvoke({"messages": lc_messages}, config={"recursion_limit": 10}),
        timeout=60.0,
    )

    reply_text = _extract_final_text(result.get("messages", []))
    return AgentTurnResult(
        message=reply_text,
        sources=sources_out,
        complaints=complaints_out,
    )

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional
from uuid import uuid4

from sqlmodel import Field, SQLModel

VALID_COMPLAINT_CATEGORIES: tuple[str, ...] = (
    "quality",
    "torn_packet",
    "late_delivery",
    "other",
)


def utcnow() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class Employee(SQLModel, table=True):
    __tablename__ = "employees"

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(max_length=120)
    email: Optional[str] = Field(default=None, max_length=255)
    department: str = Field(max_length=120)
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=utcnow)


class RoutingRule(SQLModel, table=True):
    __tablename__ = "routing_rules"

    category: str = Field(primary_key=True, max_length=64)
    employee_id: int = Field(foreign_key="employees.id")


class KnowledgeConfig(SQLModel, table=True):
    __tablename__ = "knowledge_config"

    id: Optional[int] = Field(default=None, primary_key=True)
    website_url: str = Field(default="", max_length=512)
    active_index: str = Field(default="", max_length=128)
    status: str = Field(default="idle", max_length=32)
    page_count: int = Field(default=0)
    chunk_count: int = Field(default=0)
    last_synced_at: Optional[datetime] = Field(default=None)
    last_error: Optional[str] = Field(default=None, max_length=1000)


class Conversation(SQLModel, table=True):
    __tablename__ = "conversations"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=64)
    created_at: datetime = Field(default_factory=utcnow)


class Message(SQLModel, table=True):
    __tablename__ = "messages"

    id: Optional[int] = Field(default=None, primary_key=True)
    conversation_id: str = Field(foreign_key="conversations.id", index=True, max_length=64)
    role: str = Field(max_length=32)
    content: str
    created_at: datetime = Field(default_factory=utcnow)


class Complaint(SQLModel, table=True):
    __tablename__ = "complaints"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=64)
    conversation_id: str = Field(foreign_key="conversations.id", index=True, max_length=64)
    category: str = Field(max_length=64)
    description: str
    customer_name: Optional[str] = Field(default=None, max_length=120)
    order_id: Optional[str] = Field(default=None, max_length=120)
    owner_id: int = Field(foreign_key="employees.id")
    owner_name: str = Field(max_length=120)
    idempotency_key: str = Field(unique=True, index=True, max_length=128)
    sheet_status: str = Field(default="pending", max_length=32)
    created_at: datetime = Field(default_factory=utcnow)

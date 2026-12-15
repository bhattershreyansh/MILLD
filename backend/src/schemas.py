"""Pydantic request and response schemas for the MILLD AI API."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str = "ok"


class ChatRequest(BaseModel):
    conversation_id: Optional[str] = Field(default=None, max_length=64)
    message: str = Field(min_length=1, max_length=2000)
    client_message_id: str = Field(min_length=1, max_length=128)


class ChatSource(BaseModel):
    url: str
    title: str


class ChatComplaint(BaseModel):
    id: str
    category: str
    status: str


class ChatResponse(BaseModel):
    conversation_id: str
    message: str
    sources: list[ChatSource] = Field(default_factory=list)
    complaints: list[ChatComplaint] = Field(default_factory=list)


class KnowledgeStatusResponse(BaseModel):
    website_url: str
    status: str
    page_count: int
    chunk_count: int
    last_synced_at: Optional[datetime] = None
    last_error: Optional[str] = None


class KnowledgePage(BaseModel):
    url: str
    title: str
    text: str


class KnowledgeScanRequest(BaseModel):
    website_url: Optional[str] = Field(default=None, max_length=512)


class SectionSummary(BaseModel):
    section: str
    label: str
    count: int
    samples: list[str] = Field(default_factory=list)
    urls: list[str] = Field(default_factory=list)


class KnowledgeScanResponse(BaseModel):
    url: str
    domain: str
    total_pages: int
    sections: list[SectionSummary] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class KnowledgeSyncRequest(BaseModel):
    website_url: Optional[str] = Field(default=None, max_length=512)
    target_urls: Optional[list[str]] = None
    allowed_sections: Optional[list[str]] = None


class EmployeeCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: Optional[str] = Field(default=None, max_length=255)
    department: str = Field(min_length=1, max_length=120)


class EmployeeUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    email: Optional[str] = Field(default=None, max_length=255)
    department: Optional[str] = Field(default=None, min_length=1, max_length=120)
    is_active: Optional[bool] = None


class EmployeeResponse(BaseModel):
    id: int
    name: str
    email: Optional[str] = None
    department: str
    is_active: bool
    created_at: datetime


class RoutingRuleResponse(BaseModel):
    category: str
    employee_id: int
    employee_name: str
    department: str


class RoutingRuleUpdate(BaseModel):
    employee_id: int


class GoogleSheetsStatusResponse(BaseModel):
    state: str
    configured: bool
    connected: bool
    spreadsheet_url: Optional[str] = None
    worksheet_name: str
    error: Optional[str] = None

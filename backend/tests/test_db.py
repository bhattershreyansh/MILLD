"""Unit tests for SQLite models, foreign keys, and startup seeding."""

from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlmodel import SQLModel, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.db.models import Employee, KnowledgeConfig, RoutingRule
from src.db.seed import seed_database


async def _make_test_session(tmp_path):
    db_path = tmp_path / "test.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}", echo=False)

    @event.listens_for(engine.sync_engine, "connect")
    def _fk_on(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)

    maker = sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    return engine, maker


def test_seed_database_is_idempotent(tmp_path):
    async def _run():
        engine, maker = await _make_test_session(tmp_path)
        try:
            async with maker() as session:
                await seed_database(session)
                await seed_database(session)

                employees = (await session.exec(select(Employee))).all()
                rules = (await session.exec(select(RoutingRule))).all()
                kb = (await session.exec(select(KnowledgeConfig))).all()

                assert len(employees) == 4
                assert {e.name for e in employees} == {"Rahul", "Priya", "Amit", "Neha"}
                assert len(rules) == 4
                assert {r.category for r in rules} == {
                    "quality",
                    "torn_packet",
                    "late_delivery",
                    "other",
                }
                assert len(kb) == 1
                assert kb[0].status == "idle"
        finally:
            await engine.dispose()

    asyncio.run(_run())


def test_foreign_keys_are_enforced(tmp_path):
    async def _run():
        engine, maker = await _make_test_session(tmp_path)
        try:
            async with maker() as session:
                session.add(RoutingRule(category="quality", employee_id=9999))
                with pytest.raises(IntegrityError):
                    await session.commit()
        finally:
            await engine.dispose()

    asyncio.run(_run())


def test_stale_running_knowledge_sync_recovers_on_startup(tmp_path):
    async def _run():
        engine, maker = await _make_test_session(tmp_path)
        try:
            async with maker() as session:
                session.add(KnowledgeConfig(website_url="https://milld.in", status="running"))
                await session.commit()

            async with maker() as session:
                await seed_database(session)
                kb = (await session.exec(select(KnowledgeConfig))).first()
                assert kb is not None
                assert kb.status == "failed"
                assert "restart" in (kb.last_error or "").lower()
        finally:
            await engine.dispose()

    asyncio.run(_run())

"""Idempotent startup seeding for fictional demo employees, routing rules, and knowledge config."""

from __future__ import annotations

from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.config import Config
from src.db.models import Employee, KnowledgeConfig, RoutingRule

DEMO_EMPLOYEES: tuple[tuple[str, str, str], ...] = (
    ("Rahul", "Quality", "quality"),
    ("Priya", "Packaging", "torn_packet"),
    ("Amit", "Logistics", "late_delivery"),
    ("Neha", "Customer Support", "other"),
)


async def seed_database(session: AsyncSession) -> None:
    """Seed fictional demo employees, default routing rules, and initial knowledge config."""
    existing_employee = (await session.exec(select(Employee).limit(1))).first()
    if existing_employee is None:
        category_to_employee: dict[str, Employee] = {}
        for name, department, category in DEMO_EMPLOYEES:
            emp = Employee(name=name, email=None, department=department, is_active=True)
            session.add(emp)
            category_to_employee[category] = emp

        await session.flush()

        for category, emp in category_to_employee.items():
            assert emp.id is not None
            session.add(RoutingRule(category=category, employee_id=emp.id))

    existing_kb = (await session.exec(select(KnowledgeConfig).limit(1))).first()
    if existing_kb is None:
        session.add(
            KnowledgeConfig(
                website_url=Config.MILLD_WEBSITE_URL,
                status="idle",
            )
        )
    elif existing_kb.status == "running":
        # Recover stale running state left behind by an unclean process restart.
        existing_kb.status = "failed"
        existing_kb.last_error = "Previous sync interrupted by server restart."

    await session.commit()

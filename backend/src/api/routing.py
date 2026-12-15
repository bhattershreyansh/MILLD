"""Admin endpoints for deterministic complaint category routing rules."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.db.main import get_session
from src.db.models import VALID_COMPLAINT_CATEGORIES, Employee, RoutingRule
from src.dependencies import require_admin
from src.schemas import RoutingRuleResponse, RoutingRuleUpdate

router = APIRouter(
    prefix="/routing-rules",
    tags=["routing"],
    dependencies=[Depends(require_admin)],
)


@router.get("", response_model=list[RoutingRuleResponse])
async def list_routing_rules(
    session: AsyncSession = Depends(get_session),
) -> list[RoutingRuleResponse]:
    rules = list((await session.exec(select(RoutingRule))).all())
    employees = {
        e.id: e
        for e in (await session.exec(select(Employee))).all()
        if e.id is not None
    }

    order_index = {cat: idx for idx, cat in enumerate(VALID_COMPLAINT_CATEGORIES)}
    rules.sort(key=lambda r: order_index.get(r.category, 999))

    response: list[RoutingRuleResponse] = []
    for rule in rules:
        emp = employees.get(rule.employee_id)
        response.append(
            RoutingRuleResponse(
                category=rule.category,
                employee_id=rule.employee_id,
                employee_name=emp.name if emp else "Unknown",
                department=emp.department if emp else "",
            )
        )
    return response


@router.put("/{category}", response_model=RoutingRuleResponse)
async def update_routing_rule(
    category: str,
    payload: RoutingRuleUpdate,
    session: AsyncSession = Depends(get_session),
) -> RoutingRuleResponse:
    if category not in VALID_COMPLAINT_CATEGORIES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid category '{category}'.",
        )

    emp = (
        await session.exec(select(Employee).where(Employee.id == payload.employee_id))
    ).first()
    if emp is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found.")
    if not emp.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot assign routing rule to an inactive employee.",
        )

    rule = (
        await session.exec(select(RoutingRule).where(RoutingRule.category == category))
    ).first()
    if rule is None:
        rule = RoutingRule(category=category, employee_id=payload.employee_id)
    else:
        rule.employee_id = payload.employee_id

    session.add(rule)
    await session.commit()
    await session.refresh(rule)

    return RoutingRuleResponse(
        category=rule.category,
        employee_id=rule.employee_id,
        employee_name=emp.name,
        department=emp.department,
    )

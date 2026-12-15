"""Admin endpoints for managing fictional demo employees."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.db.main import get_session
from src.db.models import Employee, RoutingRule
from src.dependencies import require_admin
from src.schemas import EmployeeCreate, EmployeeResponse, EmployeeUpdate

router = APIRouter(
    prefix="/employees",
    tags=["employees"],
    dependencies=[Depends(require_admin)],
)


@router.get("", response_model=list[EmployeeResponse])
async def list_employees(
    session: AsyncSession = Depends(get_session),
) -> list[Employee]:
    result = await session.exec(select(Employee).order_by(Employee.id))  # type: ignore[arg-type]
    return list(result.all())


@router.post("", response_model=EmployeeResponse, status_code=status.HTTP_201_CREATED)
async def create_employee(
    payload: EmployeeCreate,
    session: AsyncSession = Depends(get_session),
) -> Employee:
    emp = Employee(
        name=payload.name.strip(),
        email=payload.email.strip() if payload.email else None,
        department=payload.department.strip(),
        is_active=True,
    )
    session.add(emp)
    await session.commit()
    await session.refresh(emp)
    return emp


@router.patch("/{employee_id}", response_model=EmployeeResponse)
async def update_employee(
    employee_id: int,
    payload: EmployeeUpdate,
    session: AsyncSession = Depends(get_session),
) -> Employee:
    emp = (await session.exec(select(Employee).where(Employee.id == employee_id))).first()
    if emp is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found.")

    if payload.is_active is False and emp.is_active:
        assigned = (
            await session.exec(select(RoutingRule).where(RoutingRule.employee_id == employee_id))
        ).first()
        if assigned is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Reassign active routing rules before deactivating this employee.",
            )

    if payload.name is not None:
        emp.name = payload.name.strip()
    if payload.email is not None:
        emp.email = payload.email.strip() or None
    if payload.department is not None:
        emp.department = payload.department.strip()
    if payload.is_active is not None:
        emp.is_active = payload.is_active

    session.add(emp)
    await session.commit()
    await session.refresh(emp)
    return emp


@router.delete("/{employee_id}", response_model=EmployeeResponse)
async def deactivate_employee(
    employee_id: int,
    session: AsyncSession = Depends(get_session),
) -> Employee:
    emp = (await session.exec(select(Employee).where(Employee.id == employee_id))).first()
    if emp is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found.")

    assigned = (
        await session.exec(select(RoutingRule).where(RoutingRule.employee_id == employee_id))
    ).first()
    if assigned is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Reassign active routing rules before deactivating this employee.",
        )

    emp.is_active = False
    session.add(emp)
    await session.commit()
    await session.refresh(emp)
    return emp

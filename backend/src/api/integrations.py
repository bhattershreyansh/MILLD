"""Admin endpoints for external integration status (Google Sheets)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from src.dependencies import require_admin
from src.schemas import GoogleSheetsStatusResponse
from src.services.google_sheets import check_sheets_status

router = APIRouter(
    prefix="/integrations",
    tags=["integrations"],
    dependencies=[Depends(require_admin)],
)


@router.get("/google-sheets/status", response_model=GoogleSheetsStatusResponse)
async def get_google_sheets_status() -> GoogleSheetsStatusResponse:
    st = await check_sheets_status()
    return GoogleSheetsStatusResponse(
        state=st.state,
        configured=st.configured,
        connected=st.connected,
        spreadsheet_url=st.spreadsheet_url,
        worksheet_name=st.worksheet_name,
        error=st.error,
    )

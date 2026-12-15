"""Thin Google Sheets integration layer using gspread and a service account."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path

import gspread

from src.config import Config

LOG = logging.getLogger(__name__)

WORKSHEET_HEADERS: list[str] = [
    "Complaint ID",
    "Created At (UTC)",
    "Conversation ID",
    "Customer Name",
    "Order ID",
    "Description",
    "Category",
    "Assigned Owner",
    "Owner Email",
    "Status",
]


class SheetsUnavailableError(RuntimeError):
    """Raised when Google Sheets is not configured or cannot be reached."""


@dataclass
class SheetsStatus:
    state: str  # "unconfigured" | "connected" | "unavailable"
    configured: bool
    connected: bool
    spreadsheet_url: str | None = None
    worksheet_name: str = ""
    error: str | None = None


def _resolve_credentials_path() -> Path | None:
    raw = Config.GOOGLE_APPLICATION_CREDENTIALS.strip()
    if not raw:
        return None
    p = Path(raw)
    if not p.is_absolute():
        p = (Path(__file__).resolve().parents[3] / p).resolve()
    return p


def is_sheets_configured() -> bool:
    creds = _resolve_credentials_path()
    return bool(creds and creds.is_file() and Config.GOOGLE_SHEET_ID.strip())


def _spreadsheet_url() -> str | None:
    sheet_id = Config.GOOGLE_SHEET_ID.strip()
    if not sheet_id:
        return None
    return f"https://docs.google.com/spreadsheets/d/{sheet_id}"


def _open_worksheet_sync():
    creds_path = _resolve_credentials_path()
    sheet_id = Config.GOOGLE_SHEET_ID.strip()
    worksheet_name = Config.GOOGLE_WORKSHEET_NAME.strip() or "Complaints"

    if not creds_path or not creds_path.is_file() or not sheet_id:
        raise SheetsUnavailableError("Google Sheets integration is not configured.")

    try:
        client = gspread.service_account(filename=str(creds_path))
        client.set_timeout((5, 15))
        spreadsheet = client.open_by_key(sheet_id)
        return spreadsheet.worksheet(worksheet_name)
    except gspread.WorksheetNotFound as exc:
        raise SheetsUnavailableError("The configured worksheet does not exist.") from exc
    except SheetsUnavailableError:
        raise
    except Exception as exc:
        LOG.warning("Google Sheets connection failed: %s", type(exc).__name__)
        raise SheetsUnavailableError("Unable to access the configured Google Sheet.") from exc


def _worksheet_needs_header(worksheet: gspread.Worksheet) -> bool:
    first_row = worksheet.row_values(1)
    if first_row == WORKSHEET_HEADERS:
        return False
    if not first_row:
        rows = worksheet.get_all_values(value_render_option="FORMULA")
        if not any(value != "" and value is not None for row in rows for value in row):
            return True
    raise SheetsUnavailableError(
        "This worksheet has data but lacks the complaint headers in row 1. "
        "Use a new blank worksheet for complaints."
    )


def _check_status_sync() -> SheetsStatus:
    worksheet_name = Config.GOOGLE_WORKSHEET_NAME.strip() or "Complaints"
    url = _spreadsheet_url()
    if not is_sheets_configured():
        return SheetsStatus(
            state="unconfigured",
            configured=False,
            connected=False,
            spreadsheet_url=url,
            worksheet_name=worksheet_name,
            error="Google Sheets credentials or spreadsheet ID not configured.",
        )
    try:
        worksheet = _open_worksheet_sync()
        _worksheet_needs_header(worksheet)
        return SheetsStatus(
            state="connected",
            configured=True,
            connected=True,
            spreadsheet_url=url,
            worksheet_name=worksheet_name,
        )
    except SheetsUnavailableError as exc:
        return SheetsStatus(
            state="unavailable",
            configured=True,
            connected=False,
            spreadsheet_url=url,
            worksheet_name=worksheet_name,
            error=str(exc),
        )
    except Exception as exc:
        LOG.warning("Google Sheets worksheet layout check failed (%s)", type(exc).__name__)
        return SheetsStatus(
            state="unavailable",
            configured=True,
            connected=False,
            spreadsheet_url=url,
            worksheet_name=worksheet_name,
            error="Unable to check the configured worksheet.",
        )


def _append_complaint_row_sync(
    *,
    complaint_id: str,
    created_at_display: str,
    conversation_id: str,
    customer_name: str | None,
    order_id: str | None,
    description: str,
    category: str,
    owner_name: str,
    owner_email: str | None,
) -> None:
    worksheet = _open_worksheet_sync()

    if _worksheet_needs_header(worksheet):
        worksheet.append_row(WORKSHEET_HEADERS, value_input_option="RAW")

    # Guard against duplicate rows if retrying an ambiguous write.
    existing_ids = worksheet.col_values(1)
    if complaint_id in existing_ids:
        return

    row = [
        complaint_id,
        created_at_display,
        conversation_id,
        customer_name or "",
        order_id or "",
        description,
        category,
        owner_name,
        owner_email or "",
        "Open",
    ]
    worksheet.append_row(row, value_input_option="RAW")


async def check_sheets_status() -> SheetsStatus:
    """Verify actual access to the configured Google Sheet."""
    return await asyncio.to_thread(_check_status_sync)


async def append_complaint_row(
    *,
    complaint_id: str,
    created_at_display: str,
    conversation_id: str,
    customer_name: str | None,
    order_id: str | None,
    description: str,
    category: str,
    owner_name: str,
    owner_email: str | None,
) -> None:
    """Append a complaint row to Google Sheets without blocking the event loop."""
    await asyncio.to_thread(
        _append_complaint_row_sync,
        complaint_id=complaint_id,
        created_at_display=created_at_display,
        conversation_id=conversation_id,
        customer_name=customer_name,
        order_id=order_id,
        description=description,
        category=category,
        owner_name=owner_name,
        owner_email=owner_email,
    )


def _update_complaint_details_sync(
    complaint_id: str,
    conversation_id: str,
    customer_name: str | None,
    order_id: str | None,
) -> None:
    worksheet = _open_worksheet_sync()
    if _worksheet_needs_header(worksheet):
        raise SheetsUnavailableError("The registered complaint row could not be found.")

    matches = [
        row for row, value in enumerate(worksheet.col_values(1), start=1)
        if value == complaint_id
    ]
    if len(matches) != 1:
        raise SheetsUnavailableError("The registered complaint row could not be identified.")
    row = matches[0]
    if worksheet.acell(f"C{row}").value != conversation_id:
        raise SheetsUnavailableError("The registered complaint row could not be verified.")

    updates = []
    if customer_name is not None:
        updates.append({"range": f"D{row}", "values": [[customer_name]]})
    if order_id is not None:
        updates.append({"range": f"E{row}", "values": [[order_id]]})
    worksheet.batch_update(updates, value_input_option="RAW")


async def update_complaint_details(
    complaint_id: str,
    conversation_id: str,
    customer_name: str | None,
    order_id: str | None,
) -> None:
    await asyncio.to_thread(
        _update_complaint_details_sync, complaint_id, conversation_id, customer_name, order_id
    )

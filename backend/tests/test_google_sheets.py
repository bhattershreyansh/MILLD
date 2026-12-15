from unittest.mock import Mock

import pytest

from src.services.google_sheets import SheetsUnavailableError, _worksheet_needs_header


@pytest.mark.parametrize("rows", [[], [[]], [["", ""]]])
def test_empty_worksheet_allows_header_initialization(rows):
    worksheet = Mock()
    worksheet.row_values.return_value = []
    worksheet.get_all_values.return_value = rows

    assert _worksheet_needs_header(worksheet)
    worksheet.get_all_values.assert_called_once_with(value_render_option="FORMULA")


@pytest.mark.parametrize("value", ["Existing data", 0, False, '=IF(TRUE,"","")'])
def test_populated_worksheet_with_blank_first_row_rejects_initialization(value):
    worksheet = Mock()
    worksheet.row_values.return_value = []
    worksheet.get_all_values.return_value = [[], [value]]

    with pytest.raises(SheetsUnavailableError, match="lacks the complaint headers"):
        _worksheet_needs_header(worksheet)


def test_update_details_targets_existing_row_and_preserves_omitted_fields(monkeypatch):
    from src.services.google_sheets import WORKSHEET_HEADERS, _update_complaint_details_sync

    worksheet = Mock()
    worksheet.row_values.return_value = WORKSHEET_HEADERS
    worksheet.col_values.return_value = ["Complaint ID", "another-ticket", "target-ticket"]
    worksheet.acell.return_value.value = "conversation"
    monkeypatch.setattr("src.services.google_sheets._open_worksheet_sync", lambda: worksheet)

    _update_complaint_details_sync("target-ticket", "conversation", None, "m-002")

    worksheet.acell.assert_called_once_with("C3")
    worksheet.batch_update.assert_called_once_with(
        [{"range": "E3", "values": [["m-002"]]}], value_input_option="RAW"
    )
    worksheet.append_row.assert_not_called()


def test_update_details_refuses_mismatched_conversation(monkeypatch):
    from src.services.google_sheets import WORKSHEET_HEADERS, _update_complaint_details_sync

    worksheet = Mock()
    worksheet.row_values.return_value = WORKSHEET_HEADERS
    worksheet.col_values.return_value = ["Complaint ID", "target-ticket"]
    worksheet.acell.return_value.value = "different-conversation"
    monkeypatch.setattr("src.services.google_sheets._open_worksheet_sync", lambda: worksheet)

    with pytest.raises(SheetsUnavailableError, match="could not be verified"):
        _update_complaint_details_sync("target-ticket", "conversation", "Test Customer", "m-002")
    worksheet.batch_update.assert_not_called()

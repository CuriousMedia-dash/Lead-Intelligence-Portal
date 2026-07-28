"""Google Sheets sink. Appends only rows whose dedupe_key isn't already present."""

from __future__ import annotations

import logging
import os

import gspread
from google.oauth2.service_account import Credentials

from scrapers.base import COLUMNS, Lead

log = logging.getLogger(__name__)

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.file",
]


class SheetSink:
    def __init__(self, spreadsheet_id: str | None = None, creds_path: str | None = None):
        self.spreadsheet_id = spreadsheet_id or os.environ["GOOGLE_SHEET_ID"]
        creds_path = creds_path or os.environ.get(
            "GOOGLE_APPLICATION_CREDENTIALS", "service_account.json"
        )
        creds = Credentials.from_service_account_file(creds_path, scopes=SCOPES)
        self.client = gspread.authorize(creds)
        self.spreadsheet = self.client.open_by_key(self.spreadsheet_id)

    def _worksheet(self, tab: str):
        try:
            ws = self.spreadsheet.worksheet(tab)
        except gspread.WorksheetNotFound:
            ws = self.spreadsheet.add_worksheet(title=tab, rows=1000, cols=len(COLUMNS))
            ws.append_row(COLUMNS, value_input_option="RAW")
            ws.freeze(rows=1)
            log.info("created tab %r", tab)
        return ws

    def existing_keys(self, tab: str) -> set[str]:
        ws = self._worksheet(tab)
        col = COLUMNS.index("dedupe_key") + 1
        return {k for k in ws.col_values(col)[1:] if k}

    def push(self, leads: list[Lead], tab: str = "leads") -> int:
        if not leads:
            return 0
        ws = self._worksheet(tab)
        known = self.existing_keys(tab)

        rows = [l.to_row(COLUMNS) for l in leads if l.dedupe_key not in known]
        if not rows:
            log.info("nothing new for %r", tab)
            return 0

        # one batched write, not one call per row - the API quota is per-request
        ws.append_rows(rows, value_input_option="USER_ENTERED", table_range="A1")
        log.info("appended %d new rows to %r (%d skipped as duplicates)",
                 len(rows), tab, len(leads) - len(rows))
        return len(rows)

"""
Verifies Google Sheets auth on its own, so credential problems don't get
tangled up with pipeline problems.

    python test_sheets.py
"""

from __future__ import annotations

import json
import os
import sys

from dotenv import load_dotenv

load_dotenv()


def fail(msg: str, fix: str) -> None:
    print(f"\n  FAILED: {msg}")
    print(f"  FIX:    {fix}\n")
    sys.exit(1)


def main() -> None:
    print("1. Checking .env ...")
    sheet_id = os.environ.get("GOOGLE_SHEET_ID")
    if not sheet_id:
        fail("GOOGLE_SHEET_ID not set",
             "Create a .env file in this folder with GOOGLE_SHEET_ID=your_id "
             "(check it isn't saved as .env.txt)")
    print(f"   sheet id: {sheet_id[:12]}...")

    creds_path = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", "service_account.json")

    print("2. Checking credentials file ...")
    if not os.path.exists(creds_path):
        fail(f"{creds_path} not found in {os.getcwd()}",
             "Download the service account JSON key and rename it to service_account.json")

    with open(creds_path) as fh:
        info = json.load(fh)
    email = info.get("client_email", "")
    if not email:
        fail("no client_email in the JSON",
             "You may have downloaded an OAuth client secret instead of a "
             "service account key. Re-do: Credentials > Service account > Keys > JSON")
    print(f"   service account: {email}")

    print("3. Authorising ...")
    try:
        import gspread
        from google.oauth2.service_account import Credentials
    except ImportError as exc:
        fail(f"missing package: {exc.name}",
             "pip install gspread google-auth python-dotenv")

    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive.file",
    ]
    creds = Credentials.from_service_account_file(creds_path, scopes=scopes)
    client = gspread.authorize(creds)
    print("   ok")

    print("4. Opening the spreadsheet ...")
    try:
        sheet = client.open_by_key(sheet_id)
    except Exception as exc:
        text = str(exc)
        if "PERMISSION_DENIED" in text or "403" in text:
            fail("permission denied",
                 f"Open your Sheet > Share > add {email} as Editor")
        if "404" in text or "not found" in text.lower():
            fail("spreadsheet not found",
                 "GOOGLE_SHEET_ID is wrong. Copy the part of the URL between "
                 "/d/ and /edit")
        if "API has not been used" in text or "SERVICE_DISABLED" in text:
            fail("API not enabled",
                 "Enable BOTH Google Sheets API and Google Drive API in the "
                 "Cloud console for this project")
        fail(text[:200], "See message above")

    print(f"   title: {sheet.title}")

    print("5. Writing a test row ...")
    try:
        ws = sheet.sheet1
        ws.append_row(["connection test", "delete this row"],
                      value_input_option="RAW")
    except Exception as exc:
        fail(str(exc)[:200], "Service account needs Editor access, not Viewer")

    print("   ok\n")
    print("=" * 60)
    print("Connection works. Delete the test row from your sheet, then run:")
    print("    python main.py --source all")
    print("=" * 60)


if __name__ == "__main__":
    main()
"""Read-only Google Drive inventory for Madan AI.

Uses Google OAuth installed-app flow with the drive.readonly scope.
No file content is modified, uploaded, renamed, moved, or deleted.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ROOT.parent
CLIENT_FILE = Path(os.environ.get("MADAN_DRIVE_CLIENT_FILE", PROJECT_ROOT / "credentials.json"))
TOKEN_FILE = Path(os.environ.get("MADAN_DRIVE_TOKEN_FILE", ROOT / "token.json"))
INDEX_FILE = Path(os.environ.get("MADAN_DRIVE_INDEX_FILE", ROOT / "drive_index.json"))
FOLDER_ID = os.environ.get("MADAN_DRIVE_FOLDER_ID", "15IUdx7QUk1vUCQummK6vFFWO2-3mytKe")

FIELDS = "nextPageToken,files(id,name,mimeType,modifiedTime,size,webViewLink,parents,md5Checksum,description)"

def get_service():
    if not CLIENT_FILE.is_file():
        raise FileNotFoundError(
            f"OAuth client file not found: {CLIENT_FILE}. "
            "Download an OAuth Desktop app JSON from Google Cloud Console and save it as "
            "madan-ai/credentials.json. Never commit this file."
        )
    creds = None
    if TOKEN_FILE.is_file():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    if not creds or not creds.valid:
        flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_FILE), SCOPES)
        creds = flow.run_local_server(host="127.0.0.1", port=0, access_type="offline", prompt="consent")
        TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
        try:
            TOKEN_FILE.chmod(0o600)
        except OSError:
            pass
    return build("drive", "v3", credentials=creds, cache_discovery=False)

def list_children(service, folder_id: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    token = None
    while True:
        response = service.files().list(
            q=f"'{folder_id}' in parents and trashed = false",
            pageSize=1000,
            pageToken=token,
            orderBy="folder,name",
            fields=FIELDS,
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
        ).execute()
        items.extend(response.get("files", []))
        token = response.get("nextPageToken")
        if not token:
            break
    return items

def build_inventory(service, folder_id: str, max_depth: int = 8) -> dict[str, Any]:
    root_meta = service.files().get(
        fileId=folder_id, fields="id,name,mimeType,webViewLink", supportsAllDrives=True
    ).execute()
    records: list[dict[str, Any]] = []
    seen: set[str] = set()

    def walk(parent_id: str, parent_path: str, depth: int):
        if depth > max_depth:
            return
        for item in list_children(service, parent_id):
            fid = item["id"]
            if fid in seen:
                continue
            seen.add(fid)
            rel = f"{parent_path}/{item['name']}" if parent_path else item["name"]
            row = dict(item)
            row["relativePath"] = rel
            records.append(row)
            if item.get("mimeType") == "application/vnd.google-apps.folder":
                walk(fid, rel, depth + 1)

    walk(folder_id, root_meta.get("name", "Drive folder"), 0)
    return {
        "source": "Google Drive",
        "root": root_meta,
        "readOnly": True,
        "fileCount": len(records),
        "files": records,
    }

def main():
    parser = argparse.ArgumentParser(description="Create a read-only inventory of the configured Google Drive folder.")
    parser.add_argument("--folder-id", default=FOLDER_ID)
    parser.add_argument("--max-depth", type=int, default=8)
    args = parser.parse_args()
    try:
        service = get_service()
        inventory = build_inventory(service, args.folder_id, args.max_depth)
        INDEX_FILE.parent.mkdir(parents=True, exist_ok=True)
        INDEX_FILE.write_text(json.dumps(inventory, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Indexed {inventory['fileCount']} files/folders into {INDEX_FILE}")
        print("Read-only inventory complete. Drive source files were not changed.")
    except HttpError as exc:
        print(f"Google Drive API error: {exc}")
        raise SystemExit(2)
    except Exception as exc:
        print(f"Setup/authentication error: {exc}")
        raise SystemExit(2)

if __name__ == "__main__":
    main()

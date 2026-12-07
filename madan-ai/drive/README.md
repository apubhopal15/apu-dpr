# Madan AI — Google Drive read-only connection

This module inventories the contents of the configured Drive folder and its subfolders. It uses the narrow `drive.readonly` OAuth scope. It does **not** upload, edit, rename, move, or delete Drive files.

## 1. Google Cloud setup (one-time; user authorizes)

1. Open Google Cloud Console and select the existing project.
2. Confirm **Google Drive API** is enabled.
3. Configure the OAuth consent screen. For a personal Google account, choose External and add your Google account as a test user if the app is in Testing.
4. Create an OAuth Client ID of type **Desktop app**, named `Madan AI Drive`.
5. Download the JSON file and save it as `madan-ai/drive/credentials.json` in your local clone. Do not upload it to GitHub or share it in chat.

Google Cloud Console: https://console.cloud.google.com/

## 2. Install dependencies (Windows PowerShell)

From the repository root:

```powershell
C:\MadanAI\.venv313\Scripts\python.exe -m pip install -r .\madan-ai\drive\requirements.txt
```

## 3. Authorize and index

From the repository root:

```powershell
$env:MADAN_DRIVE_FOLDER_ID = "15IUdx7QUk1vUCQummK6vFFWO2-3mytKe"
C:\MadanAI\.venv313\Scripts\python.exe .\madan-ai\drive\drive_indexer.py
```

A browser window opens for Google sign-in and consent. Review the permission: Madan AI requests read-only access to files. After consent, a local token is stored at `madan-ai/drive/token.json`; keep it private. The inventory is written to `madan-ai/drive/drive_index.json`.

## 4. Search indexed files

```powershell
C:\MadanAI\.venv313\Scripts\python.exe .\madan-ai\drive\drive_search.py "CSS HT Panel"
C:\MadanAI\.venv313\Scripts\python.exe .\madan-ai\drive\drive_search.py "HVAC BOQ"
```

Search currently covers indexed metadata (file name, folder path, MIME type), not PDF/Excel/DWG contents. Content extraction is a separate next phase.

## Privacy and security

- OAuth client JSON and token JSON are local secrets and must never be committed.
- The index contains file names, IDs, links, MIME types, timestamps and metadata. Treat it as project-confidential.
- No file contents are downloaded by this initial indexer.
- The default folder ID is the APU/Madan AI folder supplied by the user.
- Revoke access from your Google Account's third-party connections page if you no longer want Madan AI to access Drive.
- Validate locally on the Windows laptop before any server deployment.

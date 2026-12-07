# Madan AI — Google Drive read-only connection

This module connects to the user's selected Drive folder using the narrow `drive.readonly` OAuth scope. It inventories files, extracts text from supported office documents, and searches locally. It never uploads, edits, renames, moves, or deletes Drive files.

## 1. Google Cloud setup (one-time; user authorization required)

1. Select the existing Google Cloud project and confirm Google Drive API is enabled.
2. Configure the OAuth consent screen. For a personal Google account, choose External and add the account as a test user while the app is in Testing.
3. Create an OAuth Client ID of type **Desktop app**, named `Madan AI Drive`.
4. Download the JSON and save it locally as `madan-ai/drive/credentials.json`. Do not send it in chat or commit it to GitHub.

## 2. Install dependencies (Windows PowerShell)

From `C:\MadanAI\repo`:

```powershell
C:\MadanAI\.venv313\Scripts\python.exe -m pip install -r .\madan-ai\drive\requirements.txt
```

## 3. Authorize and create metadata inventory

```powershell
$env:MADAN_DRIVE_FOLDER_ID = "15IUdx7QUk1vUCQummK6vFFWO2-3mytKe"
C:\MadanAI\.venv313\Scripts\python.exe .\madan-ai\drive\drive_indexer.py
```

A browser window opens for Google sign-in and read-only consent. The token is stored locally at `madan-ai/drive/token.json`; the metadata inventory is `madan-ai/drive/drive_index.json`.

## 4. Search filenames and folders

```powershell
C:\MadanAI\.venv313\Scripts\python.exe .\madan-ai\drive\drive_search.py "CSS HT Panel"
```

## 5. Extract searchable document text

```powershell
C:\MadanAI\.venv313\Scripts\python.exe .\madan-ai\drive\drive_content.py --limit 200
C:\MadanAI\.venv313\Scripts\python.exe .\madan-ai\drive\drive_content_search.py "pump head discharge"
```

Supported extraction: Google Docs, Google Sheets, Google Slides, PDF text layer, DOCX, XLSX, PPTX, TXT, CSV and Markdown. File downloads are bounded by a default 15 MB per file; extracted text is capped at 250,000 characters per file. Change limits only through environment variables if required. Re-run the content extractor after refreshing the metadata index to pick up changed files.

Not supported: scanned/image-only PDF OCR, DWG/DXF/CAD parsing, legacy DOC/XLS/PPT, password-protected or malformed files. Unsupported files are skipped and remain unchanged in Drive. A PDF with no text layer needs OCR in a separate phase.

## Privacy and operational safety

- OAuth credentials, token, metadata index and extracted text index are local confidential files; never commit or share them.
- The extracted text index can contain sensitive project data. Keep it on the user's laptop and protect the Windows account/device.
- This code is read-only against Drive. It downloads supported file content to the local machine for search.
- No Drive data has been indexed until the user completes OAuth and runs the commands.
- Validate on the Windows laptop before considering any server deployment. Do not deploy Drive credentials or project documents to the Oracle server.

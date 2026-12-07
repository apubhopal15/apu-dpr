"""Read-only, bounded text extraction for files in the Madan AI Drive inventory.

Only downloads supported document formats, never changes Drive files, and stores
extracted text locally. Scanned PDFs and CAD/DWG files require separate OCR/CAD
processing and are intentionally skipped.
"""
from __future__ import annotations

import argparse
import io
import json
import os
from pathlib import Path
from typing import Any

from googleapiclient.http import MediaIoBaseDownload
from drive_indexer import get_service

ROOT = Path(__file__).resolve().parent
INDEX_FILE = Path(os.environ.get("MADAN_DRIVE_INDEX_FILE", ROOT / "drive_index.json"))
TEXT_INDEX = Path(os.environ.get("MADAN_DRIVE_TEXT_INDEX", ROOT / "drive_text_index.json"))
MAX_FILE_BYTES = int(os.environ.get("MADAN_DRIVE_MAX_FILE_BYTES", str(15 * 1024 * 1024)))
MAX_TEXT_CHARS = int(os.environ.get("MADAN_DRIVE_MAX_TEXT_CHARS", "250000"))
GOOGLE_DOC = "application/vnd.google-apps.document"
GOOGLE_SHEET = "application/vnd.google-apps.spreadsheet"
GOOGLE_SLIDE = "application/vnd.google-apps.presentation"
GOOGLE_FOLDER = "application/vnd.google-apps.folder"

def download_bytes(service, item: dict[str, Any]) -> bytes:
    mime = item.get("mimeType")
    export_types = {
        GOOGLE_DOC: "text/plain",
        GOOGLE_SHEET: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        GOOGLE_SLIDE: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    }
    request = (service.files().export_media(fileId=item["id"], mimeType=export_types[mime])
               if mime in export_types
               else service.files().get_media(fileId=item["id"], supportsAllDrives=True))
    buffer = io.BytesIO()
    downloader = MediaIoBaseDownload(buffer, request, chunksize=1024 * 1024)
    done = False
    while not done:
        _, done = downloader.next_chunk()
        if buffer.tell() > MAX_FILE_BYTES:
            raise ValueError("File exceeds configured download limit")
    return buffer.getvalue()

def extract_text(item: dict[str, Any], raw: bytes) -> str:
    mime = item.get("mimeType", "")
    name = item.get("name", "").lower()
    if mime == GOOGLE_DOC:
        return raw.decode("utf-8", errors="replace")
    if mime == GOOGLE_SHEET:
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        chunks = []
        for ws in wb.worksheets:
            chunks.append(f"\n[SHEET: {ws.title}]")
            for row in ws.iter_rows(values_only=True):
                vals = [str(v) for v in row if v is not None]
                if vals:
                    chunks.append(" | ".join(vals))
        wb.close()
        return "\n".join(chunks)
    if mime == GOOGLE_SLIDE:
        from pptx import Presentation
        prs = Presentation(io.BytesIO(raw))
        return "\n".join(shape.text for slide in prs.slides for shape in slide.shapes if getattr(shape, "has_text_frame", False))
    if mime == "application/pdf" or name.endswith(".pdf"):
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(raw))
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    if mime == "application/vnd.openxmlformats-officedocument.wordprocessingml.document" or name.endswith(".docx"):
        from docx import Document
        doc = Document(io.BytesIO(raw))
        parts = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            for row in table.rows:
                parts.append(" | ".join(cell.text for cell in row.cells))
        return "\n".join(parts)
    if mime == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" or name.endswith(".xlsx"):
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        parts = []
        for ws in wb.worksheets:
            parts.append(f"\n[SHEET: {ws.title}]")
            for row in ws.iter_rows(values_only=True):
                vals = [str(v) for v in row if v is not None]
                if vals:
                    parts.append(" | ".join(vals))
        wb.close()
        return "\n".join(parts)
    if mime == "application/vnd.openxmlformats-officedocument.presentationml.presentation" or name.endswith(".pptx"):
        from pptx import Presentation
        prs = Presentation(io.BytesIO(raw))
        return "\n".join(shape.text for slide in prs.slides for shape in slide.shapes if getattr(shape, "has_text_frame", False))
    if mime.startswith("text/") or name.endswith((".txt", ".csv", ".md")):
        return raw.decode("utf-8", errors="replace")
    raise NotImplementedError("Unsupported format; skipped without modification")

def main() -> None:
    parser = argparse.ArgumentParser(description="Extract searchable text from supported Drive documents (read-only).")
    parser.add_argument("--limit", type=int, default=200, help="Maximum files to process in this run")
    args = parser.parse_args()
    if not INDEX_FILE.is_file():
        raise SystemExit(f"Metadata index not found: {INDEX_FILE}. Run drive_indexer.py first.")
    inventory = json.loads(INDEX_FILE.read_text(encoding="utf-8"))
    service = get_service()
    output = {"source": "Google Drive", "readOnly": True, "items": []}
    previous = {}
    if TEXT_INDEX.is_file():
        try:
            previous = {x["fileId"]: x for x in json.loads(TEXT_INDEX.read_text(encoding="utf-8")).get("items", [])}
        except (ValueError, KeyError, TypeError):
            previous = {}
    processed = 0
    for item in inventory.get("files", []):
        if item.get("mimeType") == GOOGLE_FOLDER:
            continue
        fid = item.get("id")
        if not fid:
            continue
        old = previous.get(fid)
        if old and old.get("modifiedTime") == item.get("modifiedTime"):
            output["items"].append(old)
            continue
        if processed >= max(0, args.limit):
            if old:
                output["items"].append(old)
            continue
        processed += 1
        record = {"fileId": fid, "name": item.get("name"), "path": item.get("relativePath"),
                  "mimeType": item.get("mimeType"), "modifiedTime": item.get("modifiedTime"),
                  "webViewLink": item.get("webViewLink")}
        try:
            raw = download_bytes(service, item)
            text = extract_text(item, raw)[:MAX_TEXT_CHARS]
            record["text"] = text
            record["status"] = "extracted" if text.strip() else "no_text_found"
        except NotImplementedError as exc:
            record["status"] = "skipped"
            record["reason"] = str(exc)
        except Exception as exc:
            record["status"] = "error"
            record["reason"] = f"{type(exc).__name__}: {exc}"
        output["items"].append(record)
    TEXT_INDEX.parent.mkdir(parents=True, exist_ok=True)
    TEXT_INDEX.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Processed {processed} changed/new files; text index: {TEXT_INDEX}")
    print("Read-only: source Drive files were not changed. Scanned PDFs need OCR; DWG/CAD is not parsed.")

if __name__ == "__main__":
    main()

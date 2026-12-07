"""Madan AI local voice-intelligence prototype.

Uses only the Python standard library. Binds to localhost and does not persist
audio or transcript data. This starter performs conservative glossary checks;
it is not a substitute for engineering verification.
"""
from __future__ import annotations

import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

HOST = "127.0.0.1"
PORT = 8765
ROOT = Path(__file__).parent

# Conservative starter glossary. Extend only with project-approved terminology.
GLOSSARY = {
    "ahu": ("AHU", "Air Handling Unit", "Recognized MEP abbreviation."),
    "fcu": ("FCU", "Fan Coil Unit", "Recognized HVAC abbreviation."),
    "vav": ("VAV", "Variable Air Volume", "Recognized HVAC abbreviation."),
    "bms": ("BMS", "Building Management System", "Recognized MEP abbreviation."),
    "boq": ("BOQ", "Bill of Quantities", "Recognized project abbreviation."),
    "dpr": ("DPR", "Daily Progress Report", "Recognized project abbreviation."),
    "dg": ("DG", "Diesel Generator", "Recognized electrical abbreviation."),
    "ht": ("HT", "High Tension", "Recognized electrical abbreviation; verify context."),
    "lt": ("LT", "Low Tension", "Recognized electrical abbreviation; verify context."),
    "css": ("CSS", "Central Substation", "Project-specific abbreviation; confirm the approved project expansion."),
    "cfm": ("CFM", "Cubic Feet per Minute", "Airflow unit."),
    "m3/h": ("m³/h", "cubic metres per hour", "Flow-rate unit."),
}

# These are formatting/normalization hints, not automatic technical substitutions.
SAFE_REPLACEMENTS = [
    (re.compile(r"\bair\s*flow\b", re.I), "airflow", "“Airflow” is normally written as one word in HVAC documentation."),
    (re.compile(r"\bc f m\b", re.I), "CFM", "The airflow unit is conventionally written as CFM."),
    (re.compile(r"\bkg\s*/\s*cm2\b", re.I), "kg/cm²", "Standardized unit typography; verify the specified pressure unit."),
]

def analyse(text: str) -> dict:
    original = text
    corrected = text.strip()
    explanations: list[str] = []

    for pattern, replacement, reason in SAFE_REPLACEMENTS:
        updated, count = pattern.subn(replacement, corrected)
        if count:
            corrected = updated
            explanations.append(reason)

    found_terms = []
    for key, (display, expansion, note) in GLOSSARY.items():
        if re.search(rf"(?<![A-Za-z0-9]){re.escape(key)}(?![A-Za-z0-9])", original, re.I):
            found_terms.append({
                "term": display,
                "expansion": expansion,
                "status": "recognized_term",
                "note": note,
            })

    if corrected != original:
        status = "suggested_correction"
    else:
        status = "no_safe_change"

    if not found_terms:
        explanations.append("No glossary match found. Please confirm technical terms that may have been misheard.")
    if not explanations:
        explanations.append("No safe wording change identified. Technical correctness has not been verified.")

    return {
        "original": original,
        "corrected": corrected,
        "status": status,
        "explanations": explanations,
        "technical_terms": found_terms,
        "engineering_verification": "not_performed",
        "warning": "Language and glossary checks are not engineering approval. Verify against approved drawings, specifications, BOQ, manufacturer data, and site conditions.",
    }

class Handler(BaseHTTPRequestHandler):
    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/health":
            self._send(200, b'{"status":"ok","service":"madan-ai-local"}', "application/json; charset=utf-8")
            return
        if path in ("/", "/index.html"):
            page = (ROOT / "index.html").read_bytes()
            self._send(200, page, "text/html; charset=utf-8")
            return
        self._send(404, b"Not found", "text/plain; charset=utf-8")

    def do_POST(self) -> None:
        if urlparse(self.path).path != "/api/correct":
            self._send(404, b'{"error":"Not found"}', "application/json; charset=utf-8")
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if size < 1 or size > 20000:
                raise ValueError("Text must be between 1 and 20,000 bytes.")
            payload = json.loads(self.rfile.read(size).decode("utf-8"))
            text = str(payload.get("text", "")).strip()
            if not text:
                raise ValueError("Please enter or transcribe some text.")
            if len(text) > 5000:
                raise ValueError("Text is too long (maximum 5,000 characters).")
            result = analyse(text)
            body = json.dumps(result, ensure_ascii=False).encode("utf-8")
            self._send(200, body, "application/json; charset=utf-8")
        except (ValueError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            body = json.dumps({"error": str(exc)}, ensure_ascii=False).encode("utf-8")
            self._send(400, body, "application/json; charset=utf-8")

    def log_message(self, fmt: str, *args) -> None:
        # Avoid writing user transcripts to console logs.
        if self.path.startswith("/api/"):
            return
        super().log_message(fmt, *args)

if __name__ == "__main__":
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Madan AI is running locally: http://{HOST}:{PORT}")
    print("Press Ctrl+C to stop. Microphone access is user-triggered in the browser.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping Madan AI.")
    finally:
        server.server_close()

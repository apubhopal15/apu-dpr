"""Madan AI: private, local-first voice and MEP drafting assistant.

No external AI/API calls, no transcript persistence, and no production writes.
This app is a deterministic text/terminology helper, not an engineering checker.
"""
from __future__ import annotations

import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

HOST = "127.0.0.1"
PORT = 8765
MAX_REQUEST_BYTES = 30000
MAX_TEXT_CHARS = 10000

# key: (canonical term, expansion, discipline, note)
# These are recognition hints; expansions must be confirmed against approved project documents.
GLOSSARY = {
    "ahu": ("AHU", "Air Handling Unit", "HVAC", "Recognized HVAC term."),
    "fcu": ("FCU", "Fan Coil Unit", "HVAC", "Recognized HVAC term."),
    "vav": ("VAV", "Variable Air Volume", "HVAC", "Recognized HVAC term."),
    "cav": ("CAV", "Constant Air Volume", "HVAC", "Recognized HVAC term."),
    "fahu": ("FAHU", "Fresh Air Handling Unit", "HVAC", "Confirm the project-specific equipment schedule."),
    "pahu": ("PAHU", "Primary Air Handling Unit", "HVAC", "Confirm the project-specific equipment schedule."),
    "bms": ("BMS", "Building Management System", "Controls", "Recognized MEP term."),
    "boq": ("BOQ", "Bill of Quantities", "Project", "Recognized project term."),
    "dpr": ("DPR", "Daily Progress Report", "Project", "Recognized project term."),
    "dg": ("DG", "Diesel Generator", "Electrical", "Recognized electrical term."),
    "ht": ("HT", "High Tension", "Electrical", "Confirm voltage class in approved project documents."),
    "lt": ("LT", "Low Tension", "Electrical", "Confirm voltage class in approved project documents."),
    "css": ("CSS", "Centralized Sub Station", "Electrical", "APU project-specific abbreviation; verify approved legend."),
    "rmu": ("RMU", "Ring Main Unit", "Electrical", "Recognized electrical term."),
    "vcb": ("VCB", "Vacuum Circuit Breaker", "Electrical", "Recognized electrical term."),
    "acb": ("ACB", "Air Circuit Breaker", "Electrical", "Recognized electrical term."),
    "mccb": ("MCCB", "Moulded Case Circuit Breaker", "Electrical", "Recognized electrical term."),
    "mcb": ("MCB", "Miniature Circuit Breaker", "Electrical", "Recognized electrical term."),
    "rccb": ("RCCB", "Residual Current Circuit Breaker", "Electrical", "Recognized electrical term."),
    "elcb": ("ELCB", "Earth Leakage Circuit Breaker", "Electrical", "Check the actual device type; ELCB and RCCB are not always interchangeable."),
    "ct": ("CT", "Current Transformer", "Electrical", "Confirm context; CT has multiple meanings."),
    "pt": ("PT", "Potential Transformer", "Electrical", "Confirm context; PT has multiple meanings."),
    "vfd": ("VFD", "Variable Frequency Drive", "Electrical", "Recognized electrical term."),
    "ats": ("ATS", "Automatic Transfer Switch", "Electrical", "Recognized electrical term."),
    "amf": ("AMF", "Automatic Mains Failure", "Electrical", "Recognized electrical term."),
    "apfc": ("APFC", "Automatic Power Factor Control", "Electrical", "Recognized electrical term."),
    "mcc": ("MCC", "Motor Control Centre", "Electrical", "Recognized electrical term."),
    "pcc": ("PCC", "Power Control Centre", "Electrical", "Confirm context; PCC may have other meanings."),
    "ups": ("UPS", "Uninterruptible Power Supply", "Electrical", "Recognized electrical term."),
    "sld": ("SLD", "Single Line Diagram", "Electrical", "Recognized drawing term."),
    "db": ("DB", "Distribution Board", "Electrical", "Confirm context; DB may have other meanings."),
    "smdb": ("SMDB", "Sub Main Distribution Board", "Electrical", "Recognized electrical term."),
    "pdb": ("PDB", "Power Distribution Board", "Electrical", "Confirm project naming convention."),
    "ldb": ("LDB", "Lighting Distribution Board", "Electrical", "Confirm project naming convention."),
    "stp": ("STP", "Sewage Treatment Plant", "PHE", "Recognized PHE term."),
    "wtp": ("WTP", "Water Treatment Plant", "PHE", "Recognized PHE term."),
    "ugt": ("UGT", "Underground Tank", "PHE", "Confirm tank naming in approved drawings."),
    "oht": ("OHT", "Overhead Tank", "PHE", "Recognized PHE term."),
    "phe": ("PHE", "Public Health Engineering", "PHE", "Recognized project discipline term."),
    "hdpe": ("HDPE", "High-Density Polyethylene", "PHE", "Recognized pipe material."),
    "cpvc": ("CPVC", "Chlorinated Polyvinyl Chloride", "PHE", "Recognized pipe material."),
    "upvc": ("uPVC", "Unplasticized Polyvinyl Chloride", "PHE", "Recognized pipe material."),
    "ppr": ("PPR", "Polypropylene Random Copolymer", "PHE", "Recognized pipe material."),
    "gi": ("GI", "Galvanized Iron", "PHE", "Recognized material abbreviation."),
    "ms": ("MS", "Mild Steel", "General", "Confirm context; MS may have other meanings."),
    "ss": ("SS", "Stainless Steel", "General", "Confirm grade from specification."),
    "rcc": ("RCC", "Reinforced Cement Concrete", "Civil", "Recognized construction term."),
    "chws": ("CHWS", "Chilled Water Supply", "HVAC", "Confirm project pipe-tag convention."),
    "chwr": ("CHWR", "Chilled Water Return", "HVAC", "Confirm project pipe-tag convention."),
    "chw": ("CHW", "Chilled Water", "HVAC", "Recognized HVAC term."),
    "esp": ("ESP", "External Static Pressure", "HVAC", "Confirm fan/AHU schedule context."),
    "cfm": ("CFM", "Cubic Feet per Minute", "HVAC", "Airflow unit."),
    "tr": ("TR", "Ton of Refrigeration", "HVAC", "Cooling-capacity unit; confirm context."),
    "btu": ("BTU", "British Thermal Unit", "HVAC", "Energy/thermal unit."),
    "fas": ("FAS", "Fire Alarm System", "Fire & Life Safety", "Recognized system abbreviation."),
    "f&g": ("F&G", "Fire and Gas", "Fire & Life Safety", "Confirm project scope."),
    "pa": ("PA", "Public Address", "ELV", "Confirm context; PA may have other meanings."),
    "cctv": ("CCTV", "Closed-Circuit Television", "ELV", "Recognized ELV term."),
    "elv": ("ELV", "Extra Low Voltage", "ELV", "Recognized MEP term."),
    "tbt": ("TBT", "Tool Box Talk", "Safety", "Recognized site safety term."),
    "m3/h": ("m³/h", "cubic metres per hour", "PHE/HVAC", "Flow-rate unit; confirm design basis."),
    "lpm": ("LPM", "Litres per Minute", "PHE", "Flow-rate unit."),
    "gpm": ("GPM", "Gallons per Minute", "PHE", "Confirm US or imperial gallon basis."),
}

SAFE_REPLACEMENTS = [
    (re.compile(r"\bair\s*flow\b", re.I), "airflow",
     "In HVAC documentation, “airflow” is normally written as one word."),
    (re.compile(r"\bc\s*f\s*m\b", re.I), "CFM",
     "The airflow unit is conventionally written as CFM."),
    (re.compile(r"\bkg\s*/\s*cm2\b", re.I), "kg/cm²",
     "Standardized unit typography; verify that this is the specified pressure unit."),
    (re.compile(r"\bwork is going on\b", re.I), "work is in progress",
     "“Work is in progress” is more suitable for a concise formal site update."),
]

def _matches_term(text: str, term: str) -> bool:
    if term == "m3/h":
        return bool(re.search(r"(?<![A-Za-z0-9])m\s*3\s*/\s*h(?![A-Za-z0-9])", text, re.I))
    if len(term) <= 3:
        return bool(re.search(rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])", text, re.I))
    return bool(re.search(rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])", text, re.I))

def analyse(text: str, workspace: str = "apu") -> dict:
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Please enter or transcribe some text.")
    if len(text) > MAX_TEXT_CHARS:
        raise ValueError(f"Text is too long (maximum {MAX_TEXT_CHARS} characters).")
    workspace = workspace if workspace in {"personal", "apu"} else "apu"
    corrected = text.strip()
    explanations = []
    for pattern, replacement, reason in SAFE_REPLACEMENTS:
        updated, count = pattern.subn(replacement, corrected)
        if count:
            corrected = updated
            explanations.append(reason)

    terms = []
    if workspace == "apu":
        seen = set()
        for key, (display, expansion, discipline, note) in GLOSSARY.items():
            if display in seen:
                continue
            if _matches_term(text, key):
                seen.add(display)
                terms.append({
                    "term": display, "expansion": expansion, "discipline": discipline,
                    "status": "recognized_term", "note": note,
                })
    if corrected != text:
        status = "suggested_correction"
    else:
        status = "no_safe_change"
    if workspace == "personal":
        explanations.append("Personal workspace selected; APU/MEP terminology hints are disabled.")
    elif not terms:
        explanations.append("No glossary match found. Confirm technical terms that may have been misheard.")
    if not explanations:
        explanations.append("No safe wording change identified. Technical correctness has not been verified.")
    return {
        "workspace": workspace, "original": text, "corrected": corrected,
        "status": status, "explanations": explanations, "technical_terms": terms,
        "engineering_verification": "not_performed",
        "warning": "Language and glossary checks are not engineering approval. Verify technical decisions against approved drawings, specifications, BOQ, manufacturer data and site conditions.",
    }

DPR_FIELDS = [
    ("name", "NAME"),
    ("date", "DATE"),
    ("area", "AREA"),
    ("today_work", "TODAY'S WORK DONE"),
    ("tomorrow_plan", "PLANNING FOR TOMORROW"),
    ("manpower", "MANPOWER"),
    ("materials_received", "MATERIAL RECEIVED"),
    ("materials_required", "MATERIAL REQUIRED"),
    ("remarks", "ADDITIONAL REMARK / DEPENDENCY"),
]

def make_dpr_draft(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("DPR data must be an object.")
    lines = [
        "SHAPOORJI PALLONJI & COMPANY LIMITED",
        "DAILY PROGRESS REPORT (MEP) — APU PHASE II",
        "",
    ]
    normalized = {}
    for key, label in DPR_FIELDS:
        value = payload.get(key, "")
        if not isinstance(value, (str, int, float)):
            raise ValueError(f"{label} must be text.")
        value = str(value).strip()
        if len(value) > 4000:
            raise ValueError(f"{label} exceeds 4,000 characters.")
        normalized[key] = value
        lines.append(f"{label}:")
        lines.append(value if value else "Not provided")
        lines.append("")
    return {
        "draft": "\n".join(lines).strip(),
        "fields": normalized,
        "saved": False,
        "submitted": False,
        "warning": "Draft only. Review all entries before copying into the official DPR. Nothing has been saved or submitted.",
    }


def calculate_water_meter_flow(payload: dict) -> dict:
    """Calculate average flow from cumulative meter readings; optional pipe velocity."""
    import math

    if not isinstance(payload, dict):
        raise ValueError("Flow calculation data must be an object.")

    def number(key: str, label: str, optional: bool = False):
        value = payload.get(key)
        if optional and (value is None or str(value).strip() == ""):
            return None
        try:
            result = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{label} must be a valid number.")
        if not math.isfinite(result):
            raise ValueError(f"{label} must be a finite number.")
        return result

    previous = number("previous_m3", "Previous meter reading")
    current = number("current_m3", "Current meter reading")
    minutes = number("duration_minutes", "Elapsed time")
    diameter = number("internal_diameter_mm", "Actual internal diameter", optional=True)

    if previous < 0 or current < 0:
        raise ValueError("Meter readings cannot be negative.")
    if current < previous:
        raise ValueError("Current meter reading cannot be less than previous reading.")
    if minutes <= 0:
        raise ValueError("Elapsed time must be greater than zero.")
    if diameter is not None and diameter <= 0:
        raise ValueError("Actual internal diameter must be greater than zero.")

    volume_m3 = current - previous
    flow_m3_h = volume_m3 * 60.0 / minutes
    flow_l_min = volume_m3 * 1000.0 / minutes
    velocity = None
    if diameter is not None:
        area_m2 = math.pi * (diameter / 1000.0) ** 2 / 4.0
        flow_m3_s = volume_m3 / (minutes * 60.0)
        velocity = flow_m3_s / area_m2

    return {
        "previous_reading_m3": previous,
        "current_reading_m3": current,
        "volume_m3": round(volume_m3, 4),
        "volume_litres": round(volume_m3 * 1000.0, 2),
        "duration_minutes": minutes,
        "average_flow_m3_h": round(flow_m3_h, 3),
        "average_flow_l_min": round(flow_l_min, 2),
        "actual_internal_diameter_mm": diameter,
        "calculated_velocity_m_s": round(velocity, 3) if velocity is not None else None,
        "warning": "Average flow is calculated from the meter-reading difference and elapsed time. Velocity is calculated only when the actual clear internal diameter is entered; nominal DN/80 mm is not assumed to be the bore. This is not a design or compliance check.",
    }

class Handler(BaseHTTPRequestHandler):
    def _send(self, status: int, body: bytes, content_type: str = "application/json; charset=utf-8") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, data: dict) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/health":
            self._json(200, {"status": "ok", "service": "madan-ai-local", "version": "0.2.0"})
        elif path == "/api/config":
            self._json(200, {
                "workspaces": ["personal", "apu"],
                "speech_languages": ["hi-IN", "en-IN", "en-GB"],
                "features": ["voice_transcription", "wording_check", "mep_glossary", "dpr_draft", "water_meter_flow"],
                "persistence": False,
            })
        elif path in ("/", "/index.html"):
            from pathlib import Path
            page = (Path(__file__).parent / "index.html").read_bytes()
            self._send(200, page, "text/html; charset=utf-8")
        else:
            self._json(404, {"error": "Not found"})

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if path not in ("/api/correct", "/api/analyse", "/api/dpr-draft", "/api/water-flow"):
            self._json(404, {"error": "Not found"})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if size < 1 or size > MAX_REQUEST_BYTES:
                raise ValueError(f"Request must be between 1 and {MAX_REQUEST_BYTES} bytes.")
            raw = self.rfile.read(size)
            payload = json.loads(raw.decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("Request body must be a JSON object.")
            if path == "/api/dpr-draft":
                self._json(200, make_dpr_draft(payload))
            elif path == "/api/water-flow":
                self._json(200, calculate_water_meter_flow(payload))
            else:
                self._json(200, analyse(payload.get("text", ""), payload.get("workspace", "apu")))
        except (ValueError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            self._json(400, {"error": str(exc)})

    def log_message(self, fmt: str, *args) -> None:
        # Avoid logging request bodies or user-entered text.
        if not self.path.startswith("/api/"):
            super().log_message(fmt, *args)

def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Madan AI is running locally: http://{HOST}:{PORT}")
    print("Localhost only. No audio/transcript persistence. Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping Madan AI.")
    finally:
        server.server_close()

if __name__ == "__main__":
    main()

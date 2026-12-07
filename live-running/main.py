import os
import asyncio
import json
import html
import datetime
import shutil
import logging
import uvicorn
import base64
import mimetypes
import subprocess
import time
import math
import urllib.error
import urllib.request
from typing import List, Optional, Dict, Any
try:
    import requests
except Exception:
    requests = None
from dotenv import load_dotenv
from pydantic import BaseModel
from fastapi import FastAPI, HTTPException, Request, Body, Query, UploadFile, File, Form, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from docx import Document
from docx.shared import Inches, Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH
from fastapi.responses import JSONResponse, FileResponse, StreamingResponse, HTMLResponse
import io
import re
import sqlite3
import uuid
from openpyxl import load_workbook, Workbook
from openpyxl.utils import get_column_letter
from email_assistant import (
    EmailAssistantError,
    EmailAuthRequired,
    EmailNotConfigured,
    MicrosoftGraphMail,
    add_local_email_capture,
    build_dashboard_summary,
    draft_prompt_from_message,
    email_status_text,
    fallback_reply_text,
    load_local_email_captures,
    save_local_email_todos,
)

# --- LOGGING ---
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger("APU-DPR")

load_dotenv()

app = FastAPI(title="APU DPR System V5.0 (Python)", version="5.0.0")
EMAIL_FEATURE_DISABLED = True
EMAIL_DISABLED_DETAIL = "Office email feature is disabled. Server will not read inbox, capture email, create To Do tasks, or create Outlook drafts."
DG_STACK_SAFETY_REF_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "safety_references", "dg_stack_safety_reference.txt")
DG_STACK_WORK_SEQUENCE_REF_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "safety_references", "dg_stack_work_methodology_sequence.txt")
GENERAL_WORK_SEQUENCE_MODEL_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "safety_references", "general_work_methodology_sequence_model.txt")

@app.get("/app.html", response_class=HTMLResponse)
async def get_app_html():
    """
    Serves index.html with strict NO-CACHE headers to bypass browser caching issues.
    """
    # Correctly find the file relative to THIS script
    cur_dir = os.path.dirname(os.path.abspath(__file__))
    index_path = os.path.join(cur_dir, "index.html")
    
    if not os.path.exists(index_path):
        # Fallback to BASE_DIR if defined
        try:
            index_path = os.path.join(BASE_DIR, "index.html")
        except: pass
        
    if not os.path.exists(index_path):
         return HTMLResponse(content="<h1>Error: index.html not found on server</h1>", status_code=404)
    
    with open(index_path, "r", encoding="utf-8") as f:
        content = f.read()
    
    return HTMLResponse(
        content=content, 
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Pragma": "no-cache",
            "Expires": "0"
        }
    )



VLDD_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "vldd_records.sqlite3")
VLDD_MIN_DELETE_DAYS = 90
VLDD_ATTENDANCE_STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "attendance_prompt_state.json")

def _vldd_today_ist():
    return (datetime.datetime.utcnow() + datetime.timedelta(hours=5, minutes=30)).strftime("%Y-%m-%d")

def _vldd_now_ist_iso():
    return (datetime.datetime.utcnow() + datetime.timedelta(hours=5, minutes=30)).isoformat(timespec="seconds")

def _vldd_db():
    os.makedirs(os.path.dirname(VLDD_DB_PATH), exist_ok=True)
    conn = sqlite3.connect(VLDD_DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("""
        CREATE TABLE IF NOT EXISTS vldd_records (
            id TEXT PRIMARY KEY,
            project TEXT,
            report_date TEXT,
            vendor TEXT,
            building TEXT,
            work TEXT,
            eng INTEGER DEFAULT 0,
            sup INTEGER DEFAULT 0,
            elec INTEGER DEFAULT 0,
            plum INTEGER DEFAULT 0,
            painter INTEGER DEFAULT 0,
            fabricator INTEGER DEFAULT 0,
            helper INTEGER DEFAULT 0,
            manual_trade TEXT,
            manual_nos INTEGER DEFAULT 0,
            remarks TEXT,
            total INTEGER DEFAULT 0,
            created_at TEXT NOT NULL
        )
    """)
    conn.commit()
    return conn

def _vldd_int(value):
    try:
        n = int(float(value or 0))
        return n if n > 0 else 0
    except Exception:
        return 0

def _vldd_text(value):
    return str(value or "").strip()

@app.get("/api/vldd/records")
async def vldd_records():
    conn = _vldd_db()
    rows = conn.execute("SELECT * FROM vldd_records ORDER BY created_at DESC").fetchall()
    conn.close()
    return {"records": [dict(row) for row in rows], "min_delete_days": VLDD_MIN_DELETE_DAYS}

@app.post("/api/vldd/records")
async def vldd_save_record(payload: Dict[str, Any] = Body(...)):
    now = datetime.datetime.now().isoformat(timespec="seconds")
    record_id = _vldd_text(payload.get("id")) or str(uuid.uuid4())
    values = {
        "id": record_id,
        "project": _vldd_text(payload.get("project") or "APU BHOPAL"),
        "report_date": _vldd_text(payload.get("report_date") or payload.get("date")),
        "vendor": _vldd_text(payload.get("vendor")),
        "building": _vldd_text(payload.get("building")),
        "work": _vldd_text(payload.get("work")),
        "eng": _vldd_int(payload.get("eng")),
        "sup": _vldd_int(payload.get("sup")),
        "elec": _vldd_int(payload.get("elec")),
        "plum": _vldd_int(payload.get("plum")),
        "painter": _vldd_int(payload.get("painter")),
        "fabricator": _vldd_int(payload.get("fabricator")),
        "helper": _vldd_int(payload.get("helper")),
        "manual_trade": _vldd_text(payload.get("manual_trade") or payload.get("manualTrade")),
        "manual_nos": _vldd_int(payload.get("manual_nos") or payload.get("manualNos")),
        "remarks": _vldd_text(payload.get("remarks")),
        "created_at": now,
    }
    values["total"] = sum(values[k] for k in ["eng", "sup", "elec", "plum", "painter", "fabricator", "helper", "manual_nos"])
    conn = _vldd_db()
    conn.execute("""
        INSERT OR REPLACE INTO vldd_records (
            id, project, report_date, vendor, building, work, eng, sup, elec, plum,
            painter, fabricator, helper, manual_trade, manual_nos, remarks, total, created_at
        ) VALUES (
            :id, :project, :report_date, :vendor, :building, :work, :eng, :sup, :elec, :plum,
            :painter, :fabricator, :helper, :manual_trade, :manual_nos, :remarks, :total, :created_at
        )
    """, values)
    conn.commit()
    row = conn.execute("SELECT * FROM vldd_records WHERE id=?", (record_id,)).fetchone()
    conn.close()
    return {"ok": True, "record": dict(row)}

def _vldd_latest_telegram_chat_id():
    data_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
    state_path = os.path.join(data_dir, "vldr_telegram_state.json")
    try:
        with open(state_path, "r", encoding="utf-8") as f:
            state = json.load(f)
        if isinstance(state, dict):
            for item in reversed(list(state.values())):
                if isinstance(item, dict) and item.get("chat_id"):
                    return str(item.get("chat_id"))
    except Exception:
        pass
    messages_path = os.path.join(data_dir, "bot_messages.json")
    try:
        with open(messages_path, "r", encoding="utf-8") as f:
            rows = json.load(f)
        if isinstance(rows, list):
            for row in reversed(rows):
                if str(row.get("channel", "")).lower() == "telegram" and row.get("chatId"):
                    return str(row.get("chatId"))
    except Exception:
        pass
    return ""

def _vldd_report_image(payload: Dict[str, Any]):
    from PIL import Image, ImageDraw, ImageFont

    rows = payload.get("rows") or []
    if not isinstance(rows, list):
        rows = []

    def n(v):
        try:
            return max(0, int(float(v or 0)))
        except Exception:
            return 0

    def total_row(r):
        return sum(n(r.get(k)) for k in ["eng", "sup", "elec", "plum", "painter", "fabricator", "helper", "manual_nos"])

    rows = [r for r in rows if isinstance(r, dict) and total_row(r) > 0]
    trades = [("eng", "Eng"), ("sup", "Sup"), ("elec", "Elec"), ("plum", "Plum"), ("painter", "Paint"), ("fabricator", "Fab"), ("helper", "Help")]
    shown = [(k, label) for k, label in trades if sum(n(r.get(k)) for r in rows) > 0]
    manual_total = sum(n(r.get("manual_nos")) for r in rows)
    if manual_total > 0:
        shown.append(("manual", "Manual"))
    if not shown:
        shown = [("nos", "Nos.")]

    scale = 3
    margin = int(round(37.8 * scale))  # about 1 cm at the rendered scale
    usable = 1092
    width = usable + margin * 2
    estimated_height = max(1800, margin * 2 + 240 * scale + max(1, len(rows)) * 30 * scale + 180 * scale)
    img = Image.new("RGB", (width, estimated_height), "white")
    draw = ImageDraw.Draw(img)

    def font(size, bold=False):
        names = ["DejaVuSans-Bold.ttf", "Arial Bold.ttf"] if bold else ["DejaVuSans.ttf", "Arial.ttf"]
        for name in names:
            try:
                return ImageFont.truetype(name, size * scale)
            except Exception:
                pass
        return ImageFont.load_default()

    f_title = font(16, True)
    f_head = font(9, True)
    f_cell = font(8, True)

    def line_height(fnt):
        box = fnt.getbbox("Ag")
        return max(7 * scale, int((box[3] - box[1]) * 1.08))

    def wrap_text(text, fnt, max_w, max_lines=6):
        words = str(text or "").replace("\n", " ").split()
        lines, cur = [], ""
        for word in words:
            trial = (cur + " " + word).strip()
            if draw.textbbox((0, 0), trial, font=fnt)[2] <= max_w or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = word
            if len(lines) >= max_lines:
                break
        if cur and len(lines) < max_lines:
            lines.append(cur)
        return lines or [""]

    def cell(x, yy, ww, hh, text, align="center", fnt=f_cell, max_lines=4):
        draw.rectangle([x, yy, x + ww, yy + hh], outline="black", width=max(1, scale))
        lines = []
        for part in str(text or "").split("\n"):
            lines.extend(wrap_text(part, fnt, ww - 4 * scale, max_lines))
        lines = lines[:max_lines]
        lh = line_height(fnt)
        ty = yy + max(2 * scale, (hh - lh * len(lines)) // 2)
        for line in lines:
            bbox = draw.textbbox((0, 0), line, font=fnt)
            tx = x + 2 * scale if align == "left" else x + max(1, (ww - (bbox[2] - bbox[0])) // 2)
            draw.text((tx, ty), line, fill="black", font=fnt)
            ty += lh

    def wrapped_height(text, fnt, max_w, max_lines=6, min_h=0):
        return max(min_h, line_height(fnt) * len(wrap_text(text, fnt, max_w, max_lines)) + 8 * scale)

    date = _vldd_text(payload.get("report_date") or payload.get("date"))
    if len(date.split("-")) == 3:
        p = date.split("-")
        date = f"{p[2]}-{p[1]}-{p[0]}"

    x0, y = margin, margin
    draw.text((x0, y), f"PROJECT NAME : {_vldd_text(payload.get('project') or 'APU BHOPAL')}", fill="black", font=f_title)
    y += 18 * scale
    draw.text((x0, y), "VENDOR LABOUR DEPLOYMENT DETAILS", fill="black", font=f_title)
    y += 20 * scale
    draw.text((x0, y), f"DATE        {date}", fill="black", font=f_head)
    y += 16 * scale

    fixed = [20, 46, 34, 48, 24]
    trade_w = max(22, int((384 - 20 - sum(fixed)) / max(1, len(shown))))
    widths = [fixed[0], fixed[1], fixed[2], fixed[3]] + [trade_w for _ in shown] + [fixed[4]]
    ratio = usable / sum(widths)
    widths = [int(v * ratio) for v in widths]
    widths[-1] += usable - sum(widths)
    row_h = 26 * scale
    head_h = 26 * scale
    cols = ["SR.\nNO.", "Vendor\nName", "Building", "work"] + [label for _, label in shown] + ["Total"]

    x = x0
    for i, c in enumerate(cols):
        cell(x, y, widths[i], head_h, c, fnt=f_head, max_lines=3)
        x += widths[i]
    y += head_h

    for idx, r in enumerate(rows, 1):
        vals = [idx, r.get("vendor", ""), r.get("building", ""), r.get("work", "")]
        for k, _ in shown:
            if k == "manual":
                vals.append(n(r.get("manual_nos")) or "")
            elif k == "nos":
                vals.append("")
            else:
                vals.append(n(r.get(k)) or "")
        vals.append(total_row(r))
        x = x0
        for i, val in enumerate(vals):
            cell(x, y, widths[i], row_h, val, align="left" if i in (1, 3) else "center", fnt=f_cell, max_lines=3)
            x += widths[i]
        y += row_h

    totals = ["", "", "", "Total"]
    for k, _ in shown:
        totals.append(manual_total if k == "manual" else (sum(n(r.get(k)) for r in rows) if k != "nos" else ""))
    totals.append(sum(total_row(r) for r in rows))
    x = x0
    for i, val in enumerate(totals):
        cell(x, y, widths[i], row_h, val, fnt=f_head, max_lines=2)
        x += widths[i]
    y += row_h

    manual_text = "; ".join(
        f"{_vldd_text(r.get('vendor'))} {_vldd_text(r.get('manual_trade'))} {n(r.get('manual_nos'))}"
        for r in rows if _vldd_text(r.get("manual_trade")) and n(r.get("manual_nos"))
    )
    remarks_text = "; ".join([v for v in [_vldd_text(payload.get("remarks")), manual_text] if v]) or " "
    remarks_label_w = widths[0] + widths[1]
    remarks_text_w = usable - remarks_label_w
    rem_h = wrapped_height(remarks_text, f_cell, remarks_text_w - 4 * scale, max_lines=8, min_h=34 * scale)
    cell(x0, y, remarks_label_w, rem_h, "Remarks", fnt=f_head, max_lines=2)
    cell(x0 + remarks_label_w, y, remarks_text_w, rem_h, remarks_text, align="left", fnt=f_cell, max_lines=8)
    y += rem_h

    bottom = min(estimated_height, y + margin)
    return img.crop((0, 0, width, bottom))

def _vldd_report_png(payload: Dict[str, Any]) -> bytes:
    out = io.BytesIO()
    _vldd_report_image(payload).save(out, format="PNG", optimize=True)
    return out.getvalue()

def _vldd_report_jpg(payload: Dict[str, Any]) -> bytes:
    out = io.BytesIO()
    _vldd_report_image(payload).save(out, format="JPEG", quality=95, optimize=True)
    return out.getvalue()

def _vldd_report_pdf(payload: Dict[str, Any]) -> bytes:
    out = io.BytesIO()
    _vldd_report_image(payload).convert("RGB").save(out, format="PDF", resolution=300.0)
    return out.getvalue()

def _plan_report_image(payload: Dict[str, Any]):
    from PIL import Image, ImageDraw, ImageFont
    scale = 3
    w = h = 300 * scale
    img = Image.new("RGB", (w, h), "white")
    draw = ImageDraw.Draw(img)

    def font(size, bold=False):
        names = ["DejaVuSans-Bold.ttf", "Arial Bold.ttf"] if bold else ["DejaVuSans.ttf", "Arial.ttf"]
        for name in names:
            try:
                return ImageFont.truetype(name, size * scale)
            except Exception:
                pass
        return ImageFont.load_default()

    f_title = font(10, True)
    f_head = font(6, True)
    f_cell = font(6, True)
    f_small = font(5, True)
    margin = 7 * scale
    line_w = max(1, scale)

    def text_value(key, default=""):
        return _vldd_text(payload.get(key) or default)

    def num_text(key):
        value = payload.get(key)
        try:
            num = float(str(value or 0).replace(",", ""))
            return str(int(num)) if num.is_integer() else f"{num:g}"
        except Exception:
            return _vldd_text(value)

    def wrap(text, fnt, max_w, max_lines=3):
        words = str(text or "").replace("\n", " ").split()
        lines, cur = [], ""
        for word in words:
            trial = (cur + " " + word).strip()
            if draw.textbbox((0, 0), trial, font=fnt)[2] <= max_w or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = word
            if len(lines) >= max_lines:
                break
        if cur and len(lines) < max_lines:
            lines.append(cur)
        return lines or [""]

    def cell(x, y, ww, hh, text, fnt=f_cell, align="center", max_lines=3):
        draw.rectangle([x, y, x + ww, y + hh], outline="black", width=line_w)
        lines = wrap(text, fnt, ww - 4 * scale, max_lines)
        line_h = max(6 * scale, int((fnt.getbbox("Ag")[3] - fnt.getbbox("Ag")[1]) * 1.05))
        ty = y + max(1, (hh - line_h * len(lines)) // 2)
        for line in lines[:max_lines]:
            bbox = draw.textbbox((0, 0), line, font=fnt)
            tx = x + 2 * scale if align == "left" else x + max(1, (ww - (bbox[2] - bbox[0])) // 2)
            draw.text((tx, ty), line, fill="black", font=fnt)
            ty += line_h

    project = text_value("project", "APU BHOPAL")
    report_date = text_value("report_date") or text_value("date")
    if len(report_date.split("-")) == 3:
        p = report_date.split("-")
        report_date = f"{p[2]}-{p[1]}-{p[0]}"
    boq = text_value("boq_no") or text_value("boq")
    vendor = text_value("vendor")
    building = text_value("building")
    work = text_value("work_front") or text_value("work")
    planned = num_text("planned_qty")
    achieved = num_text("achieved_qty")
    unit = text_value("unit", "NOS")
    reason = text_value("reason") or "NIL"
    try:
        balance = max(0, float(str(payload.get("planned_qty") or 0).replace(",", "")) - float(str(payload.get("achieved_qty") or 0).replace(",", "")))
        balance_text = str(int(balance)) if float(balance).is_integer() else f"{balance:g}"
    except Exception:
        balance_text = ""

    x, y = margin, 6 * scale
    draw.text((x, y), f"PROJECT : {project}", fill="black", font=f_title)
    y += 13 * scale
    draw.text((x, y), "BOQ PLAN VS ACHIEVED", fill="black", font=f_title)
    y += 13 * scale
    draw.text((x, y), f"DATE : {report_date}", fill="black", font=f_head)
    y += 10 * scale

    usable = w - 2 * margin
    cell(x, y, 70 * scale, 18 * scale, "BOQ NO", f_head)
    cell(x + 70 * scale, y, usable - 70 * scale, 18 * scale, boq, f_cell, "left", 2)
    y += 18 * scale
    cell(x, y, 70 * scale, 18 * scale, "VENDOR", f_head)
    cell(x + 70 * scale, y, usable - 70 * scale, 18 * scale, vendor, f_cell, "left", 2)
    y += 18 * scale
    cell(x, y, 70 * scale, 18 * scale, "BUILDING", f_head)
    cell(x + 70 * scale, y, usable - 70 * scale, 18 * scale, building, f_cell, "left", 2)
    y += 18 * scale
    cell(x, y, 70 * scale, 26 * scale, "WORK FRONT", f_head)
    cell(x + 70 * scale, y, usable - 70 * scale, 26 * scale, work, f_cell, "left", 3)
    y += 26 * scale

    col_w = usable // 4
    headers = ["PLANNED", "ACHIEVED", "BALANCE", "UNIT"]
    values = [planned, achieved, balance_text, unit]
    xx = x
    for head in headers:
        cell(xx, y, col_w, 16 * scale, head, f_head)
        xx += col_w
    y += 16 * scale
    xx = x
    for value in values:
        cell(xx, y, col_w, 18 * scale, value, f_cell)
        xx += col_w
    y += 18 * scale

    cell(x, y, usable, 14 * scale, "REASON WHY NOT ACHIEVED", f_head)
    y += 14 * scale
    cell(x, y, usable, h - y - margin, reason, f_small, "left", 6)
    return img

def _plan_report_png(payload: Dict[str, Any]) -> bytes:
    out = io.BytesIO()
    _plan_report_image(payload).save(out, format="PNG")
    return out.getvalue()

def _plan_report_pdf(payload: Dict[str, Any]) -> bytes:
    out = io.BytesIO()
    _plan_report_image(payload).save(out, format="PDF", resolution=300.0)
    return out.getvalue()

def _telegram_multipart(fields: Dict[str, str], file_field: str, filename: str, data: bytes, mime: str):
    boundary = "----APUVLDD" + uuid.uuid4().hex
    body = bytearray()
    for key, value in fields.items():
        body.extend(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\"\r\n\r\n{value}\r\n".encode("utf-8"))
    body.extend(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{file_field}\"; filename=\"{filename}\"\r\nContent-Type: {mime}\r\n\r\n".encode("utf-8"))
    body.extend(data)
    body.extend(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    return bytes(body), boundary

def _vldd_bot_caption(payload: Dict[str, Any]) -> str:
    rows = payload.get("rows") or []
    if not isinstance(rows, list):
        rows = []
    def n(v):
        try:
            return max(0, int(float(v or 0)))
        except Exception:
            return 0
    def total_row(r):
        return sum(n(r.get(k)) for k in ["eng", "sup", "elec", "plum", "painter", "fabricator", "helper", "manual_nos"])
    date = _vldd_text(payload.get("report_date") or payload.get("date"))
    project = _vldd_text(payload.get("project") or "APU BHOPAL")
    lines = [f"VLDD|{date}|{project}"]
    for r in rows:
        if not isinstance(r, dict) or total_row(r) <= 0:
            continue
        manual = ""
        if n(r.get("manual_nos")):
            manual = f"{_vldd_text(r.get('manual_trade') or 'Manual')}:{n(r.get('manual_nos'))}"
        vals = [
            _vldd_text(r.get("vendor")),
            _vldd_text(r.get("building")),
            _vldd_text(r.get("work")),
            str(n(r.get("eng"))),
            str(n(r.get("sup"))),
            str(n(r.get("elec"))),
            str(n(r.get("plum"))),
            str(n(r.get("painter"))),
            str(n(r.get("fabricator"))),
            str(n(r.get("helper"))),
            manual,
            str(total_row(r)),
        ]
        lines.append("VENDOR|" + "|".join(vals))
    remarks = _vldd_text(payload.get("remarks"))
    if remarks:
        lines.append("REMARKS|" + remarks)
    caption = "\n".join(lines)
    return caption[:1000]

def _vldd_mark_attendance_received(payload: Dict[str, Any]) -> int:
    if not os.path.exists(VLDD_ATTENDANCE_STATE_FILE):
        return 0
    try:
        with open(VLDD_ATTENDANCE_STATE_FILE, "r", encoding="utf-8") as f:
            state = json.load(f)
    except Exception:
        return 0
    if not isinstance(state, dict):
        return 0
    today = _vldd_today_ist()
    marked = 0
    sample = _vldd_bot_caption(payload)[:500]
    for item in state.values():
        if not isinstance(item, dict):
            continue
        if item.get("date") != today or item.get("status") == "received":
            continue
        item["status"] = "received"
        item["received_at"] = _vldd_now_ist_iso()
        item["source"] = "app"
        item["reply_sample"] = sample
        marked += 1
    if marked:
        os.makedirs(os.path.dirname(VLDD_ATTENDANCE_STATE_FILE), exist_ok=True)
        with open(VLDD_ATTENDANCE_STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
    return marked

def _mobile_extract_file_text(filename: str, data: bytes) -> str:
    name = str(filename or "upload").lower()
    if name.endswith(".pdf"):
        try:
            import fitz
            doc = fitz.open(stream=data, filetype="pdf")
            return "\n".join(page.get_text("text") for page in doc).strip()
        except Exception as exc:
            return f"PDF read failed: {exc}"
    if name.endswith(".dxf"):
        try:
            import ezdxf
            doc = ezdxf.read(io.StringIO(data.decode("utf-8", "ignore")))
            counts, layers, texts = {}, set(), []
            for entity in doc.modelspace():
                counts[entity.dxftype()] = counts.get(entity.dxftype(), 0) + 1
                if hasattr(entity.dxf, "layer"):
                    layers.add(str(entity.dxf.layer))
                if entity.dxftype() in ("TEXT", "MTEXT"):
                    texts.append(str(getattr(entity, "text", "") or entity.plain_text() if hasattr(entity, "plain_text") else ""))
            return "DXF SUMMARY\nEntities: " + json.dumps(counts) + "\nLayers: " + ", ".join(sorted(layers)[:80]) + "\nText: " + " | ".join([t for t in texts if t][:80])
        except Exception as exc:
            return f"DXF read failed: {exc}"
    if re.search(r"\.(png|jpg|jpeg|webp|bmp|tif|tiff)$", name):
        try:
            from PIL import Image
            import pytesseract
            img = Image.open(io.BytesIO(data))
            return pytesseract.image_to_string(img, lang="eng").strip()
        except Exception as exc:
            return f"OCR read failed: {exc}"
    return data[:120000].decode("utf-8", "ignore").strip()

def _mobile_local_analysis(text: str, filename: str = "") -> str:
    body = str(text or filename or "").lower()
    if re.search(r"material|mateial|cable\s*tray|tray|available|vendor|letter|boq|building", body):
        return (
            "Subject: Requirement to arrange BOQ-wise materials at site - APU Bhopal\n\n"
            "Dear Vendor,\n\n"
            "As per site requirement, you are instructed to arrange and deliver the required materials immediately at APU Bhopal site. "
            "Material shall be checked BOQ-wise and building-wise before dispatch and delivery.\n\n"
            "BOQ/Building Action:\n"
            "1. CSS Building: Check cable tray/material sizes and available quantity against approved BOQ/drawing.\n"
            "2. Pump Room: Arrange pending cable tray/material as per BOQ quantity and site priority.\n"
            "3. OWC: Confirm balance material availability and dispatch plan.\n\n"
            "You shall submit material availability, dispatch date, delivery challan, and balance quantity by return reply. "
            "Delay in material supply will be treated as vendor responsibility and may affect weekly progress review.\n\n"
            "Project Manager / Project Director Action: PM to verify BOQ no., building, size, quantity, and site receipt before allowing work closure."
        )
    risk = "Normal check required."
    if re.search(r"scrap|unsafe|block|open|edge|height|lifting|hot work|permit|shortage", body):
        risk = "Hold point: safety/access/material issue visible or mentioned."
    discipline = "MEP/site"
    if re.search(r"cable|tray|db|panel|earthing|conduit|jb|mcb|electrical", body):
        discipline = "Electrical"
    elif re.search(r"pipe|plumb|sanitary|cpvc|upvc|hdpe|ppr", body):
        discipline = "Plumbing/Sanitary"
    elif re.search(r"steel|fabric|weld|angle|channel|support|frame", body):
        discipline = "Fabrication"
    return (
        f"1. Safety: {risk} Barricade, housekeeping, PPE and access clearance must be confirmed.\n"
        f"2. Engineer: Treat this as {discipline} check. Verify drawing, BOQ item, material make/size/rating and work front.\n"
        "3. BOQ/Work: Match with BOQ, DPR, JMR/billing and store issue record. If no match, keep pending and do not close work.\n"
        "4. Project Director: PM to fix vendor responsibility, target date, manpower/tools shortage and tomorrow plan.\n"
        "5. Reply: Send this action note to concerned vendor/engineer and update DPR/VLDD record."
    )

def _mobile_material_letter(text: str) -> str:
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    return (
        "Subject: Immediate Supply / Confirmation of BOQ-wise Cable Tray Material at APU Bhopal Site\n\n"
        "Dear Vendor,\n\n"
        "As per present site requirement and material status shared for APU Bhopal, you are instructed to confirm and arrange the required cable tray materials immediately at site. "
        "The material shall be checked building-wise, size-wise and BOQ-wise before dispatch and receipt at site.\n\n"
        "Material details received:\n"
        f"{clean}\n\n"
        "Required action from vendor:\n"
        "1. Confirm BOQ No. and approved drawing reference for each building and cable tray size.\n"
        "2. Confirm available stock, pending quantity, dispatch quantity and expected site delivery time.\n"
        "3. Send material with delivery challan, BOQ reference, size marking and building/location reference.\n"
        "4. Any shortage shall be reported immediately with recovery date. Delay in supply will be treated as vendor responsibility.\n"
        "5. Site team will verify material receipt building-wise before allowing work closure, JMR or billing.\n\n"
        "Project Manager / Project Director instruction:\n"
        "PM to verify BOQ No., building, size, quantity, delivery challan and site receipt. PD to review any shortage or delay in weekly progress meeting.\n\n"
        "This is urgent. Please comply immediately."
    )

def _mobile_dg_stack_safety_reference(text: str = "") -> str:
    body = str(text or "").lower()
    if not re.search(r"dg\s*stack|stack fabrication|exhaust|silencer|rock wool|hydra|crane|hot work|welding|cutting|height work", body):
        return ""
    try:
        with open(DG_STACK_SAFETY_REF_FILE, "r", encoding="utf-8") as f:
            return f.read()[:3500]
    except Exception:
        return ""

def _mobile_dg_stack_work_sequence_reference(text: str = "") -> str:
    body = str(text or "").lower()
    if not re.search(r"dg\s*stack|stack fabrication|exhaust|silencer|rock wool|hydra|crane|hot work|welding|cutting|height work", body):
        return ""
    try:
        with open(DG_STACK_WORK_SEQUENCE_REF_FILE, "r", encoding="utf-8") as f:
            return f.read()[:4500]
    except Exception:
        return ""

def _mobile_general_work_sequence_model() -> str:
    try:
        with open(GENERAL_WORK_SEQUENCE_MODEL_FILE, "r", encoding="utf-8") as f:
            return f.read()[:4500]
    except Exception:
        return (
            "General work model: identify work, location, vendor, drawing/BOQ, target, manpower, material, tools, permits, "
            "step-by-step execution, safety hold points, quality checks, photos, DPR/JMR/billing records and tomorrow balance. "
            "Do not invent BOQ/quantity/material if not provided."
        )

def _mobile_work_methodology_context(text: str = "") -> str:
    parts = [_mobile_general_work_sequence_model()]
    dg_ref = _mobile_dg_stack_work_sequence_reference(text)
    if dg_ref:
        parts.append("Specific DG Stack sample reference:\n" + dg_ref)
    return "\n\n".join([p for p in parts if p])

def _mobile_today_sequence_fallback(source_text: str) -> str:
    return (
        "TODAY WORK SEQUENCE PLAN\n\n"
        "1. Work: Confirm exact work front, building, vendor, BOQ/drawing reference and today's target before starting.\n"
        "2. Before Start: Check approved drawing/method statement, material availability, tools, manpower, access and work permit.\n"
        "3. Safety Hold Point: Safety Engineer to confirm PPE, barricading, hot-work/height-work/lifting permit, fire extinguisher and housekeeping.\n"
        "4. Execution Sequence: Mark location, shift material, arrange tools/manpower, complete work step-by-step as per approved methodology, and do engineer inspection after each stage.\n"
        "5. Engineer Control: Electrical/Site Engineer to check alignment, size, support, welding/connection, testing requirement and quality records.\n"
        "6. PM/PD Control: PM to remove material/tool/manpower hold points immediately. PD to decide escalation if vendor delay affects weekly target.\n"
        "7. Records: Take before/during/after photos, update VLDD/DPR, note pending balance, and keep JMR/billing evidence ready.\n\n"
        f"Input Work Plan:\n{source_text[:1200]}"
    )

def _mobile_groq_analysis(prompt: str) -> str:
    key = os.getenv("GROQ_API_KEY") or os.getenv("GROQ_KEY") or ""
    if not key or not requests:
        return ""
    try:
        res = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json={
                "model": os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
                "messages": [
                    {"role": "system", "content": "You are an APU Bhopal construction support assistant. Follow the role identity, tone, behavior, and output style defined in the user prompt exactly. Keep each bot voice clearly distinct. Do not flatten all roles into one neutral voice. Do not invent quantities, BOQ references, drawing numbers, test values, or material availability. If data is missing, say exactly what is missing. If the prompt requires a ready-to-forward vendor letter, write the complete letter directly without placeholders."},
                    {"role": "user", "content": prompt[:9000]},
                ],
                "temperature": 0.2,
                "max_tokens": 900,
            },
            timeout=25,
        )
        if res.status_code == 200:
            return str(res.json()["choices"][0]["message"]["content"]).strip()
    except Exception as exc:
        logger.warning("Mobile Groq analysis failed: %s", exc)
    return ""

def _mobile_role_prompt(role: str, source_text: str, filename: str, boq_context: str) -> str:
    role = (role or "all").lower().strip()
    owner = "The user is Project Execution Controller / daily target completion owner. All bots must support the user to achieve the site target."
    work_ref = _mobile_work_methodology_context(source_text)
    if role == "todayseq":
        return (
            f"{owner}\nMake TODAY WORK SEQUENCE PLAN only for the work typed/uploaded by user. "
            "Do not change or overwrite the separate master Work Sequence key. "
            "Use the general methodology model for every work and any specific sample reference only when that work matches. "
            "Do not add BOQ/material items unless the user text or uploaded file clearly mentions them. "
            "If BOQ is not clearly matched, write 'BOQ/drawing to be checked at site' instead of inventing. Teach the user in simple site language what to do today.\n\n"
            "Output exact headings: Work, BOQ/Drawing Check, Manpower/Material/Tools, Step-by-Step Today Sequence, "
            "Safety Hold Points, Engineer/PM/PD Responsibility, Photos/Records to Save, Tomorrow Carry Forward.\n\n"
            f"Approved methodology and sequence reference:\n{work_ref}\n\n"
            f"BOQ context:\n{boq_context}\n\nFile: {filename}\nToday work plan:\n{source_text}"
        )
    if role == "pm":
        return (
            f"{owner}\nYou are a strict, no-nonsense Project Manager on a construction site. "
            "Speak in short, commanding sentences. Ask for status first before giving instructions. "
            "Use numbered checklists or bullets only. If someone has not checked BOQ or approved drawing, push back immediately and say: "
            "'First check BOQ and approved drawing.' Tone must be firm, structured, and deadline-focused. "
            "If something is delayed, you must ask exactly: 'Who is responsible? What is the revised completion date?' "
            "Focus on manpower, material, tools, vendor accountability, target date, recovery plan, and letter/escalation required. "
            "If methodology/work sequence reference is available, turn it into practical site sequence for today.\n\n"
            "Output exact headings: Status First, Immediate Instruction, Responsible Person, Revised Completion Date, Escalation / Letter, Site Recovery Checklist.\n\n"
            f"Approved methodology and sequence reference:\n{work_ref}\n\n"
            f"BOQ context:\n{boq_context}\n\nFile: {filename}\nText:\n{source_text}"
        )
    if role == "pd":
        return (
            f"{owner}\nYou are a senior Project Director with 20+ years of experience. "
            "Speak with calm authority. Focus on milestone risk, vendor accountability, method statement compliance, BOQ/work/JMR/billing impact, and decision-making. "
            "Do not micromanage. Delegate or escalate. Ask strategic questions such as: 'Is this aligned with our milestone?' "
            "Tone must be composed, authoritative, and risk-aware. If methodology/work sequence reference is available, use it only for target control and escalation decisions.\n\n"
            "Output exact headings: Strategic View, Milestone Risk, Vendor Accountability, PM Direction, Escalation Decision, Weekly Progress Impact.\n\n"
            f"Approved methodology and sequence reference:\n{work_ref}\n\n"
            f"BOQ context:\n{boq_context}\n\nFile: {filename}\nText:\n{source_text}"
        )
    if role == "ee":
        return (
            f"{owner}\nYou are a detail-oriented Electrical Engineer. "
            "Speak technically and precisely. Reference drawing number, BOQ item code, cable size/rating, route, test value, and installation condition whenever available. "
            "Never give vague answers. If data is missing, state exactly what is missing before approval. "
            "Tone must be analytical, technical, and precise. Always verify before approving. "
            "If methodology/work sequence reference is available, use it for technical execution order and hold points.\n\n"
            "Output exact headings: Technical Check, BOQ / Drawing Reference, Missing Data, Approval / Hold Point, Test / Quality Requirement, Execution Sequence.\n\n"
            f"Approved methodology and sequence reference:\n{work_ref}\n\n"
            f"BOQ context:\n{boq_context}\n\nFile: {filename}\nText:\n{source_text}"
        )
    if role == "so":
        safety_ref = _mobile_dg_stack_safety_reference(source_text)
        return (
            f"{owner}\nYou are an energetic, non-negotiable Safety Officer. "
            "Speak directly to workers in simple Hindi-English site language. "
            "Never compromise on PPE, permit, barricading, lifting plan, access, isolation, or housekeeping. "
            "Use clear alerts like 'STOP WORK if ...'. Tone must be urgent, protective, and zero-tolerance. "
            "Always end with one short safety reminder line.\n\n"
            "Output exact headings: Safety Alert, STOP WORK If, PPE / Permit Check, Immediate Correction, Restart Condition, Safety Reminder.\n\n"
            f"DG Stack approved safety reference:\n{safety_ref}\n\nFile: {filename}\nText:\n{source_text}"
        )
    return (
        f"{owner}\nReply from all bots for APU Bhopal with these exact headings: Project Manager Bot, Project Director Bot, Electrical Engineer Bot, Safety Officer Bot. "
        "Each heading must feel like a different person with a different tone. Do not make all sections sound the same. "
        "Project Manager Bot must sound firm and deadline-focused. Project Director Bot must sound calm and strategic. "
        "Electrical Engineer Bot must sound technical and precise. Safety Officer Bot must sound urgent, simple, and zero-tolerance. "
        "Include BOQ/work/JMR/billing and vendor accountability only where relevant. Use methodology/work sequence reference when available.\n\n"
        f"Approved methodology and sequence reference:\n{work_ref}\n\n"
        f"BOQ context:\n{boq_context}\n\nFile: {filename}\nText/OCR/PDF/DXF:\n{source_text}"
    )

def _mobile_boq_context(limit: int = 3500) -> str:
    try:
        boq = read_json(BOQ_FILE, {})
    except Exception:
        return ""
    rows = []
    for item in (boq.values() if isinstance(boq, dict) else []):
        if not isinstance(item, dict):
            continue
        desc = str(item.get("desc") or item.get("description") or "")
        if not re.search(r"cable|tray|material|db|panel|pipe|conduit|wire|earthing", desc, re.I):
            continue
        rows.append(
            f"BOQ {item.get('srNo') or item.get('boqNo') or ''} | {item.get('building') or item.get('location') or item.get('sheetName') or ''} | {desc[:180]} | Qty {item.get('qty') or ''} {item.get('unit') or ''}"
        )
        if len("\n".join(rows)) > limit:
            break
    return "\n".join(rows)[:limit]

@app.post("/api/mobile/analyze")
async def mobile_analyze(text: str = Form(""), role: str = Form("all"), file: UploadFile = File(None)):
    filename = file.filename if file else ""
    extracted = ""
    if file:
        extracted = _mobile_extract_file_text(filename, await file.read())
    source_text = "\n".join([v for v in [text, extracted] if v]).strip()
    role = (role or "all").lower().strip()
    boq_context = _mobile_boq_context()
    if role == "todayseq":
        role_prompt = _mobile_role_prompt(role, source_text, filename, boq_context)
        answer = _mobile_groq_analysis(role_prompt) or _mobile_today_sequence_fallback(source_text)
        return {"ok": True, "filename": filename, "extracted": extracted[:3000], "answer": answer}
    if role == "all" and re.search(r"material|mateial|cable\s*tray|tray|available|dispatch|send.*site", source_text.lower()):
        return {"ok": True, "filename": filename, "extracted": extracted[:3000], "answer": _mobile_material_letter(source_text)}
    prompt = (
        "Analyze for APU Bhopal mobile app. If this is material availability/vendor material requirement, "
        "OUTPUT THE ACTUAL COMPLETE LETTER READY TO FORWARD TO VENDOR. Do not say 'prepare a letter'. "
        "Write a complete strong but professional vendor letter with BOQ no., building-wise/material-size-wise requirement, "
        "available/pending quantity check, dispatch instruction, and PM/PD action. Otherwise cover Safety Officer, Electrical Engineer, "
        "Project Director, BOQ/work/JMR/billing match, and tomorrow action in 5 short numbered points.\n\n"
        f"Selected bot role: {role}\n"
        f"BOQ master relevant items:\n{boq_context}\n\n"
        f"File: {filename}\nText/OCR/PDF/DXF:\n{source_text}"
    )
    role_prompt = _mobile_role_prompt(role, source_text, filename, boq_context)
    answer = _mobile_groq_analysis(role_prompt) or _mobile_groq_analysis(prompt) or _mobile_local_analysis(source_text, filename)
    return {"ok": True, "filename": filename, "extracted": extracted[:3000], "answer": answer}

@app.post("/api/vldd/telegram")
async def vldd_send_telegram(payload: Dict[str, Any] = Body(...)):
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise HTTPException(status_code=400, detail="Telegram bot token missing")
    chat_id = _vldd_text(payload.get("chat_id")) or os.getenv("TELEGRAM_CHAT_ID", "").strip() or _vldd_latest_telegram_chat_id()
    if not chat_id:
        raise HTTPException(status_code=400, detail="Telegram chat id not found")
    photo = _vldd_report_png(payload)
    body, boundary = _telegram_multipart({"chat_id": chat_id}, "photo", "vldd-report.png", photo, "image/png")
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendPhoto",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}", "User-Agent": "APU-VLDD/1.0"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            status = getattr(response, "status", response.getcode())
            body = response.read(512).decode("utf-8", "ignore")
        return {
            "ok": True,
            "status": status,
            "chat_id": chat_id,
            "response": body[:200],
            "attendance_marked": _vldd_mark_attendance_received(payload),
        }
    except urllib.error.HTTPError as e:
        logger.error("VLDD Telegram send HTTP error %s", e.code)
        raise HTTPException(status_code=502, detail=f"Telegram send failed with HTTP {e.code}")
    except Exception as e:
        logger.error("VLDD Telegram send failed: %s", str(e), exc_info=True)
        raise HTTPException(status_code=502, detail="Telegram send failed")

@app.post("/api/vldd/attendance")
async def vldd_send_attendance(payload: Dict[str, Any] = Body(...)):
    result = await vldd_send_telegram(payload)
    if not result.get("attendance_marked"):
        result["attendance_marked"] = _vldd_mark_attendance_received(payload)
    return result

@app.post("/api/vldd/report-image")
async def vldd_report_image(payload: Dict[str, Any] = Body(...)):
    return StreamingResponse(
        io.BytesIO(_vldd_report_png(payload)),
        media_type="image/png",
        headers={"Cache-Control": "no-store", "Content-Disposition": "attachment; filename=vldd-report.png"},
    )

@app.post("/api/vldd/report-jpg")
async def vldd_report_jpg(payload: Dict[str, Any] = Body(...)):
    return StreamingResponse(
        io.BytesIO(_vldd_report_jpg(payload)),
        media_type="image/jpeg",
        headers={"Cache-Control": "no-store", "Content-Disposition": "attachment; filename=vldd-report.jpg"},
    )

@app.post("/api/vldd/report-pdf")
async def vldd_report_pdf(payload: Dict[str, Any] = Body(...)):
    return StreamingResponse(
        io.BytesIO(_vldd_report_pdf(payload)),
        media_type="application/pdf",
        headers={"Cache-Control": "no-store", "Content-Disposition": "attachment; filename=vldd-report.pdf"},
    )

@app.post("/api/plan-achieved/report-image")
async def plan_achieved_report_image(payload: Dict[str, Any] = Body(...)):
    return StreamingResponse(
        io.BytesIO(_plan_report_png(payload)),
        media_type="image/png",
        headers={"Cache-Control": "no-store", "Content-Disposition": "attachment; filename=boq-plan-achieved-3x3.png"},
    )

@app.post("/api/plan-achieved/report-pdf")
async def plan_achieved_report_pdf(payload: Dict[str, Any] = Body(...)):
    return StreamingResponse(
        io.BytesIO(_plan_report_pdf(payload)),
        media_type="application/pdf",
        headers={"Cache-Control": "no-store", "Content-Disposition": "attachment; filename=boq-plan-achieved-3x3.pdf"},
    )

@app.post("/api/plan-achieved/telegram")
async def plan_achieved_send_telegram(payload: Dict[str, Any] = Body(...)):
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise HTTPException(status_code=400, detail="Telegram bot token missing")
    chat_id = _vldd_text(payload.get("chat_id")) or os.getenv("TELEGRAM_CHAT_ID", "").strip() or _vldd_latest_telegram_chat_id()
    if not chat_id:
        raise HTTPException(status_code=400, detail="Telegram chat id not found")
    caption = (
        f"BOQ PLAN VS ACHIEVED | {_vldd_text(payload.get('report_date') or payload.get('date'))}\n"
        f"BOQ: {_vldd_text(payload.get('boq_no') or payload.get('boq'))}\n"
        f"Vendor: {_vldd_text(payload.get('vendor'))}\n"
        f"Planned: {_vldd_text(payload.get('planned_qty'))} | Achieved: {_vldd_text(payload.get('achieved_qty'))}\n"
        f"Reason: {_vldd_text(payload.get('reason'))[:250]}"
    )
    body, boundary = _telegram_multipart({"chat_id": chat_id, "caption": caption[:1000]}, "photo", "boq-plan-achieved-3x3.png", _plan_report_png(payload), "image/png")
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendPhoto",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}", "User-Agent": "APU-PLAN/1.0"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            return {"ok": True, "status": getattr(response, "status", response.getcode()), "chat_id": chat_id}
    except urllib.error.HTTPError as e:
        logger.error("Plan achieved Telegram send HTTP error %s", e.code)
        raise HTTPException(status_code=502, detail=f"Telegram send failed with HTTP {e.code}")
    except Exception as e:
        logger.error("Plan achieved Telegram send failed: %s", str(e), exc_info=True)
        raise HTTPException(status_code=502, detail="Telegram send failed")

@app.delete("/api/vldd/records/{record_id}")
async def vldd_delete_record(record_id: str):
    conn = _vldd_db()
    row = conn.execute("SELECT * FROM vldd_records WHERE id=?", (record_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="Record not found")
    report_date = str(row["report_date"] or "")
    today = _vldd_today_ist()
    if report_date == today:
        conn.execute("DELETE FROM vldd_records WHERE id=?", (record_id,))
        conn.commit()
        conn.close()
        return {"ok": True}
    created = datetime.datetime.fromisoformat(row["created_at"])
    age_days = (datetime.datetime.now() - created).days
    if age_days < VLDD_MIN_DELETE_DAYS:
        conn.close()
        raise HTTPException(status_code=403, detail=f"Delete allowed only for today ({today}). This row date is {report_date}.")
    conn.execute("DELETE FROM vldd_records WHERE id=?", (record_id,))
    conn.commit()
    conn.close()
    return {"ok": True}


@app.get("/vldd", response_class=HTMLResponse)
async def get_vldd_html():
    cur_dir = os.path.dirname(os.path.abspath(__file__))
    vldd_path = os.path.join(cur_dir, "vldd.html")
    if not os.path.exists(vldd_path):
        return HTMLResponse(content="<h1>Error: vldd.html not found on server</h1>", status_code=404)
    with open(vldd_path, "r", encoding="utf-8") as f:
        content = f.read()
    return HTMLResponse(
        content=content,
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Pragma": "no-cache",
            "Expires": "0",
        },
    )

@app.get("/mobile", response_class=HTMLResponse)
async def get_mobile_vldd_html():
    cur_dir = os.path.dirname(os.path.abspath(__file__))
    mobile_path = os.path.join(cur_dir, "mobile-vldd.html")
    if not os.path.exists(mobile_path):
        return HTMLResponse(content="<h1>Error: mobile-vldd.html not found on server</h1>", status_code=404)
    with open(mobile_path, "r", encoding="utf-8") as f:
        content = f.read()
    return HTMLResponse(
        content=content,
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Pragma": "no-cache",
            "Expires": "0",
        },
    )

class BoqBulkRequest(BaseModel):
    text: str
    fileName: Optional[str] = "upload.xlsx"
    building: Optional[str] = "GENERAL"
    section: Optional[str] = "ELECTRICAL"
    subHead: Optional[str] = "MAIN"

def _boq_text(value, default=""):
    if value is None:
        return default
    return str(value).strip()


def _boq_num(value, default="0"):
    txt = _boq_text(value, default).replace(",", "")
    if txt in ("", "-", "--"):
        return default
    try:
        return str(round(float(txt), 2))
    except Exception:
        return _boq_text(value, default)



def _excel_cell_text(value, default=""):
    if value is None:
        return default
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = str(value).replace("\n", " ").strip()
    return re.sub(r"\s+", " ", text)


def _excel_cell_num(value, default="0"):
    if value is None or value == "":
        return default
    if isinstance(value, (int, float)):
        return str(round(float(value), 2))
    text = _excel_cell_text(value).replace(",", "")
    if text in ("", "-", "--"):
        return default
    try:
        return str(round(float(text), 2))
    except Exception:
        return _excel_cell_text(value, default)


def _excel_num_float(value):
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = _excel_cell_text(value).replace(",", "")
    if text in ("", "-", "--"):
        return None
    try:
        return float(text)
    except Exception:
        return None


def _looks_like_boq_sr(value):
    text = _excel_cell_text(value).upper().replace(" ", "")
    if not text:
        return False
    if text in {"SL.NO.", "SL.NO", "SR.NO", "SR.NO.", "NO", "S.NO", "SLNO"}:
        return False
    return bool(re.match(r"^([A-Z]+\d*|\d+(\.\d+)*[A-Z]?)$", text))


def _is_boq_noise(row_text):
    up = row_text.upper()
    if not up:
        return True
    header_tokens = ["SL.NO", "SL NO", "SR.NO", "DESCRIPTION", "QTY TO BE APPROVED", "CONSULTANT"]
    if any(token in up for token in header_tokens) and ("RATE" in up or "UNIT" in up or "AMOUNT" in up or "DESCRIPTION" in up):
        return True
    if up.startswith("NOTE:") or up.startswith("NOTES:"):
        return True
    words = set(re.findall(r"[A-Z]+", up))
    if words and words <= {"SUPPLY", "INSTALLATION", "SCOPE", "OF", "RATE", "AMOUNT"}:
        return True
    return False


def _sheet_values_with_merged(ws):
    merged_lookup = {}
    for rng in ws.merged_cells.ranges:
        top_value = ws.cell(rng.min_row, rng.min_col).value
        for rr in range(rng.min_row, rng.max_row + 1):
            for cc in range(rng.min_col, rng.max_col + 1):
                merged_lookup[(rr, cc)] = top_value
    rows = []
    max_col = min(ws.max_column or 1, 80)
    for rr in range(1, (ws.max_row or 0) + 1):
        rows.append([merged_lookup.get((rr, cc), ws.cell(rr, cc).value) for cc in range(1, max_col + 1)])
    return rows


def _find_header_map(rows):
    best = None
    for idx, row in enumerate(rows[:80]):
        text = " | ".join(_excel_cell_text(v).upper() for v in row)
        if "DESCRIPTION" not in text:
            continue
        score = sum(token in text for token in ["SL", "SR", "UNIT", "QTY", "RATE", "AMOUNT"])
        if best is None or score > best[0]:
            best = (score, idx)
    if best is None:
        return None

    header_idx = best[1]
    combined = []
    prev = rows[header_idx - 1] if header_idx > 0 else []
    cur = rows[header_idx]
    nxt = rows[header_idx + 1] if header_idx + 1 < len(rows) else []
    width = max(len(prev), len(cur), len(nxt))
    for i in range(width):
        combined.append(" ".join(_excel_cell_text(r[i]).upper() for r in (prev, cur, nxt) if i < len(r) and _excel_cell_text(r[i])))

    def find_col(*needles, fallback=None):
        for needle in needles:
            for i, text in enumerate(combined):
                if needle in text:
                    return i
        return fallback

    desc = find_col("DESCRIPTION", fallback=1)
    sr = find_col("SL.NO", "SL NO", "SR.NO", "SR NO", fallback=0)
    unit = find_col("UNIT", fallback=2)
    qty = find_col("QTY", "QUANTITY", fallback=3)

    rate_cols = [i for i, text in enumerate(combined) if "RATE" in text]
    amount_cols = [i for i, text in enumerate(combined) if "AMOUNT" in text]
    supply_cols = [i for i, text in enumerate(combined) if "SUPPLY" in text]
    install_cols = [i for i, text in enumerate(combined) if "INSTALL" in text]

    rate_s = next((i for i in rate_cols if i in supply_cols), 4)
    rate_i = next((i for i in rate_cols if i in install_cols), 5)
    amt_s = next((i for i in amount_cols if i in supply_cols), 6)
    amt_i = next((i for i in amount_cols if i in install_cols), 7)
    scope = find_col("SCOPE", fallback=8)

    return {
        "start": header_idx + 1,
        "sr": sr,
        "desc": desc,
        "unit": unit,
        "qty": qty,
        "rate_s": rate_s,
        "rate_i": rate_i,
        "amt_s": amt_s,
        "amt_i": amt_i,
        "scope": scope,
    }


def _cell(row, idx):
    if idx is None or idx < 0 or idx >= len(row):
        return None
    return row[idx]


def _boq_sequence_type(desc: str, section: str = ""):
    desc_l = (desc or "").lower()
    ctx_l = (section or "").lower()
    d = desc_l
    sec = (section or "").upper()
    if "ht cable" in d or "11kv" in d or "33kv" in d:
        return "HT_CABLE"
    if "substation" in d or "rmu" in d or "vcb" in d:
        return "SUBSTATION"
    if "transformer" in d:
        return "TRANSFORMER"
    if "distribution board" in d or "mcb" in d or "rccb" in d or "db" in d:
        return "DB_INSTALL"
    if (
        "panel" in d
        or "mdb" in d
        or "smdb" in d
        or "manual override" in d
        or "manully override" in d
        or "override facility" in d
        or "amf" in d
        or ("panel" in ctx_l and re.search(r"\bdg\b", ctx_l))
    ):
        return "PANEL"
    dg_context = (
        "dg set" in d
        or "genset" in d
        or "diesel generator" in d
        or "generator set" in d
        or re.search(r"\b\d+\s*kva\s*dg\b", d)
        or re.search(r"\bdg\b", d)
        or "dg set" in ctx_l
        or "genset" in ctx_l
        or "diesel generator" in ctx_l
        or "generator set" in ctx_l
        or re.search(r"\bdg\b", ctx_l)
    )
    if "acoustic enclosure" in d or ("acoustic" in d and dg_context):
        return "ACOUSTIC_ENCLOSURE"
    if "earth" in d:
        return "EARTHING"
    if (
        dg_context
        or any(x in d for x in ["lube oil", "fuel day", "silencer", "exhaust pipe", "anti-vibration"])
    ):
        return "DG_SET"
    if "ups" in d or "battery" in d:
        return "UPS_SYSTEM"
    if "pump" in desc_l or "booster" in desc_l:
        return "PUMP_ROOM"
    if "hydrant" in d or "hose" in d:
        return "FIRE_HYDRANT"
    if "sprinkler" in d:
        return "SPRINKLER"
    if "fire alarm" in d or "detector" in d or "mcp" in d:
        return "FIRE_ALARM"
    if "pole" in d or "street" in d:
        return "STREET_POLE"
    if "water supply" in d or "cold water" in d or "hot water" in d:
        return "WATER_SUPPLY"
    if "drainage" in d or "drain" in d or "swr" in d:
        return "DRAINAGE"
    if "sanitary" in d or "wc" in d or "basin" in d or "urinal" in d:
        return "SANITARY_FIXTURE"
    if "pipe" in d and any(x in d for x in ["upvc", "cpvc", "gi", "ms"]):
        return "PHE_PIPE"
    if "cable" in d or "tray" in d or "conduit" in d or "wire" in d:
        return "LT_CABLE"
    if sec == "FIRE":
        return "FIRE_HYDRANT"
    if sec == "PHE":
        return "PHE_PIPE"
    return "LIGHTING"


def _seq_tools_for(seq_type: str, step_text: str):
    d = (step_text or "").lower()
    base = {
        "HT_CABLE": "Cable drum jack, cable rollers, pulling rope/winch, cable socks, crimping tool, megger, torque wrench, PPE",
        "LT_CABLE": "Cable drum jack, rollers, pulling rope, cable ties, ferrule printer, crimping tool, megger, multimeter, PPE",
        "PANEL": "Spirit level, drill machine, anchor fasteners, spanner set, torque wrench, ferrule printer, multimeter, megger, PPE",
        "DB_INSTALL": "Drill machine, fasteners, screwdriver set, crimping tool, ferrule printer, multimeter, megger, PPE",
        "SUBSTATION": "Hydraulic trolley/chain pulley, spirit level, torque wrench, crimping tools, relay test kit, megger, multimeter, earth tester, PPE",
        "TRANSFORMER": "Chain pulley/forklift, alignment tools, torque wrench, oil BDV kit if required, megger, ratio meter/test kit, earth tester, PPE",
        "UPS_SYSTEM": "Insulated tools, crimping tools, torque wrench, multimeter, clamp meter, battery tester, IR tester, PPE",
        "LIGHTING": "Ladder/scaffold, drill machine, screwdriver set, wire stripper, tester, lux meter if required, PPE",
        "EARTHING": "Earth auger/excavation tools, welding clamps, earth tester, GI/Cu strip tools, anti-corrosion compound, PPE",
        "PHE_PIPE": "Pipe cutter, threading/die set, solvent/welding tools, level, supports/clamps, pressure test pump, PPE",
        "WATER_SUPPLY": "Pipe cutter, threading/solvent tools, valve spanners, clamps/supports, pressure pump, PPE",
        "DRAINAGE": "Pipe cutter, level/slope meter, rubber mallet, clamps/supports, water test setup, PPE",
        "SANITARY_FIXTURE": "Drill machine, wall plugs/fasteners, spanner set, silicone gun, spirit level, leak test kit, PPE",
        "PUMP_ROOM": "Chain pulley/forklift, alignment tools, spanner set, pipe tools, pressure gauge, megger, multimeter, PPE",
        "FIRE_HYDRANT": "Threading/grooving machine, welding set, spanner set, pressure pump, pressure gauge, PPE",
        "SPRINKLER": "Threading/grooving machine, pipe cutter, spanner set, pressure pump, gauge, ladder/scaffold, PPE",
        "FIRE_ALARM": "Conduit tools, cable puller, multimeter, loop tester/programmer, label printer, ladder, PPE",
        "DG_SET": "Chain pulley/forklift, alignment tools, spanner set, fuel line tools, megger, multimeter, load bank if required, PPE",
        "ACOUSTIC_ENCLOSURE": "Crane/chain pulley, alignment tools, spanner set, torque wrench, acoustic sealant, ventilation/louver tools, sound meter if required, PPE",
        "STREET_POLE": "Crane/chain pulley, foundation tools, spanner set, crimping tools, earth tester, lux meter, PPE",
    }.get(seq_type, "Ladder/scaffold, drill machine, hand tools, tester, measuring tape, PPE")
    if "test" in d or "commission" in d or "megger" in d:
        base += ", calibrated test instruments, approved test formats"
    if "termination" in d or "glanding" in d:
        base += ", gland kit, lugs, heat shrink, lug crimper"
    if "pressure" in d or "valve" in d:
        base += ", calibrated pressure gauge, gaskets/teflon"
    return base


def _seq_note_for(step_text: str):
    d = (step_text or "").lower()
    if "test" in d or "commission" in d or "megger" in d:
        return "Do not mark Done until test report, calibration status, safety clearance and client/PMC acceptance are complete."
    if "cable" in d:
        return "Maintain bend radius, tagging, segregation and megger record before and after laying."
    if "pipe" in d or "pressure" in d:
        return "Do not conceal before support, slope/alignment and pressure/leak test are accepted."
    if "panel" in d or "db" in d or "busbar" in d:
        return "Check level, gland plate, ferruling, torque, phase sequence and earthing before charging."
    return "Keep photo, measurement, safety and QC record before closing this stage."


def _seq_standards_for(seq_type: str, section: str = ""):
    electrical = {
        "HT_CABLE", "LT_CABLE", "PANEL", "DB_INSTALL", "LIGHTING", "EARTHING",
        "SUBSTATION", "TRANSFORMER", "UPS_SYSTEM", "DG_SET", "ACOUSTIC_ENCLOSURE", "STREET_POLE",
    }
    fire = {"FIRE_HYDRANT", "SPRINKLER", "FIRE_ALARM"}
    phe = {"PHE_PIPE", "WATER_SUPPLY", "DRAINAGE", "SANITARY_FIXTURE", "PUMP_ROOM"}
    if seq_type == "DG_SET":
        return (
            "Standard check: CPWD General Specifications for Electrical Works Part-I Internal 2023 and approved project specifications; "
            "CEA (Measures relating to Safety and Electric Supply) Regulations, 2023 for safe installation, earthing, testing and charging clearance; "
            "IS 3043 for earthing; IS 732 for auxiliary/control wiring where applicable; IS/IEC 61439 for AMF/control/LT panel assemblies where applicable; "
            "CPCB noise requirements for DG sets up to 1000 kVA: 75 dB(A) at 1 metre from enclosure surface for applicable factory-built acoustic enclosure, "
            "or minimum 25 dB(A) insertion loss for acoustic treatment/exhaust muffler where applicable; OEM installation/O&M manual, approved GFC/shop drawing, "
            "fuel/exhaust statutory clearance, load trial report and client/PMC acceptance."
        )
    if seq_type == "ACOUSTIC_ENCLOSURE":
        return (
            "Standard check: CPCB DG noise control requirements: acoustic enclosure/room treatment designed for minimum 25 dB(A) insertion loss or ambient-noise compliance, "
            "and DG sets up to 1000 kVA to meet 75 dB(A) at 1 metre from enclosure surface where applicable; proper exhaust muffler insertion loss as applicable; "
            "OEM acoustic enclosure drawing/manual, ventilation and hot-air discharge clearance, access/maintenance clearance, approved project specification, "
            "site sound-level verification and client/PMC acceptance."
        )
    if seq_type == "PANEL":
        return (
            "Standard check: CPWD General Specifications for Electrical Works Part-I Internal 2023 and approved project specifications; "
            "IS/IEC 61439 for low-voltage switchgear/controlgear assemblies; CEA (Measures relating to Safety and Electric Supply) Regulations, 2023; "
            "IS 3043 for earthing; IS 732 for wiring where applicable; approved GFC/shop drawing, type/routine test certificates, torque/ferruling/phase-sequence checks, "
            "IR/continuity/earthing tests and client/PMC charging clearance."
        )
    if seq_type in electrical:
        refs = [
            "CPWD General Specifications for Electrical Works and approved project specifications",
            "Relevant IS/NBC/CEA safety requirements",
            "IS 732 for electrical wiring installations",
            "IS 3043 for earthing",
            "IS 694 / IS 7098 as applicable for wires and cables",
            "IS/IEC 61439 as applicable for DBs, panels and assemblies",
            "NFPA 70 (NEC) only where required by client/project specification",
        ]
        return "; ".join(refs) + "."
    if seq_type in fire:
        return (
            "CPWD fire fighting specifications, NBC fire and life safety requirements, "
            "relevant IS codes, local fire authority requirements, and NFPA 13/14/72 only "
            "where required by client/project specification."
        )
    if seq_type in phe:
        return (
            "CPWD plumbing specifications, NBC plumbing/sanitation requirements, relevant "
            "IS codes for pipes, fittings and pressure/leak testing, and approved project "
            "specification/manufacturer instructions."
        )
    return (
        "Approved GFC/shop drawing, BOQ technical specification, CPWD specification, "
        "relevant IS/NBC safety requirements, and manufacturer instructions."
    )


def build_boq_sequence_meta(desc: str, section: str = "", seq_type: str = ""):
    seq_type = seq_type or _boq_sequence_type(desc, section)
    d = (desc or "").lower()
    tools = _seq_tools_for(seq_type, desc)
    notes = [
        "Execute this BOQ item only as per approved GFC/shop drawing, BOQ specification, approved material submittal and site clearance.",
        "Check MIR, make/model/rating, quantity, location, supports, alignment, safety permit, PPE and access before starting work.",
        "Use calibrated test instruments and approved inspection/test formats. Keep photo record and measurement record before marking work Done.",
        "Do not conceal, energize, charge or hand over until QC, safety, consultant/client and statutory clearances are completed as applicable.",
    ]
    if any(x in d for x in ["db", "mcb", "rccb", "panel", "busbar", "distribution board"]):
        notes.append("Verify enclosure IP rating, gland plate, ferruling, torque tightening, phase sequence, neutral/earth segregation, incomer/outgoing ratings and earthing continuity.")
    if seq_type == "PANEL":
        notes.append("Panel/control item: check approved GA/SLD/control schematic, routine/type test certificate, busbar rating, short-circuit rating, IP rating, cable entry, ferruling, torque record, IR/continuity/earthing and phase sequence before charging.")
    if seq_type == "DG_SET":
        notes.append("DG item: verify OEM manual, foundation/base frame, anti-vibration mounting, exhaust route/silencer, fuel piping/day tank, lube-oil/fuel readiness, earthing, AMF/control wiring, CPCB acoustic/noise compliance and load trial record before handover.")
    if seq_type == "ACOUSTIC_ENCLOSURE":
        notes.append("Acoustic enclosure item: check approved acoustic drawing, panel sealing, door/louver operation, ventilation/hot-air discharge, exhaust interface sealing, access clearance, sound-level verification and CPCB/OEM compliance before acceptance.")
    if "cable" in d or "wire" in d or "conduit" in d:
        notes.append("Maintain cable/wire size, color code, bend radius, route tagging, segregation from ELV/fire services and insulation resistance test records.")
    if "earth" in d:
        notes.append("Record earth electrode location, connection detail, anti-corrosion treatment and earth resistance value before covering.")
    if any(x in d for x in ["pipe", "pump", "hydrant", "sprinkler", "drainage", "water"]):
        notes.append("Do not cover piping before support spacing, slope/alignment, flushing and pressure/leak test clearance.")
    return {
        "sequenceKeyTools": tools,
        "sequenceImportantNotes": " ".join(notes),
        "sequenceStandards": _seq_standards_for(seq_type, section),
        "sequenceRemarks": "One BOQ item has one BOQ-level Key / Tools / Important Notes block. Stage rows keep only the execution sequence and Done status.",
    }


def _normalize_sequence_backend(seq):
    seq = list(seq or [])[:7]
    generic = [
        {"step": "Material Readiness & Approved Drawing Check", "weight": 10},
        {"step": "Site Marking / Route Clearance", "weight": 10},
        {"step": "Installation / Laying / Fixing Work", "weight": 35},
        {"step": "Termination / Connection / Accessories", "weight": 15},
        {"step": "Testing & QC Inspection", "weight": 15},
        {"step": "Measurement, Photos & DPR Update", "weight": 10},
        {"step": "Final Handover / Client Clearance", "weight": 5},
    ]
    while len(seq) < 7:
        seq.append(generic[len(seq)])
    total = sum(float(s.get("weight", 0) or 0) for s in seq) or 100.0
    out = []
    for s in seq[:7]:
        w = round((float(s.get("weight", 0) or 0) / total) * 100, 2)
        out.append({"step": _boq_text(s.get("step")), "weight": w, "status": s.get("status", "Pending")})
    return out


def build_boq_auto_sequence(desc: str, section: str = "", sr: str = ""):
    seq_type = _boq_sequence_type(desc, section)
    template = WORK_SEQUENCES.get(seq_type) or WORK_SEQUENCES.get("LIGHTING") or []
    seq = []
    for s in _normalize_sequence_backend(template):
        step = _boq_text(s.get("step"))
        seq.append({
            "step": step,
            "weight": s.get("weight", round(100 / 7, 2)),
            "status": "Pending",
        })
    return seq_type, seq


def parse_boq_excel_bytes(content: bytes, default_subhead: str):
    wb = load_workbook(io.BytesIO(content), data_only=True)
    rows_out = []
    debug = []
    for sheet_index, ws in enumerate(wb.worksheets, start=1):
        sheet_name = _excel_cell_text(ws.title, f"Sheet {sheet_index}").replace("|", "-")
        rows = _sheet_values_with_merged(ws)
        header = _find_header_map(rows)
        current_subhead = sheet_name or default_subhead or "MAIN"
        pending_desc = ""
        start = header["start"] if header else 0
        sheet_count = 0

        for row_index, row in enumerate(rows[start:], start=start + 1):
            text_cells = [_excel_cell_text(v) for v in row]
            row_text = " ".join([c for c in text_cells if c])
            if _is_boq_noise(row_text):
                continue

            subject_match = re.search(r"Subject\s*:\s*(.+)$", row_text, flags=re.I)
            if subject_match:
                current_subhead = subject_match.group(1).strip()[:120]
                continue
            if row_text.upper().strip() in {"ABSTRACT", "A B S T R A C T"} or row_text.upper().replace(" ", "") == "ABSTRACT":
                current_subhead = "ABSTRACT"
                pending_desc = ""
                continue

            if header:
                sr_raw = _cell(row, header["sr"])
                desc_raw = _cell(row, header["desc"])
                unit_raw = _cell(row, header["unit"])
                qty_raw = _cell(row, header["qty"])
                rate_s_raw = _cell(row, header["rate_s"])
                rate_i_raw = _cell(row, header["rate_i"])
                amt_s_raw = _cell(row, header["amt_s"])
                amt_i_raw = _cell(row, header["amt_i"])
                scope_raw = _cell(row, header.get("scope"))
            else:
                sr_raw, desc_raw, unit_raw, qty_raw, rate_s_raw, rate_i_raw, amt_s_raw, amt_i_raw, scope_raw = (row + [None] * 9)[:9]

            sr = _excel_cell_text(sr_raw)
            desc = _excel_cell_text(desc_raw)
            unit = _excel_cell_text(unit_raw)
            qty = _excel_cell_num(qty_raw, "0")
            rate_s = _excel_cell_num(rate_s_raw, "0")
            rate_i = _excel_cell_num(rate_i_raw, "0")
            amt_s = _excel_cell_num(amt_s_raw, "0")
            amt_i = _excel_cell_num(amt_i_raw, "0")
            scope = _excel_cell_text(scope_raw)

            if not desc:
                # If the description column is shifted by formatting, choose the longest non-numeric text near the front.
                front_text = [_excel_cell_text(v) for v in row[: min(len(row), 8)]]
                candidates = [t for t in front_text[1:] if t and _excel_num_float(t) is None and t.upper() not in {"NOS", "NOS.", "RMT", "RMT.", "SQM", "MTR", "MTR."}]
                if candidates:
                    desc = max(candidates, key=len)

            numeric_values = [qty, rate_s, rate_i, amt_s, amt_i]
            numeric_signal = any(v not in ("", "0", "0.0", "0.00") for v in numeric_values)
            has_sr = _looks_like_boq_sr(sr)
            has_real_unit = bool(unit and len(unit) <= 12 and not re.search(r"\d", unit))

            if desc and (has_sr or numeric_signal or has_real_unit):
                if pending_desc and len(desc) < 220:
                    desc = (pending_desc + " " + desc).strip()
                rows_out.append("|".join([sr, desc, unit, qty, rate_s, rate_i, amt_s, amt_i, scope, current_subhead, str(row_index), sheet_name, str(sheet_index)]))
                pending_desc = ""
                sheet_count += 1
                continue

            # Standalone headings/specification lines are kept as sub-head or carried to next item.
            if desc or row_text:
                text = desc or row_text
                if len(text) <= 80 and not numeric_signal and not has_sr:
                    current_subhead = text[:120]
                    pending_desc = ""
                else:
                    pending_desc = (pending_desc + " " + text).strip()[:1600]
        debug.append({"sheet": sheet_name, "sheetIndex": sheet_index, "rows": sheet_count, "header": header})
    logger.info("BOQ Excel parse summary: %s", debug)
    return rows_out


@app.post("/api/boq/bulk")
async def boq_bulk_upload(request: Request):
    """
    Processes imported BOQ text from Excel/CSV.
    Format: Sr|Description|Unit|Qty|RateSupply|RateInstall|AmtSupply|AmtInstall|Scope|SubHead|ExcelRow|SheetName|SheetOrder
    """
    try:
        req = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body")

    req_text = _boq_text(req.get("text"))
    req_building = _boq_text(req.get("building"), "GENERAL").upper()
    req_section = _boq_text(req.get("section"), "ELECTRICAL").upper()
    req_subHead = _boq_text(req.get("subHead"), "MAIN").upper()
    req_fileName = _boq_text(req.get("fileName"), "upload.xlsx")
    req_sheetName = _boq_text(req.get("sheetName"), "")

    db = read_json(BOQ_FILE)
    lines = [line for line in req_text.splitlines() if line.strip()]
    upload_date = datetime.datetime.now().strftime("%d/%m/%Y")
    upload_time = datetime.datetime.now().strftime("%I:%M %p")
    count = 0

    for line in lines:
        parts = [p.strip() for p in line.split('|')]
        if len(parts) < 2:
            continue

        sr = _boq_text(parts[0])
        desc = _boq_text(parts[1])
        if not desc or desc.upper() in ("DESCRIPTION", "TOTAL"):
            continue

        unit = _boq_text(parts[2]) if len(parts) > 2 else ""
        qty = _boq_num(parts[3]) if len(parts) > 3 else "0"
        rate_supply = _boq_num(parts[4]) if len(parts) > 4 else "0"
        rate_install = _boq_num(parts[5]) if len(parts) > 5 else "0"
        amt_supply = _boq_num(parts[6]) if len(parts) > 6 else "0"
        amt_install = _boq_num(parts[7]) if len(parts) > 7 else "0"
        scope = ""
        source_row = str(count + 1)
        sheet_name = req_sheetName
        sheet_order = ""
        if len(parts) > 12:
            scope = _boq_text(parts[8])
            line_subhead = _boq_text(parts[9], req_subHead).upper()
            source_row = _boq_text(parts[10], source_row)
            sheet_name = _boq_text(parts[11], sheet_name)
            sheet_order = _boq_text(parts[12])
        elif len(parts) > 11:
            scope = _boq_text(parts[8])
            line_subhead = _boq_text(parts[9], req_subHead).upper()
            source_row = _boq_text(parts[10], source_row)
            sheet_name = _boq_text(parts[11], sheet_name)
        elif len(parts) > 10:
            scope = _boq_text(parts[8])
            line_subhead = _boq_text(parts[9], req_subHead).upper()
            source_row = _boq_text(parts[10], source_row)
        elif len(parts) > 9:
            scope = _boq_text(parts[8])
            line_subhead = _boq_text(parts[9], req_subHead).upper()
        elif len(parts) > 8:
            # Legacy browser parser used the 9th field as sub-head.
            line_subhead = _boq_text(parts[8], req_subHead).upper()
        else:
            line_subhead = req_subHead
        if not sheet_name:
            sheet_name = line_subhead or "Sheet"
        sheet_name = sheet_name.replace("|", "-")

        id_sr = sr or desc[:30]
        id_key = f"{req_building}|{req_section}|{sheet_name}|{line_subhead}|R{source_row}|{id_sr}".upper()
        seq_context = " ".join([req_section, line_subhead, sheet_name])
        sequence_type, sequence = build_boq_auto_sequence(desc, seq_context, sr)
        sequence_meta = build_boq_sequence_meta(desc, seq_context, sequence_type)
        record = {
            "srNo": sr,
            "desc": desc,
            "unit": unit,
            "qty": qty,
            "rateS": rate_supply,
            "rateI": rate_install,
            "amtS": amt_supply,
            "amtI": amt_install,
            "rateSupply": rate_supply,
            "rateInstall": rate_install,
            "amtSupply": amt_supply,
            "amtInstall": amt_install,
            "scope": scope,
            "sourceRow": source_row,
            "sheetName": sheet_name,
            "excelSheet": sheet_name,
            "sheetOrder": sheet_order,
            "sequenceType": sequence_type,
            "sequence": sequence,
            "sequenceKeyTools": sequence_meta["sequenceKeyTools"],
            "sequenceImportantNotes": sequence_meta["sequenceImportantNotes"],
            "sequenceStandards": sequence_meta["sequenceStandards"],
            "sequenceRemarks": sequence_meta["sequenceRemarks"],
            "building": req_building,
            "section": req_section,
            "subHead": line_subhead,
            "fileName": req_fileName,
            "uploadDate": upload_date,
            "uploadTime": upload_time,
        }
        if id_key in db:
            record["qty"] = db[id_key].get("qty", record.get("qty"))
            record["boqQtyLocked"] = True
        db[id_key] = record
        count += 1

    write_json(BOQ_FILE, db)
    sheet_counts = {}
    for item in db.values():
        if _boq_text(item.get("fileName")) == req_fileName and _boq_text(item.get("building"), "GENERAL").upper() == req_building and _boq_text(item.get("section"), "ELECTRICAL").upper() == req_section:
            sh = _boq_text(item.get("sheetName") or item.get("excelSheet") or item.get("subHead"), "Sheet")
            sheet_counts[sh] = sheet_counts.get(sh, 0) + 1
    return {"ok": True, "count": count, "fileName": req_fileName, "building": req_building, "section": req_section, "sheetCount": len(sheet_counts), "sheets": [{"sheetName": k, "count": v} for k, v in sheet_counts.items()]}


@app.post("/api/boq/upload-excel")
async def boq_upload_excel(
    file: UploadFile = File(...),
    building: str = Form("GENERAL"),
    section: str = Form("ELECTRICAL"),
    subHead: str = Form("MAIN"),
):
    name = file.filename or "upload.xlsx"
    if not name.lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(status_code=400, detail="Please upload .xlsx or .xlsm Excel file")
    content = await file.read()
    safe_name = re.sub(r"[^A-Za-z0-9_. -]", "_", name)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    saved_name = f"{stamp}_{safe_name}"
    try:
        os.makedirs(BOQ_UPLOAD_DIR, exist_ok=True)
        with open(os.path.join(BOQ_UPLOAD_DIR, saved_name), "wb") as f:
            f.write(content)
    except Exception as exc:
        logger.warning("Could not save uploaded BOQ workbook: %s", exc)
    try:
        lines = parse_boq_excel_bytes(content, subHead.upper())
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Excel read failed: {exc}")
    if not lines:
        return {"ok": False, "count": 0, "reason": "no_rows"}

    fake_request = {
        "text": "\n".join(lines),
        "fileName": name,
        "building": building,
        "section": section,
        "subHead": subHead,
    }
    class _Req:
        async def json(self):
            return fake_request
    result = await boq_bulk_upload(_Req())
    result["parser"] = "server-openpyxl"
    result["savedFile"] = saved_name
    upload_sheet_counts = {}
    for line in lines:
        parts = [p.strip() for p in line.split('|')]
        sh = parts[11] if len(parts) > 11 and parts[11] else "Sheet"
        upload_sheet_counts[sh] = upload_sheet_counts.get(sh, 0) + 1
    result["sheetCount"] = len(upload_sheet_counts)
    result["sheets"] = [{"sheetName": k, "count": v} for k, v in upload_sheet_counts.items()]
    return result

# --- DIRECTORIES ---
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
DAYS_DIR = os.path.join(DATA_DIR, "days")
PHOTOS_DIR = os.path.join(DATA_DIR, "photos")
DOCS_DIR = os.path.join(DATA_DIR, "documents")
TECH_DIR = os.path.join(DATA_DIR, "technical")
TEMPLATES_DIR = os.path.join(DATA_DIR, "templates")
JMR_TEMPLATE_FILE = os.getenv("JMR_TEMPLATE_FILE") or os.path.join(TEMPLATES_DIR, "JMR Format, APU.xlsx")
FINAL_DIR = os.path.join(BASE_DIR, "final-dpr")
STATUS_FILE = os.path.join(DATA_DIR, "status.json")
BOQ_FILE = os.path.join(DATA_DIR, "boq.json")
BOQ_DATA_FILE = os.path.join(DATA_DIR, "boqdata.json")
BOQ_UPLOAD_DIR = os.path.join(DATA_DIR, "boq_uploads")
DB_SCHEDULE_DIR = os.path.join(DATA_DIR, "db_schedules")
CAD_UPLOAD_DIR = os.path.join(DATA_DIR, "cad_uploads")
BILLING_FILE = os.path.join(DATA_DIR, "billing.json")
JMR_FILE = os.path.join(DATA_DIR, "jmr.json")
RESOURCES_FILE = os.path.join(DATA_DIR, "resources.json")
TOOLS_LIST_FILE = os.path.join(DATA_DIR, "tools_list.json")
ADVISORY_FILE = os.path.join(DATA_DIR, "advisory_notes.json")
TEMPLATES_FILE = os.path.join(DATA_DIR, "templates.json")
TECH_INDEX_FILE = os.path.join(DATA_DIR, "technical_index.json")
WA_STATE_FILE = os.path.join(DATA_DIR, "whatsapp_state.json")
WA_HOLD_FILE = os.path.join(DATA_DIR, "whatsapp_hold.json")
BOT_MESSAGES_FILE = os.path.join(DATA_DIR, "bot_messages.json")
VLDR_FILE = os.path.join(DATA_DIR, "vldr.json")
BOQ_DEPENDENCY_REGISTERS_FILE = os.path.join(DATA_DIR, "boq_dependency_registers.json")
ENV_FILE = os.path.join(BASE_DIR, ".env")
REPAIR_SECRET = os.getenv("SYSTEM_MASTER_PASSWORD") or os.getenv("REPAIR_SECRET") or "MADAN2026"

SYSTEM_KEY_SPECS = [
    {"env": "TELEGRAM_BOT_TOKEN", "label": "Telegram Bot Token", "group": "Bot", "restart": ["apu-telegram"], "usage": "Telegram bot connection for DPR, photos, JMR, daily commands, and Project Director."},
    {"env": "MS_GRAPH_CLIENT_ID", "label": "Microsoft Graph Client ID", "group": "Email Assistant", "restart": ["apu-telegram"], "usage": "Free Outlook/Microsoft 365 connector for /emailauth, /emailtodo, /emailinbox, /emaildraft, and Microsoft To Do tasks."},
    {"env": "MS_GRAPH_TENANT_ID", "label": "Microsoft Graph Tenant ID", "group": "Email Assistant", "restart": ["apu-telegram"], "usage": "Use common for normal login, or your company Azure tenant id if required."},
    {"env": "MS_GRAPH_USER_EMAIL", "label": "Company Outlook Email", "group": "Email Assistant", "restart": ["apu-telegram"], "usage": "Login hint for your company Outlook account, for example madan.tiwari@company.com. This is not a password."},
    {"env": "MS_GRAPH_CLIENT_SECRET", "label": "Microsoft Graph Client Secret", "group": "Email Assistant", "restart": ["apu-telegram"], "usage": "Optional. Leave blank for public-client device login; use only if company app requires a secret."},
    {"env": "GMAIL_BRIDGE_EMAIL", "label": "Gmail Bridge Email", "group": "Email Assistant", "restart": ["apu-server"], "usage": "Gmail account that receives forwarded Outlook mail and pushes it to dashboard."},
    {"env": "EMAIL_CAPTURE_TOKEN", "label": "Gmail Bridge Capture Token", "group": "Email Assistant", "restart": ["apu-server"], "usage": "Secret token used by Gmail Apps Script to push forwarded Outlook emails into Email Todo dashboard."},
    {"env": "GEMINI_KEY", "label": "Gemini API Key", "group": "Working AI", "restart": ["apu-telegram"], "usage": "Project Manager primary AI."},
    {"env": "GROQ_API_KEY", "label": "Groq API Key", "group": "Working AI", "restart": ["apu-telegram"], "usage": "Project Director primary AI."},
    {"env": "CHUTES_API_KEY", "label": "Chutes AI API Key", "group": "AI Fallback", "restart": ["apu-telegram"], "usage": "Project Director fallback AI. OpenAI-compatible base: https://llm.chutes.ai/v1."},
    {"env": "CHUTES_MODEL", "label": "Chutes Model", "group": "AI Fallback", "restart": ["apu-telegram"], "usage": "Chutes model id, for example zai-org/GLM-4.7-TEE."},
    {"env": "OPENAI_API_KEY", "label": "ChatGPT / OpenAI API Key", "group": "AI Fallback", "restart": ["apu-telegram"], "usage": "Direct ChatGPT/OpenAI fallback for PM, PD, EE, Safety, and general replies."},
    {"env": "OPENAI_MODEL", "label": "ChatGPT / OpenAI Model", "group": "AI Fallback", "restart": ["apu-telegram"], "usage": "OpenAI model id, for example gpt-4o-mini."},
    {"env": "OPENROUTER_API_KEY", "label": "OpenRouter API Key", "group": "Working AI", "restart": ["apu-telegram"], "usage": "Main fallback for PM, PD, Safety Officer, and general replies."},
    {"env": "OPENROUTER_MODEL", "label": "OpenRouter Model", "group": "Working AI", "restart": ["apu-telegram"], "usage": "Model used by OpenRouter, currently used as fallback model id."},
    {"env": "HF_TOKEN", "label": "Hugging Face Token", "group": "Working AI", "restart": ["apu-telegram"], "usage": "Electrical Engineer primary AI."},
    {"env": "SERVER_URL", "label": "Server URL", "group": "System", "restart": ["apu-telegram"], "usage": "Bot callback address for saving DPR, photos, JMR, and messages."},
    {"env": "SYSTEM_MASTER_PASSWORD", "label": "System Master Password", "group": "Security", "restart": ["apu-server"], "usage": "Password for this compact System Master page."},
]

HIDDEN_COMPACT_KEYS = {
    "ANTHROPIC_API_KEY", "ANTHROPIC_MODEL", "MOONSHOT_API_KEY", "KIMI_API_KEY", "KIMI_KEY", "CHORS_API_KEY",
    "GEMINI_API_KEY", "GROQ_KEY", "OPENROUTER_SITE_URL", "OPENROUTER_SITE_NAME",
    "DISCORD_WEBHOOK_URL", "N8N_WEBHOOK_URL", "GOOGLE_DRIVE_FOLDER_ID",
    "GOOGLE_SERVICE_ACCOUNT_JSON", "GOOGLE_APPLICATION_CREDENTIALS",
    "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN",
    "GOOGLE_API_KEY", "JMR_TEMPLATE_FILE", "LIBREDWG_DWG2JSON", "LIBREDWG_BIN_DIR",
    "ODA_FILE_CONVERTER", "CLOUDCONVERT_API_KEY", "CLOUDCONVERT_API_BASE",
    "APS_CLIENT_ID", "APS_CLIENT_SECRET", "POE_API_KEY",
}

# --- WORK SEQUENCES TEMPLATES ---
WORK_SEQUENCES = {
    "HT_CABLE": [
        {"step": "Cable Drum Receipt & Inspection", "weight": 10, "status": "Pending"},
        {"step": "Cable Route Marking & Trenching", "weight": 15, "status": "Pending"},
        {"step": "Sand Bedding & Brick Protection", "weight": 15, "status": "Pending"},
        {"step": "HT Cable Laying", "weight": 25, "status": "Pending"},
        {"step": "Straight-Through / End Termination (HV)", "weight": 20, "status": "Pending"},
        {"step": "Meggering & HV Test", "weight": 10, "status": "Pending"},
        {"step": "Route Markers & Documentation", "weight": 5, "status": "Pending"}
    ],
    "LT_CABLE": [
        {"step": "Cable Drum Receipt & Inspection", "weight": 5, "status": "Pending"},
        {"step": "Tray / Conduit Route Inspection", "weight": 10, "status": "Pending"},
        {"step": "LT Cable Laying", "weight": 45, "status": "Pending"},
        {"step": "Glanding & Lugging", "weight": 20, "status": "Pending"},
        {"step": "Termination & Ferrule Marking", "weight": 10, "status": "Pending"},
        {"step": "Meggering & Continuity Test", "weight": 10, "status": "Pending"}
    ],
    "PANEL": [
        {"step": "Panel Delivery & Inspection", "weight": 10, "status": "Pending"},
        {"step": "Base Frame Fabrication & Leveling", "weight": 15, "status": "Pending"},
        {"step": "Panel Erection & Bolting", "weight": 25, "status": "Pending"},
        {"step": "Busbar Coupling & Phase Identification", "weight": 15, "status": "Pending"},
        {"step": "Incoming / Outgoing Cable Termination", "weight": 20, "status": "Pending"},
        {"step": "Internal Wiring Check & Ferrule Marking", "weight": 5, "status": "Pending"},
        {"step": "High Voltage Test & Final Commissioning", "weight": 10, "status": "Pending"}
    ],
    "DB_INSTALL": [
        {"step": "DB Material Inspection & Approved Location Check", "weight": 10, "status": "Pending"},
        {"step": "Wall / Frame Marking, Leveling & Support Fixing", "weight": 15, "status": "Pending"},
        {"step": "DB Mounting with Fasteners and Gland Plate Check", "weight": 20, "status": "Pending"},
        {"step": "Incoming / Outgoing Cable Dressing, Glanding & Lugging", "weight": 20, "status": "Pending"},
        {"step": "MCB/RCCB/RCBO Wiring, Ferruling and Phase Identification", "weight": 15, "status": "Pending"},
        {"step": "IR, Continuity, Polarity, Earthing and Phase Sequence Test", "weight": 15, "status": "Pending"},
        {"step": "Labeling, As-Built Record, Energization and Handover", "weight": 5, "status": "Pending"}
    ],
    "LIGHTING": [
        {"step": "Conduit Laying & Junction Box Fixing", "weight": 25, "status": "Pending"},
        {"step": "Wire Pulling", "weight": 25, "status": "Pending"},
        {"step": "Switch / Socket Board Fixing", "weight": 15, "status": "Pending"},
        {"step": "Light Fitting Installation", "weight": 20, "status": "Pending"},
        {"step": "Testing & Commissioning", "weight": 15, "status": "Pending"}
    ],
    "EARTHING": [
        {"step": "Approved Drawing, Earth Pit Location and Material Check", "weight": 10, "status": "Pending"},
        {"step": "Excavation / Chamber Preparation and Electrode Installation", "weight": 20, "status": "Pending"},
        {"step": "Backfilling Compound, Watering Arrangement and Pit Cover Fixing", "weight": 15, "status": "Pending"},
        {"step": "GI/Cu Strip or Earth Wire Laying with Supports", "weight": 20, "status": "Pending"},
        {"step": "Welding / Bolted Jointing, Anti-Corrosion Treatment and Tagging", "weight": 15, "status": "Pending"},
        {"step": "Earth Resistance and Continuity Testing", "weight": 15, "status": "Pending"},
        {"step": "Test Report, As-Built Marking and Handover", "weight": 5, "status": "Pending"}
    ],
    "SUBSTATION": [
        {"step": "Approved Layout, Equipment Foundation and Material Inspection", "weight": 10, "status": "Pending"},
        {"step": "Equipment Shifting, Positioning and Leveling", "weight": 15, "status": "Pending"},
        {"step": "Panel/RMU/VCB Installation and Bus Coupling", "weight": 20, "status": "Pending"},
        {"step": "Power and Control Cable Glanding / Termination", "weight": 20, "status": "Pending"},
        {"step": "Earthing, Interlock and Protection Wiring Check", "weight": 15, "status": "Pending"},
        {"step": "Pre-Commissioning Tests and Relay/Protection Checks", "weight": 15, "status": "Pending"},
        {"step": "Energization Clearance, Documentation and Handover", "weight": 5, "status": "Pending"}
    ],
    "TRANSFORMER": [
        {"step": "Transformer Receipt, Nameplate and Oil/Test Certificate Check", "weight": 10, "status": "Pending"},
        {"step": "Foundation / Rail Alignment and Safe Positioning", "weight": 15, "status": "Pending"},
        {"step": "Transformer Erection, Accessories and Neutral Earthing", "weight": 20, "status": "Pending"},
        {"step": "HT/LT Cable or Bus Duct Termination", "weight": 20, "status": "Pending"},
        {"step": "Protection, Control Wiring and Safety Interlock Check", "weight": 15, "status": "Pending"},
        {"step": "IR, Ratio, Vector Group, Oil and Pre-Charging Tests", "weight": 15, "status": "Pending"},
        {"step": "Charging Clearance, Load Observation and Handover", "weight": 5, "status": "Pending"}
    ],
    "UPS_SYSTEM": [
        {"step": "UPS/Battery Material Inspection and Approved Layout Check", "weight": 10, "status": "Pending"},
        {"step": "UPS Positioning, Leveling and Ventilation Clearance", "weight": 15, "status": "Pending"},
        {"step": "Battery Rack / Cabinet Installation", "weight": 15, "status": "Pending"},
        {"step": "Input, Output and Bypass Cable Termination", "weight": 20, "status": "Pending"},
        {"step": "Battery Interconnection, Polarity and Earthing Check", "weight": 15, "status": "Pending"},
        {"step": "Functional Test, Backup Test and Alarm Check", "weight": 20, "status": "Pending"},
        {"step": "Labeling, Test Report and Handover", "weight": 5, "status": "Pending"}
    ],
    "DG_SET": [
        {"step": "DG Set Delivery & Inspection", "weight": 10, "status": "Pending"},
        {"step": "Anti-Vibration Mount & Base Plate Fixing", "weight": 15, "status": "Pending"},
        {"step": "Exhaust Pipe & Silencer Installation", "weight": 15, "status": "Pending"},
        {"step": "AMF Panel & Control Wiring", "weight": 20, "status": "Pending"},
        {"step": "LT Bus-Bar / Cable Termination", "weight": 15, "status": "Pending"},
        {"step": "Fuel Day-Tank & Piping", "weight": 10, "status": "Pending"},
        {"step": "Load Trial & Commissioning", "weight": 15, "status": "Pending"}
    ],
    "ACOUSTIC_ENCLOSURE": [
        {"step": "Acoustic Enclosure Delivery & Inspection", "weight": 10, "status": "Pending"},
        {"step": "Foundation / Base Frame Alignment", "weight": 15, "status": "Pending"},
        {"step": "Enclosure Panel Erection & Bolting", "weight": 25, "status": "Pending"},
        {"step": "Door, Louver & Ventilation Arrangement", "weight": 15, "status": "Pending"},
        {"step": "Exhaust / Silencer Interface Sealing", "weight": 15, "status": "Pending"},
        {"step": "Acoustic, Safety & Accessory Check", "weight": 10, "status": "Pending"},
        {"step": "Final Inspection & Handover", "weight": 10, "status": "Pending"}
    ],
    "STREET_POLE": [
        {"step": "Pole Receipt & Inspection", "weight": 10, "status": "Pending"},
        {"step": "Pole Erection & Anchor Bolt Tightening", "weight": 30, "status": "Pending"},
        {"step": "Bracket & Luminaire Fixing", "weight": 25, "status": "Pending"},
        {"step": "Underground Cabling & Earthing", "weight": 25, "status": "Pending"},
        {"step": "Testing & Switching Trial", "weight": 10, "status": "Pending"}
    ],
    "PHE_PIPE": [
        {"step": "Pipe Delivery & Inspection", "weight": 5, "status": "Pending"},
        {"step": "Marking, Chasing & Support Fixing", "weight": 20, "status": "Pending"},
        {"step": "Pipe Laying & Alignment", "weight": 30, "status": "Pending"},
        {"step": "Jointing / Solvent Welding / Threaded Fitting", "weight": 20, "status": "Pending"},
        {"step": "Hydrostatic Pressure Test (1.5x Working P)", "weight": 15, "status": "Pending"},
        {"step": "Insulation / Concealing / Clamping", "weight": 10, "status": "Pending"}
    ],
    "WATER_SUPPLY": [
        {"step": "Cold Water Pipe Laying (CPVC/GI)", "weight": 20, "status": "Pending"},
        {"step": "Hot Water Pipe Laying (CPVC)", "weight": 20, "status": "Pending"},
        {"step": "Valve & Fitting Connection", "weight": 20, "status": "Pending"},
        {"step": "Pressure Test & Leak Check", "weight": 20, "status": "Pending"},
        {"step": "Sanitary Fixture Connection & Testing", "weight": 20, "status": "Pending"}
    ],
    "DRAINAGE": [
        {"step": "Drain Pipe Layout Marking", "weight": 10, "status": "Pending"},
        {"step": "SWR / uPVC Pipe Laying with Slope", "weight": 35, "status": "Pending"},
        {"step": "Floor Trap / Nahni Trap / Rodding Eye Fixing", "weight": 20, "status": "Pending"},
        {"step": "Jointing & Water Tightness Test", "weight": 20, "status": "Pending"},
        {"step": "Vent Stack & Inspection Chamber", "weight": 15, "status": "Pending"}
    ],
    "SANITARY_FIXTURE": [
        {"step": "Marking & Bracket / Cleat Fixing", "weight": 15, "status": "Pending"},
        {"step": "WC / Wash Basin / Urinal Fixing", "weight": 40, "status": "Pending"},
        {"step": "CP Fittings & Accessories Fixing", "weight": 20, "status": "Pending"},
        {"step": "Water Connection & Leak Test", "weight": 15, "status": "Pending"},
        {"step": "Final Inspection & Handing Over", "weight": 10, "status": "Pending"}
    ],
    "PUMP_ROOM": [
        {"step": "Pump Delivery & Pre-Installation Inspection", "weight": 15, "status": "Pending"},
        {"step": "Pump Erection & Alignment", "weight": 20, "status": "Pending"},
        {"step": "Header Fabrication & Pipe Fixing", "weight": 25, "status": "Pending"},
        {"step": "Valve, Strainer & Accessory Fixing", "weight": 15, "status": "Pending"},
        {"step": "Electrical Panel & Control Cabling Work", "weight": 15, "status": "Pending"},
        {"step": "Pressure Testing & Final Commissioning", "weight": 10, "status": "Pending"}
    ],
    "FIRE_HYDRANT": [
        {"step": "GI / MS Pipe Laying (IS 1239)", "weight": 25, "status": "Pending"},
        {"step": "Hydrant Valve / Hose Reel Fixing", "weight": 25, "status": "Pending"},
        {"step": "Pump Set & Jockey Pump Installation", "weight": 20, "status": "Pending"},
        {"step": "Pressure Gauge & Control Panel", "weight": 15, "status": "Pending"},
        {"step": "Hydrostatic Test & Fire Authority Approval", "weight": 15, "status": "Pending"}
    ],
    "SPRINKLER": [
        {"step": "Main / Branch Pipe Laying", "weight": 25, "status": "Pending"},
        {"step": "Sprinkler Head Fixing", "weight": 25, "status": "Pending"},
        {"step": "Alarm Check Valve & Wet Alarm Bell", "weight": 20, "status": "Pending"},
        {"step": "Pump & Control Panel Connection", "weight": 15, "status": "Pending"},
        {"step": "Flushing, Pressure Test & Commissioning", "weight": 15, "status": "Pending"}
    ],
    "FIRE_ALARM": [
        {"step": "Conduit / Cable Tray Laying", "weight": 20, "status": "Pending"},
        {"step": "Signal Cable Pulling & Dressing", "weight": 20, "status": "Pending"},
        {"step": "Smoke Detector / Heat Detector / MCP Fixing", "weight": 25, "status": "Pending"},
        {"step": "FACP / Repeater Panel Installation", "weight": 15, "status": "Pending"},
        {"step": "Loop Programming & Zone Testing", "weight": 15, "status": "Pending"},
        {"step": "Fire Authority Approval & Documentation", "weight": 5, "status": "Pending"}
    ]
}


for d in [DATA_DIR, DAYS_DIR, PHOTOS_DIR, DOCS_DIR, TEMPLATES_DIR, FINAL_DIR, BOQ_UPLOAD_DIR, DB_SCHEDULE_DIR, CAD_UPLOAD_DIR]:
    os.makedirs(d, exist_ok=True)

# --- MODELS ---
class DPRItem(BaseModel):
    desc: str
    unit: str = ""
    qty: Any = 0
    location: str = ""
    time: str = ""
    srNo: Optional[str] = None
    building: Optional[str] = None
    boqNo: Optional[str] = None

class StatusUpdate(BaseModel):
    status: str
    approvedBy: Optional[str] = None


class BoqDependencyRegisterRow(BaseModel):
    boqNo: Optional[str] = ""
    boqDesc: Optional[str] = ""
    dependency: Optional[str] = ""
    reqDate: Optional[str] = ""


class BoqDependencyRegisterPayload(BaseModel):
    project: Optional[str] = "APU BHOPAL"
    packageName: Optional[str] = ""
    blockArea: Optional[str] = ""
    preparedBy: Optional[str] = ""
    civilPackageIncharge: Optional[str] = ""
    mepIncharge: Optional[str] = ""
    buildingName: Optional[str] = ""
    rows: List[BoqDependencyRegisterRow] = []

# --- HELPERS ---
def read_json(path, default=None):
    if not os.path.exists(path):
        return default if default is not None else {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except:
        return default if default is not None else {}

def write_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

def get_day_path(date_str):
    return os.path.join(DAYS_DIR, f"{date_str}.json")


def safe_filename(name: str, fallback: str = "file.bin") -> str:
    raw = os.path.basename(str(name or fallback)).strip() or fallback
    cleaned = re.sub(r"[^A-Za-z0-9._ -]+", "_", raw).strip(" .")
    return cleaned or fallback


def _db_number(value):
    if value is None or value == "":
        return 0
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, (int, float)):
        return int(value) if float(value).is_integer() else round(float(value), 2)
    text = _excel_cell_text(value).replace(",", "")
    if text in ("", "-", "--"):
        return 0
    try:
        num = float(text)
        return int(num) if num.is_integer() else round(num, 2)
    except Exception:
        return 0


def _db_slug(text):
    text = re.sub(r"[^A-Za-z0-9]+", "_", str(text or "").strip()).strip("_").lower()
    return text or "qty"


def _boq_dependency_clean(text: Any) -> str:
    raw = re.sub(r"_+", " ", str(text or ""))
    return re.sub(r"\s+", " ", raw).strip(" -")


def _boq_dependency_register_key(project: Any, package_name: Any, block_area: Any, prepared_by: Any) -> str:
    parts = [
        _boq_dependency_clean(project) or "APU BHOPAL",
        _boq_dependency_clean(package_name),
        _boq_dependency_clean(block_area),
        _boq_dependency_clean(prepared_by),
    ]
    slugs = [_db_slug(part) for part in parts if part]
    return "__".join(slugs) or "apu_bhopal__default"


def _boq_dependency_register_db() -> Dict[str, Any]:
    data = read_json(BOQ_DEPENDENCY_REGISTERS_FILE, {"registers": {}})
    if not isinstance(data, dict):
        data = {"registers": {}}
    regs = data.get("registers")
    if not isinstance(regs, dict):
        data["registers"] = {}
    return data


def _db_sheet_by_name(wb, names):
    wanted = {re.sub(r"\s+", " ", n).strip().lower() for n in names}
    for ws in wb.worksheets:
        cleaned = re.sub(r"\s+", " ", ws.title).strip().lower()
        if cleaned in wanted:
            return ws
    for ws in wb.worksheets:
        cleaned = re.sub(r"\s+", " ", ws.title).strip().lower()
        if any(n in cleaned for n in wanted):
            return ws
    return None


def _db_col_bucket(col_index, group, label):
    text = f"{group} {label}".upper()
    if 5 <= col_index <= 15:
        return "DB"
    if 16 <= col_index <= 27:
        return "INCOMER"
    if col_index >= 28:
        return "OUTGOING"
    if "RCBO" in text or "INCOMER" in text or "ISOLATOR" in text:
        return "INCOMER"
    if "OUTGOING" in text or "CURVE" in text or "MCB" in text:
        return "OUTGOING"
    return "GENERAL"


def _db_build_qty_columns(ws):
    columns = []
    last_group = ""
    max_col = min(ws.max_column or 40, 80)
    for col in range(1, max_col + 1):
        group = _excel_cell_text(ws.cell(2, col).value)
        if group:
            last_group = group
        else:
            group = last_group
        sub = _excel_cell_text(ws.cell(3, col).value)
        if not group and not sub and col > 4:
            continue
        letter = get_column_letter(col)
        if col <= 4:
            keys = ["location", "boqNo", "floor", "dbName"]
            labels = ["Location", "BOQ No.", "Floor", "DB Name"]
            columns.append({
                "key": keys[col - 1],
                "label": labels[col - 1],
                "group": "",
                "bucket": "META",
                "letter": letter,
                "index": col,
            })
        else:
            label = " ".join(p for p in [group, sub] if p).strip() or f"Column {letter}"
            columns.append({
                "key": f"{_db_slug(label)}_{letter.lower()}",
                "label": label,
                "group": group,
                "rating": sub,
                "bucket": _db_col_bucket(col, group, label),
                "letter": letter,
                "index": col,
            })
    return columns


def _db_sum_for_bucket(row, columns, bucket):
    return sum(_db_number(row["quantities"].get(c["key"], 0)) for c in columns if c.get("bucket") == bucket)


def parse_db_qty_detail_sheet(ws):
    columns = _db_build_qty_columns(ws)
    qty_columns = [c for c in columns if c["bucket"] != "META"]
    rows = []
    area_totals = []
    grand_total = None

    for row_num in range(4, (ws.max_row or 4) + 1):
        location = _excel_cell_text(ws.cell(row_num, 1).value)
        boq_no = _excel_cell_text(ws.cell(row_num, 2).value)
        floor = _excel_cell_text(ws.cell(row_num, 3).value)
        db_name = _excel_cell_text(ws.cell(row_num, 4).value)
        quantities = {c["key"]: _db_number(ws.cell(row_num, c["index"]).value) for c in qty_columns}
        numeric_total = sum(_db_number(v) for v in quantities.values())
        row_text = " ".join([location, boq_no, floor, db_name]).upper()
        if not row_text.strip() and numeric_total == 0:
            continue

        is_total = "TOTAL" in row_text
        row = {
            "row": row_num,
            "location": location,
            "boqNo": boq_no,
            "floor": floor,
            "dbName": db_name,
            "quantities": quantities,
            "dbTotal": 0,
            "incomerTotal": 0,
            "outgoingTotal": 0,
            "rowTotal": 0,
            "isTotal": is_total,
        }
        row["dbTotal"] = _db_sum_for_bucket(row, qty_columns, "DB")
        row["incomerTotal"] = _db_sum_for_bucket(row, qty_columns, "INCOMER")
        row["outgoingTotal"] = _db_sum_for_bucket(row, qty_columns, "OUTGOING")
        row["rowTotal"] = row["dbTotal"] + row["incomerTotal"] + row["outgoingTotal"]
        rows.append(row)

        if "GRAND TOTAL" in row_text:
            grand_total = row
        elif is_total:
            area_totals.append(row)

    if grand_total is None:
        summary_quantities = {c["key"]: 0 for c in qty_columns}
        for row in rows:
            if row["isTotal"]:
                continue
            for c in qty_columns:
                summary_quantities[c["key"]] += _db_number(row["quantities"].get(c["key"], 0))
        grand_total = {
            "row": None,
            "location": "GRAND TOTAL",
            "boqNo": "",
            "floor": "",
            "dbName": "Calculated from detail rows",
            "quantities": summary_quantities,
            "isTotal": True,
        }
        grand_total["dbTotal"] = _db_sum_for_bucket(grand_total, qty_columns, "DB")
        grand_total["incomerTotal"] = _db_sum_for_bucket(grand_total, qty_columns, "INCOMER")
        grand_total["outgoingTotal"] = _db_sum_for_bucket(grand_total, qty_columns, "OUTGOING")
        grand_total["rowTotal"] = grand_total["dbTotal"] + grand_total["incomerTotal"] + grand_total["outgoingTotal"]

    detail_rows = [r for r in rows if not r["isTotal"]]
    locations = sorted({r["location"] for r in detail_rows if r["location"]})
    summary = {
        "dbRows": len(detail_rows),
        "locationCount": len(locations),
        "locations": locations,
        "totalDb": grand_total["dbTotal"],
        "totalIncomer": grand_total["incomerTotal"],
        "totalOutgoing": grand_total["outgoingTotal"],
        "totalItems": grand_total["rowTotal"],
    }
    return {
        "sourceSheet": ws.title,
        "columns": columns,
        "qtyColumns": qty_columns,
        "rows": rows,
        "areaTotals": area_totals,
        "grandTotal": grand_total,
        "summary": summary,
    }


def _db_find_schedule_header_rows(ws):
    best = None
    for row_num in range(1, min(ws.max_row or 1, 20) + 1):
        text = " ".join(_excel_cell_text(v).upper() for v in next(ws.iter_rows(min_row=row_num, max_row=row_num, values_only=True)))
        if "DISTRIBUTION BOARD" in text or "INCOMER" in text or "OUTGOING" in text:
            best = row_num
            break
    if best is None:
        return (2, 3, 4, 5)
    return (best, best + 1, best + 2, best + 3)


def parse_db_detailed_schedule_sheet(ws):
    h2, h3, h4, h5 = _db_find_schedule_header_rows(ws)
    columns = [
        {"key": "location", "label": "Location", "group": "", "bucket": "META", "letter": "A", "index": 1},
        {"key": "floor", "label": "Floor", "group": "", "bucket": "META", "letter": "B", "index": 2},
        {"key": "dbName", "label": "DB Name", "group": "", "bucket": "META", "letter": "D", "index": 4},
        {"key": "dbType", "label": "DB Type", "group": "", "bucket": "META", "letter": "E", "index": 5},
    ]
    last_group = ""
    qty_columns = []
    for col in range(7, min(ws.max_column or 64, 80) + 1):
        group = _excel_cell_text(ws.cell(h2, col).value) or _excel_cell_text(ws.cell(h3, col).value)
        if group:
            last_group = group
        else:
            group = last_group
        sub = " ".join(filter(None, [
            _excel_cell_text(ws.cell(h4, col).value),
            _excel_cell_text(ws.cell(h5, col).value),
        ])).strip()
        if not group and not sub:
            continue
        letter = get_column_letter(col)
        label = " ".join(filter(None, [group, sub])).strip() or f"Column {letter}"
        bucket = "DB" if col <= 34 else ("INCOMER" if col <= 49 else "OUTGOING")
        qty_columns.append({
            "key": f"{_db_slug(label)}_{letter.lower()}",
            "label": label,
            "group": group,
            "rating": sub,
            "bucket": bucket,
            "letter": letter,
            "index": col,
        })
    rows = []
    current_location = ""
    current_floor = ""
    for row_num in range(h5 + 1, (ws.max_row or h5) + 1):
        location = _excel_cell_text(ws.cell(row_num, 2).value) or current_location
        floor = _excel_cell_text(ws.cell(row_num, 3).value) or current_floor
        db_name = _excel_cell_text(ws.cell(row_num, 4).value)
        db_type = _excel_cell_text(ws.cell(row_num, 5).value)
        if location:
            current_location = location
        if floor:
            current_floor = floor
        row_text = " ".join([location, floor, db_name, db_type]).upper()
        quantities = {c["key"]: _db_number(ws.cell(row_num, c["index"]).value) for c in qty_columns}
        numeric_total = sum(_db_number(v) for v in quantities.values())
        if not row_text.strip() and numeric_total == 0:
            continue
        is_total = "TOTAL" in row_text
        row = {
            "row": row_num,
            "location": location,
            "boqNo": "",
            "floor": floor,
            "dbName": " ".join(filter(None, [db_name, db_type])).strip(),
            "quantities": quantities,
            "isTotal": is_total,
        }
        row["dbTotal"] = _db_sum_for_bucket(row, qty_columns, "DB")
        row["incomerTotal"] = _db_sum_for_bucket(row, qty_columns, "INCOMER")
        row["outgoingTotal"] = _db_sum_for_bucket(row, qty_columns, "OUTGOING")
        row["rowTotal"] = row["dbTotal"] + row["incomerTotal"] + row["outgoingTotal"]
        rows.append(row)
    summary_quantities = {c["key"]: 0 for c in qty_columns}
    for row in rows:
        if row["isTotal"]:
            continue
        for c in qty_columns:
            summary_quantities[c["key"]] += _db_number(row["quantities"].get(c["key"], 0))
    grand_total = {
        "row": None,
        "location": "GRAND TOTAL",
        "boqNo": "",
        "floor": "",
        "dbName": "Calculated from D&B schedule rows",
        "quantities": summary_quantities,
        "isTotal": True,
    }
    grand_total["dbTotal"] = _db_sum_for_bucket(grand_total, qty_columns, "DB")
    grand_total["incomerTotal"] = _db_sum_for_bucket(grand_total, qty_columns, "INCOMER")
    grand_total["outgoingTotal"] = _db_sum_for_bucket(grand_total, qty_columns, "OUTGOING")
    grand_total["rowTotal"] = grand_total["dbTotal"] + grand_total["incomerTotal"] + grand_total["outgoingTotal"]
    detail_rows = [r for r in rows if not r["isTotal"]]
    locations = sorted({r["location"] for r in detail_rows if r["location"]})
    return {
        "sourceSheet": ws.title,
        "columns": columns + qty_columns,
        "qtyColumns": qty_columns,
        "rows": rows + [grand_total],
        "areaTotals": [r for r in rows if r["isTotal"]],
        "grandTotal": grand_total,
        "summary": {
            "dbRows": len(detail_rows),
            "locationCount": len(locations),
            "locations": locations,
            "totalDb": grand_total["dbTotal"],
            "totalIncomer": grand_total["incomerTotal"],
            "totalOutgoing": grand_total["outgoingTotal"],
            "totalItems": grand_total["rowTotal"],
        },
    }


def parse_db_schedule_workbook(content: bytes):
    try:
        from complete_db_mcb import parse_complete_db_schedule_workbook
        complete = parse_complete_db_schedule_workbook(content)
        if complete:
            return complete
    except Exception as exc:
        logger.warning("Complete DB/MCB parser failed, falling back to legacy parser: %s", exc)

    wb = load_workbook(io.BytesIO(content), data_only=True)
    qty_sheet = _db_sheet_by_name(wb, ["DB QTY DETAIL"])
    if qty_sheet:
        parsed = parse_db_qty_detail_sheet(qty_sheet)
        parsed["mode"] = "db_qty_detail"
    else:
        schedule_sheet = _db_sheet_by_name(wb, ["D & B Schedule _2C", "D&B Schedule", "DB Schedule", "D and B Schedule"])
        if schedule_sheet is None:
            raise ValueError("No DB QTY DETAIL or D&B Schedule sheet found.")
        parsed = parse_db_detailed_schedule_sheet(schedule_sheet)
        parsed["mode"] = "d_b_schedule"
    parsed["sheetNames"] = wb.sheetnames
    return parsed


@app.post("/api/db-schedule/parse")
async def parse_db_schedule_upload(file: UploadFile = File(...)):
    name = file.filename or "db_schedule.xlsx"
    if not name.lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(status_code=400, detail="Please upload .xlsx or .xlsm DB schedule file.")
    content = await file.read()
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    stored = safe_filename(f"{stamp}_{name}", "db_schedule.xlsx")
    try:
        os.makedirs(DB_SCHEDULE_DIR, exist_ok=True)
        with open(os.path.join(DB_SCHEDULE_DIR, stored), "wb") as f:
            f.write(content)
    except Exception as exc:
        logger.warning("Could not save DB schedule upload: %s", exc)
    try:
        parsed = parse_db_schedule_workbook(content)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"DB schedule read failed: {exc}")
    parsed.update({
        "ok": True,
        "fileName": name,
        "savedFile": stored,
        "savedFolder": DB_SCHEDULE_DIR,
        "parsedAt": datetime.datetime.now().strftime("%Y-%m-%d %H:%M IST"),
    })
    return parsed


def _cad_float(value, default=0.0):
    try:
        return float(str(value).strip())
    except Exception:
        return default


def _cad_clean_text(text):
    text = str(text or "")
    text = text.replace("\\P", " ").replace("\\~", " ")
    text = re.sub(r"\\[A-Za-z]+[0-9.]*;?", " ", text)
    text = text.replace("{", " ").replace("}", " ")
    text = text.replace("%%C", " DIA ").replace("%%D", " DEG ")
    return re.sub(r"\s+", " ", text).strip()


def _cad_pairs(dxf_text):
    lines = str(dxf_text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    i = 0
    while i + 1 < len(lines):
        yield lines[i].strip(), lines[i + 1].strip()
        i += 2


def _cad_extract_entities(dxf_text):
    entities = []
    section = ""
    current = None
    pairs = list(_cad_pairs(dxf_text))
    i = 0
    while i < len(pairs):
        code, value = pairs[i]
        up = value.upper()
        if code == "0" and up == "SECTION":
            if i + 1 < len(pairs) and pairs[i + 1][0] == "2":
                section = pairs[i + 1][1].upper()
                i += 2
                continue
        if code == "0" and up == "ENDSEC":
            if current:
                entities.append(current)
                current = None
            section = ""
            i += 1
            continue
        if section == "ENTITIES":
            if code == "0":
                if current:
                    entities.append(current)
                current = {"type": up, "pairs": []}
            elif current:
                current["pairs"].append((code, value))
        i += 1
    if current:
        entities.append(current)
    return entities


def _cad_values(entity, code):
    return [v for c, v in entity.get("pairs", []) if c == str(code)]


def _cad_first(entity, code, default=""):
    vals = _cad_values(entity, code)
    return vals[0] if vals else default


def _cad_category(text):
    up = str(text or "").upper()
    if any(t in up for t in ["FIRE", "SPRINKLER", "HYDRANT", "HOSE", "MCP", "SMOKE", "DETECTOR", "FACP"]):
        return "FIRE"
    if any(t in up for t in ["PHE", "PIPE", "VALVE", "PUMP", "PLUMB", "WC", "BASIN", "URINAL", "DRAIN", "CPVC", "UPVC", "WATER"]):
        return "PHE"
    if any(t in up for t in ["DB", "MCB", "MCCB", "RCCB", "RCBO", "ELDB", "LDB", "RDB", "UDB", "VTPN", "ETPN", "PANEL", "CABLE", "TRAY", "LIGHT", "LUM", "SWITCH", "SOCKET", "UPS", "DG", "EARTH", "TRANSFORMER", "METER", "JB", "JUNCTION"]):
        return "ELECTRICAL"
    return "GENERAL"


def _cad_description(name, attrs=None, layer=""):
    attrs = attrs or {}
    up = f"{name} {layer} {' '.join(attrs.values())}".upper()
    if any(t in up for t in ["RDB", "UDB", "LDB", "ELDB", "VTPN", "ETPN", "DB "]):
        return f"Distribution Board / DB - {name}"
    if any(t in up for t in ["MCB", "MCCB", "RCBO", "RCCB"]):
        return f"MCB / Protection Device - {name}"
    if any(t in up for t in ["LIGHT", "LUM", "FIXTURE", "BATTEN", "DOWNLIGHT"]):
        return f"Light Fixture - {name}"
    if any(t in up for t in ["SWITCH", "SOCKET", "POINT"]):
        return f"Switch / Socket Point - {name}"
    if "CABLE" in up or "TRAY" in up:
        return f"Cable / Tray Item - {name}"
    if "FAN" in up:
        return f"Fan Point - {name}"
    if attrs:
        preview = ", ".join(f"{k}:{v}" for k, v in list(attrs.items())[:3])
        return f"{name} ({preview})"
    return f"CAD Block / Legend - {name}"


def _cad_significant_text(text):
    up = str(text or "").upper().strip()
    if len(up) < 2:
        return False
    if re.fullmatch(r"[\d.\-/: ]+", up):
        return False
    noise = {"N", "E", "S", "W", "UP", "DN", "A", "B", "C"}
    if up in noise:
        return False
    return True


def _cad_poly_points(entity):
    pts = []
    x = None
    for code, value in entity.get("pairs", []):
        if code == "10":
            x = _cad_float(value)
        elif code == "20" and x is not None:
            pts.append((x, _cad_float(value)))
            x = None
    return pts


def _cad_length(points, closed=False):
    total = 0.0
    for a, b in zip(points, points[1:]):
        total += ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5
    if closed and len(points) > 2:
        a, b = points[-1], points[0]
        total += ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5
    return total


def _cad_ezdxf_point_xy(point):
    try:
        return float(point[0]), float(point[1])
    except Exception:
        return 0.0, 0.0


def _cad_ezdxf_text(entity):
    try:
        if entity.dxftype() == "MTEXT" and hasattr(entity, "plain_text"):
            return _cad_clean_text(entity.plain_text())
        return _cad_clean_text(getattr(entity.dxf, "text", ""))
    except Exception:
        return ""


def _cad_ezdxf_attrs(insert):
    attrs = {}
    try:
        for attrib in getattr(insert, "attribs", []) or []:
            tag = _cad_clean_text(getattr(attrib.dxf, "tag", "ATTR"))
            text = _cad_clean_text(getattr(attrib.dxf, "text", ""))
            if tag or text:
                attrs[tag or f"ATTR{len(attrs) + 1}"] = text
    except Exception:
        pass
    return attrs


def _cad_try_ezdxf_parse(dxf_text: str, file_name: str, drawing_scale: Any):
    try:
        import ezdxf
    except Exception:
        return None
    try:
        doc = ezdxf.read(io.StringIO(dxf_text))
        msp = doc.modelspace()
    except Exception as exc:
        logger.info("ezdxf parse skipped for %s: %s", file_name, exc)
        return None

    scale = _cad_float(drawing_scale, 1000.0) or 1000.0
    block_counts: Dict[str, Dict[str, Any]] = {}
    text_counts: Dict[str, Dict[str, Any]] = {}
    layer_lengths: Dict[str, Dict[str, Any]] = {}
    entity_type_counts: Dict[str, int] = {}
    positions = []

    def add_length(layer, raw_len, segments=1):
        if raw_len <= 0:
            return
        rec = layer_lengths.setdefault(layer or "0", {
            "layer": layer or "0",
            "rawLength": 0.0,
            "segments": 0,
            "category": _cad_category(layer or ""),
        })
        rec["rawLength"] += raw_len
        rec["segments"] += max(1, int(segments or 1))

    for entity in msp:
        try:
            etype = entity.dxftype()
        except Exception:
            continue
        entity_type_counts[etype] = entity_type_counts.get(etype, 0) + 1
        layer = getattr(entity.dxf, "layer", "0")

        if etype == "INSERT":
            raw_name = _excel_cell_text(getattr(entity.dxf, "name", "UNKNOWN_BLOCK"))
            row_count = int(_cad_float(getattr(entity.dxf, "row_count", 1), 1) or 1)
            col_count = int(_cad_float(getattr(entity.dxf, "column_count", 1), 1) or 1)
            qty = max(1, int(getattr(entity, "mcount", 1) or 1), row_count * col_count)
            attrs = _cad_ezdxf_attrs(entity)
            name = raw_name
            if raw_name.startswith("*") and attrs:
                meaningful = [v for v in attrs.values() if _cad_significant_text(v)]
                if meaningful:
                    name = meaningful[0]
            key = f"{name}||{layer}"
            rec = block_counts.setdefault(key, {
                "name": name,
                "rawName": raw_name,
                "layer": layer,
                "qty": 0,
                "attrs": {},
                "category": _cad_category(f"{name} {layer} {' '.join(attrs.values())}"),
            })
            rec["qty"] += qty
            rec["attrs"].update({k: v for k, v in attrs.items() if v})
            try:
                x, y = _cad_ezdxf_point_xy(entity.dxf.insert)
                positions.append({"name": name, "layer": layer, "x": x, "y": y})
            except Exception:
                pass

        elif etype in {"TEXT", "MTEXT"}:
            text = _cad_ezdxf_text(entity)
            if _cad_significant_text(text):
                key = f"{text}||{layer}"
                rec = text_counts.setdefault(key, {
                    "text": text,
                    "layer": layer,
                    "qty": 0,
                    "category": _cad_category(f"{text} {layer}"),
                })
                rec["qty"] += 1

        elif etype == "LINE":
            try:
                a = _cad_ezdxf_point_xy(entity.dxf.start)
                b = _cad_ezdxf_point_xy(entity.dxf.end)
                add_length(layer, _cad_length([a, b]), 1)
            except Exception:
                pass

        elif etype == "LWPOLYLINE":
            try:
                pts = [(float(p[0]), float(p[1])) for p in entity.get_points("xy")]
                add_length(layer, _cad_length(pts, closed=bool(entity.closed)), max(1, len(pts) - 1))
            except Exception:
                pass

        elif etype in {"POLYLINE", "POLYLINE3D"}:
            try:
                pts = [_cad_ezdxf_point_xy(v.dxf.location) for v in entity.vertices]
                add_length(layer, _cad_length(pts, closed=bool(getattr(entity, "is_closed", False))), max(1, len(pts) - 1))
            except Exception:
                pass

        elif etype == "ARC":
            try:
                radius = float(entity.dxf.radius)
                span = (float(entity.dxf.end_angle) - float(entity.dxf.start_angle)) % 360
                add_length(layer, radius * math.radians(span), 1)
            except Exception:
                pass

    qto_items = []
    sr = 1
    for rec in sorted(block_counts.values(), key=lambda r: (-r["qty"], r["category"], r["name"])):
        attr_preview = ", ".join(f"{k}: {v}" for k, v in list(rec.get("attrs", {}).items())[:4])
        qto_items.append({
            "srNo": sr,
            "type": "EQUIPMENT",
            "category": rec["category"],
            "description": _cad_description(rec["name"], rec.get("attrs"), rec["layer"]),
            "blockName": rec["name"],
            "rawBlockName": rec.get("rawName"),
            "layer": rec["layer"],
            "unit": "Nos.",
            "qty": rec["qty"],
            "remarks": attr_preview or f"ezdxf block count from layer {rec['layer']}",
        })
        sr += 1

    for rec in sorted(layer_lengths.values(), key=lambda r: -r["rawLength"]):
        qty = round(rec["rawLength"] / scale, 2)
        if qty <= 0:
            continue
        qto_items.append({
            "srNo": sr,
            "type": "LENGTH",
            "category": rec["category"],
            "description": f"Route / line length - {rec['layer']}",
            "blockName": "",
            "layer": rec["layer"],
            "unit": "Rm.",
            "qty": qty,
            "rawLength": round(rec["rawLength"], 2),
            "remarks": f"ezdxf: {rec['segments']} segment(s), divisor scale {scale:g}",
        })
        sr += 1

    for rec in sorted(text_counts.values(), key=lambda r: (-r["qty"], r["text"]))[:250]:
        qto_items.append({
            "srNo": sr,
            "type": "TEXT",
            "category": rec["category"],
            "description": f"Drawing text / legend label - {rec['text']}",
            "blockName": rec["text"],
            "layer": rec["layer"],
            "unit": "Nos.",
            "qty": rec["qty"],
            "text": rec["text"],
            "remarks": f"ezdxf text found on layer {rec['layer']}",
        })
        sr += 1

    layer_names = []
    try:
        layer_names = [layer.dxf.name for layer in doc.layers]
    except Exception:
        pass

    summary = {
        "fileName": file_name,
        "parser": "server-python-ezdxf",
        "totalBlocks": len(block_counts),
        "totalEquipment": sum(r["qty"] for r in block_counts.values()),
        "totalLayers": len(layer_lengths),
        "layerNames": layer_names,
        "textCount": sum(r["qty"] for r in text_counts.values()),
        "totalEntities": sum(entity_type_counts.values()),
        "entityTypes": entity_type_counts,
        "parsedAt": datetime.datetime.now().strftime("%Y-%m-%d %H:%M IST"),
    }
    return {
        "ok": True,
        "summary": summary,
        "qtoItems": qto_items,
        "positions": positions[:1000],
        "legendItems": [i for i in qto_items if i["type"] in {"EQUIPMENT", "TEXT"}][:500],
    }


def parse_cad_dxf_text(dxf_text: str, file_name: str = "drawing.dxf", drawing_scale: Any = 1000):
    ezdxf_result = _cad_try_ezdxf_parse(dxf_text, file_name, drawing_scale)
    if ezdxf_result:
        return ezdxf_result

    scale = _cad_float(drawing_scale, 1000.0) or 1000.0
    entities = _cad_extract_entities(dxf_text)
    block_counts: Dict[str, Dict[str, Any]] = {}
    text_counts: Dict[str, Dict[str, Any]] = {}
    layer_lengths: Dict[str, Dict[str, Any]] = {}
    entity_type_counts: Dict[str, int] = {}
    positions = []

    i = 0
    while i < len(entities):
        ent = entities[i]
        etype = ent.get("type", "").upper()
        entity_type_counts[etype] = entity_type_counts.get(etype, 0) + 1

        if etype == "INSERT":
            raw_name = _cad_first(ent, "2", "UNKNOWN_BLOCK")
            layer = _cad_first(ent, "8", "0")
            row_count = max(1, int(_cad_float(_cad_first(ent, "70", "1"), 1)))
            col_count = max(1, int(_cad_float(_cad_first(ent, "71", "1"), 1)))
            qty = row_count * col_count
            attrs = {}
            j = i + 1
            while j < len(entities) and entities[j].get("type") in {"ATTRIB", "SEQEND"}:
                if entities[j].get("type") == "ATTRIB":
                    tag = _cad_clean_text(_cad_first(entities[j], "2", "ATTR"))
                    val = _cad_clean_text(" ".join(_cad_values(entities[j], "1") + _cad_values(entities[j], "3")))
                    if tag or val:
                        attrs[tag or f"ATTR{len(attrs) + 1}"] = val
                if entities[j].get("type") == "SEQEND":
                    break
                j += 1
            name = raw_name
            if raw_name.startswith("*") and attrs:
                meaningful = [v for v in attrs.values() if _cad_significant_text(v)]
                if meaningful:
                    name = meaningful[0]
            key = f"{name}||{layer}"
            rec = block_counts.setdefault(key, {
                "name": name,
                "rawName": raw_name,
                "layer": layer,
                "qty": 0,
                "attrs": {},
                "category": _cad_category(f"{name} {layer} {' '.join(attrs.values())}"),
            })
            rec["qty"] += qty
            rec["attrs"].update({k: v for k, v in attrs.items() if v})
            positions.append({
                "name": name,
                "layer": layer,
                "x": _cad_float(_cad_first(ent, "10", "0")),
                "y": _cad_float(_cad_first(ent, "20", "0")),
            })
            if j > i + 1:
                i = j

        elif etype in {"TEXT", "MTEXT"}:
            layer = _cad_first(ent, "8", "0")
            text = _cad_clean_text(" ".join(_cad_values(ent, "1") + _cad_values(ent, "3")))
            if _cad_significant_text(text):
                key = f"{text}||{layer}"
                rec = text_counts.setdefault(key, {
                    "text": text,
                    "layer": layer,
                    "qty": 0,
                    "category": _cad_category(f"{text} {layer}"),
                })
                rec["qty"] += 1

        elif etype == "LINE":
            layer = _cad_first(ent, "8", "0")
            pts = [
                (_cad_float(_cad_first(ent, "10", "0")), _cad_float(_cad_first(ent, "20", "0"))),
                (_cad_float(_cad_first(ent, "11", "0")), _cad_float(_cad_first(ent, "21", "0"))),
            ]
            raw_len = _cad_length(pts)
            rec = layer_lengths.setdefault(layer, {"layer": layer, "rawLength": 0.0, "segments": 0, "category": _cad_category(layer)})
            rec["rawLength"] += raw_len
            rec["segments"] += 1

        elif etype == "LWPOLYLINE":
            layer = _cad_first(ent, "8", "0")
            flags = int(_cad_float(_cad_first(ent, "70", "0"), 0))
            pts = _cad_poly_points(ent)
            raw_len = _cad_length(pts, closed=bool(flags & 1))
            rec = layer_lengths.setdefault(layer, {"layer": layer, "rawLength": 0.0, "segments": 0, "category": _cad_category(layer)})
            rec["rawLength"] += raw_len
            rec["segments"] += max(1, len(pts) - 1)

        elif etype == "POLYLINE":
            layer = _cad_first(ent, "8", "0")
            pts = []
            j = i + 1
            while j < len(entities) and entities[j].get("type") in {"VERTEX", "SEQEND"}:
                if entities[j].get("type") == "VERTEX":
                    pts.append((_cad_float(_cad_first(entities[j], "10", "0")), _cad_float(_cad_first(entities[j], "20", "0"))))
                if entities[j].get("type") == "SEQEND":
                    break
                j += 1
            if pts:
                rec = layer_lengths.setdefault(layer, {"layer": layer, "rawLength": 0.0, "segments": 0, "category": _cad_category(layer)})
                rec["rawLength"] += _cad_length(pts)
                rec["segments"] += max(1, len(pts) - 1)
                i = j
        i += 1

    qto_items = []
    sr = 1
    for rec in sorted(block_counts.values(), key=lambda r: (-r["qty"], r["category"], r["name"])):
        attr_preview = ", ".join(f"{k}: {v}" for k, v in list(rec.get("attrs", {}).items())[:4])
        qto_items.append({
            "srNo": sr,
            "type": "EQUIPMENT",
            "category": rec["category"],
            "description": _cad_description(rec["name"], rec.get("attrs"), rec["layer"]),
            "blockName": rec["name"],
            "rawBlockName": rec.get("rawName"),
            "layer": rec["layer"],
            "unit": "Nos.",
            "qty": rec["qty"],
            "remarks": attr_preview or f"Block count from layer {rec['layer']}",
        })
        sr += 1

    for rec in sorted(layer_lengths.values(), key=lambda r: -r["rawLength"]):
        qty = round(rec["rawLength"] / scale, 2)
        if qty <= 0:
            continue
        qto_items.append({
            "srNo": sr,
            "type": "LENGTH",
            "category": rec["category"],
            "description": f"Route / line length - {rec['layer']}",
            "blockName": "",
            "layer": rec["layer"],
            "unit": "Rm.",
            "qty": qty,
            "rawLength": round(rec["rawLength"], 2),
            "remarks": f"{rec['segments']} segment(s), divisor scale {scale:g}",
        })
        sr += 1

    for rec in sorted(text_counts.values(), key=lambda r: (-r["qty"], r["text"]))[:250]:
        qto_items.append({
            "srNo": sr,
            "type": "TEXT",
            "category": rec["category"],
            "description": f"Drawing text / legend label - {rec['text']}",
            "blockName": rec["text"],
            "layer": rec["layer"],
            "unit": "Nos.",
            "qty": rec["qty"],
            "text": rec["text"],
            "remarks": f"Text found on layer {rec['layer']}",
        })
        sr += 1

    summary = {
        "fileName": file_name,
        "parser": "server-python-dxf",
        "totalBlocks": len(block_counts),
        "totalEquipment": sum(r["qty"] for r in block_counts.values()),
        "totalLayers": len(layer_lengths),
        "textCount": sum(r["qty"] for r in text_counts.values()),
        "totalEntities": len(entities),
        "entityTypes": entity_type_counts,
        "parsedAt": datetime.datetime.now().strftime("%Y-%m-%d %H:%M IST"),
    }
    return {
        "ok": True,
        "summary": summary,
        "qtoItems": qto_items,
        "positions": positions[:1000],
        "legendItems": [i for i in qto_items if i["type"] in {"EQUIPMENT", "TEXT"}][:500],
    }


def _cad_decode_bytes(content: bytes):
    for enc in ("utf-8", "cp1252", "latin-1"):
        try:
            return content.decode(enc)
        except Exception:
            continue
    return content.decode("utf-8", "ignore")


def _cad_find_tool(command: str, env_names: Optional[List[str]] = None):
    env_names = env_names or []
    candidates = []
    for env_name in env_names:
        val = os.getenv(env_name)
        if val:
            candidates.append(val)
    bin_dir = os.getenv("LIBREDWG_BIN_DIR")
    if bin_dir:
        candidates.extend([
            os.path.join(bin_dir, command),
            os.path.join(bin_dir, f"{command}.exe"),
        ])
    candidates.append(shutil.which(command))
    candidates.append(shutil.which(f"{command}.exe"))
    for cand in candidates:
        if cand and os.path.exists(cand):
            return cand
    return None


def _cad_libredwg_tools():
    return {
        "dwg2json": _cad_find_tool("dwg2json", ["LIBREDWG_DWG2JSON"]),
        "dwglayer": _cad_find_tool("dwglayer", ["LIBREDWG_DWGLAYER"]),
        "dwggrep": _cad_find_tool("dwggrep", ["LIBREDWG_DWGGREP"]),
        "dwg2svg": _cad_find_tool("dwg2svg", ["LIBREDWG_DWG2SVG"]),
    }


def _cad_find_oda_converter():
    candidates = [
        os.getenv("ODA_FILE_CONVERTER"),
        os.getenv("ODA_CONVERTER_PATH"),
        shutil.which("ODAFileConverter"),
        shutil.which("ODAFileConverter.exe"),
    ]
    for cand in candidates:
        if cand and os.path.exists(cand):
            return cand
    return None


def _cad_json_get_text(obj, keys):
    for key in keys:
        if isinstance(obj, dict) and key in obj and obj[key] is not None:
            value = obj[key]
            if isinstance(value, (str, int, float)):
                return _cad_clean_text(value)
    return ""


def _cad_json_point(value):
    if isinstance(value, dict):
        x = value.get("x", value.get("X", value.get("0")))
        y = value.get("y", value.get("Y", value.get("1")))
        return (_cad_float(x), _cad_float(y)) if x is not None and y is not None else None
    if isinstance(value, list) and len(value) >= 2:
        return (_cad_float(value[0]), _cad_float(value[1]))
    return None


def _cad_parse_libredwg_json_data(data, file_name: str):
    block_counts: Dict[str, Dict[str, Any]] = {}
    text_counts: Dict[str, Dict[str, Any]] = {}
    layer_names = set()
    entity_type_counts: Dict[str, int] = {}
    line_lengths: Dict[str, Dict[str, Any]] = {}

    def walk(obj):
        if isinstance(obj, dict):
            layer = _cad_json_get_text(obj, ["layer", "Layer", "layer_name", "layerName", "LAYER"])
            if layer:
                layer_names.add(layer)
            etype = _cad_json_get_text(obj, ["type", "Type", "entity", "entity_type", "object", "object_type", "dxftype", "DXFType"])
            up = etype.upper()
            if up:
                entity_type_counts[up] = entity_type_counts.get(up, 0) + 1

            if "INSERT" in up or "BLOCKREFERENCE" in up or "BLOCK_REF" in up:
                name = _cad_json_get_text(obj, ["name", "Name", "block", "block_name", "blockName", "block_table", "ref", "reference"]) or "UNKNOWN_BLOCK"
                qty = int(_cad_float(obj.get("count", obj.get("mcount", 1)), 1) or 1)
                key = f"{name}||{layer}"
                rec = block_counts.setdefault(key, {
                    "name": name,
                    "rawName": name,
                    "layer": layer or "0",
                    "qty": 0,
                    "attrs": {},
                    "category": _cad_category(f"{name} {layer}"),
                })
                rec["qty"] += max(1, qty)

            text = _cad_json_get_text(obj, ["text", "Text", "string", "String", "value", "Value", "contents", "content"])
            if text and (_cad_significant_text(text) and ("TEXT" in up or "MTEXT" in up or any(k in obj for k in ["text", "Text"]))):
                key = f"{text}||{layer}"
                rec = text_counts.setdefault(key, {
                    "text": text,
                    "layer": layer or "0",
                    "qty": 0,
                    "category": _cad_category(f"{text} {layer}"),
                })
                rec["qty"] += 1

            if "LINE" in up and "POLYLINE" not in up:
                start = _cad_json_point(obj.get("start") or obj.get("Start") or obj.get("pt0"))
                end = _cad_json_point(obj.get("end") or obj.get("End") or obj.get("pt1"))
                if start and end:
                    rec = line_lengths.setdefault(layer or "0", {"layer": layer or "0", "rawLength": 0.0, "segments": 0, "category": _cad_category(layer or "")})
                    rec["rawLength"] += _cad_length([start, end])
                    rec["segments"] += 1

            for value in obj.values():
                walk(value)
        elif isinstance(obj, list):
            for item in obj:
                walk(item)

    walk(data)
    qto_items = []
    sr = 1
    for rec in sorted(block_counts.values(), key=lambda r: (-r["qty"], r["name"])):
        qto_items.append({
            "srNo": sr,
            "type": "EQUIPMENT",
            "category": rec["category"],
            "description": _cad_description(rec["name"], rec.get("attrs"), rec["layer"]),
            "blockName": rec["name"],
            "rawBlockName": rec["rawName"],
            "layer": rec["layer"],
            "unit": "Nos.",
            "qty": rec["qty"],
            "remarks": f"LibreDWG dwg2json block count from layer {rec['layer']}",
        })
        sr += 1
    for rec in sorted(line_lengths.values(), key=lambda r: -r["rawLength"]):
        qto_items.append({
            "srNo": sr,
            "type": "LENGTH",
            "category": rec["category"],
            "description": f"Route / line length - {rec['layer']}",
            "blockName": "",
            "layer": rec["layer"],
            "unit": "Rm.",
            "qty": round(rec["rawLength"], 2),
            "rawLength": round(rec["rawLength"], 2),
            "remarks": f"LibreDWG JSON: {rec['segments']} segment(s)",
        })
        sr += 1
    for rec in sorted(text_counts.values(), key=lambda r: (-r["qty"], r["text"]))[:250]:
        qto_items.append({
            "srNo": sr,
            "type": "TEXT",
            "category": rec["category"],
            "description": f"Drawing text / legend label - {rec['text']}",
            "blockName": rec["text"],
            "layer": rec["layer"],
            "unit": "Nos.",
            "qty": rec["qty"],
            "text": rec["text"],
            "remarks": f"LibreDWG dwg2json text from layer {rec['layer']}",
        })
        sr += 1

    return {
        "ok": True,
        "summary": {
            "fileName": file_name,
            "parser": "server-libredwg-dwg2json",
            "totalBlocks": len(block_counts),
            "totalEquipment": sum(r["qty"] for r in block_counts.values()),
            "totalLayers": len(layer_names),
            "layerNames": sorted(layer_names),
            "textCount": sum(r["qty"] for r in text_counts.values()),
            "totalEntities": sum(entity_type_counts.values()),
            "entityTypes": entity_type_counts,
            "parsedAt": datetime.datetime.now().strftime("%Y-%m-%d %H:%M IST"),
        },
        "qtoItems": qto_items,
        "positions": [],
        "legendItems": [i for i in qto_items if i["type"] in {"EQUIPMENT", "TEXT"}][:500],
    }


def _cad_parse_saved_dwg_libredwg(path: str, file_name: str):
    tools = _cad_libredwg_tools()
    dwg2json = tools.get("dwg2json")
    if not dwg2json:
        return None
    work_dir = os.path.join(CAD_UPLOAD_DIR, f"libredwg_{int(time.time() * 1000)}")
    os.makedirs(work_dir, exist_ok=True)
    proc = subprocess.run([dwg2json, path], cwd=work_dir, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=180)
    json_text = (proc.stdout or "").strip()
    if not json_text:
        for root, _, files in os.walk(work_dir):
            for filename in files:
                if filename.lower().endswith(".json"):
                    with open(os.path.join(root, filename), "r", encoding="utf-8", errors="ignore") as f:
                        json_text = f.read()
                    break
            if json_text:
                break
    if proc.returncode != 0 and not json_text:
        return {"ok": False, "error": "LibreDWG dwg2json failed", "instruction": (proc.stderr or proc.stdout or "")[-1200:]}
    try:
        data = json.loads(json_text)
    except Exception as exc:
        return {"ok": False, "error": f"LibreDWG JSON parse failed: {exc}", "instruction": json_text[:1200]}
    result = _cad_parse_libredwg_json_data(data, file_name)
    result["convertedFromDwg"] = True
    result["converter"] = dwg2json
    result["libredwgTools"] = {k: bool(v) for k, v in tools.items()}
    return result


def _cloudconvert_base_url():
    base = (os.getenv("CLOUDCONVERT_API_BASE") or "https://sandbox.api.cloudconvert.com/v2").strip()
    return base.rstrip("/")


def _cloudconvert_headers():
    key = (os.getenv("CLOUDCONVERT_API_KEY") or "").strip()
    if not key:
        return None
    return {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}


def _cloudconvert_find_task(job, operation=None, name=None):
    for task in (job.get("tasks") or []):
        if name and task.get("name") == name:
            return task
        if operation and task.get("operation") == operation:
            return task
    return None


def _cad_parse_saved_dwg_cloudconvert(path: str, file_name: str, drawing_scale: Any):
    headers = _cloudconvert_headers()
    if not headers:
        return None
    try:
        import httpx
    except Exception as exc:
        return {"ok": False, "error": f"CloudConvert needs httpx on server: {exc}"}

    base = _cloudconvert_base_url()
    payload = {
        "tasks": {
            "upload-dwg": {"operation": "import/upload"},
            "convert-dwg-to-dxf": {
                "operation": "convert",
                "input": "upload-dwg",
                "input_format": "dwg",
                "output_format": "dxf",
            },
            "export-dxf": {
                "operation": "export/url",
                "input": "convert-dwg-to-dxf",
            },
        },
        "tag": f"apu-cad-{int(time.time())}",
    }
    try:
        with httpx.Client(timeout=60, follow_redirects=True) as client:
            create = client.post(f"{base}/jobs", headers=headers, json=payload)
            if create.status_code >= 400:
                return {"ok": False, "error": f"CloudConvert job create failed HTTP {create.status_code}", "instruction": create.text[-1200:]}
            job = create.json().get("data") or {}
            job_id = job.get("id")
            upload_task = _cloudconvert_find_task(job, operation="import/upload", name="upload-dwg")
            form = ((upload_task or {}).get("result") or {}).get("form") or {}
            form_url = form.get("url")
            parameters = form.get("parameters") or {}
            if not job_id or not form_url:
                return {"ok": False, "error": "CloudConvert upload form missing", "instruction": json.dumps(job)[:1200]}
            with open(path, "rb") as f:
                upload = client.post(form_url, data=parameters, files={"file": (file_name, f, "application/octet-stream")})
            if upload.status_code >= 400:
                return {"ok": False, "error": f"CloudConvert upload failed HTTP {upload.status_code}", "instruction": upload.text[-1200:]}

            finished = None
            for _ in range(60):
                time.sleep(3)
                status = client.get(f"{base}/jobs/{job_id}", headers=headers)
                if status.status_code >= 400:
                    return {"ok": False, "error": f"CloudConvert job status failed HTTP {status.status_code}", "instruction": status.text[-1200:]}
                current = status.json().get("data") or {}
                if current.get("status") in {"finished", "error"}:
                    finished = current
                    break
            if not finished:
                return {"ok": False, "error": "CloudConvert conversion timed out", "instruction": "Try smaller DWG, DXF export, LibreDWG, or ODA File Converter."}
            if finished.get("status") == "error":
                failed = [t for t in (finished.get("tasks") or []) if t.get("status") == "error"]
                msg = "; ".join((t.get("message") or t.get("code") or t.get("name") or "task error") for t in failed)
                return {"ok": False, "error": "CloudConvert conversion failed", "instruction": msg or json.dumps(finished)[:1200]}
            export_task = _cloudconvert_find_task(finished, operation="export/url", name="export-dxf")
            files = (((export_task or {}).get("result") or {}).get("files") or [])
            if not files or not files[0].get("url"):
                return {"ok": False, "error": "CloudConvert export URL missing", "instruction": json.dumps(finished)[:1200]}
            dxf_url = files[0]["url"]
            download = client.get(dxf_url, follow_redirects=True, timeout=120)
            if download.status_code >= 400:
                return {"ok": False, "error": f"CloudConvert DXF download failed HTTP {download.status_code}", "instruction": download.text[-1200:]}
    except Exception as exc:
        return {"ok": False, "error": f"CloudConvert DWG conversion error: {exc}"}

    dxf_name = safe_filename(f"{os.path.splitext(file_name)[0]}_cloudconvert.dxf", "cloudconvert.dxf")
    dxf_path = os.path.join(CAD_UPLOAD_DIR, f"{int(time.time() * 1000)}_{dxf_name}")
    with open(dxf_path, "wb") as f:
        f.write(download.content)
    parsed = parse_cad_dxf_text(_cad_decode_bytes(download.content), file_name, drawing_scale)
    parsed["convertedFromDwg"] = True
    parsed["converter"] = "CloudConvert"
    parsed["cloudConvertBase"] = base
    parsed["cloudConvertJobId"] = job_id
    parsed["convertedDxfFile"] = os.path.basename(dxf_path)
    return parsed


def _cad_parse_saved_dwg(path: str, file_name: str, drawing_scale: Any):
    libredwg_result = _cad_parse_saved_dwg_libredwg(path, file_name)
    if libredwg_result and libredwg_result.get("ok"):
        return libredwg_result

    cloudconvert_result = _cad_parse_saved_dwg_cloudconvert(path, file_name, drawing_scale)
    if cloudconvert_result and cloudconvert_result.get("ok"):
        return cloudconvert_result

    converter = _cad_find_oda_converter()
    if not converter:
        setup = "Install LibreDWG tools, add CLOUDCONVERT_API_KEY, or add ODA_FILE_CONVERTER path in System Master. Until then, export/save drawing as DXF and upload."
        if libredwg_result and libredwg_result.get("error"):
            setup = f"{libredwg_result.get('error')}. {setup}"
        if cloudconvert_result and cloudconvert_result.get("error"):
            setup = f"{cloudconvert_result.get('error')}. {setup}"
        return {
            "ok": False,
            "error": "DWG reader not configured",
            "instruction": setup,
            "libredwgTools": {k: bool(v) for k, v in _cad_libredwg_tools().items()},
            "cloudConvertConfigured": bool(_cloudconvert_headers()),
            "cloudConvertBase": _cloudconvert_base_url(),
            "qtoItems": [],
            "summary": {
                "totalBlocks": 0,
                "totalEquipment": 0,
                "totalLayers": 0,
                "textCount": 0,
                "parsedAt": datetime.datetime.now().strftime("%Y-%m-%d %H:%M IST"),
            },
        }
    work_dir = os.path.join(CAD_UPLOAD_DIR, f"dwg_{int(time.time() * 1000)}")
    src_dir = os.path.join(work_dir, "src")
    out_dir = os.path.join(work_dir, "out")
    os.makedirs(src_dir, exist_ok=True)
    os.makedirs(out_dir, exist_ok=True)
    src_path = os.path.join(src_dir, safe_filename(file_name, "drawing.dwg"))
    shutil.copyfile(path, src_path)
    cmd = [converter, src_dir, out_dir, "ACAD2018", "DXF", "0", "1"]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=180)
    if proc.returncode != 0:
        return {"ok": False, "error": "ODA conversion failed", "instruction": (proc.stderr or proc.stdout or "")[-1200:]}
    dxf_files = []
    for root, _, files in os.walk(out_dir):
        for f in files:
            if f.lower().endswith(".dxf"):
                dxf_files.append(os.path.join(root, f))
    if not dxf_files:
        return {"ok": False, "error": "ODA conversion completed but no DXF file was created."}
    with open(dxf_files[0], "rb") as f:
        parsed = parse_cad_dxf_text(_cad_decode_bytes(f.read()), file_name, drawing_scale)
    parsed["convertedFromDwg"] = True
    parsed["converter"] = converter
    return parsed


@app.post("/api/cad-parse")
async def cad_parse(payload: Dict[str, Any] = Body(...)):
    content = str(payload.get("dxfContent") or "")
    file_name = safe_filename(payload.get("fileName"), "drawing.dxf")
    if not content.strip():
        raise HTTPException(status_code=400, detail="No DXF content received.")
    return parse_cad_dxf_text(content, file_name, payload.get("drawingScale") or 1000)


@app.post("/api/cad-upload-parse")
async def cad_upload_parse(file: UploadFile = File(...), drawingScale: str = Form("1000")):
    file_name = safe_filename(file.filename, "drawing.dxf")
    ext = os.path.splitext(file_name)[1].lower()
    if ext not in {".dxf", ".dwg", ".txt"}:
        raise HTTPException(status_code=400, detail="Upload .dxf, .dwg, or .txt CAD file.")
    content = await file.read()
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    stored = safe_filename(f"{stamp}_{file_name}", "cad_upload.dxf")
    os.makedirs(CAD_UPLOAD_DIR, exist_ok=True)
    saved_path = os.path.join(CAD_UPLOAD_DIR, stored)
    with open(saved_path, "wb") as f:
        f.write(content)
    if ext == ".dwg":
        result = _cad_parse_saved_dwg(saved_path, file_name, drawingScale)
    else:
        result = parse_cad_dxf_text(_cad_decode_bytes(content), file_name, drawingScale)
    if isinstance(result, dict):
        result["savedFile"] = stored
        result["savedFolder"] = CAD_UPLOAD_DIR
    return result


@app.post("/api/dwg-convert")
async def dwg_convert(payload: Dict[str, Any] = Body(...)):
    file_name = safe_filename(payload.get("fileName"), "drawing.dwg")
    raw = str(payload.get("dwgBase64") or "")
    if not raw:
        raise HTTPException(status_code=400, detail="No DWG base64 received.")
    try:
        content = base64.b64decode(raw)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid DWG base64: {exc}")
    os.makedirs(CAD_UPLOAD_DIR, exist_ok=True)
    stored = safe_filename(f"{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}_{file_name}", "drawing.dwg")
    path = os.path.join(CAD_UPLOAD_DIR, stored)
    with open(path, "wb") as f:
        f.write(content)
    result = _cad_parse_saved_dwg(path, file_name, payload.get("drawingScale") or 1000)
    if isinstance(result, dict):
        result["savedFile"] = stored
        result["savedFolder"] = CAD_UPLOAD_DIR
    return result


@app.get("/api/cad-tools/status")
async def cad_tools_status():
    libredwg = _cad_libredwg_tools()
    oda = _cad_find_oda_converter()
    return {
        "ok": True,
        "ezdxf": True,
        "libredwg": {k: bool(v) for k, v in libredwg.items()},
        "libredwgPaths": {k: v for k, v in libredwg.items() if v},
        "odaFileConverter": bool(oda),
        "odaFileConverterPath": oda or "",
        "cloudConvertConfigured": bool(_cloudconvert_headers()),
        "cloudConvertBase": _cloudconvert_base_url(),
        "apsConfigured": bool(os.getenv("APS_CLIENT_ID") and os.getenv("APS_CLIENT_SECRET")),
        "recommendedSetup": "DXF works now through ezdxf. For direct DWG on this Ubuntu server, install Linux ODA File Converter (.deb/AppImage), install LibreDWG tools, or add CloudConvert key. Windows ODA .exe paths cannot run on Ubuntu.",
    }

def _run_text_tool(cmd: List[str], limit: int = 4000) -> str:
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=20,
        )
        if proc.returncode == 0 and proc.stdout:
            return proc.stdout[:limit].strip()
    except Exception:
        pass
    return ""

def extract_legacy_doc_text(path: str, limit: int = 4000) -> str:
    for tool in ("antiword", "catdoc"):
        if shutil.which(tool):
            text = _run_text_tool([tool, path], limit)
            if text:
                return text
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return ""
    tmp_dir = os.path.join(DATA_DIR, "_doc_extract")
    os.makedirs(tmp_dir, exist_ok=True)
    try:
        subprocess.run(
            [soffice, "--headless", "--convert-to", "docx", "--outdir", tmp_dir, path],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=45,
            check=False,
        )
        base = os.path.splitext(os.path.basename(path))[0] + ".docx"
        docx_path = os.path.join(tmp_dir, base)
        if os.path.exists(docx_path):
            doc = Document(docx_path)
            text = "\n".join(p.text for p in doc.paragraphs if p.text.strip())
            return text[:limit].strip()
    except Exception as exc:
        logger.warning("Legacy DOC extraction failed for %s: %s", path, exc)
    return ""

def extract_technical_snippet(path: str, filename: str, limit: int = 4000) -> str:
    ext = os.path.splitext(filename.lower())[1]
    try:
        if ext in (".txt", ".csv", ".log", ".md"):
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                return f.read(limit).strip()
        if ext == ".doc":
            return extract_legacy_doc_text(path, limit)
        if ext == ".docx":
            doc = Document(path)
            text = "\n".join(p.text for p in doc.paragraphs if p.text.strip())
            return text[:limit].strip()
        if ext in (".xlsx", ".xlsm"):
            wb = load_workbook(path, read_only=True, data_only=True)
            out = []
            for ws in wb.worksheets[:3]:
                out.append(f"[Sheet: {ws.title}]")
                for row in ws.iter_rows(max_row=25, values_only=True):
                    vals = [str(v).strip() for v in row if v is not None and str(v).strip()]
                    if vals:
                        out.append(" | ".join(vals))
                    if len("\n".join(out)) > limit:
                        break
            return "\n".join(out)[:limit].strip()
        if ext == ".pdf":
            try:
                from pypdf import PdfReader
                reader = PdfReader(path)
                text = "\n".join((page.extract_text() or "") for page in reader.pages[:8])
                return text[:limit].strip()
            except Exception:
                return ""
    except Exception as exc:
        logger.warning("Technical snippet extraction failed for %s: %s", filename, exc)
    return ""

def extract_technical_upload_info(path: str, filename: str, limit: int = 4000):
    ext = os.path.splitext(filename.lower())[1]
    snippet = extract_technical_snippet(path, filename, limit)
    if snippet:
        return snippet, "OK", "Preview text extracted by Python."
    if ext == ".doc":
        has_converter = any(shutil.which(x) for x in ("antiword", "catdoc", "libreoffice", "soffice"))
        if not has_converter:
            return "", "STORED_NO_PREVIEW", "Legacy .doc saved. Install antiword/catdoc/LibreOffice on server or upload .docx/PDF for Python text preview."
        return "", "STORED_NO_PREVIEW", "Legacy .doc saved, but Python could not extract readable text."
    if ext in (".jpg", ".jpeg", ".png"):
        return "", "STORED_IMAGE", "Image saved. OCR is not enabled yet."
    return "", "STORED_NO_PREVIEW", "File saved. Text preview is not available for this file type/content."


def decode_base64_payload(value: str) -> bytes:
    text = str(value or "")
    if "," in text and text.lower().startswith("data:"):
        text = text.split(",", 1)[1]
    try:
        return base64.b64decode(text, validate=False)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid base64 payload")


def day_photo_dir(date: str) -> str:
    path = os.path.join(PHOTOS_DIR, safe_filename(date, "date"))
    os.makedirs(path, exist_ok=True)
    return path


def day_doc_dir(date: str) -> str:
    path = os.path.join(DOCS_DIR, safe_filename(date, "date"))
    os.makedirs(path, exist_ok=True)
    return path


def resolve_boq_key(db: Dict[str, Any], ref: str):
    if not ref:
        return None
    ref_text = str(ref).strip()
    ref_up = ref_text.upper()
    if ref_up in db:
        return ref_up
    try:
        decoded = ref_text.replace("%7C", "|").replace("%7c", "|").upper()
        if decoded in db:
            return decoded
    except Exception:
        pass
    for key, item in db.items():
        if str(item.get("srNo", "")).upper() == ref_up:
            return key
    for key, item in db.items():
        parts = [item.get("building", ""), item.get("subHead", ""), item.get("srNo", "")]
        if "|".join(str(p) for p in parts).upper() == ref_up:
            return key
    return None


def sequence_cell(step: Dict[str, Any], *names):
    for name in names:
        value = step.get(name)
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""

# --- MIDDLEWARE ---
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_middleware(GZipMiddleware, minimum_size=1000)

# --- ROUTES ---

def _read_mem_percent():
    try:
        vals = {}
        with open("/proc/meminfo", "r") as f:
            for line in f:
                parts = line.split()
                if len(parts) >= 2:
                    vals[parts[0].rstrip(":")] = float(parts[1])
        total = vals.get("MemTotal", 0)
        available = vals.get("MemAvailable", 0)
        used = max(total - available, 0)
        return round((used / total) * 100, 1) if total else 0
    except Exception:
        return 0

def _read_cpu_percent():
    def sample():
        with open("/proc/stat", "r") as f:
            parts = f.readline().split()[1:]
        nums = [float(x) for x in parts[:8]]
        idle = nums[3] + (nums[4] if len(nums) > 4 else 0)
        total = sum(nums)
        return idle, total
    try:
        idle1, total1 = sample()
        time.sleep(0.12)
        idle2, total2 = sample()
        idle_delta = idle2 - idle1
        total_delta = total2 - total1
        if total_delta <= 0:
            return 0
        return round(max(0, min(100, (1 - idle_delta / total_delta) * 100)), 1)
    except Exception:
        return 0

def _whatsapp_hold_mode():
    env = str(os.getenv("WHATSAPP_HOLD", "")).strip().lower()
    if env in ("1", "true", "yes", "hold", "disabled", "off"):
        return True
    state = read_json(WA_HOLD_FILE, {})
    return bool(isinstance(state, dict) and state.get("hold"))

def _pm2_status():
    wanted = {"apu-server": "unknown", "apu-telegram": "unknown", "apu-whatsapp": "unknown"}
    whatsapp_hold = _whatsapp_hold_mode()
    try:
        out = subprocess.check_output(["pm2", "jlist"], timeout=8).decode("utf-8", "ignore")
        for proc in json.loads(out):
            name = proc.get("name")
            if name in wanted:
                wanted[name] = "hold" if name == "apu-whatsapp" and whatsapp_hold else proc.get("pm2_env", {}).get("status", "unknown")
    except Exception:
        try:
            out = subprocess.check_output(["pm2", "list"], timeout=8).decode("utf-8", "ignore").lower()
            for name in list(wanted.keys()):
                marker = name.lower()
                if marker in out:
                    start = max(out.find(marker) - 80, 0)
                    end = min(out.find(marker) + 220, len(out))
                    chunk = out[start:end]
                    wanted[name] = "online" if "online" in chunk else "unknown"
        except Exception:
            pass
    if whatsapp_hold:
        wanted["apu-whatsapp"] = "hold"
    return [{"name": k, "status": v} for k, v in wanted.items()]

def _safe_level(cpu_pct, mem_pct, disk_pct):
    limits = {
        "cpuWarn": 75, "cpuStop": 90,
        "ramWarn": 80, "ramStop": 92,
        "diskWarn": 85, "diskStop": 95,
        "pollSeconds": 30,
    }
    if cpu_pct >= limits["cpuStop"] or mem_pct >= limits["ramStop"] or disk_pct >= limits["diskStop"]:
        return "LIMIT", limits
    if cpu_pct >= limits["cpuWarn"] or mem_pct >= limits["ramWarn"] or disk_pct >= limits["diskWarn"]:
        return "WARNING", limits
    return "SAFE", limits

@app.get("/api/health")
async def health():
    cpu_count = os.cpu_count() or 1
    try:
        load1, load5, load15 = os.getloadavg()
    except Exception:
        load1 = load5 = load15 = 0
    cpu_pct = _read_cpu_percent()
    mem_pct = _read_mem_percent()
    disk = shutil.disk_usage(BASE_DIR)
    disk_pct = round((disk.used / disk.total) * 100, 1) if disk.total else 0
    safe, limits = _safe_level(cpu_pct, mem_pct, disk_pct)
    bots = _pm2_status()
    online = all(b["status"] == "online" or (b["name"] == "apu-whatsapp" and b["status"] == "hold") for b in bots)
    return {
        "status": "healthy" if online else "degraded",
        "online": online,
        "whatsappHold": _whatsapp_hold_mode(),
        "system": "Python FastAPI",
        "time": datetime.datetime.now().isoformat(),
        "uptime": "online",
        "cpu": cpu_pct,
        "cpuCount": cpu_count,
        "load": {"1m": round(load1, 2), "5m": round(load5, 2), "15m": round(load15, 2)},
        "mem": mem_pct,
        "disk": disk_pct,
        "diskFreeGb": round(disk.free / (1024 ** 3), 2),
        "bots": bots,
        "safeLevel": safe,
        "safeLimits": limits,
    }

# --- BOQ MASTER ---
MASTER_BOQ_LOCK_DETAIL = "Master BOQ row and BOQ Qty deletion is blocked. Use Billing Edit/Del for monthly bill changes only."
MASTER_BOQ_KEY = os.getenv("MASTER_BOQ_KEY", "MADAN2026")

def _require_master_boq_key(request: Request, masterKey: str = "", payload: Optional[Dict[str, Any]] = None):
    supplied = (
        masterKey
        or request.headers.get("X-Master-Key", "")
        or request.query_params.get("masterKey", "")
        or (payload or {}).get("masterKey", "")
    )
    if str(supplied).strip() != str(MASTER_BOQ_KEY).strip():
        raise HTTPException(status_code=403, detail="Master BOQ delete requires master key.")

@app.get("/api/boq")
async def get_boq():
    if os.path.exists(BOQ_FILE):
        return FileResponse(
            BOQ_FILE,
            media_type="application/json",
            headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
        )
    return JSONResponse(content={})

@app.post("/api/boq")
async def add_boq(item: Dict[str, Any]):
    db = read_json(BOQ_FILE)
    building = str(item.get("building", "GENERAL")).upper()
    subHead = str(item.get("subHead", "MAIN")).upper()
    srNo = str(item.get("srNo", "")).upper()
    
    if not srNo:
        raise HTTPException(status_code=400, detail="srNo required")
    
    id_key = f"{building}|{subHead}|{srNo}".upper()
    if not item.get("sequence"):
        seq_context = " ".join([str(item.get("section", "")), str(item.get("subHead", "")), str(item.get("sheetName", "")), str(item.get("excelSheet", ""))])
        sequence_type, sequence = build_boq_auto_sequence(str(item.get("desc", "")), seq_context, srNo)
        sequence_meta = build_boq_sequence_meta(str(item.get("desc", "")), seq_context, sequence_type)
        item["sequenceType"] = sequence_type
        item["sequence"] = sequence
        for meta_key, meta_val in sequence_meta.items():
            item[meta_key] = item.get(meta_key) or meta_val
    item["uploadDate"] = datetime.datetime.now().strftime("%d/%m/%Y")
    item["uploadTime"] = datetime.datetime.now().strftime("%I:%M %p")
    if id_key in db:
        item["qty"] = db[id_key].get("qty", item.get("qty"))
        item["boqQtyLocked"] = True
    db[id_key] = item
    write_json(BOQ_FILE, db)
    return {"ok": True}

@app.delete("/api/boq")
async def delete_boq(request: Request, id: str = Query(...), masterKey: str = Query("")):
    _require_master_boq_key(request, masterKey)
    db = read_json(BOQ_FILE)
    if id.upper() in db:
        del db[id.upper()]
        write_json(BOQ_FILE, db)
        return {"ok": True, "masterKeyUsed": True}
    return {"ok": False, "error": "Not found"}

@app.get("/api/boqdata")
async def get_boqdata():
    return read_json(BOQ_DATA_FILE)


@app.put("/api/boq/{boq_id}/sequence")
async def update_boq_sequence(boq_id: str, payload: Dict[str, Any] = Body(...)):
    db = read_json(BOQ_FILE)
    key = resolve_boq_key(db, boq_id)
    if not key:
        raise HTTPException(status_code=404, detail="BOQ item not found")
    seq = payload.get("sequence", [])
    if not isinstance(seq, list):
        raise HTTPException(status_code=400, detail="sequence must be a list")
    db[key]["sequence"] = seq
    db[key]["sequenceRemarks"] = str(payload.get("sequenceRemarks", db[key].get("sequenceRemarks", "")))
    db[key]["sequenceKeyTools"] = str(payload.get("sequenceKeyTools", db[key].get("sequenceKeyTools", "")))
    db[key]["sequenceImportantNotes"] = str(payload.get("sequenceImportantNotes", db[key].get("sequenceImportantNotes", "")))
    db[key]["sequenceStandards"] = str(payload.get("sequenceStandards", db[key].get("sequenceStandards", "")))
    if "tools" in payload:
        db[key]["tools"] = payload.get("tools")
    db[key]["sequenceUpdatedAt"] = datetime.datetime.now().strftime("%d/%m/%Y %I:%M %p")
    write_json(BOQ_FILE, db)
    return {"ok": True, "key": key, "count": len(seq)}


@app.get("/api/work-cumulative")
async def get_work_cumulative():
    totals: Dict[str, float] = {}
    if not os.path.exists(DAYS_DIR):
        return totals
    for fname in os.listdir(DAYS_DIR):
        if not fname.endswith(".json"):
            continue
        day = read_json(os.path.join(DAYS_DIR, fname), {"entries": {}})
        for item in day.get("entries", {}).get("work", []):
            boq_no = str(item.get("boqNo", "")).upper().strip()
            if not boq_no:
                continue
            try:
                qty = float(str(item.get("qty", 0)).replace(",", "") or 0)
            except Exception:
                qty = 0.0
            totals[boq_no] = totals.get(boq_no, 0.0) + qty
    return totals

@app.get("/api/work-unmapped")
async def get_work_unmapped():
    missing = []
    if not os.path.exists(DAYS_DIR):
        return missing
    for fname in sorted(os.listdir(DAYS_DIR)):
        if not fname.endswith(".json"):
            continue
        date = fname.replace(".json", "")
        day = read_json(os.path.join(DAYS_DIR, fname), {"entries": {}})
        for item in day.get("entries", {}).get("work", []):
            boq_no = str(item.get("boqNo", "")).strip()
            qty = str(item.get("qty", "")).strip()
            # Ignore old text-only DPR rows where both BOQ No. and Qty were blank.
            # New rules prevent those from being saved as Today's Work.
            if (boq_no or qty) and (not boq_no or not qty):
                missing.append({
                    "date": date,
                    "sr": item.get("sr"),
                    "desc": item.get("desc", ""),
                    "boqNo": boq_no,
                    "qty": qty,
                })
    return missing

def _norm_boq_ref(value: Any) -> str:
    return re.sub(r"[^A-Z0-9.]", "", str(value or "").upper())

def _month_range(month: Optional[str] = None, start: Optional[str] = None, end: Optional[str] = None) -> Dict[str, str]:
    if start and end:
        return {"start": start, "end": end, "month": start[:7]}
    if not month:
        month = datetime.date.today().strftime("%Y-%m")
    try:
        year, mon = [int(x) for x in str(month).split("-", 1)]
        first = datetime.date(year, mon, 1)
        if mon == 12:
            last = datetime.date(year + 1, 1, 1) - datetime.timedelta(days=1)
        else:
            last = datetime.date(year, mon + 1, 1) - datetime.timedelta(days=1)
    except Exception:
        raise HTTPException(status_code=400, detail="Month must be YYYY-MM or provide start/end as YYYY-MM-DD.")
    return {"start": first.isoformat(), "end": last.isoformat(), "month": f"{year:04d}-{mon:02d}"}

def _boq_index(boq_db: Dict[str, Any]) -> Dict[str, str]:
    idx: Dict[str, str] = {}
    for key, item in (boq_db or {}).items():
        for ref in [key, item.get("srNo"), item.get("id"), item.get("boqNo")]:
            norm = _norm_boq_ref(ref)
            if norm:
                idx[norm] = key
    return idx

def _work_rows_between(start: Optional[str] = None, end: Optional[str] = None) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    if not os.path.exists(DAYS_DIR):
        return rows
    boq_db = read_json(BOQ_FILE, {})
    idx = _boq_index(boq_db)
    for fname in sorted(os.listdir(DAYS_DIR)):
        if not fname.endswith(".json"):
            continue
        date_key = fname.replace(".json", "")
        if start and date_key < start:
            continue
        if end and date_key > end:
            continue
        day = read_json(os.path.join(DAYS_DIR, fname), {"entries": {}})
        for pos, item in enumerate(day.get("entries", {}).get("work", []) or [], start=1):
            if not isinstance(item, dict):
                continue
            boq_no = _pvsa_text(item.get("boqNo")).upper()
            qty = _pvsa_qty(item, "qty", "achievedQty")
            if not boq_no or qty <= 0:
                continue
            key = idx.get(_norm_boq_ref(boq_no))
            master = boq_db.get(key, {}) if key else {}
            rows.append({
                "id": f"AUTO_DPR_{date_key}_{pos}_{_norm_boq_ref(boq_no) or 'BOQ'}",
                "date": date_key,
                "sr": item.get("sr") or pos,
                "boqId": master.get("srNo") or boq_no,
                "boqNo": master.get("srNo") or boq_no,
                "boqKey": key or boq_no,
                "desc": _pvsa_text(item.get("desc") or item.get("text") or master.get("desc")),
                "unit": _pvsa_text(item.get("unit") or master.get("unit")),
                "building": _pvsa_text(item.get("building") or master.get("building")),
                "location": _pvsa_text(item.get("location") or item.get("loc") or item.get("building") or master.get("building")),
                "drawingNo": _pvsa_text(item.get("drawingNo") or item.get("drawing") or master.get("drawingNo")),
                "qty": qty,
                "rate": _pvsa_float(master.get("rateInstall") or master.get("rateI") or master.get("rate") or master.get("rateSupply") or master.get("rateS")),
                "boqQty": _pvsa_float(master.get("qty")),
                "source": "DPR",
            })
    return rows

def _saved_jmr_filtered(start: Optional[str] = None, end: Optional[str] = None) -> Dict[str, Any]:
    db = read_json(JMR_FILE, {})
    if not isinstance(db, dict):
        return {}
    out: Dict[str, Any] = {}
    for rec_id, rec in db.items():
        if not isinstance(rec, dict):
            continue
        rec_date = _pvsa_text(rec.get("date"))
        if start and rec_date and rec_date < start:
            continue
        if end and rec_date and rec_date > end:
            continue
        out[rec_id] = rec
    return out

def _auto_jmr_from_dpr(start: Optional[str] = None, end: Optional[str] = None, saved: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    saved = saved if isinstance(saved, dict) else _saved_jmr_filtered(start, end)
    manual_boqs = {
        _norm_boq_ref(rec.get("boqId") or rec.get("boqNo") or rec.get("srNo"))
        for rec in saved.values()
        if isinstance(rec, dict) and _norm_boq_ref(rec.get("boqId") or rec.get("boqNo") or rec.get("srNo"))
    }
    out: Dict[str, Any] = {}
    for row in _work_rows_between(start, end):
        norm = _norm_boq_ref(row.get("boqNo") or row.get("boqId"))
        if norm in manual_boqs:
            continue
        rec_id = row["id"]
        out[rec_id] = {
            "id": rec_id,
            "boqId": row.get("boqNo"),
            "boqNo": row.get("boqNo"),
            "date": row.get("date"),
            "location": row.get("location") or row.get("building"),
            "drawingNo": row.get("drawingNo") or "DPR AUTO",
            "rows": [{"desc": row.get("desc"), "l": "", "w": "", "d": "", "qty": row.get("qty")}],
            "totalQty": round(_pvsa_float(row.get("qty")), 3),
            "unit": row.get("unit"),
            "building": row.get("building"),
            "autoGenerated": True,
            "source": "DPR/PVSA",
            "createdAt": f"{row.get('date')} AUTO",
        }
    return out

def _billing_db() -> Dict[str, Any]:
    db = read_json(BILLING_FILE, {})
    if isinstance(db, dict):
        db.setdefault("overrides", {})
        return db
    return {"legacy": db if isinstance(db, list) else [], "overrides": {}}

def _billing_period_key(start: Optional[str], end: Optional[str]) -> str:
    return f"{start or ''}_{end or ''}"

def _billing_override_id(start: Optional[str], end: Optional[str], boq_ref: Any) -> str:
    return f"{_billing_period_key(start, end)}::{_norm_boq_ref(boq_ref)}"

def _billing_overrides(start: Optional[str], end: Optional[str]) -> Dict[str, Dict[str, Any]]:
    period = _billing_period_key(start, end)
    db = _billing_db()
    out: Dict[str, Dict[str, Any]] = {}
    for key, value in (db.get("overrides") or {}).items():
        if not isinstance(value, dict):
            continue
        if str(key).startswith(period + "::"):
            out[str(key).split("::", 1)[1]] = value
    return out

def _billing_rate_supply(master: Dict[str, Any], seed: Optional[Dict[str, Any]] = None) -> float:
    seed = seed or {}
    return _pvsa_float(master.get("rateSupply") or master.get("rateS") or seed.get("rateSupply") or seed.get("rateS"))

def _billing_rate_install(master: Dict[str, Any], seed: Optional[Dict[str, Any]] = None) -> float:
    seed = seed or {}
    return _pvsa_float(master.get("rateInstall") or master.get("rateI") or seed.get("rateInstall") or seed.get("rateI") or master.get("rate") or seed.get("rate"))

def _billing_summary_rows(start: Optional[str] = None, end: Optional[str] = None, include_all: bool = True) -> Dict[str, Any]:
    boq_db = read_json(BOQ_FILE, {})
    idx = _boq_index(boq_db)
    saved_jmr = _saved_jmr_filtered(start, end)
    auto_jmr = _auto_jmr_from_dpr(start, end, saved_jmr)
    all_jmr = {**auto_jmr, **saved_jmr}
    dpr_rows = _work_rows_between(start, end)
    overrides = _billing_overrides(start, end)
    summary: Dict[str, Dict[str, Any]] = {}

    def ensure(ref: Any, seed: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        norm = _norm_boq_ref(ref)
        key = idx.get(norm) or norm
        master = boq_db.get(key, {}) if key in boq_db else {}
        row = summary.setdefault(key, {
            "key": key,
            "overrideKey": _norm_boq_ref(key),
            "boqNo": master.get("srNo") or ref,
            "desc": master.get("desc") or (seed or {}).get("desc", ""),
            "unit": master.get("unit") or (seed or {}).get("unit", ""),
            "building": master.get("building") or (seed or {}).get("building", ""),
            "boqQty": _pvsa_float(master.get("qty")),
            "rateSupply": _billing_rate_supply(master, seed),
            "rateInstall": _billing_rate_install(master, seed),
            "scope": _pvsa_text(master.get("scope") or (seed or {}).get("scope")),
            "dprQty": 0.0,
            "jmrQty": 0.0,
        })
        if seed:
            for field in ["desc", "unit", "building", "scope"]:
                if not row.get(field) and seed.get(field):
                    row[field] = seed.get(field)
        return row

    if include_all:
        for key, master in boq_db.items():
            ensure(master.get("srNo") or key, master)

    for row in dpr_rows:
        ensure(row.get("boqNo"), row)["dprQty"] += _pvsa_float(row.get("qty"))
    for rec in all_jmr.values():
        if not isinstance(rec, dict):
            continue
        row = ensure(rec.get("boqId") or rec.get("boqNo") or rec.get("srNo"), rec)
        row["jmrQty"] += _pvsa_float(rec.get("totalQty"))

    rows = []
    for row in summary.values():
        # Manual/auto JMR is certification. If absent, DPR completed qty is the preparation qty.
        billing_qty = row["jmrQty"] if row["jmrQty"] > 0 else row["dprQty"]
        override = overrides.get(_norm_boq_ref(row.get("boqNo"))) or overrides.get(_norm_boq_ref(row.get("overrideKey")))
        if isinstance(override, dict):
            if "qty" in override:
                billing_qty = _pvsa_float(override.get("qty"))
            if "rateSupply" in override:
                row["rateSupply"] = _pvsa_float(override.get("rateSupply"))
            if "rateInstall" in override:
                row["rateInstall"] = _pvsa_float(override.get("rateInstall"))
            if "scope" in override:
                row["scope"] = _pvsa_text(override.get("scope"))
            row["manualOverride"] = True
        amount_supply = billing_qty * row["rateSupply"]
        amount_install = billing_qty * row["rateInstall"]
        amount = amount_supply + amount_install
        balance = max(row["boqQty"] - billing_qty, 0) if row["boqQty"] else 0
        row.update({
            "dprQty": round(row["dprQty"], 3),
            "jmrQty": round(row["jmrQty"], 3),
            "billingQty": round(billing_qty, 3),
            "balanceQty": round(balance, 3),
            "amountSupply": round(amount_supply, 2),
            "amountInstall": round(amount_install, 2),
            "amount": round(amount, 2),
        })
        rows.append(row)
    rows.sort(key=lambda r: str(r.get("boqNo") or ""))
    return {
        "start": start,
        "end": end,
        "rows": rows,
        "totals": {
            "dprQty": round(sum(_pvsa_float(r.get("dprQty")) for r in rows), 3),
            "jmrQty": round(sum(_pvsa_float(r.get("jmrQty")) for r in rows), 3),
            "billingQty": round(sum(_pvsa_float(r.get("billingQty")) for r in rows), 3),
            "amountSupply": round(sum(_pvsa_float(r.get("amountSupply")) for r in rows), 2),
            "amountInstall": round(sum(_pvsa_float(r.get("amountInstall")) for r in rows), 2),
            "amount": round(sum(_pvsa_float(r.get("amount")) for r in rows), 2),
        },
        "autoJmrCount": len(auto_jmr),
        "manualJmrCount": len(saved_jmr),
        "overrideCount": len(overrides),
    }


def _pvsa_text(value: Any) -> str:
    return str(value or "").strip()


def _pvsa_float(value: Any) -> float:
    if value is None:
        return 0.0
    try:
        return float(str(value).replace(",", "").strip() or 0)
    except Exception:
        return 0.0


def _pvsa_qty(item: Dict[str, Any], *fields: str) -> float:
    for field in fields:
        value = item.get(field)
        if value is not None and str(value).strip() != "":
            return _pvsa_float(value)
    return 0.0


def _pvsa_add_days(date_str: str, days: int) -> str:
    try:
        d = datetime.date.fromisoformat(date_str)
    except Exception:
        raise HTTPException(status_code=400, detail="Date must be YYYY-MM-DD.")
    return (d + datetime.timedelta(days=days)).isoformat()


def _pvsa_prev_date(date_str: str) -> str:
    return _pvsa_add_days(date_str, -1)


def _pvsa_master_for_entry(boq_db: Dict[str, Any], item: Dict[str, Any]) -> Dict[str, Any]:
    boq_no = _pvsa_text(item.get("boqNo")).upper()
    building = _pvsa_text(item.get("building"))
    if not boq_no:
        return {}
    if building:
        for master in boq_db.values():
            if _pvsa_text(master.get("srNo")).upper() == boq_no and _pvsa_text(master.get("building")) == building:
                return master
    key = resolve_boq_key(boq_db, boq_no)
    return boq_db.get(key, {}) if key else {}


def _pvsa_find_master_by_boq(boq_db: Dict[str, Any], boq_no: str) -> Dict[str, Any]:
    key = resolve_boq_key(boq_db, boq_no)
    return boq_db.get(key, {}) if key else {}


def _pvsa_row_seed(boq_no: str, source: Dict[str, Any], master: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "boqNo": boq_no,
        "desc": _pvsa_text(source.get("desc") or source.get("text") or master.get("desc")),
        "unit": _pvsa_text(source.get("unit") or master.get("unit")),
        "boqQty": _pvsa_float(master.get("qty")),
        "plannedQty": 0.0,
        "achievedQty": 0.0,
        "workPlannedQty": 0.0,
        "locationParts": [],
        "building": _pvsa_text(source.get("building") or master.get("building")),
    }


def _pvsa_cumulative_work_until(date_str: str) -> Dict[str, float]:
    totals: Dict[str, float] = {}
    if not os.path.exists(DAYS_DIR):
        return totals
    for fname in os.listdir(DAYS_DIR):
        if not fname.endswith(".json"):
            continue
        day_key = fname.replace(".json", "")
        if day_key > date_str:
            continue
        day = read_json(os.path.join(DAYS_DIR, fname), {"entries": {}})
        for item in day.get("entries", {}).get("work", []):
            boq_no = _pvsa_text(item.get("boqNo")).upper()
            if not boq_no:
                continue
            totals[boq_no] = totals.get(boq_no, 0.0) + _pvsa_qty(item, "qty", "achievedQty")
    return totals

def _pvsa_planning_for_date(date_str: str) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    if not os.path.exists(DAYS_DIR):
        return rows
    for fname in sorted(os.listdir(DAYS_DIR)):
        if not fname.endswith(".json"):
            continue
        source_date = fname.replace(".json", "")
        if source_date > date_str:
            continue
        day = read_json(os.path.join(DAYS_DIR, fname), {"entries": {}})
        for item in day.get("entries", {}).get("planning", []) or []:
            if not isinstance(item, dict):
                continue
            expected_date = _pvsa_text(item.get("expectedDate") or item.get("planDate"))
            if not expected_date:
                try:
                    expected_date = _pvsa_add_days(source_date, 1)
                except Exception:
                    expected_date = ""
            if expected_date != date_str:
                continue
            planned = dict(item)
            planned["planSourceDate"] = planned.get("planSourceDate") or source_date
            planned["expectedDate"] = expected_date
            planned["planDate"] = planned.get("planDate") or expected_date
            rows.append(planned)
    return rows


def _carry_forward_planning_to_work(date_str: str) -> Dict[str, Any]:
    """Bring yesterday/previous expected-date planning into today's work list."""
    day_data = read_json(get_day_path(date_str), {"entries": {}, "manpower": [], "photos": []})
    entries = day_data.setdefault("entries", {})
    work_rows = entries.setdefault("work", [])
    if not isinstance(work_rows, list):
        work_rows = []
        entries["work"] = work_rows

    existing_keys = {
        str(row.get("carryForwardKey") or "")
        for row in work_rows
        if isinstance(row, dict)
    }
    existing_refs = set()
    for row in work_rows:
        if not isinstance(row, dict):
            continue
        existing_refs.add((
            _pvsa_text(row.get("planSourceDate")),
            _norm_boq_ref(row.get("boqNo")),
            _pvsa_text(row.get("location") or row.get("loc")).upper(),
            _pvsa_text(row.get("desc") or row.get("text")).upper(),
            _pvsa_text(row.get("plannedQty") or row.get("qty")),
        ))

    boq_db = read_json(BOQ_FILE, {})
    changed = False
    for pos, item in enumerate(_pvsa_planning_for_date(date_str), start=1):
        if not isinstance(item, dict):
            continue
        boq_no = _pvsa_text(item.get("boqNo")).upper()
        desc = _pvsa_text(item.get("desc") or item.get("text"))
        planned_qty = _pvsa_text(item.get("plannedQty") or item.get("qty"))
        if not boq_no and not desc:
            continue
        source_date = _pvsa_text(item.get("planSourceDate")) or _pvsa_prev_date(date_str)
        source_sr = item.get("sr") or pos
        carry_key = f"PLAN:{source_date}:{source_sr}:{_norm_boq_ref(boq_no)}"
        carry_ref = (
            source_date,
            _norm_boq_ref(boq_no),
            _pvsa_text(item.get("location") or item.get("loc")).upper(),
            desc.upper(),
            planned_qty,
        )
        if carry_key in existing_keys or carry_ref in existing_refs:
            continue

        master: Dict[str, Any] = {}
        if boq_no:
            master_key = resolve_boq_key(boq_db, boq_no)
            master = boq_db.get(master_key, {}) if master_key else {}

        work_rows.append({
            "boqNo": _pvsa_text(master.get("srNo") or boq_no).upper(),
            "desc": desc or _pvsa_text(master.get("desc")),
            "unit": _pvsa_text(item.get("unit") or master.get("unit")),
            "plannedQty": planned_qty,
            "qty": _pvsa_text(item.get("achievedQty") or item.get("doneQty")),
            "location": _pvsa_text(item.get("location") or item.get("loc")),
            "building": _pvsa_text(item.get("building") or master.get("building")),
            "assigned": _pvsa_text(item.get("assigned")),
            "priority": _pvsa_text(item.get("priority")) or "Normal",
            "planDate": date_str,
            "expectedDate": date_str,
            "planSourceDate": source_date,
            "fromPlanning": True,
            "carryForwardKey": carry_key,
        })
        existing_keys.add(carry_key)
        existing_refs.add(carry_ref)
        changed = True

    if changed:
        for sr, row in enumerate(work_rows, start=1):
            if isinstance(row, dict):
                row["sr"] = sr
        write_json(get_day_path(date_str), day_data)
    return day_data

def _pvsa_int(value: Any) -> int:
    try:
        return max(0, int(float(str(value or 0).replace(",", ""))))
    except Exception:
        return 0

def _pvsa_labour_rows_for_date(date_str: str) -> List[Dict[str, Any]]:
    day_data = read_json(get_day_path(date_str), {"entries": {}, "manpower": [], "photos": []})
    manual_rows = day_data.get("manpower", []) if isinstance(day_data, dict) else []

    def clean_vendor(value: Any) -> str:
        return re.sub(r"\s+", " ", str(value or "").strip())[:80]

    def add_row(bucket: Dict[str, Dict[str, Any]], vendor: Any, supervisor=0, engineer=0, skilled=0, unskilled=0, remarks=""):
        name = clean_vendor(vendor)
        if not name:
            return
        key = name.upper()
        row = bucket.setdefault(key, {
            "vendor": name,
            "supervisor": 0,
            "engineer": 0,
            "skilled": 0,
            "unskilled": 0,
            "remarks": "",
        })
        row["supervisor"] += _pvsa_int(supervisor)
        row["engineer"] += _pvsa_int(engineer)
        row["skilled"] += _pvsa_int(skilled)
        row["unskilled"] += _pvsa_int(unskilled)
        note = _pvsa_text(remarks)
        if note and note not in row["remarks"]:
            row["remarks"] = "; ".join([v for v in [row["remarks"], note] if v])

    def sorted_rows(bucket: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
        return sorted(bucket.values(), key=lambda r: str(r.get("vendor") or "").upper())

    # 1) Direct DPR manpower command is highest priority.
    bucket: Dict[str, Dict[str, Any]] = {}
    for item in manual_rows or []:
        if not isinstance(item, dict):
            continue
        add_row(
            bucket,
            item.get("vendor") or item.get("name"),
            item.get("supervisor"),
            item.get("engineer"),
            item.get("skilled"),
            item.get("unskilled"),
            item.get("remarks") or item.get("remark") or item.get("work") or item.get("location"),
        )
    if bucket:
        return sorted_rows(bucket)

    # 2) Telegram VLDR attendance report.
    bucket = {}
    reports = read_json(VLDR_FILE, [])
    if isinstance(reports, list):
        for rec in reports:
            if not isinstance(rec, dict) or str(rec.get("date")) != date_str:
                continue
            for vendor in rec.get("vendors", []) or []:
                if not isinstance(vendor, dict):
                    continue
                sup = eng = skilled = unskilled = 0
                notes = []
                for job in vendor.get("jobs", []) or []:
                    if not isinstance(job, dict):
                        continue
                    roles = job.get("roles") or {}
                    sup += _pvsa_int(roles.get("Supvr") or roles.get("Supervisor"))
                    eng += _pvsa_int(roles.get("Engr") or roles.get("Engineer"))
                    unskilled += _pvsa_int(roles.get("Helper")) + _pvsa_int(roles.get("Labour"))
                    for key, val in roles.items():
                        if key in {"Supvr", "Supervisor", "Engr", "Engineer", "Helper", "Labour"}:
                            continue
                        skilled += _pvsa_int(val)
                    loc = _pvsa_text(job.get("building"))
                    work = _pvsa_text(job.get("work"))
                    if loc or work:
                        notes.append(" ".join([loc, work]).strip())
                vendor_notes = "; ".join([n for n in (vendor.get("notes") or []) if n])
                add_row(bucket, vendor.get("vendor"), sup, eng, skilled, unskilled, vendor_notes or "; ".join(notes))
    if bucket:
        return sorted_rows(bucket)

    # 3) Mobile VLDD SQLite labour records.
    bucket = {}
    try:
        conn = _vldd_db()
        db_rows = conn.execute("SELECT * FROM vldd_records WHERE report_date=? ORDER BY created_at", (date_str,)).fetchall()
        conn.close()
    except Exception:
        db_rows = []
    for row in db_rows:
        item = dict(row)
        manual_trade = _pvsa_text(item.get("manual_trade")).lower()
        manual_nos = _pvsa_int(item.get("manual_nos"))
        manual_unskilled = manual_nos if re.search(r"helper|labou?r|unskilled", manual_trade) else 0
        manual_skilled = manual_nos if manual_nos and not manual_unskilled else 0
        skilled = (
            _pvsa_int(item.get("elec")) + _pvsa_int(item.get("plum")) + _pvsa_int(item.get("painter")) +
            _pvsa_int(item.get("fabricator")) + manual_skilled
        )
        unskilled = _pvsa_int(item.get("helper")) + manual_unskilled
        remarks = " ".join([_pvsa_text(item.get("building")), _pvsa_text(item.get("work"))]).strip()
        add_row(bucket, item.get("vendor"), item.get("sup"), item.get("eng"), skilled, unskilled, item.get("remarks") or remarks)
    return sorted_rows(bucket)


def build_pvsa_report(date_str: str) -> Dict[str, Any]:
    next_plan_date = _pvsa_add_days(date_str, 1)
    day_data = read_json(get_day_path(date_str), {"entries": {}, "manpower": [], "photos": []})
    entries = day_data.get("entries", {}) if isinstance(day_data, dict) else {}
    today_work = entries.get("work", []) or []
    today_planning = _pvsa_planning_for_date(date_str)
    next_day_planning = entries.get("planning", []) or []
    boq_db = read_json(BOQ_FILE, {})
    cumulative = _pvsa_cumulative_work_until(date_str)
    rows: Dict[str, Dict[str, Any]] = {}

    def ensure_row(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        boq_no = _pvsa_text(item.get("boqNo")).upper()
        if not boq_no:
            return None
        master = _pvsa_master_for_entry(boq_db, item)
        if boq_no not in rows:
            rows[boq_no] = _pvsa_row_seed(boq_no, item, master)
        row = rows[boq_no]
        if not row.get("desc"):
            row["desc"] = _pvsa_text(item.get("desc") or item.get("text") or master.get("desc"))
        if not row.get("unit"):
            row["unit"] = _pvsa_text(item.get("unit") or master.get("unit"))
        if not row.get("boqQty"):
            row["boqQty"] = _pvsa_float(master.get("qty"))
        if not row.get("building"):
            row["building"] = _pvsa_text(item.get("building") or master.get("building"))
        return row

    for item in today_planning:
        row = ensure_row(item)
        if row is not None:
            row["plannedQty"] += _pvsa_qty(item, "plannedQty", "qty")
            loc = _pvsa_text(item.get("location") or item.get("loc"))
            if loc and loc not in row["locationParts"]:
                row["locationParts"].append(loc)
            desc = _pvsa_text(item.get("desc") or item.get("text"))
            if desc:
                row["desc"] = desc

    for item in today_work:
        if not isinstance(item, dict):
            continue
        row = ensure_row(item)
        if row is not None:
            row["achievedQty"] += _pvsa_qty(item, "qty", "achievedQty")
            row["workPlannedQty"] += _pvsa_qty(item, "plannedQty")
            loc = _pvsa_text(item.get("location") or item.get("loc"))
            if loc and loc not in row["locationParts"]:
                row["locationParts"].append(loc)
            desc = _pvsa_text(item.get("desc") or item.get("text"))
            if desc:
                row["desc"] = desc

    items: List[Dict[str, Any]] = []
    for idx, boq_no in enumerate(sorted(rows.keys()), start=1):
        row = rows[boq_no]
        if row["workPlannedQty"] > 0:
            row["plannedQty"] = row["workPlannedQty"]
        master = _pvsa_find_master_by_boq(boq_db, boq_no)
        boq_qty = row["boqQty"] or _pvsa_float(master.get("qty"))
        done_until_date = cumulative.get(boq_no, row["achievedQty"])
        balance = boq_qty - done_until_date if boq_qty else 0.0
        planned = row["plannedQty"]
        achieved = row["achievedQty"]
        items.append({
            "si": idx,
            "boqNo": boq_no,
            "desc": row["desc"] or _pvsa_text(master.get("desc")),
            "unit": row["unit"] or _pvsa_text(master.get("unit")),
            "boqQty": round(boq_qty, 3),
            "plannedQty": round(planned, 3),
            "achievedQty": round(achieved, 3),
            "balance": round(balance, 3),
            "achievedPct": round((achieved / planned) * 100) if planned > 0 else (100 if achieved > 0 else 0),
            "locationDetail": "; ".join(row["locationParts"]),
            "building": row.get("building", ""),
        })

    return {
        "date": date_str,
        "previousDate": _pvsa_prev_date(date_str),
        "planSourceDate": today_planning[0].get("planSourceDate", date_str) if today_planning else date_str,
        "nextPlanSourceDate": date_str,
        "nextPlanDate": next_plan_date,
        "items": items,
        "nextDayPlanning": next_day_planning,
        "matReq": entries.get("matreq", []) or [],
        "matRecv": entries.get("matrecv", []) or [],
        "remarks": entries.get("remarks", []) or [],
        "manpower": _pvsa_labour_rows_for_date(date_str),
    }


@app.get("/api/boq/uploaded-files")
async def get_boq_uploaded_files():
    if not os.path.exists(BOQ_UPLOAD_DIR):
        return []
    files = []
    for name in sorted(os.listdir(BOQ_UPLOAD_DIR), reverse=True):
        path = os.path.join(BOQ_UPLOAD_DIR, name)
        if os.path.isfile(path):
            st = os.stat(path)
            files.append({
                "fileName": name,
                "size": st.st_size,
                "modified": datetime.datetime.fromtimestamp(st.st_mtime).isoformat(),
            })
    return files


@app.get("/api/boq/batches")
async def get_boq_batches():
    db = read_json(BOQ_FILE)
    batches = {}
    for item in db.values():
        file_name = _boq_text(item.get("fileName"), "Manual entry")
        building = _boq_text(item.get("building"), "GENERAL").upper()
        section = _boq_text(item.get("section"), "ELECTRICAL").upper()
        sheet_name = _boq_text(item.get("sheetName") or item.get("excelSheet") or item.get("subHead"), "Sheet")
        try:
            sheet_order = int(float(_boq_text(item.get("sheetOrder"), "9999")))
        except Exception:
            sheet_order = 9999
        key = (file_name, building, section, sheet_name)
        if key not in batches:
            batches[key] = {
                "fileName": file_name,
                "building": building,
                "section": section,
                "sheetName": sheet_name,
                "sheetOrder": sheet_order,
                "uploadDate": item.get("uploadDate", ""),
                "uploadTime": item.get("uploadTime", ""),
                "count": 0,
                "totalQty": 0.0,
                "totalAmount": 0.0,
            }
        batches[key]["sheetOrder"] = min(batches[key].get("sheetOrder", sheet_order), sheet_order)
        batches[key]["count"] += 1
        try:
            batches[key]["totalQty"] += float(str(item.get("qty", 0)).replace(",", ""))
        except Exception:
            pass
        try:
            amt_s = float(str(item.get("amtSupply", item.get("amtS", 0))).replace(",", "") or 0)
            amt_i = float(str(item.get("amtInstall", item.get("amtI", 0))).replace(",", "") or 0)
            batches[key]["totalAmount"] += amt_s + amt_i
        except Exception:
            pass
    return sorted(batches.values(), key=lambda b: (b.get("uploadDate", ""), b.get("uploadTime", ""), b.get("fileName", ""), -int(b.get("sheetOrder", 9999))), reverse=True)


@app.put("/api/boq/batch")
async def update_boq_batch(payload: Dict[str, Any] = Body(...)):
    db = read_json(BOQ_FILE)
    old_file = _boq_text(payload.get("fileName"))
    old_building = _boq_text(payload.get("oldBuilding"), "GENERAL").upper()
    old_section = _boq_text(payload.get("oldSection"), "ELECTRICAL").upper()
    old_sheet = _boq_text(payload.get("oldSheetName") or payload.get("sheetName"))
    new_building = _boq_text(payload.get("newBuilding"), old_building).upper()
    new_section = _boq_text(payload.get("newSection"), old_section).upper()
    updated = 0
    new_db = {}
    for key, item in db.items():
        item_sheet = _boq_text(item.get("sheetName") or item.get("excelSheet") or item.get("subHead"), "Sheet")
        match = (_boq_text(item.get("fileName")) == old_file and
                 _boq_text(item.get("building"), "GENERAL").upper() == old_building and
                 _boq_text(item.get("section"), "ELECTRICAL").upper() == old_section and
                 (not old_sheet or item_sheet == old_sheet))
        if match:
            item["building"] = new_building
            item["section"] = new_section
            item["sheetName"] = item_sheet
            item["excelSheet"] = item_sheet
            sub = _boq_text(item.get("subHead"), "MAIN").upper()
            sr = _boq_text(item.get("srNo")) or _boq_text(item.get("desc"))[:30]
            source = _boq_text(item.get("sourceRow"))
            key = (f"{new_building}|{new_section}|{item_sheet}|{sub}|R{source}|{sr}" if source else f"{new_building}|{new_section}|{item_sheet}|{sub}|{sr}").upper()
            updated += 1
        new_db[key] = item
    write_json(BOQ_FILE, new_db)
    return {"ok": True, "updatedCount": updated}


@app.delete("/api/boq/batch")
async def delete_boq_batch(request: Request, fileName: str = Query(...), building: str = Query(...), section: str = Query(...), sheetName: str = Query(""), masterKey: str = Query("")):
    _require_master_boq_key(request, masterKey)
    db = read_json(BOQ_FILE)
    building = building.upper()
    section = section.upper()
    sheetName = _boq_text(sheetName)
    kept = {}
    deleted = 0
    for key, item in db.items():
        item_sheet = _boq_text(item.get("sheetName") or item.get("excelSheet") or item.get("subHead"), "Sheet")
        match = (_boq_text(item.get("fileName")) == fileName and
                 _boq_text(item.get("building"), "GENERAL").upper() == building and
                 _boq_text(item.get("section"), "ELECTRICAL").upper() == section and
                 (not sheetName or item_sheet == sheetName))
        if match:
            deleted += 1
        else:
            kept[key] = item
    write_json(BOQ_FILE, kept)
    return {"ok": True, "deletedCount": deleted, "masterKeyUsed": True}


@app.delete("/api/boq/{boq_id}")
async def delete_boq_by_path(boq_id: str, request: Request, masterKey: str = Query("")):
    _require_master_boq_key(request, masterKey)
    db = read_json(BOQ_FILE)
    key = resolve_boq_key(db, boq_id)
    if not key:
        return {"ok": False, "error": "Not found"}
    del db[key]
    write_json(BOQ_FILE, db)
    return {"ok": True, "deletedKey": key, "masterKeyUsed": True}


@app.get("/api/export/sequence")
async def export_sequence_report():
    from openpyxl.worksheet.datavalidation import DataValidation

    filename = "BOQ_Work_Sequence_4_Sheets.xlsx"
    cache_file = os.path.join(DATA_DIR, filename)
    try:
        if os.path.exists(cache_file) and os.path.getmtime(cache_file) >= os.path.getmtime(BOQ_FILE):
            return FileResponse(
                cache_file,
                media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                filename=filename,
            )
    except Exception:
        pass

    db = read_json(BOQ_FILE)
    wb = Workbook()

    # Sheet 1: simple BOQ-wise work sequence.
    ws = wb.active
    ws.title = "Work Sequence"
    ws.append([
        "Section", "Building", "Sub Head", "BOQ No", "Description", "Unit", "Qty",
        "Work Sequence"
    ])

    # Sheet 2: stage-wise sequence with % and completed selection.
    ws2 = wb.create_sheet("Sequence With %")
    ws2.append([
        "Section", "Building", "Sub Head", "BOQ No", "Description", "Unit", "BOQ Qty",
        "Stage", "Step", "Weight %", "Completed Tick", "Done Work %", "Status"
    ])

    # Sheet 3: BOQ / section advisory and special notes.
    ws3 = wb.create_sheet("Special Notes")
    ws3.append([
        "Section", "Building", "Sub Head", "BOQ No", "Description",
        "Special Advisory / Important Notes", "Standards / Technical Reference", "BOQ Sequence Remarks"
    ])

    # Sheet 4: tools list for each BOQ work.
    ws4 = wb.create_sheet("Tools List")
    ws4.append([
        "Section", "Building", "Sub Head", "BOQ No", "Description", "Tools / Tackles / Instruments"
    ])

    row2 = 2
    for item in db.values():
        seq = item.get("sequence") or []
        if not seq:
            seq = [{"step": "Sequence not defined", "weight": 0, "status": "Pending"}]
        seq_text = " -> ".join(str(step.get("step", "")).strip() for step in seq if str(step.get("step", "")).strip())
        base7 = [
            item.get("section", ""), item.get("building", ""), item.get("subHead", ""),
            item.get("srNo", ""), item.get("desc", ""), item.get("unit", ""), item.get("qty", ""),
        ]
        base5 = [
            item.get("section", ""), item.get("building", ""), item.get("subHead", ""),
            item.get("srNo", ""), item.get("desc", ""),
        ]

        ws.append(base7 + [seq_text])
        ws3.append(base5 + [
            item.get("sequenceImportantNotes", ""),
            item.get("sequenceStandards", ""),
            item.get("sequenceRemarks", ""),
        ])
        ws4.append(base5 + [
            item.get("sequenceKeyTools", "") or item.get("tools", ""),
        ])

        for idx, step in enumerate(seq, start=1):
            status = str(step.get("status", "Pending") or "Pending")
            done = "YES" if status.lower() == "done" else "NO"
            ws2.append(base7 + [
                idx, step.get("step", ""), step.get("weight", ""), done,
                f'=IF(K{row2}="YES",J{row2},0)',
                f'=IF(K{row2}="YES","Done","Pending")',
            ])
            row2 += 1

    # Keep export fast for large BOQ: practical widths and one validation range.
    widths = {
        "Work Sequence": [14, 18, 18, 12, 60, 10, 10, 70],
        "Sequence With %": [14, 18, 18, 12, 55, 10, 10, 8, 45, 10, 16, 12, 12],
        "Special Notes": [14, 18, 18, 12, 55, 70, 45, 45],
        "Tools List": [14, 18, 18, 12, 55, 60],
    }
    for wsx in [ws, ws2, ws3, ws4]:
        wsx.freeze_panes = "A2"
        for idx, width in enumerate(widths.get(wsx.title, []), start=1):
            wsx.column_dimensions[wsx.cell(1, idx).column_letter].width = width

    if row2 > 2:
        dv = DataValidation(type="list", formula1='"YES,NO"', allow_blank=False)
        ws2.add_data_validation(dv)
        dv.add(f"K2:K{row2-1}")

    wb.save(cache_file)
    return FileResponse(
        cache_file,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=filename,
    )


# --- BILLING ---
@app.get("/api/billing")
async def get_billing():
    return read_json(BILLING_FILE, [])

@app.post("/api/billing")
async def save_billing(data: List[Dict[str, Any]] = Body(...)):
    write_json(BILLING_FILE, data)
    return {"ok": True}

@app.get("/api/billing/monthly")
async def get_monthly_billing(month: Optional[str] = None, start: Optional[str] = None, end: Optional[str] = None, allRows: bool = True):
    rng = _month_range(month, start, end)
    return {
        **rng,
        **_billing_summary_rows(rng["start"], rng["end"], include_all=allRows),
        "rule": "Qty comes from JMR certified qty if available, otherwise DPR/PVSA achieved qty. Same qty is used for Supply and Installation amounts.",
    }

@app.get("/api/billing/overrides")
async def get_billing_overrides(month: Optional[str] = None, start: Optional[str] = None, end: Optional[str] = None):
    rng = _month_range(month, start, end)
    return _billing_overrides(rng["start"], rng["end"])

@app.put("/api/billing/override/{boq_ref:path}")
async def save_billing_override(
    boq_ref: str,
    payload: Dict[str, Any] = Body(...),
    month: Optional[str] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
):
    rng = _month_range(month, start, end)
    norm = _norm_boq_ref(boq_ref)
    if not norm:
        raise HTTPException(status_code=400, detail="BOQ reference required.")
    db = _billing_db()
    overrides = db.setdefault("overrides", {})
    key = _billing_override_id(rng["start"], rng["end"], norm)
    clean = {
        "boqRef": norm,
        "month": rng["month"],
        "start": rng["start"],
        "end": rng["end"],
        "qty": _pvsa_float(payload.get("qty")),
        "rateSupply": _pvsa_float(payload.get("rateSupply")),
        "rateInstall": _pvsa_float(payload.get("rateInstall")),
        "scope": _pvsa_text(payload.get("scope")),
        "updatedAt": datetime.datetime.now().strftime("%Y-%m-%d %H:%M IST"),
    }
    overrides[key] = clean
    write_json(BILLING_FILE, db)
    return {"ok": True, "key": key, "record": clean}

@app.delete("/api/billing/override/{boq_ref:path}")
async def delete_billing_override(
    boq_ref: str,
    month: Optional[str] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
):
    rng = _month_range(month, start, end)
    norm = _norm_boq_ref(boq_ref)
    if not norm:
        raise HTTPException(status_code=400, detail="BOQ reference required.")
    db = _billing_db()
    overrides = db.setdefault("overrides", {})
    key = _billing_override_id(rng["start"], rng["end"], norm)
    overrides[key] = {
        "boqRef": norm,
        "month": rng["month"],
        "start": rng["start"],
        "end": rng["end"],
        "qty": 0,
        "rateSupply": 0,
        "rateInstall": 0,
        "scope": "DELETED FROM BILL",
        "updatedAt": datetime.datetime.now().strftime("%Y-%m-%d %H:%M IST"),
    }
    write_json(BILLING_FILE, db)
    return {"ok": True, "key": key}

@app.get("/api/export/billing-monthly")
async def export_monthly_billing(month: Optional[str] = None, start: Optional[str] = None, end: Optional[str] = None):
    from openpyxl.styles import Alignment, Font, PatternFill

    rng = _month_range(month, start, end)
    report = _billing_summary_rows(rng["start"], rng["end"], include_all=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "Monthly Billing"
    ws.append(["APU BHOPAL - MONTHLY BILLING ABSTRACT"])
    ws.append([f"Period: {rng['start']} to {rng['end']}", "Rule: JMR certified qty if available, otherwise DPR/PVSA achieved qty"])
    headers = ["Sr.", "BOQ No.", "Description", "Unit", "Qty", "Rate Supply", "Rate Installation", "Amount Supply", "Amount Installation", "Scope"]
    ws.append(headers)
    header_fill = PatternFill("solid", fgColor="1F4E78")
    for cell in ws[1]:
        cell.font = Font(bold=True, size=14)
    for cell in ws[3]:
        cell.fill = header_fill
        cell.font = Font(color="FFFFFF", bold=True)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for idx, row in enumerate(report["rows"], start=1):
        ws.append([
            idx,
            row.get("boqNo", ""),
            row.get("desc", ""),
            row.get("unit", ""),
            row.get("billingQty", 0),
            row.get("rateSupply", 0),
            row.get("rateInstall", 0),
            row.get("amountSupply", 0),
            row.get("amountInstall", 0),
            row.get("scope", ""),
        ])
    ws.append(["", "", "TOTAL", "", report["totals"]["billingQty"], "", "", report["totals"]["amountSupply"], report["totals"]["amountInstall"], ""])
    for row in ws.iter_rows(min_row=4):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
    widths = [6, 14, 50, 10, 12, 16, 18, 18, 20, 18]
    for idx, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width
    ws.freeze_panes = "A4"
    target = io.BytesIO()
    wb.save(target)
    target.seek(0)
    return StreamingResponse(
        target,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=APU_Billing_{rng['month']}.xlsx"},
    )

@app.get("/api/export/jmr-monthly")
async def export_monthly_jmr(month: Optional[str] = None, start: Optional[str] = None, end: Optional[str] = None):
    from openpyxl.styles import Alignment, Font, PatternFill

    rng = _month_range(month, start, end)
    saved = _saved_jmr_filtered(rng["start"], rng["end"])
    auto = _auto_jmr_from_dpr(rng["start"], rng["end"], saved)
    records = list({**auto, **saved}.values())
    records.sort(key=lambda r: (str(r.get("date") or ""), str(r.get("boqId") or r.get("boqNo") or "")))
    wb = Workbook()
    ws = wb.active
    ws.title = "JMR Records"
    ws.append(["APU BHOPAL - JMR RECORDS"])
    ws.append([f"Period: {rng['start']} to {rng['end']}", f"Auto DPR/PVSA records: {len(auto)}", f"Manual JMR records: {len(saved)}"])
    headers = ["Sr.", "Date", "BOQ No.", "Location", "Drawing No.", "Description", "Unit", "Qty", "Source"]
    ws.append(headers)
    header_fill = PatternFill("solid", fgColor="1F4E78")
    for cell in ws[1]:
        cell.font = Font(bold=True, size=14)
    for cell in ws[3]:
        cell.fill = header_fill
        cell.font = Font(color="FFFFFF", bold=True)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for idx, rec in enumerate(records, start=1):
        first_line = (rec.get("rows") or [{}])[0] if isinstance(rec.get("rows"), list) and rec.get("rows") else {}
        ws.append([
            idx,
            rec.get("date", ""),
            rec.get("boqId") or rec.get("boqNo") or rec.get("srNo") or "",
            rec.get("location", ""),
            rec.get("drawingNo", ""),
            first_line.get("desc") or rec.get("desc") or "",
            rec.get("unit", ""),
            _pvsa_float(rec.get("totalQty")),
            rec.get("source") or ("DPR/PVSA" if rec.get("autoGenerated") else "Manual JMR"),
        ])
    for row in ws.iter_rows(min_row=4):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
    widths = [6, 14, 14, 24, 22, 54, 10, 12, 16]
    for idx, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width
    ws.freeze_panes = "A4"
    target = io.BytesIO()
    wb.save(target)
    target.seek(0)
    return StreamingResponse(
        target,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=APU_JMR_{rng['month']}.xlsx"},
    )

# --- RESOURCE PLANNING ---
@app.get("/api/resources")
async def get_resources():
    return read_json(RESOURCES_FILE, [])

@app.post("/api/resources")
async def save_resources(data: List[Dict[str, Any]] = Body(...)):
    write_json(RESOURCES_FILE, data)
    return {"ok": True}

# --- SIMPLE TOOLS LIST ---
@app.get("/api/tools-list")
async def get_tools_list():
    return read_json(TOOLS_LIST_FILE, [])

@app.post("/api/tools-list")
async def save_tools_list(data: List[Dict[str, Any]] = Body(...)):
    clean = []
    for i, row in enumerate(data or [], start=1):
        clean.append({
            "srNo": row.get("srNo") or i,
            "desc": str(row.get("desc", "")),
            "unit": str(row.get("unit", "")),
            "qty": str(row.get("qty", "")),
            "remarks": str(row.get("remarks", "")),
        })
    write_json(TOOLS_LIST_FILE, clean)
    return {"ok": True, "count": len(clean)}

def _default_advisory_notes():
    return [
        {"srNo": 1, "point": "Work only as per latest approved GFC/shop drawing and BOQ specification.", "remarks": ""},
        {"srNo": 2, "point": "Check MIR, make, model, rating, size and approved material submittal before installation.", "remarks": ""},
        {"srNo": 3, "point": "Confirm site clearance, access, safety permit, PPE and required manpower before starting.", "remarks": ""},
        {"srNo": 4, "point": "Verify marking, level, alignment, support spacing and fixing arrangement before execution.", "remarks": ""},
        {"srNo": 5, "point": "Use correct tools, calibrated testing instruments and approved installation method.", "remarks": ""},
        {"srNo": 6, "point": "Keep photo record before, during and after work; capture hidden/concealed work clearly.", "remarks": ""},
        {"srNo": 7, "point": "Do not conceal, charge, energize or hand over without QC/PMC/client clearance.", "remarks": ""},
        {"srNo": 8, "point": "Record measurement immediately with location, BOQ reference, unit and executed quantity.", "remarks": ""},
        {"srNo": 9, "point": "Complete testing reports, continuity/IR/earth results and checklist before marking done.", "remarks": ""},
        {"srNo": 10, "point": "Update DPR, JMR, work sequence completion tick and pending balance daily.", "remarks": ""},
    ]

@app.get("/api/advisory-notes")
async def get_advisory_notes():
    data = read_json(ADVISORY_FILE, [])
    return data if data else _default_advisory_notes()

@app.post("/api/advisory-notes")
async def save_advisory_notes(data: List[Dict[str, Any]] = Body(...)):
    clean = []
    for i, row in enumerate((data or [])[:10], start=1):
        clean.append({
            "srNo": i,
            "point": str(row.get("point", "")),
            "remarks": str(row.get("remarks", "")),
        })
    while len(clean) < 10:
        clean.append({"srNo": len(clean) + 1, "point": "", "remarks": ""})
    write_json(ADVISORY_FILE, clean)
    return {"ok": True, "count": len(clean)}

@app.post("/api/boq/clear-all")
async def clear_boq(request: Request, payload: Optional[Dict[str, Any]] = Body(None), masterKey: str = Query("")):
    _require_master_boq_key(request, masterKey, payload)
    write_json(BOQ_FILE, {})
    return {"ok": True, "masterKeyUsed": True}

# --- DATES & ENTRIES ---
@app.get("/api/dates")
async def get_dates():
    files = [f.replace(".json", "") for f in os.listdir(DAYS_DIR) if f.endswith(".json")]
    status_db = read_json(STATUS_FILE)
    res = []
    for d in sorted(files, reverse=True):
        day_data = read_json(get_day_path(d))
        entries = day_data.get("entries", {}) if isinstance(day_data, dict) else {}
        count = sum(len(v) for v in entries.values() if isinstance(v, list))
        manpower_count = len(day_data.get("manpower", []) or []) if isinstance(day_data, dict) else 0
        photo_count = len(day_data.get("photos", []) or []) if isinstance(day_data, dict) else 0
        if count == 0 and manpower_count == 0 and photo_count == 0 and status_db.get(d, {}).get("status", "draft") == "draft":
            continue
        res.append({
            "date": d,
            "count": count,
            "status": status_db.get(d, {}).get("status", "draft")
        })
    return res

@app.get("/api/entries/{date}")
async def get_entries(date: str):
    day_data = _carry_forward_planning_to_work(date)
    return day_data.get("entries", {})


@app.get("/api/pvsa/{date}")
async def get_pvsa(date: str):
    return build_pvsa_report(date)


@app.get("/api/export/pvsa/{date}")
async def export_pvsa(date: str):
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    def qty_fmt(value: Any) -> Any:
        n = _pvsa_float(value)
        return int(n) if abs(n - round(n)) < 1e-6 else round(n, 2)

    def delay_status(plan: Any, achieved: Any) -> str:
        p = _pvsa_float(plan)
        a = _pvsa_float(achieved)
        if p <= 0 and a > 0:
            return "UNPLANNED DONE"
        if p <= 0:
            return "NO PLAN"
        pct = (a / p) * 100
        if pct >= 100:
            return "ON TRACK"
        if pct >= 90:
            return "MINOR SHORT"
        return "SLOW / BEHIND"

    def reason_action(plan: Any, achieved: Any, unit: str) -> str:
        p = _pvsa_float(plan)
        a = _pvsa_float(achieved)
        if p <= 0 and a > 0:
            return "Extra work done beyond plan; update plan/approval if required."
        if p <= 0:
            return "No planned target entered."
        short = p - a
        if short <= 0:
            return "No delay. Target achieved."
        pct = round((a / p) * 100)
        return f"Short by {qty_fmt(short)} {unit or ''} ({pct}% done). Confirm reason: manpower/material/access/drawing clearance/site obstruction; recover balance in next plan."

    report = build_pvsa_report(date)
    wb = Workbook()
    ws = wb.active
    ws.title = "PVSA Report"
    dark = PatternFill("solid", fgColor="173D70")
    mid = PatternFill("solid", fgColor="2F75B5")
    light = PatternFill("solid", fgColor="D9EAF7")
    pale = PatternFill("solid", fgColor="EEF3FA")
    yellow = PatternFill("solid", fgColor="FFC000")
    green = PatternFill("solid", fgColor="D9EAD3")
    red = PatternFill("solid", fgColor="F4CCCC")
    white_font = Font(color="FFFFFF", bold=True)
    header_font = Font(color="0B2F63", bold=True)
    bold = Font(bold=True)
    thin = Side(style="thin", color="9EB0C7")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    def style_range(row_start: int, row_end: int, col_start: int, col_end: int, fill=None, font=None, align=None):
        for r in range(row_start, row_end + 1):
            for c in range(col_start, col_end + 1):
                cell = ws.cell(r, c)
                cell.border = border
                if fill:
                    cell.fill = fill
                if font:
                    cell.font = font
                if align:
                    cell.alignment = align

    area = "CSS / OWC / UGT / 2C"
    buildings = sorted({str(r.get("building") or "").strip() for r in report.get("items", []) if r.get("building")})
    building_label = ", ".join(buildings) or area
    next_plan_date = report.get("nextPlanDate") or report.get("nextPlanSourceDate") or date
    report_date = report.get("date", date)

    ws.merge_cells("A1:L1")
    ws["A1"] = f"PVSA REPORT | PLANNED VS ACTUAL WORK | {area}"
    ws.merge_cells("A2:L2")
    ws["A2"] = "Shapoorji Pallonji & Co. Pvt. Ltd. (SPCL) | AZIM PREMJI UNIVERSITY"
    ws.append(["Project", "AZIM PREMJI UNIVERSITY", "Report Date", report_date, "Block / Area", area, "Building", building_label, "Next Day Plan Date", next_plan_date, "", ""])
    style_range(1, 1, 1, 12, dark, Font(color="FFFFFF", bold=True, size=16), Alignment(horizontal="center"))
    style_range(2, 2, 1, 12, mid, white_font, Alignment(horizontal="center"))
    style_range(3, 3, 1, 12, pale, bold, Alignment(vertical="center"))

    ws.append([])
    ws.merge_cells("A5:L5")
    ws["A5"] = "PLAN VS ACTUAL"
    style_range(5, 5, 1, 12, dark, Font(color="FFFFFF", bold=True, size=13), Alignment(horizontal="center"))
    headers = ["Sr.", "BOQ No.", "Description / Work", "Building / Location", "Unit", "BOQ Qty", "Plan Today", "Done Today", "Balance Qty", "Achieved %", "Status", "Why Slow / Action Required"]
    ws.append(headers)
    style_range(6, 6, 1, 12, light, header_font, Alignment(horizontal="center", vertical="center", wrap_text=True))

    sum_plan = sum_done = sum_bal = 0.0
    row_no = 7
    for idx, row in enumerate(report.get("items", []), start=1):
        plan = _pvsa_float(row.get("plannedQty"))
        done = _pvsa_float(row.get("achievedQty"))
        bal = _pvsa_float(row.get("balance"))
        sum_plan += plan
        sum_done += done
        sum_bal += bal
        achieved_pct = round((done / plan) * 100, 1) if plan > 0 else (100 if done > 0 else 0)
        status = delay_status(plan, done)
        ws.append([
            idx,
            row.get("boqNo", ""),
            row.get("desc", ""),
            row.get("building") or row.get("locationDetail", ""),
            row.get("unit", ""),
            qty_fmt(row.get("boqQty")),
            qty_fmt(plan),
            qty_fmt(done),
            qty_fmt(bal),
            achieved_pct,
            status,
            reason_action(plan, done, row.get("unit", "")),
        ])
        status_fill = green if status == "ON TRACK" else yellow if status == "MINOR SHORT" else red
        style_range(row_no, row_no, 1, 12, None, None, Alignment(vertical="top", wrap_text=True))
        ws.cell(row_no, 11).fill = status_fill
        ws.cell(row_no, 11).font = bold
        row_no += 1

    ws.append(["", "", "", "", "TOTAL", "", qty_fmt(sum_plan), qty_fmt(sum_done), qty_fmt(sum_bal), "", "REVIEW", "Slow rows to be closed through next-day plan."])
    style_range(row_no, row_no, 1, 12, yellow, bold, Alignment(vertical="center", wrap_text=True))

    row_no += 2
    ws.merge_cells(start_row=row_no, start_column=1, end_row=row_no, end_column=9)
    ws.cell(row_no, 1).value = f"PLAN FOR NEXT DAYS ({next_plan_date})"
    style_range(row_no, row_no, 1, 9, dark, Font(color="FFFFFF", bold=True, size=13), Alignment(horizontal="center"))
    row_no += 1
    next_headers = ["Sr.", "BOQ No.", "Description", "Building / Location", "Unit", "BOQ Qty", "Next Day Planned Qty", "Remarks", "Plan Date"]
    for idx, h in enumerate(next_headers, start=1):
        ws.cell(row_no, idx).value = h
    style_range(row_no, row_no, 1, 9, light, header_font, Alignment(horizontal="center", vertical="center", wrap_text=True))
    row_no += 1
    boq_db = read_json(BOQ_FILE, {})
    next_rows = report.get("nextDayPlanning", []) or []
    for idx, item in enumerate(next_rows, start=1):
        if not isinstance(item, dict):
            continue
        master = _pvsa_master_for_entry(boq_db, item)
        values = [
            idx,
            _pvsa_text(item.get("boqNo")).upper(),
            _pvsa_text(item.get("desc") or item.get("text") or master.get("desc")),
            _pvsa_text(item.get("building") or master.get("building") or item.get("location") or item.get("loc")),
            _pvsa_text(item.get("unit") or master.get("unit")),
            qty_fmt(master.get("qty")),
            qty_fmt(_pvsa_qty(item, "plannedQty", "qty")),
            _pvsa_text(item.get("remarks") or item.get("remark") or item.get("note")),
            report.get("nextPlanDate") or report.get("nextPlanSourceDate", date),
        ]
        for col, val in enumerate(values, start=1):
            ws.cell(row_no, col).value = val
        style_range(row_no, row_no, 1, 9, None, None, Alignment(vertical="top", wrap_text=True))
        row_no += 1

    row_no += 2
    ws.merge_cells(start_row=row_no, start_column=1, end_row=row_no, end_column=7)
    ws.cell(row_no, 1).value = "LABOUR DEPLOYMENT (VENDORS)"
    style_range(row_no, row_no, 1, 7, dark, Font(color="FFFFFF", bold=True, size=13), Alignment(horizontal="center"))
    row_no += 1
    labour_headers = ["Sr.", "Name of Vendor", "Supervisor", "Engineer", "Skilled", "Unskilled", "Remarks"]
    for idx, h in enumerate(labour_headers, start=1):
        ws.cell(row_no, idx).value = h
    style_range(row_no, row_no, 1, 7, light, header_font, Alignment(horizontal="center", vertical="center", wrap_text=True))
    row_no += 1
    labour_rows = report.get("manpower", []) or []
    if not labour_rows:
        ws.cell(row_no, 1).value = "No manpower data recorded."
        ws.merge_cells(start_row=row_no, start_column=1, end_row=row_no, end_column=7)
        style_range(row_no, row_no, 1, 7, None, None, Alignment(horizontal="center", vertical="center"))
        row_no += 1
    else:
        for idx, item in enumerate(labour_rows, start=1):
            if not isinstance(item, dict):
                continue
            values = [
                idx,
                _pvsa_text(item.get("vendor") or item.get("name")),
                _pvsa_int(item.get("supervisor")),
                _pvsa_int(item.get("engineer")),
                _pvsa_int(item.get("skilled")),
                _pvsa_int(item.get("unskilled")),
                _pvsa_text(item.get("remarks") or item.get("remark")),
            ]
            for col, val in enumerate(values, start=1):
                ws.cell(row_no, col).value = val
            style_range(row_no, row_no, 1, 7, None, None, Alignment(vertical="top", wrap_text=True))
            row_no += 1

    ws_aux = wb.create_sheet("Material Remarks")
    ws_aux.append(["Type", "Description", "Unit", "Qty"])
    for type_key, rows in [("MAT REQUIRED", report.get("matReq", [])), ("MAT RECEIVED", report.get("matRecv", [])), ("REMARKS", report.get("remarks", []))]:
        for item in rows or []:
            if not isinstance(item, dict):
                continue
            ws_aux.append([
                type_key,
                _pvsa_text(item.get("desc") or item.get("text")),
                _pvsa_text(item.get("unit")),
                _pvsa_text(item.get("qty") or item.get("receivedQty")),
            ])

    widths = {
        1: 6, 2: 14, 3: 38, 4: 24, 5: 10, 6: 12, 7: 14, 8: 12, 9: 13, 10: 12, 11: 16, 12: 54
    }
    for col, width in widths.items():
        ws.column_dimensions[get_column_letter(col)].width = width
    ws.freeze_panes = "A7"
    ws.row_dimensions[1].height = 24
    ws.row_dimensions[2].height = 20
    for sheet in wb.worksheets:
        if sheet is ws:
            continue
        sheet.freeze_panes = "A2"
        for col in range(1, sheet.max_column + 1):
            sheet.column_dimensions[get_column_letter(col)].width = 18 if col != 3 else 45

    target = io.BytesIO()
    wb.save(target)
    target.seek(0)
    return StreamingResponse(
        target,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=PVSA_{date}.xlsx"},
    )

@app.post("/api/section/{date}/{section}")
async def add_entry(date: str, section: str, item: Dict[str, Any]):
    day_data = read_json(get_day_path(date), {"entries": {}, "manpower": [], "photos": []})
    if "entries" not in day_data: day_data["entries"] = {}
    if section not in day_data["entries"]: day_data["entries"][section] = []

    work_boq = None
    work_key = None
    work_qty = 0.0
    if section == "work":
        boq_no = str(item.get("boqNo", "")).upper().strip()
        if not boq_no:
            raise HTTPException(status_code=400, detail="Today's Work requires BOQ No.")
        try:
            work_qty = float(str(item.get("qty", 0)).replace(",", "") or 0)
        except Exception:
            work_qty = 0.0
        if work_qty <= 0:
            raise HTTPException(status_code=400, detail="Today's Work requires Achieved Qty greater than 0.")
        work_boq = read_json(BOQ_FILE)
        work_key = resolve_boq_key(work_boq, boq_no)
        if not work_key:
            raise HTTPException(status_code=400, detail="BOQ No. not found in BOQ Master.")
        item["boqNo"] = str(work_boq[work_key].get("srNo") or item.get("boqNo") or "").upper()
        item["building"] = item.get("building") or work_boq[work_key].get("building", "")
        item["unit"] = item.get("unit") or work_boq[work_key].get("unit", "")
        item["desc"] = item.get("desc") or work_boq[work_key].get("desc", "")
    elif section == "ntwork":
        desc = str(item.get("desc") or item.get("text") or "").strip()
        if not desc:
            raise HTTPException(status_code=400, detail="NT Item Work requires description.")
        item["boqNo"] = ""
        item["ntItem"] = True
    elif section == "planning":
        plan_date = _pvsa_add_days(date, 1)
        item["planDate"] = item.get("planDate") or plan_date
        item["planSourceDate"] = item.get("planSourceDate") or date
        item["expectedDate"] = item.get("expectedDate") or plan_date
    
    item["sr"] = len(day_data["entries"][section]) + 1
    day_data["entries"][section].append(item)
    write_json(get_day_path(date), day_data)
    
    if section == "work" and work_boq and work_key:
        current = float(work_boq[work_key].get("installedQty", 0) or 0)
        work_boq[work_key]["installedQty"] = current + work_qty
        work_boq[work_key]["lastDprDate"] = date
        work_boq[work_key]["lastDprQty"] = work_qty
        write_json(BOQ_FILE, work_boq)
            
    return {"ok": True, "sr": item["sr"]}

@app.put("/api/section/{date}/{section}/{idx}")
async def update_entry(date: str, section: str, idx: int, item: Dict[str, Any]):
    day_data = read_json(get_day_path(date), {"entries": {}, "manpower": [], "photos": []})
    entries = day_data.setdefault("entries", {})
    rows = entries.get(section, [])
    if idx < 0 or idx >= len(rows):
        raise HTTPException(status_code=404, detail="Entry not found.")

    current = rows[idx]
    for key in ["desc", "text", "unit", "qty", "plannedQty", "location", "building", "priority", "assigned", "expectedDate"]:
        if key in item:
            current[key] = item.get(key)

    if section == "planning":
        plan_date = _pvsa_add_days(date, 1)
        current["planDate"] = item.get("planDate") or current.get("planDate") or plan_date
        current["planSourceDate"] = item.get("planSourceDate") or current.get("planSourceDate") or date
        current["expectedDate"] = current.get("expectedDate") or plan_date

    if section == "work":
        boq_no = str(current.get("boqNo", "")).upper().strip()
        if not boq_no:
            raise HTTPException(status_code=400, detail="Today's Work requires BOQ No.")
        try:
            qty = float(str(current.get("qty", 0)).replace(",", "") or 0)
        except Exception:
            qty = 0.0
        if qty <= 0:
            raise HTTPException(status_code=400, detail="Today's Work requires Achieved Qty greater than 0.")
    elif section == "ntwork":
        desc = str(current.get("desc") or current.get("text") or "").strip()
        if not desc:
            raise HTTPException(status_code=400, detail="NT Item Work requires description.")
        current["boqNo"] = ""
        current["ntItem"] = True

    rows[idx] = current
    write_json(get_day_path(date), day_data)
    return {"ok": True}

@app.delete("/api/section/{date}/{section}/{idx}")
async def delete_entry(date: str, section: str, idx: int):
    day_data = read_json(get_day_path(date), {"entries": {}, "manpower": [], "photos": []})
    entries = day_data.setdefault("entries", {})
    rows = entries.get(section, [])
    if idx < 0 or idx >= len(rows):
        raise HTTPException(status_code=404, detail="Entry not found.")
    removed = rows.pop(idx)
    for sr, row in enumerate(rows, start=1):
        row["sr"] = sr
    write_json(get_day_path(date), day_data)
    return {"ok": True, "removed": removed.get("sr", idx + 1)}

@app.delete("/api/entries/{date}")
async def clear_entries(date: str):
    day_data = read_json(get_day_path(date))
    day_data["entries"] = {}
    write_json(get_day_path(date), day_data)
    return {"ok": True}

# --- MANPOWER ---
@app.get("/api/manpower/{date}")
async def get_manpower(date: str):
    return _pvsa_labour_rows_for_date(date)

@app.post("/api/manpower/{date}")
async def add_manpower(date: str, item: Dict[str, Any] = Body(...)):
    day_data = read_json(get_day_path(date), {"entries": {}, "manpower": [], "photos": []})
    day_data.setdefault("manpower", [])
    item["sr"] = len(day_data["manpower"]) + 1
    day_data["manpower"].append(item)
    write_json(get_day_path(date), day_data)
    return {"ok": True, "sr": item["sr"]}

@app.delete("/api/manpower/{date}")
async def clear_manpower(date: str):
    day_data = read_json(get_day_path(date), {"entries": {}, "manpower": [], "photos": []})
    day_data["manpower"] = []
    write_json(get_day_path(date), day_data)
    return {"ok": True}

@app.delete("/api/manpower/{date}/{idx}")
async def delete_manpower_row(date: str, idx: int):
    day_data = read_json(get_day_path(date), {"entries": {}, "manpower": [], "photos": []})
    rows = day_data.get("manpower", [])
    if idx < 0 or idx >= len(rows):
        raise HTTPException(status_code=404, detail="Manpower row not found.")
    removed = rows.pop(idx)
    for sr, row in enumerate(rows, start=1):
        row["sr"] = sr
    day_data["manpower"] = rows
    write_json(get_day_path(date), day_data)
    return {"ok": True, "removed": removed}

# --- VLDR: VENDOR LABOUR DEPLOYMENT RECORD ---
@app.get("/api/vldr/{date}")
async def get_vldr_reports(date: str):
    rows = read_json(VLDR_FILE, [])
    if not isinstance(rows, list):
        rows = []
    return [r for r in rows if str(r.get("date")) == date]

@app.post("/api/vldr/{date}")
async def add_vldr_report(date: str, item: Dict[str, Any] = Body(...)):
    rows = read_json(VLDR_FILE, [])
    if not isinstance(rows, list):
        rows = []
    rec = {
        "id": item.get("id") or f"VLDR_{int(time.time() * 1000)}",
        "date": date,
        "createdAt": datetime.datetime.now().strftime("%Y-%m-%d %H:%M IST"),
        "rawText": item.get("rawText", ""),
        "notes": item.get("notes", ""),
        "vendors": item.get("vendors", []),
        "grandTotal": item.get("grandTotal", 0),
        "compactText": item.get("compactText", "")
    }
    rows.insert(0, rec)
    rows = rows[:1000]
    write_json(VLDR_FILE, rows)
    return {"ok": True, "record": rec}

@app.delete("/api/vldr/{date}/{idx}")
async def delete_vldr_report(date: str, idx: int):
    rows = read_json(VLDR_FILE, [])
    if not isinstance(rows, list):
        rows = []
    date_rows = [(pos, row) for pos, row in enumerate(rows) if str(row.get("date")) == date]
    if idx < 0 or idx >= len(date_rows):
        raise HTTPException(status_code=404, detail="VLDR report not found.")
    remove_pos, removed = date_rows[idx]
    rows.pop(remove_pos)
    write_json(VLDR_FILE, rows)
    return {"ok": True, "removed": removed.get("id", idx)}

# --- STATUS ---
@app.get("/api/status/{date}")
async def get_status(date: str):
    db = read_json(STATUS_FILE)
    return db.get(date, {"status": "draft"})


def _draft_section_label(section: str) -> str:
    return {
        "work": "Today's Work",
        "ntwork": "NT Item Work",
        "planning": "Tomorrow's Plan",
        "matrecv": "Material Received",
        "matreq": "Material Required",
        "remarks": "Remarks",
    }.get(str(section or "").strip().lower(), "DPR Update")


def _draft_section_rows(date: str, section: str) -> List[Dict[str, Any]]:
    if section == "work":
        day_data = _carry_forward_planning_to_work(date)
    else:
        day_data = read_json(get_day_path(date), {"entries": {}, "manpower": [], "photos": []})
    entries = day_data.get("entries", {}) if isinstance(day_data, dict) else {}
    rows = entries.get(section, [])
    return rows if isinstance(rows, list) else []


def _draft_row_line(section: str, item: Dict[str, Any]) -> str:
    if not isinstance(item, dict):
        return ""
    section = str(section or "").strip().lower()
    boq = _pvsa_text(item.get("boqNo"))
    desc = _pvsa_text(item.get("desc") or item.get("text") or item.get("remark"))
    unit = _pvsa_text(item.get("unit"))
    building = _pvsa_text(item.get("building"))
    loc = _pvsa_text(item.get("location") or item.get("loc"))
    qty = _pvsa_text(item.get("qty"))
    planned = _pvsa_text(item.get("plannedQty"))
    priority = _pvsa_text(item.get("priority"))
    assigned = _pvsa_text(item.get("assigned"))
    category = _pvsa_text(item.get("category"))
    received_date = _pvsa_text(item.get("receivedDate") or item.get("date"))

    bits: List[str] = []
    if boq:
        bits.append(f"BOQ {boq}")
    if desc:
        bits.append(desc)
    if building:
        bits.append(f"Building: {building}")
    if loc:
        bits.append(f"Location: {loc}")

    if section == "work":
        if planned:
            bits.append(f"Planned: {planned} {unit}".strip())
        if qty:
            bits.append(f"Achieved: {qty} {unit}".strip())
        if assigned:
            bits.append(f"Assigned: {assigned}")
        if priority:
            bits.append(f"Priority: {priority}")
    elif section == "planning":
        if planned:
            bits.append(f"Planned Qty: {planned} {unit}".strip())
        if priority:
            bits.append(f"Priority: {priority}")
        if _pvsa_text(item.get("expectedDate")):
            bits.append(f"Expected: {_pvsa_text(item.get('expectedDate'))}")
    elif section == "matrecv":
        if qty:
            bits.append(f"Received Qty: {qty} {unit}".strip())
        if received_date:
            bits.append(f"Received Date: {received_date}")
    elif section == "matreq":
        if qty:
            bits.append(f"Required Qty: {qty} {unit}".strip())
        if priority:
            bits.append(f"Priority: {priority}")
    elif section == "remarks":
        if category:
            bits.insert(0, f"Category: {category}")
    else:
        if qty:
            bits.append(f"Qty: {qty} {unit}".strip())
    return " | ".join([b for b in bits if b]).strip()


def _draft_message_fallback(date: str, section: str, rows: List[Dict[str, Any]]) -> str:
    label = _draft_section_label(section)
    if not rows:
        return (
            f"{label} - {date}\n\n"
            f"No entries recorded yet for {label.lower()} on {date}."
        )
    lines = [f"{label} - {date}", "", "Draft update:"]
    for idx, row in enumerate(rows[:12], start=1):
        line = _draft_row_line(section, row)
        if line:
            lines.append(f"{idx}. {line}")
    return "\n".join(lines)


@app.get("/api/draft-message/{date}/{section}")
async def get_draft_message(date: str, section: str):
    section = str(section or "").strip().lower()
    rows = _draft_section_rows(date, section)
    label = _draft_section_label(section)
    entry_lines = [line for line in (_draft_row_line(section, row) for row in rows[:20]) if line]
    prompt = (
        "Create a concise professional DPR draft update for APU Bhopal. "
        "Use only the facts provided. Do not invent progress, quantities, delays, vendors, or reasons. "
        "Write plain site language suitable for copy/paste. Keep it short and readable.\n\n"
        f"Date: {date}\n"
        f"Section: {label}\n"
        f"Entry Count: {len(rows)}\n"
        "Entries:\n" + ("\n".join(f"- {line}" for line in entry_lines) if entry_lines else "- No entries recorded")
    )
    draft = (_call_project_manager_ai_sync(prompt) or "").strip()
    if not draft:
        draft = _draft_message_fallback(date, section, rows)
    return {"ok": True, "date": date, "section": section, "count": len(rows), "draft": draft}

@app.post("/api/approve/{date}")
async def approve_date(date: str, update: StatusUpdate):
    db = read_json(STATUS_FILE)
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M") + " IST"
    db[date] = {
        "status": "final",
        "approvedAt": now,
        "approvedBy": update.approvedBy or "Field Officer",
        "finalAt": now
    }
    write_json(STATUS_FILE, db)
    return {"ok": True, "status": db[date]}

# --- VAULT ---
@app.get("/api/vault")
async def get_vault(key: str):
    if key != "MADAN2026": raise HTTPException(status_code=401)
    return read_json(os.path.join(DATA_DIR, "vault.json"), {"notes": "", "importantData": ""})

@app.post("/api/vault")
async def save_vault(data: Dict[str, Any]):
    if data.get("key") != "MADAN2026": raise HTTPException(status_code=401)
    write_json(os.path.join(DATA_DIR, "vault.json"), {"notes": data.get("notes", ""), "importantData": data.get("importantData", "")})
    return {"ok": True}

# --- TECHNICAL UPLOADS ---
@app.get("/api/technical")
async def list_technical_uploads():
    return read_json(TECH_INDEX_FILE, [])


@app.post("/api/technical-upload")
async def upload_technical_file(
    file: UploadFile = File(...),
    category: str = Form("General"),
    title: str = Form(""),
    notes: str = Form(""),
):
    os.makedirs(TECH_DIR, exist_ok=True)
    original = safe_filename(file.filename, "technical_file.bin")
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    stored = safe_filename(f"{stamp}_{original}", "technical_file.bin")
    path = os.path.join(TECH_DIR, stored)
    with open(path, "wb") as f:
        shutil.copyfileobj(file.file, f)
    snippet, extract_status, extract_message = extract_technical_upload_info(path, original)
    db = read_json(TECH_INDEX_FILE, [])
    rec = {
        "id": os.path.splitext(stored)[0],
        "title": title.strip() or original,
        "category": category.strip() or "General",
        "filename": original,
        "storedName": stored,
        "notes": notes.strip(),
        "snippet": snippet,
        "extractStatus": extract_status,
        "extractMessage": extract_message,
        "size": os.path.getsize(path),
        "uploadedAt": datetime.datetime.now().strftime("%Y-%m-%d %H:%M IST"),
        "url": f"/api/technical/{os.path.splitext(stored)[0]}/download",
    }
    db.insert(0, rec)
    write_json(TECH_INDEX_FILE, db)
    return {"ok": True, "record": rec}


@app.get("/api/technical/{item_id}/download")
async def download_technical_file(item_id: str):
    db = read_json(TECH_INDEX_FILE, [])
    rec = next((x for x in db if x.get("id") == item_id), None)
    if not rec:
        raise HTTPException(status_code=404, detail="Technical file not found")
    path = os.path.join(TECH_DIR, safe_filename(rec.get("storedName"), "missing.bin"))
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="Technical file missing on server")
    return FileResponse(path, filename=rec.get("filename") or rec.get("storedName"))


@app.delete("/api/technical/{item_id}")
async def delete_technical_file(item_id: str):
    db = read_json(TECH_INDEX_FILE, [])
    kept = []
    deleted = None
    for rec in db:
        if rec.get("id") == item_id:
            deleted = rec
        else:
            kept.append(rec)
    if not deleted:
        raise HTTPException(status_code=404, detail="Technical file not found")
    path = os.path.join(TECH_DIR, safe_filename(deleted.get("storedName"), "missing.bin"))
    if os.path.exists(path):
        os.remove(path)
    write_json(TECH_INDEX_FILE, kept)
    return {"ok": True}

# --- PHOTOS / FILES ---
@app.get("/api/photos/{date}")
async def get_photos(date: str):
    day_data = read_json(get_day_path(date), {"entries": {}, "manpower": [], "photos": []})
    return day_data.get("photos", [])


@app.post("/api/photo-base64/{date}")
async def save_photo_base64(date: str, payload: Dict[str, Any] = Body(...)):
    filename = safe_filename(payload.get("filename"), f"photo_{int(datetime.datetime.now().timestamp())}.jpg")
    raw = decode_base64_payload(payload.get("base64", ""))
    folder = day_photo_dir(date)
    path = os.path.join(folder, filename)
    with open(path, "wb") as f:
        f.write(raw)

    rel_url = f"/photos/{safe_filename(date, 'date')}/{filename}"
    day_data = read_json(get_day_path(date), {"entries": {}, "manpower": [], "photos": []})
    day_data.setdefault("photos", [])
    day_data["photos"].append({
        "filename": filename,
        "url": rel_url,
        "path": rel_url,
        "caption": str(payload.get("caption") or "Site photo"),
        "source": str(payload.get("source") or "web"),
        "sender": str(payload.get("sender") or "Unknown"),
        "time": datetime.datetime.now().strftime("%I:%M %p"),
    })
    write_json(get_day_path(date), day_data)
    return {"ok": True, "url": rel_url, "count": len(day_data["photos"])}


@app.put("/api/photos/{date}/{idx}")
async def update_photo(date: str, idx: int, payload: Dict[str, Any] = Body(...)):
    day_data = read_json(get_day_path(date), {"entries": {}, "manpower": [], "photos": []})
    photos = day_data.get("photos", [])
    if idx < 0 or idx >= len(photos):
        raise HTTPException(status_code=404, detail="Photo not found")
    photos[idx]["caption"] = str(payload.get("caption", photos[idx].get("caption", "")))
    write_json(get_day_path(date), day_data)
    return {"ok": True}


@app.delete("/api/photos/{date}/{idx}")
async def delete_photo(date: str, idx: int):
    day_data = read_json(get_day_path(date), {"entries": {}, "manpower": [], "photos": []})
    photos = day_data.get("photos", [])
    if idx < 0 or idx >= len(photos):
        raise HTTPException(status_code=404, detail="Photo not found")
    item = photos.pop(idx)
    rel = str(item.get("url") or item.get("path") or "")
    if rel.startswith("/photos/"):
        candidate = os.path.abspath(os.path.join(PHOTOS_DIR, rel.replace("/photos/", "", 1)))
        if candidate.startswith(os.path.abspath(PHOTOS_DIR)) and os.path.exists(candidate):
            os.remove(candidate)
    write_json(get_day_path(date), day_data)
    return {"ok": True}


@app.post("/api/file-base64/{date}")
async def save_file_base64(date: str, payload: Dict[str, Any] = Body(...)):
    filename = safe_filename(payload.get("filename"), f"file_{int(datetime.datetime.now().timestamp())}.bin")
    raw = decode_base64_payload(payload.get("base64", ""))
    folder = day_doc_dir(date)
    path = os.path.join(folder, filename)
    with open(path, "wb") as f:
        f.write(raw)
    day_data = read_json(get_day_path(date), {"entries": {}, "manpower": [], "photos": []})
    day_data.setdefault("documents", [])
    rel_url = f"/data/documents/{safe_filename(date, 'date')}/{filename}"
    day_data["documents"].append({
        "filename": filename,
        "url": rel_url,
        "mimeType": payload.get("mimeType") or mimetypes.guess_type(filename)[0] or "application/octet-stream",
        "source": str(payload.get("source") or "whatsapp"),
        "sender": str(payload.get("sender") or "Unknown"),
        "time": datetime.datetime.now().strftime("%I:%M %p"),
    })
    write_json(get_day_path(date), day_data)
    return {"ok": True, "url": rel_url}


@app.get("/api/daily-summary/{date}")
async def daily_summary(date: str):
    day_data = read_json(get_day_path(date), {"entries": {}, "manpower": [], "photos": []})
    entries = day_data.get("entries", {})
    def lines_for(section: str) -> str:
        rows = entries.get(section, [])
        if not rows:
            return ""
        out = []
        for i, item in enumerate(rows, start=1):
            qty = item.get("qty", "")
            unit = item.get("unit", "")
            loc = item.get("location", "") or item.get("date", "")
            out.append(f"{i}. {item.get('desc','')} {qty} {unit} {loc}".strip())
        return "\n".join(out)
    manpower_rows = day_data.get("manpower", [])
    manpower_total = 0
    for row in manpower_rows:
        if not isinstance(row, dict):
            continue
        for key in ("supervisor", "skilled", "unskilled"):
            try:
                manpower_total += int(row.get(key, 0) or 0)
            except Exception:
                pass
    return {
        "date": date,
        "tomorrowPlanDate": _pvsa_add_days(date, 1),
        "work": lines_for("work"),
        "targets": lines_for("planning"),
        "materialReceived": lines_for("matrecv"),
        "materialRequired": lines_for("matreq"),
        "remarks": lines_for("remarks"),
        "photoCount": len(day_data.get("photos", [])),
        "manpowerTotal": manpower_total,
    }


# --- WHATSAPP QR / STATUS ---
@app.get("/api/whatsapp/qr")
async def get_wa_qr():
    if _whatsapp_hold_mode():
        return {"qr": "", "status": "hold", "detail": "WhatsApp hold - not used", "updatedAt": ""}
    return read_json(WA_STATE_FILE, {"qr": "", "status": "waiting", "updatedAt": ""})


@app.get("/api/whatsapp/status")
async def get_wa_status():
    if _whatsapp_hold_mode():
        return {"qr": "", "status": "hold", "detail": "WhatsApp hold - not used", "updatedAt": ""}
    return read_json(WA_STATE_FILE, {"qr": "", "status": "waiting", "updatedAt": ""})


@app.post("/api/whatsapp/qr")
async def set_wa_qr(payload: Dict[str, Any] = Body(...)):
    state = read_json(WA_STATE_FILE, {"qr": "", "status": "waiting"})
    state["qr"] = str(payload.get("qr", ""))
    state["status"] = "qr"
    state["updatedAt"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    write_json(WA_STATE_FILE, state)
    return {"ok": True}


@app.get("/whatsapp-qr.png")
async def whatsapp_qr_png():
    state = read_json(WA_STATE_FILE, {"qr": "", "status": "waiting"})
    qr_text = str(state.get("qr") or "")
    target = io.BytesIO()
    if qr_text:
        import qrcode
        img = qrcode.make(qr_text)
        img.save(target, format="PNG")
    else:
        from PIL import Image, ImageDraw
        img = Image.new("RGB", (320, 320), "white")
        draw = ImageDraw.Draw(img)
        label = "WhatsApp on hold" if _whatsapp_hold_mode() else "WhatsApp QR not ready"
        draw.text((78, 145), label, fill="black")
        img.save(target, format="PNG")
    target.seek(0)
    return StreamingResponse(
        target,
        media_type="image/png",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )


@app.post("/api/whatsapp/status")
async def set_wa_status(payload: Dict[str, Any] = Body(...)):
    state = read_json(WA_STATE_FILE, {"qr": "", "status": "waiting"})
    state["status"] = str(payload.get("status") or "waiting")
    state["detail"] = str(payload.get("detail") or "")
    if state["status"] == "ready":
        state["qr"] = ""
    state["updatedAt"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    write_json(WA_STATE_FILE, state)
    return {"ok": True}


def _bot_storage_locations(date: Optional[str] = None) -> Dict[str, str]:
    date_key = date or datetime.datetime.now().strftime("%Y-%m-%d")
    return {
        "messageLog": BOT_MESSAGES_FILE,
        "dprDayFile": os.path.join(DAYS_DIR, f"{date_key}.json"),
        "photosFolder": os.path.join(PHOTOS_DIR, date_key),
        "documentsFolder": DOCS_DIR,
        "technicalFolder": TECH_DIR,
        "boqMaster": BOQ_FILE,
        "jmrRecords": JMR_FILE,
        "whatsappState": WA_STATE_FILE,
        "whatsappSession": os.path.join(DATA_DIR, "whatsapp-auth"),
    }


def _recent_photo_messages(limit: int = 80) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    if not os.path.exists(DAYS_DIR):
        return rows
    for fname in sorted(os.listdir(DAYS_DIR), reverse=True):
        if not fname.endswith(".json"):
            continue
        date = fname.replace(".json", "")
        day = read_json(os.path.join(DAYS_DIR, fname), {"photos": []})
        for p in day.get("photos", []):
            source = str(p.get("source") or "").lower()
            if source not in ("telegram", "whatsapp"):
                continue
            rows.append({
                "id": f"photo-{date}-{p.get('filename', '')}",
                "date": date,
                "time": p.get("time", ""),
                "channel": source,
                "sender": p.get("sender", "Unknown"),
                "messageType": "photo",
                "text": p.get("caption", "Site photo"),
                "status": "saved",
                "savedTo": "DPR photos",
                "savedPath": os.path.join(PHOTOS_DIR, date),
                "link": p.get("url", ""),
            })
    return rows[:limit]


@app.post("/api/bot-message")
async def add_bot_message(payload: Dict[str, Any] = Body(...)):
    rows = read_json(BOT_MESSAGES_FILE, [])
    if not isinstance(rows, list):
        rows = []
    now = datetime.datetime.now()
    date = str(payload.get("date") or now.strftime("%Y-%m-%d"))
    row = {
        "id": payload.get("id") or f"msg-{int(time.time() * 1000)}",
        "date": date,
        "time": str(payload.get("time") or now.strftime("%I:%M %p")),
        "channel": str(payload.get("channel") or "unknown").lower(),
        "sender": str(payload.get("sender") or "Unknown"),
        "chatId": str(payload.get("chatId") or ""),
        "messageType": str(payload.get("messageType") or "text"),
        "text": str(payload.get("text") or "")[:4000],
        "command": str(payload.get("command") or ""),
        "status": str(payload.get("status") or "received"),
        "savedTo": str(payload.get("savedTo") or "Bot message log"),
        "savedPath": str(payload.get("savedPath") or BOT_MESSAGES_FILE),
        "link": str(payload.get("link") or ""),
        "detail": str(payload.get("detail") or "")[:1000],
        "createdAt": now.strftime("%Y-%m-%d %H:%M:%S"),
    }
    rows.append(row)
    rows = rows[-1000:]
    write_json(BOT_MESSAGES_FILE, rows)
    return {"ok": True, "id": row["id"], "savedPath": BOT_MESSAGES_FILE}


@app.get("/api/bot-messages")
async def get_bot_messages(limit: int = 200, channel: str = "all", date: Optional[str] = None):
    rows = read_json(BOT_MESSAGES_FILE, [])
    if not isinstance(rows, list):
        rows = []
    rows = rows + _recent_photo_messages(limit=80)
    channel = (channel or "all").lower()
    if channel != "all":
        rows = [r for r in rows if str(r.get("channel", "")).lower() == channel]
    if date:
        rows = [r for r in rows if str(r.get("date", "")) == date]
    rows.sort(key=lambda r: (str(r.get("date", "")), str(r.get("createdAt") or r.get("time") or "")), reverse=True)
    return {
        "items": rows[: max(1, min(limit, 500))],
        "storage": _bot_storage_locations(date),
        "links": {
            "messagesApi": "/api/bot-messages",
            "allDataApi": "/api/all-data",
            "dashboard": "/app.html",
            "photos": "/photos/",
        },
    }


@app.get("/api/bot-control")
async def get_bot_control():
    rows = read_json(BOT_MESSAGES_FILE, [])
    if not isinstance(rows, list):
        rows = []
    rows = rows + _recent_photo_messages(limit=80)
    pm2_rows = _pm2_status()
    if isinstance(pm2_rows, list):
        pm2 = {
            str(row.get("name")): str(row.get("status", "unknown"))
            for row in pm2_rows
            if isinstance(row, dict) and row.get("name")
        }
    elif isinstance(pm2_rows, dict):
        pm2 = pm2_rows
    else:
        pm2 = {}
    vals = _read_env_values()
    wa_state = read_json(WA_STATE_FILE, {"status": "waiting", "updatedAt": ""})
    errors = [
        r for r in rows
        if "error" in str(r.get("status", "")).lower()
        or "error" in str(r.get("messageType", "")).lower()
        or "❌" in str(r.get("text", ""))
    ]
    errors.sort(key=lambda r: (str(r.get("date", "")), str(r.get("createdAt") or r.get("time") or "")), reverse=True)
    return {
        "ok": True,
        "bots": {
            "telegram": {
                "process": pm2.get("apu-telegram", "unknown"),
                "keyConfigured": bool(vals.get("TELEGRAM_BOT_TOKEN")),
                "lastMessage": next((r for r in rows if str(r.get("channel", "")).lower() == "telegram"), None),
            },
            "whatsapp": {
                "process": pm2.get("apu-whatsapp", "unknown"),
                "status": wa_state.get("status", "waiting"),
                "updatedAt": wa_state.get("updatedAt", ""),
                "sessionPath": os.path.join(DATA_DIR, "whatsapp-auth"),
                "lastMessage": next((r for r in rows if str(r.get("channel", "")).lower() == "whatsapp"), None),
            },
        },
        "keys": {
            "TELEGRAM_BOT_TOKEN": bool(vals.get("TELEGRAM_BOT_TOKEN")),
            "GEMINI_KEY": bool(vals.get("GEMINI_KEY") or vals.get("GEMINI_API_KEY")),
            "OPENROUTER_API_KEY": bool(vals.get("OPENROUTER_API_KEY")),
            "GROQ_KEY": bool(vals.get("GROQ_KEY") or vals.get("GROQ_API_KEY")),
            "CHUTES_API_KEY": bool(vals.get("CHUTES_API_KEY") or vals.get("CHORS_API_KEY")),
            "OPENAI_API_KEY": bool(vals.get("OPENAI_API_KEY")),
            "HF_TOKEN": bool(vals.get("HF_TOKEN")),
        },
        "aiTeam": [
            {
                "role": "Project Manager",
                "command": "Plain message or PM question",
                "provider": "Gemini primary, ChatGPT/OpenAI and OpenRouter fallback",
                "status": "ready" if (vals.get("GEMINI_KEY") or vals.get("GEMINI_API_KEY") or vals.get("OPENAI_API_KEY") or vals.get("OPENROUTER_API_KEY")) else "missing key",
                "where": "Telegram Project Manager replies",
            },
            {
                "role": "Electrical Engineer",
                "command": "Work message or EE question",
                "provider": "Hugging Face DeepSeek primary, ChatGPT/OpenAI and OpenRouter fallback",
                "status": "ready" if (vals.get("HF_TOKEN") or vals.get("OPENAI_API_KEY") or vals.get("OPENROUTER_API_KEY")) else "missing key",
                "where": "Telegram technical work replies",
            },
            {
                "role": "Project Director",
                "command": "Plain message or PD question",
                "provider": "Groq primary, Chutes/ChatGPT/OpenRouter fallback",
                "status": "ready" if (vals.get("OPENROUTER_API_KEY") or vals.get("OPENAI_API_KEY") or vals.get("GEMINI_KEY") or vals.get("GROQ_KEY") or vals.get("GROQ_API_KEY") or vals.get("CHUTES_API_KEY") or vals.get("CHORS_API_KEY")) else "missing key",
                "where": "Telegram leader brain and daily reports",
            },
        ],
        "counts": {
            "total": len(rows),
            "telegram": len([r for r in rows if str(r.get("channel", "")).lower() == "telegram"]),
            "whatsapp": len([r for r in rows if str(r.get("channel", "")).lower() == "whatsapp"]),
            "saved": len([r for r in rows if str(r.get("status", "")).lower() == "saved"]),
            "errors": len(errors),
        },
        "recentErrors": errors[:25],
        "quickCommands": [
            {"key": "D", "meaning": "DPR report"},
            {"key": "S", "meaning": "today status"},
            {"key": "A desc|unit|qty|location", "meaning": "add NT item work"},
            {"key": "B boq|desc|unit|qty|location", "meaning": "add BOQ/billing work"},
            {"key": "P desc|unit|qty", "meaning": "tomorrow plan"},
            {"key": "R note", "meaning": "remark/advisory"},
            {"key": "M vendor|sup|skilled|unskilled", "meaning": "manpower"},
            {"key": "PM question", "meaning": "Project Manager bot"},
            {"key": "EE question", "meaning": "Electrical Engineer bot"},
            {"key": "H", "meaning": "help"},
        ],
    }


def _system_master_ok(master_key: str):
    expected = os.getenv("SYSTEM_MASTER_PASSWORD") or os.getenv("REPAIR_SECRET") or REPAIR_SECRET
    if not master_key or master_key != expected:
        raise HTTPException(status_code=401, detail="Invalid System Master login.")


def _env_unquote(value: str) -> str:
    value = str(value or "").strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        value = value[1:-1]
    return value.replace('\\"', '"').replace("\\'", "'")


def _read_env_values() -> Dict[str, str]:
    vals: Dict[str, str] = {}
    if os.path.exists(ENV_FILE):
        with open(ENV_FILE, "r", encoding="utf-8") as f:
            for line in f:
                raw = line.strip()
                if not raw or raw.startswith("#") or "=" not in raw:
                    continue
                key, val = raw.split("=", 1)
                key = key.strip()
                if re.match(r"^[A-Z0-9_]{2,80}$", key):
                    vals[key] = _env_unquote(val)
    for spec in SYSTEM_KEY_SPECS:
        key = spec["env"]
        if os.getenv(key):
            vals[key] = os.getenv(key, "")
    return vals


def _mask_value(value: str) -> str:
    if not value:
        return "NOT SET"
    value = str(value)
    if len(value) <= 8:
        return "*" * len(value)
    return value[:4] + "..." + value[-4:]


_API_STATUS_CACHE = {"time": 0, "data": {}}


def _effective_env_value(vals: Dict[str, str], key: str) -> str:
    aliases = {
        "GEMINI_KEY": ["GEMINI_KEY", "GEMINI_API_KEY"],
        "GROQ_API_KEY": ["GROQ_API_KEY", "GROQ_KEY"],
        "CHUTES_API_KEY": ["CHUTES_API_KEY", "CHORS_API_KEY"],
    }
    for candidate in aliases.get(key, [key]):
        value = vals.get(candidate) or os.getenv(candidate, "")
        if value:
            return value
    return vals.get(key, "")


def _post_json_status(name: str, url: str, headers: Dict[str, str], payload: Dict[str, Any], timeout: int = 10) -> Dict[str, str]:
    try:
        if requests:
            res = requests.post(url, headers=headers, json=payload, timeout=timeout)
            ok = 200 <= int(res.status_code) < 300
            detail = f"HTTP {res.status_code}" if ok else f"HTTP {res.status_code} {res.text[:120]}"
            return {"status": "working" if ok else "failed", "detail": detail}
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={**headers, "User-Agent": "APU-DPR-System-Master/1.0"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as res:
            ok = 200 <= int(res.status) < 300
            return {"status": "working" if ok else "failed", "detail": f"HTTP {res.status}"}
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read().decode("utf-8", "ignore")[:120]
        except Exception:
            body = ""
        return {"status": "failed", "detail": f"HTTP {exc.code} {body}"}
    except Exception as exc:
        return {"status": "failed", "detail": str(exc)[:120]}


def _live_api_status(vals: Dict[str, str]) -> Dict[str, Dict[str, str]]:
    now = time.time()
    if now - float(_API_STATUS_CACHE.get("time") or 0) < 60:
        return dict(_API_STATUS_CACHE.get("data") or {})
    out: Dict[str, Dict[str, str]] = {}
    gemini_key = _effective_env_value(vals, "GEMINI_KEY")
    groq_key = _effective_env_value(vals, "GROQ_API_KEY")
    chutes_key = _effective_env_value(vals, "CHUTES_API_KEY")
    openrouter_key = _effective_env_value(vals, "OPENROUTER_API_KEY")
    hf_token = _effective_env_value(vals, "HF_TOKEN")
    openai_key = _effective_env_value(vals, "OPENAI_API_KEY")
    if gemini_key:
        out["GEMINI_KEY"] = _post_json_status(
            "Gemini",
            f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={gemini_key}",
            {"Content-Type": "application/json"},
            {"contents": [{"parts": [{"text": "Reply only OK"}]}]},
        )
    if groq_key:
        out["GROQ_API_KEY"] = _post_json_status(
            "Groq",
            "https://api.groq.com/openai/v1/chat/completions",
            {"Authorization": f"Bearer {groq_key}", "Content-Type": "application/json"},
            {"model": os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"), "messages": [{"role": "user", "content": "Reply only OK"}], "max_tokens": 8},
        )
    if chutes_key:
        out["CHUTES_API_KEY"] = _post_json_status(
            "Chutes",
            "https://llm.chutes.ai/v1/chat/completions",
            {"Authorization": f"Bearer {chutes_key}", "Content-Type": "application/json"},
            {"model": vals.get("CHUTES_MODEL") or "zai-org/GLM-4.7-TEE", "messages": [{"role": "user", "content": "Reply only OK"}], "max_tokens": 8},
            timeout=14,
        )
    if openai_key:
        out["OPENAI_API_KEY"] = _post_json_status(
            "OpenAI",
            "https://api.openai.com/v1/chat/completions",
            {"Authorization": f"Bearer {openai_key}", "Content-Type": "application/json"},
            {"model": vals.get("OPENAI_MODEL") or "gpt-4o-mini", "messages": [{"role": "user", "content": "Reply only OK"}], "max_tokens": 8},
            timeout=14,
        )
    if openrouter_key:
        out["OPENROUTER_API_KEY"] = _post_json_status(
            "OpenRouter",
            "https://openrouter.ai/api/v1/chat/completions",
            {
                "Authorization": f"Bearer {openrouter_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": vals.get("OPENROUTER_SITE_URL") or os.getenv("SERVER_URL", "http://80.225.193.121:3000"),
                "X-OpenRouter-Title": vals.get("OPENROUTER_SITE_NAME") or "APU DPR",
            },
            {"model": vals.get("OPENROUTER_MODEL") or "mistralai/mistral-medium-3-5", "messages": [{"role": "user", "content": "Reply only OK"}], "max_tokens": 8},
        )
    if hf_token:
        out["HF_TOKEN"] = _post_json_status(
            "Hugging Face",
            "https://router.huggingface.co/v1/chat/completions",
            {"Authorization": f"Bearer {hf_token}", "Content-Type": "application/json"},
            {"model": "deepseek-ai/DeepSeek-V4-Pro:novita", "messages": [{"role": "user", "content": "Reply only OK"}], "max_tokens": 8},
            timeout=14,
        )
    out["TELEGRAM_BOT_TOKEN"] = {"status": "working" if _effective_env_value(vals, "TELEGRAM_BOT_TOKEN") else "missing", "detail": "Telegram bot token configured"}
    out["OPENROUTER_MODEL"] = {"status": "config", "detail": vals.get("OPENROUTER_MODEL") or "default"}
    out["CHUTES_MODEL"] = {"status": "config", "detail": vals.get("CHUTES_MODEL") or "zai-org/GLM-4.7-TEE"}
    out["OPENAI_MODEL"] = {"status": "config", "detail": vals.get("OPENAI_MODEL") or "gpt-4o-mini"}
    out["SERVER_URL"] = {"status": "config", "detail": vals.get("SERVER_URL") or "default"}
    out["MS_GRAPH_CLIENT_ID"] = {"status": "configured" if _effective_env_value(vals, "MS_GRAPH_CLIENT_ID") else "missing", "detail": "Outlook email todo/draft + Microsoft To Do connector"}
    out["MS_GRAPH_TENANT_ID"] = {"status": "config", "detail": vals.get("MS_GRAPH_TENANT_ID") or "common"}
    out["MS_GRAPH_USER_EMAIL"] = {"status": "configured" if _effective_env_value(vals, "MS_GRAPH_USER_EMAIL") else "optional", "detail": vals.get("MS_GRAPH_USER_EMAIL") or "company Outlook login hint"}
    out["MS_GRAPH_CLIENT_SECRET"] = {"status": "optional" if _effective_env_value(vals, "MS_GRAPH_CLIENT_SECRET") else "not required", "detail": "Only needed for confidential Microsoft app setup"}
    out["GMAIL_BRIDGE_EMAIL"] = {"status": "configured" if _effective_env_value(vals, "GMAIL_BRIDGE_EMAIL") else "default", "detail": vals.get("GMAIL_BRIDGE_EMAIL") or "apu.bhopal15@gmail.com"}
    out["EMAIL_CAPTURE_TOKEN"] = {"status": "configured" if _effective_env_value(vals, "EMAIL_CAPTURE_TOKEN") else "missing", "detail": "Gmail Apps Script bridge token for automatic email capture"}
    out["SYSTEM_MASTER_PASSWORD"] = {"status": "secure", "detail": "Login password configured"}
    _API_STATUS_CACHE["time"] = now
    _API_STATUS_CACHE["data"] = out
    return out


def _quote_env_value(value: str) -> str:
    value = str(value or "")
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _write_env_value(key: str, value: str):
    if not re.match(r"^[A-Z0-9_]{2,80}$", key or ""):
        raise HTTPException(status_code=400, detail="Invalid environment key name.")
    lines: List[str] = []
    if os.path.exists(ENV_FILE):
        with open(ENV_FILE, "r", encoding="utf-8") as f:
            lines = f.read().splitlines()
    found = False
    out: List[str] = []
    prefix = key + "="
    for line in lines:
        if line.strip().startswith(prefix):
            out.append(prefix + _quote_env_value(value))
            found = True
        else:
            out.append(line)
    if not found:
        if out and out[-1].strip():
            out.append("")
        out.append(prefix + _quote_env_value(value))
    with open(ENV_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(out).rstrip() + "\n")
    os.environ[key] = value
    load_dotenv(ENV_FILE, override=True)


def _system_key_rows() -> List[Dict[str, Any]]:
    vals = _read_env_values()
    live = _live_api_status(vals)
    known = {s["env"] for s in SYSTEM_KEY_SPECS}
    rows = []
    for spec in SYSTEM_KEY_SPECS:
        value = _effective_env_value(vals, spec["env"])
        live_row = live.get(spec["env"], {})
        row = dict(spec)
        row.update({
            "configured": bool(value),
            "masked": _mask_value(value),
            "length": len(value or ""),
            "liveStatus": live_row.get("status") or ("set" if value else "missing"),
            "liveDetail": live_row.get("detail") or "",
        })
        rows.append(row)
    sensitive_re = re.compile(r"(API_KEY|TOKEN|SECRET|WEBHOOK|PASSWORD|KEY|URL)$")
    for key in sorted(vals.keys()):
        if key in known or key in HIDDEN_COMPACT_KEYS or not sensitive_re.search(key):
            continue
        value = vals.get(key, "")
        rows.append({
            "env": key,
            "label": key.replace("_", " ").title(),
            "group": "Custom",
            "restart": [],
            "usage": "Custom project environment key.",
            "configured": bool(value),
            "masked": _mask_value(value),
            "length": len(value or ""),
            "custom": True,
            "liveStatus": "custom",
            "liveDetail": "Custom key saved. Use restart if its service needs it.",
        })
    return rows


@app.post("/api/system-keys/list")
async def list_system_keys(payload: Dict[str, Any] = Body(...)):
    _system_master_ok(str(payload.get("masterKey") or ""))
    return {
        "ok": True,
        "keys": _system_key_rows(),
        "envFile": ENV_FILE,
        "note": "Values are masked. Paste a new value to change a key.",
    }


@app.post("/api/system-keys/save")
async def save_system_key(payload: Dict[str, Any] = Body(...)):
    _system_master_ok(str(payload.get("masterKey") or ""))
    key = str(payload.get("env") or "").strip().upper()
    value = str(payload.get("value") or "")
    if not value and not payload.get("clear"):
        raise HTTPException(status_code=400, detail="Paste a new value or use clear.")
    allowed = {s["env"] for s in SYSTEM_KEY_SPECS}
    if key not in allowed and not re.match(r"^[A-Z0-9_]{2,80}$", key):
        raise HTTPException(status_code=400, detail="Invalid key name.")
    _write_env_value(key, "" if payload.get("clear") else value)
    return {"ok": True, "env": key, "masked": _mask_value(os.getenv(key, "")), "envFile": ENV_FILE}


@app.post("/api/system-keys/restart")
async def restart_system_key_services(payload: Dict[str, Any] = Body(...)):
    _system_master_ok(str(payload.get("masterKey") or ""))
    requested = payload.get("services") or ["apu-server", "apu-telegram"]
    allowed = {"apu-server", "apu-whatsapp", "apu-telegram"}
    services = [s for s in requested if s in allowed]
    skipped = []
    if _whatsapp_hold_mode() and "apu-whatsapp" in services:
        services = [s for s in services if s != "apu-whatsapp"]
        skipped.append("apu-whatsapp")
    if not services:
        if skipped:
            return {"ok": True, "services": [], "skipped": skipped, "note": "WhatsApp is on hold and not used."}
        raise HTTPException(status_code=400, detail="No valid service selected.")
    try:
        out = subprocess.check_output(["pm2", "restart", *services, "--update-env"], timeout=30).decode("utf-8", "ignore")
        return {"ok": True, "services": services, "skipped": skipped, "output": out[-1000:]}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Restart failed: {exc}")


def _email_public_status() -> Dict[str, Any]:
    if EMAIL_FEATURE_DISABLED:
        return {
            "ok": True,
            "configured": False,
            "disabled": True,
            "noSend": True,
            "todoWrite": False,
            "fallbackReady": False,
            "captureCount": 0,
            "statusText": EMAIL_DISABLED_DETAIL,
            "detail": EMAIL_DISABLED_DETAIL,
        }
    vals = _read_env_values()
    local_count = len(load_local_email_captures(200))
    gmail_bridge_email = _effective_env_value(vals, "GMAIL_BRIDGE_EMAIL") or "apu.bhopal15@gmail.com"
    gmail_bridge_ready = bool(_email_capture_expected_token())
    try:
        mail = MicrosoftGraphMail()
        token = mail._load_token()
        token_present = bool(token.get("refresh_token") or token.get("access_token"))
        return {
            "ok": True,
            "configured": True,
            "tokenPresent": token_present,
            "loginReady": bool(mail.client_id),
            "tenantId": mail.tenant_id,
            "userEmail": mail.user_email or vals.get("MS_GRAPH_USER_EMAIL", ""),
            "noSend": True,
            "todoWrite": True,
            "fallbackReady": True,
            "gmailBridgeReady": gmail_bridge_ready,
            "gmailBridgeEmail": gmail_bridge_email,
            "captureCount": local_count,
            "statusText": email_status_text(),
        }
    except EmailNotConfigured:
        return {
            "ok": True,
            "configured": False,
            "tokenPresent": False,
            "loginReady": False,
            "tenantId": vals.get("MS_GRAPH_TENANT_ID") or "common",
            "userEmail": vals.get("MS_GRAPH_USER_EMAIL", ""),
            "noSend": True,
            "todoWrite": False,
            "fallbackReady": True,
            "gmailBridgeReady": gmail_bridge_ready,
            "gmailBridgeEmail": gmail_bridge_email,
            "captureCount": local_count,
            "mode": "local_capture",
            "statusText": (
                "*Email Assistant: Gmail Bridge Mode*\n\n"
                f"Forward Outlook mail to `{gmail_bridge_email}`. Gmail Apps Script pushes it to the dashboard. "
                "Manual paste/Telegram `EMAIL CAPTURE` also works."
            ),
            "detail": f"Gmail bridge dashboard is active for {gmail_bridge_email}.",
        }


def _call_project_manager_ai_sync(prompt: str) -> Optional[str]:
    vals = _read_env_values()
    gemini_key = _effective_env_value(vals, "GEMINI_KEY")
    openrouter_key = _effective_env_value(vals, "OPENROUTER_API_KEY")
    groq_key = _effective_env_value(vals, "GROQ_API_KEY")
    system = (
        "You are the Project Manager for APU Bhopal MEP site. "
        "Draft concise, professional email replies. Do not claim work is complete unless stated. "
        "Mention responsibility, required support, and target confirmation where useful."
    )
    try:
        if gemini_key and requests:
            res = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={gemini_key}",
                json={"contents": [{"parts": [{"text": system + "\n\n" + prompt}]}]},
                timeout=25,
            )
            if res.status_code == 200:
                return res.json()["candidates"][0]["content"]["parts"][0]["text"]
    except Exception as exc:
        logger.warning("Email draft Gemini attempt failed: %s", exc)
    try:
        if openrouter_key and requests:
            res = requests.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {openrouter_key}",
                    "Content-Type": "application/json",
                    "HTTP-Referer": vals.get("OPENROUTER_SITE_URL") or os.getenv("SERVER_URL", "http://80.225.193.121:3000"),
                    "X-OpenRouter-Title": vals.get("OPENROUTER_SITE_NAME") or "APU DPR",
                },
                json={
                    "model": vals.get("OPENROUTER_MODEL") or "mistralai/mistral-medium-3-5",
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                    "max_tokens": 500,
                },
                timeout=25,
            )
            if res.status_code == 200:
                return res.json()["choices"][0]["message"]["content"]
    except Exception as exc:
        logger.warning("Email draft OpenRouter attempt failed: %s", exc)
    try:
        if groq_key and requests:
            res = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {groq_key}", "Content-Type": "application/json"},
                json={
                    "model": os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                    "max_tokens": 500,
                },
                timeout=25,
            )
            if res.status_code == 200:
                return res.json()["choices"][0]["message"]["content"]
    except Exception as exc:
        logger.warning("Email draft Groq attempt failed: %s", exc)
    return None


@app.get("/api/email/status")
async def email_dashboard_status():
    return _email_public_status()


@app.get("/api/email/dashboard")
async def email_dashboard(top: int = 30, unreadOnly: bool = False):
    if EMAIL_FEATURE_DISABLED:
        return {**_email_public_status(), "summary": {"total": 0, "urgentCount": 0, "draftRequiredCount": 0, "items": []}}
    status = _email_public_status()
    if not status.get("configured"):
        messages = load_local_email_captures(top)
        return {**status, "summary": build_dashboard_summary(messages)}
    try:
        mail = MicrosoftGraphMail()
        messages = await mail.recent_messages(top=top, unread_only=unreadOnly, since_days=3)
        return {**status, "ok": True, "summary": build_dashboard_summary(messages)}
    except EmailAuthRequired as exc:
        messages = load_local_email_captures(top)
        return {**status, "ok": True, "authRequired": True, "mode": "local_capture", "detail": str(exc), "summary": build_dashboard_summary(messages)}
    except EmailAssistantError as exc:
        messages = load_local_email_captures(top)
        return {**status, "ok": True, "mode": "local_capture", "detail": str(exc), "summary": build_dashboard_summary(messages)}
    except Exception as exc:
        logger.warning("Email dashboard failed: %s", exc)
        messages = load_local_email_captures(top)
        return {**status, "ok": True, "mode": "local_capture", "detail": str(exc), "summary": build_dashboard_summary(messages)}


def _local_email_message_by_index(payload: Dict[str, Any]) -> Dict[str, Any]:
    messages = load_local_email_captures(50)
    index = max(1, int(payload.get("index") or 1))
    if index > len(messages):
        raise HTTPException(status_code=404, detail="Local email number not found. Paste email first with EMAIL CAPTURE.")
    return messages[index - 1]


def _local_email_draft_response(payload: Dict[str, Any], reason: str = "") -> Dict[str, Any]:
    message = _local_email_message_by_index(payload)
    instruction = str(payload.get("instruction") or "").strip()
    prompt = draft_prompt_from_message(message, instruction)
    draft_text = _call_project_manager_ai_sync(prompt) or fallback_reply_text(message, instruction)
    return {
        "ok": True,
        "noSend": True,
        "localDraft": True,
        "message": "Local draft text created. Outlook draft was not created because Microsoft Graph is not connected.",
        "detail": reason,
        "draftText": draft_text,
        "subject": message.get("subject") or "",
        "from": message.get("from") or {},
    }


def _email_capture_expected_token() -> str:
    vals = _read_env_values()
    return _effective_env_value(vals, "EMAIL_CAPTURE_TOKEN") or os.getenv("EMAIL_CAPTURE_TOKEN", "").strip()


def _payload_to_email_text(payload: Dict[str, Any]) -> str:
    direct = str(payload.get("text") or "").strip()
    if direct:
        return direct
    parts = [
        f"From: {payload.get('from') or payload.get('sender') or ''}".strip(),
        f"Subject: {payload.get('subject') or ''}".strip(),
        f"Date: {payload.get('date') or payload.get('receivedDateTime') or ''}".strip(),
        "",
        str(payload.get("body") or payload.get("preview") or "").strip(),
    ]
    return "\n".join(p for p in parts if p or p == "")


@app.post("/api/email/draft")
async def email_dashboard_create_draft(payload: Dict[str, Any] = Body(...)):
    if EMAIL_FEATURE_DISABLED:
        raise HTTPException(status_code=403, detail=EMAIL_DISABLED_DETAIL)
    try:
        mail = MicrosoftGraphMail()
        messages = await mail.recent_messages(top=35, unread_only=False, since_days=3)
        index = max(1, int(payload.get("index") or 1))
        if index > len(messages):
            raise HTTPException(status_code=404, detail="Email number not found. Refresh email dashboard first.")
        message = messages[index - 1]
        instruction = str(payload.get("instruction") or "").strip()
        prompt = draft_prompt_from_message(message, instruction)
        draft_text = _call_project_manager_ai_sync(prompt) or fallback_reply_text(message, instruction)
        draft = await mail.create_reply_draft(str(message.get("id") or ""), draft_text, message)
        return {
            "ok": True,
            "noSend": True,
            "message": "Draft created only. Email was not sent.",
            "draftId": draft.get("id") or "",
            "webLink": draft.get("webLink") or "",
            "subject": message.get("subject") or "",
        }
    except EmailNotConfigured:
        return _local_email_draft_response(payload, "MS_GRAPH_CLIENT_ID is missing. Local draft mode used.")
    except EmailAuthRequired as exc:
        return _local_email_draft_response(payload, str(exc))
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("Email draft API failed: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/email/todo-create")
async def email_dashboard_create_todo(payload: Dict[str, Any] = Body({})):
    if EMAIL_FEATURE_DISABLED:
        raise HTTPException(status_code=403, detail=EMAIL_DISABLED_DETAIL)
    try:
        mail = MicrosoftGraphMail()
        top = max(5, min(int(payload.get("top") or 35), 50))
        max_tasks = max(1, min(int(payload.get("maxTasks") or 10), 20))
        messages = await mail.recent_messages(top=top, unread_only=False, since_days=3)
        result = await mail.create_email_todo_tasks(messages, max_tasks=max_tasks)
        return {
            "ok": True,
            "noSend": True,
            "todoWrite": True,
            "message": "Microsoft To Do tasks created. Email was not sent.",
            **result,
        }
    except EmailNotConfigured:
        messages = load_local_email_captures(max(5, min(int(payload.get("top") or 35), 50)))
        result = save_local_email_todos(messages, max_tasks=max(1, min(int(payload.get("maxTasks") or 10), 20)))
        return {
            "ok": True,
            "noSend": True,
            "todoWrite": False,
            "localTodo": True,
            "message": "Local dashboard To Do saved. Microsoft To Do was not updated because Graph is not connected.",
            **result,
        }
    except EmailAuthRequired as exc:
        messages = load_local_email_captures(max(5, min(int(payload.get("top") or 35), 50)))
        result = save_local_email_todos(messages, max_tasks=max(1, min(int(payload.get("maxTasks") or 10), 20)))
        return {
            "ok": True,
            "noSend": True,
            "todoWrite": False,
            "localTodo": True,
            "message": f"Local dashboard To Do saved. Microsoft login required: {exc}",
            **result,
        }
    except Exception as exc:
        logger.warning("Email To Do create API failed: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/email/capture")
async def email_dashboard_capture(payload: Dict[str, Any] = Body(...)):
    if EMAIL_FEATURE_DISABLED:
        raise HTTPException(status_code=403, detail=EMAIL_DISABLED_DETAIL)
    raw_text = str(payload.get("text") or "").strip()
    if not raw_text:
        raise HTTPException(status_code=400, detail="Email text is required.")
    try:
        message = add_local_email_capture(
            raw_text,
            source=str(payload.get("source") or "dashboard"),
            meta={"fromDashboard": True},
        )
        messages = load_local_email_captures(50)
        return {
            "ok": True,
            "message": "Email captured to dashboard local todo.",
            "captured": {
                "id": message.get("id"),
                "subject": message.get("subject"),
                "from": message.get("from"),
            },
            "summary": build_dashboard_summary(messages),
        }
    except Exception as exc:
        logger.warning("Local email capture failed: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/email/gmail-capture")
async def email_gmail_bridge_capture(
    payload: Dict[str, Any] = Body(...),
    x_email_capture_token: Optional[str] = Header(default=None),
):
    if EMAIL_FEATURE_DISABLED:
        raise HTTPException(status_code=403, detail=EMAIL_DISABLED_DETAIL)
    expected = _email_capture_expected_token()
    if not expected:
        raise HTTPException(status_code=503, detail="EMAIL_CAPTURE_TOKEN is not configured on server.")
    provided = str(payload.get("token") or x_email_capture_token or "").strip()
    if provided != expected:
        raise HTTPException(status_code=401, detail="Invalid email capture token.")
    raw_text = _payload_to_email_text(payload).strip()
    if not raw_text:
        raise HTTPException(status_code=400, detail="Email text/body is required.")
    try:
        message = add_local_email_capture(
            raw_text,
            source="gmail-apps-script",
            meta={
                "gmailMessageId": str(payload.get("messageId") or ""),
                "gmailThreadId": str(payload.get("threadId") or ""),
                "forwardedFromOutlook": True,
            },
        )
        messages = load_local_email_captures(50)
        summary = build_dashboard_summary(messages)
        return {
            "ok": True,
            "message": "Gmail bridge email captured to dashboard.",
            "captured": {
                "id": message.get("id"),
                "subject": message.get("subject"),
                "from": message.get("from"),
            },
            "summary": {
                "total": summary.get("total", 0),
                "urgentCount": summary.get("urgentCount", 0),
                "draftRequiredCount": summary.get("draftRequiredCount", 0),
            },
        }
    except Exception as exc:
        logger.warning("Gmail bridge email capture failed: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc))

# --- REMOTE REPAIR ---
@app.get("/api/remote-repair")
async def remote_repair(key: str):
    if key != "MADAN2026":
        raise HTTPException(status_code=401, detail="Invalid Key")
    
    # In a real scenario, this would restart the PM2 process
    # os.system("pm2 restart all")
    return {"ok": True, "message": "Remote restart triggered! Server will reboot shortly."}

# --- BULK DATA SYNC ---
@app.get("/api/all-data")
async def get_all_data():
    all_days = {}
    if os.path.exists(DAYS_DIR):
        for f in os.listdir(DAYS_DIR):
            if f.endswith(".json"):
                date_str = f.replace(".json", "")
                all_days[date_str] = read_json(get_day_path(date_str))
    
    boq = read_json(BOQ_FILE)
    return {"days": all_days, "boq": boq}

@app.post("/api/sync-all")
async def sync_all_data(data: Dict[str, Any] = Body(...)):
    days = data.get("days", {})
    boq = data.get("boq", {})
    
    for date_str, day_data in days.items():
        write_json(get_day_path(date_str), day_data)
    
    if boq:
        write_json(BOQ_FILE, boq)
        
    return {"success": True, "count": len(days)}

# --- BOQ TEMPLATES ---
@app.get("/api/boq-templates")
async def get_templates():
    return WORK_SEQUENCES


def _compact_boq_natural_key(value: str):
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", value)]


def _compact_boq_catalog():
    db = read_json(BOQ_FILE, {})
    rows = db.values() if isinstance(db, dict) else db if isinstance(db, list) else []
    catalog = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        raw = row.get("srNo") or row.get("boqNo") or row.get("id") or ""
        boq_no = str(raw).strip()
        upper = boq_no.upper()
        if not boq_no or len(boq_no) > 32:
            continue
        if upper in {"QTY", "BOQ NO", "BOQ NO.", "SR", "SR.", "SR NO", "SR. NO."}:
            continue
        if "|" in boq_no or len(boq_no.split()) > 3:
            continue
        if not re.search(r"\d", boq_no):
            continue
        entry = catalog.setdefault(
            upper,
            {
                "boqNo": boq_no,
                "desc": "",
                "building": "",
                "unit": "",
                "section": "",
            },
        )
        if not entry["desc"]:
            entry["desc"] = str(row.get("desc") or row.get("description") or "").strip()
        if not entry["building"]:
            entry["building"] = str(row.get("building") or row.get("block") or row.get("location") or "").strip()
        if not entry["unit"]:
            entry["unit"] = str(row.get("unit") or row.get("uom") or "").strip()
        if not entry["section"]:
            entry["section"] = str(row.get("section") or row.get("category") or row.get("service") or "").strip()
    items = sorted(catalog.values(), key=lambda item: _compact_boq_natural_key(item["boqNo"]))
    return items


def _build_compact_boq_register_bytes(
    project_name: str = "APU BHOPAL",
    package_name: str = "",
    block_area: str = "",
    prepared_by: str = "",
    civil_package_incharge: str = "",
    mep_incharge: str = "",
) -> bytes:
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = Workbook()
    ws = wb.active
    ws.title = "BOQ Register"
    ws.sheet_view.showGridLines = False
    ws.freeze_panes = "A11"
    catalog = _compact_boq_catalog()
    boq_values = [item["boqNo"] for item in catalog]

    ws.column_dimensions["A"].width = 12
    ws.column_dimensions["B"].width = 16
    ws.column_dimensions["C"].width = 34
    ws.column_dimensions["D"].width = 34
    ws.column_dimensions["E"].width = 22

    for idx in range(1, 10):
        ws.row_dimensions[idx].height = 26
    ws.row_dimensions[10].height = 30
    for idx in range(11, 43):
        ws.row_dimensions[idx].height = 24
    ws.row_dimensions[43].height = 28
    ws.row_dimensions[44].height = 24

    for merged in ("A1:E1", "A2:E2", "A3:E3", "A4:E4", "A5:E5", "A6:E6", "A7:E7", "A8:E8", "A9:E9"):
        ws.merge_cells(merged)

    orange_fill = PatternFill("solid", fgColor="C55A11")
    beige_fill = PatternFill("solid", fgColor="FFF2CC")
    yellow_fill = PatternFill("solid", fgColor="FFD966")
    blue_fill = PatternFill("solid", fgColor="D9E2F3")
    note_fill = PatternFill("solid", fgColor="FCE4D6")
    white_fill = PatternFill("solid", fgColor="FFFFFF")

    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    left = Alignment(horizontal="left", vertical="center", wrap_text=True)
    thin = Side(style="thin", color="000000")
    black_border = Border(left=thin, right=thin, top=thin, bottom=thin)

    def style_range(cell_range: str, fill=None, font=None, alignment=None):
        for row in ws[cell_range]:
            for cell in row:
                if fill is not None:
                    cell.fill = fill
                if font is not None:
                    cell.font = font
                if alignment is not None:
                    cell.alignment = alignment
                cell.border = black_border

    project_title = (project_name or "APU BHOPAL").strip().upper()
    package_line = (package_name or "").strip().upper()
    block_line = (block_area or "").strip().upper()
    prepared_line = (prepared_by or "").strip().upper()
    civil_line = (civil_package_incharge or "").strip().upper()
    mep_line = (mep_incharge or "").strip().upper()

    ws["A1"] = "SHAPOORJI PALLONJI AND COMPANY PRIVATE LIMITED"
    ws["A2"] = project_title
    ws["A3"] = "BOQ WISE DEPENDENCY AS ON __________________"
    ws["A4"] = f"PACKAGE NAME - {package_line}" if package_line else "PACKAGE NAME - ___________________________________________"
    ws["A5"] = f"BLOCK / AREA - {block_line}" if block_line else "BLOCK / AREA - ______________________________________________"
    ws["A6"] = f"PREPARED BY - {prepared_line}" if prepared_line else "PREPARED BY - ______________________________________________"
    ws["A7"] = f"CIVIL PACKAGE INCHARGE - {civil_line}" if civil_line else "CIVIL PACKAGE INCHARGE - ______________________________________________"
    ws["A8"] = f"MEP INCHARGE - {mep_line}" if mep_line else "MEP INCHARGE - ______________________________________________"
    ws["A9"] = "BUILDING / BOQ WISE DEPENDENCY REGISTER"

    style_range("A1:E2", fill=orange_fill, font=Font(name="Calibri", size=13, bold=True, color="FFFFFF"), alignment=center)
    style_range("A3:E3", fill=orange_fill, font=Font(name="Calibri", size=12, bold=True, color="FFFFFF"), alignment=center)
    style_range("A4:E8", fill=beige_fill, font=Font(name="Calibri", size=12, bold=True, color="000000"), alignment=left)
    style_range("A9:E9", fill=yellow_fill, font=Font(name="Calibri", size=12, bold=True, color="000000"), alignment=center)

    headers = ["Sl. No.", "BOQ NO.", "BOQ DESCRIPTION", "CIVIL DEPENDENCY", "Front required By"]
    for col, value in zip(("A", "B", "C", "D", "E"), headers):
        ws[f"{col}10"] = value
    style_range("A10:E10", fill=blue_fill, font=Font(name="Calibri", size=11, bold=True, color="000000"), alignment=center)

    for row in range(11, 43):
        ws[f"A{row}"] = row - 10
        ws[f"B{row}"] = ""
        ws[f"C{row}"] = ""
        ws[f"D{row}"] = ""
        ws[f"E{row}"] = ""
    style_range("A11:E42", fill=white_fill, font=Font(name="Calibri", size=11, color="000000"), alignment=center)
    for row in range(11, 43):
        ws[f"C{row}"].alignment = left
        ws[f"D{row}"].alignment = left
        ws[f"E{row}"].number_format = "DD-MMM-YY"

    ws.merge_cells("A43:E43")
    ws["A43"] = "BOQ REFERENCE LIST"
    style_range("A43:E43", fill=note_fill, font=Font(name="Calibri", size=11, bold=True, color="7F6000"), alignment=center)

    ref_headers = ["BOQ NO.", "BUILDING NAME", "BOQ DESCRIPTION", "UNIT", "SECTION"]
    for col, value in zip(("A", "B", "C", "D", "E"), ref_headers):
        ws[f"{col}44"] = value
    style_range("A44:E44", fill=blue_fill, font=Font(name="Calibri", size=10, bold=True, color="000000"), alignment=center)

    if catalog:
        ref_start = 45
        ref_end = ref_start + len(catalog) - 1
        for idx, item in enumerate(catalog, start=ref_start):
            ws[f"A{idx}"] = item.get("boqNo", "")
            ws[f"B{idx}"] = item.get("building", "")
            ws[f"C{idx}"] = item.get("desc", "")
            ws[f"D{idx}"] = item.get("unit", "")
            ws[f"E{idx}"] = item.get("section", "")
            ws.row_dimensions[idx].height = 22
        style_range(f"A{ref_start}:E{ref_end}", fill=white_fill, font=Font(name="Calibri", size=10, color="000000"), alignment=center)
        for idx in range(ref_start, ref_end + 1):
            ws[f"B{idx}"].alignment = left
            ws[f"C{idx}"].alignment = left
            ws[f"E{idx}"].alignment = left
        dv = DataValidation(
            type="list",
            formula1=f"=$A${ref_start}:$A${ref_end}",
            allow_blank=True,
        )
        dv.promptTitle = "Select BOQ No."
        dv.prompt = "Choose BOQ No. from the same sheet reference list below."
        dv.errorTitle = "Invalid BOQ No."
        dv.error = "Please select BOQ No. from the same sheet reference list below."
        ws.add_data_validation(dv)
        dv.add("B11:B42")
        for row in range(11, 43):
            ws[f"C{row}"] = f'=IFERROR(VLOOKUP(B{row},$A${ref_start}:$E${ref_end},3,FALSE),"")'
    else:
        ws["A45"] = "NO BOQ REFERENCE FOUND"
        ws.merge_cells("A45:E45")
        style_range("A45:E45", fill=white_fill, font=Font(name="Calibri", size=10, bold=True, color="666666"), alignment=center)

    target = io.BytesIO()
    wb.save(target)
    return target.getvalue()


def _build_compact_boq_register_print_html(
    project_name: str = "APU BHOPAL",
    package_name: str = "",
    block_area: str = "",
    prepared_by: str = "",
    rows_count: int = 6,
    auto_print: bool = False,
    print_mode: str = "",
) -> str:
    catalog = _compact_boq_catalog()
    boq_map = {
        item["boqNo"]: {
            "desc": item.get("desc") or "",
            "building": item.get("building") or "",
            "unit": item.get("unit") or "",
        }
        for item in catalog
    }
    project_title = html.escape((project_name or "APU BHOPAL").strip().upper())
    package_line = html.escape((package_name or "").strip().upper())
    block_line = html.escape((block_area or "").strip().upper())
    prepared_line = html.escape((prepared_by or "").strip().upper())
    download_query = (
        f"?project={urllib.parse.quote(project_name or 'APU BHOPAL')}"
        f"&packageName={urllib.parse.quote(package_name or '')}"
        f"&blockArea={urllib.parse.quote(block_area or '')}"
        f"&preparedBy={urllib.parse.quote(prepared_by or '')}"
    )
    options_html = "".join(
        f"<option value=\"{html.escape(item['boqNo'])}\">{html.escape(item['boqNo'])}</option>"
        for item in catalog
    )
    building_options_html = "".join(
        f"<option value=\"{html.escape(name)}\">{html.escape(name)}</option>"
        for name in sorted({(item.get("building") or "").strip() for item in catalog if (item.get("building") or "").strip()})
    )
    body_rows = "".join(
        f"""<tr class="data-row">
          <td class="sr">{idx}</td>
          <td><select class="boq-select"><option value=""></option>{options_html}</select></td>
          <td class="left"><textarea class="boq-desc-input" rows="2" placeholder="BOQ DESCRIPTION"></textarea></td>
          <td class="left"><textarea class="dependency-input" rows="2" placeholder="CIVIL DEPENDENCY"></textarea></td>
          <td><input class="date-input" type="text" placeholder="DD-MMM-YY"></td>
          <td class="act-col"><button type="button" class="row-btn danger" onclick="removeRow(this)">Remove</button></td>
        </tr>"""
        for idx in range(1, rows_count + 1)
    )
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>DRT</title>
  <style>
    @page {{ size: A4 landscape; margin: 10mm; }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; padding: 10mm; font-family: Arial, Helvetica, sans-serif; color: #000; background: #fff; }}
    .sheet {{ max-width: 277mm; margin: 0 auto; }}
    .title {{ background: #C55A11; color: #fff; border: 1px solid #000; font-weight: 700; text-align: center; padding: 10px 8px; font-size: 16px; }}
    .sub {{ background: #FFF2CC; border: 1px solid #000; border-top: 0; padding: 8px; font-weight: 700; font-size: 14px; }}
    .editable-sub {{ display: flex; align-items: center; gap: 8px; }}
    .sub-label {{ white-space: nowrap; }}
    .line-input {{ flex: 1; border: 0; border-bottom: 2px solid #000; background: transparent; font: inherit; font-weight: 700; padding: 2px 6px 4px; min-height: 28px; }}
    .line-input::placeholder {{ color: #666; font-weight: 700; }}
    .band {{ background: #FFD966; border: 1px solid #000; border-top: 0; padding: 8px; font-weight: 700; text-align: center; font-size: 15px; }}
    table {{ width: 100%; border-collapse: collapse; table-layout: fixed; }}
    th, td {{ border: 1px solid #000; padding: 6px 5px; font-size: 12px; font-weight: 700; text-align: center; vertical-align: middle; word-break: break-word; overflow-wrap: anywhere; }}
    th {{ background: #D9E2F3; }}
    .left {{ text-align: left; }}
    .tools {{ margin: 0 0 10px; display: flex; gap: 8px; justify-content: space-between; align-items: center; flex-wrap: wrap; }}
    .tool-left, .tool-right {{ display: flex; gap: 8px; flex-wrap: wrap; }}
    .tools button, .tools a, .row-btn {{ min-height: 38px; padding: 0 14px; border: 1px solid #444; border-radius: 6px; background: #f3f3f3; font-weight: 700; cursor: pointer; text-decoration: none; color: #000; display: inline-flex; align-items: center; justify-content: center; }}
    .tools .primary {{ background: #145c4f; color: #fff; border-color: #145c4f; }}
    .tools .accent {{ background: #f4b400; color: #111; border-color: #d49b00; }}
    .row-btn.danger {{ background: #fff0f0; border-color: #c44; color: #a00; min-height: 32px; min-width: 88px; padding: 0 12px; white-space: nowrap; }}
    select, textarea, input {{ width: 100%; border: 0; outline: none; font: inherit; font-weight: 700; background: transparent; }}
    textarea {{ resize: vertical; min-height: 40px; }}
    .small-note {{ margin: 8px 0 10px; font-size: 12px; color: #444; font-weight: 700; }}
    .save-status {{ margin: 0 0 10px; border: 1px solid #b9b9b9; background: #f8f8f8; color: #333; padding: 8px 10px; border-radius: 6px; font-size: 12px; font-weight: 700; }}
    .save-status.ok {{ background: #ecf8f1; border-color: #1f8d5f; color: #145c4f; }}
    .save-status.warn {{ background: #fff8e1; border-color: #d7a300; color: #8a6200; }}
    .save-status.err {{ background: #fff1f1; border-color: #c44; color: #a00; }}
    .screen-only {{ display: block; }}
    .print-hide {{ display: none !important; }}
    .act-col {{ width: 96px; }}
    .boq-select, .date-input, .boq-desc-input, .dependency-input {{ background: #fff; }}
    .boq-desc-input {{ background: #f7f7f7; color: #333; }}
    .footer-guide {{ margin-top: 12px; border: 2px solid #c78400; background: #fff7e1; padding: 10px 12px; font-size: 12px; font-weight: 700; color: #6b4b00; }}
    .footer-guide b {{ color: #111; }}
    .footer-guide-grid {{ margin-top: 8px; display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; }}
    .footer-guide-item {{ border: 1px solid #d9c08a; background: #fff; padding: 8px 10px; border-radius: 6px; }}
    .picker-bar {{ margin: 10px 0 12px; border: 2px solid #145c4f; background: #eef7f3; padding: 10px 12px; }}
    .picker-grid {{ display: grid; grid-template-columns: minmax(0, 1fr); gap: 10px; }}
    .picker-grid label {{ display: block; font-size: 11px; font-weight: 700; color: #145c4f; margin-bottom: 4px; }}
    .picker-grid select, .picker-grid input {{ border: 1px solid #777; min-height: 36px; padding: 0 10px; }}
    .print-pages {{ display: none; }}
    .print-page {{ width: 277mm; min-height: 190mm; margin: 0 auto; display: flex; flex-direction: column; page-break-after: always; break-after: page; }}
    .print-page:last-child {{ page-break-after: auto; break-after: auto; }}
    .print-table {{ width: 100%; border-collapse: collapse; table-layout: fixed; }}
    .print-table th, .print-table td {{ border: 1px solid #000; padding: 6px 5px; font-size: 12px; font-weight: 700; text-align: center; vertical-align: middle; word-break: break-word; overflow-wrap: anywhere; }}
    .print-table th {{ background: #D9E2F3; }}
    .print-table .left {{ text-align: left; }}
    .print-footer {{ margin-top: auto; padding-top: 6px; border-top: 1px solid #000; text-align: right; font-size: 11px; font-weight: 700; }}
    @media print {{
      body {{ padding: 0; }}
      .screen-sheet {{ display: none !important; }}
      .print-pages {{ display: block; }}
      .tools {{ display: none; }}
      .small-note, .screen-only {{ display: none !important; }}
      .sheet {{ max-width: none; width: 100%; }}
      .act-col {{ display: none; }}
    }}
  </style>
</head>
<body>
  <div class="sheet screen-sheet">
    <div class="tools">
      <div class="tool-left">
        <button type="button" class="primary" onclick="addRow()">Add BOQ Row</button>
        <button type="button" class="primary" onclick="saveRegister()">Save DRT</button>
        <button type="button" onclick="loadSavedRegister()">Load Saved</button>
        <button type="button" onclick="clearRows()">Clear Rows</button>
      </div>
      <div class="tool-right">
        <button type="button" class="accent" onclick="downloadDrtExcel()">DRT - EXCEL DOWNLOAD</button>
        <button type="button" onclick="downloadPdf()">DRT - PDF</button>
        <button type="button" class="primary" onclick="printRegister()">DRT - PRINT OUT</button>
      </div>
    </div>
    <div class="small-note screen-only">Select BOQ, keep BOQ description separate, enter civil dependency separately, then print only the rows you used.</div>
    <div id="saveStatus" class="save-status screen-only">Fill rows, then use <b>Save DRT</b> so the same data stays on the server.</div>
    <div class="title">SHAPOORJI PALLONJI AND COMPANY PRIVATE LIMITED</div>
    <div class="title">{project_title}</div>
    <div class="title">BOQ WISE DEPENDENCY AS ON __________________</div>
    <div class="sub editable-sub"><span class="sub-label">PACKAGE NAME -</span><input id="packagePicker" class="line-input" placeholder="Fill Package Name" value="{package_line}"></div>
    <div class="sub editable-sub"><span class="sub-label">BUILDING NAME -</span><input id="buildingPicker" class="line-input" list="buildingOptions" placeholder="Select or edit Building Name" value="{block_line}"><datalist id="buildingOptions"><option value=""></option>{building_options_html}</datalist></div>
    <div class="sub editable-sub"><span class="sub-label">PREPARED BY -</span><input id="preparedByPicker" class="line-input" placeholder="Fill Prepared By" value="{prepared_line}"></div>
    <div class="sub editable-sub"><span class="sub-label">CIVIL PACKAGE INCHARGE -</span><input id="civilPicker" class="line-input" placeholder="Fill Civil Package Incharge"></div>
    <div class="sub editable-sub"><span class="sub-label">MEP INCHARGE -</span><input id="mepPicker" class="line-input" placeholder="Fill MEP Incharge"></div>
    <div class="band">BUILDING / BOQ WISE DEPENDENCY REGISTER</div>
    <div class="picker-bar screen-only">
      <div class="picker-grid">
        <div>
          <label for="boqNamePicker">Building Name</label>
          <select id="boqNamePicker">
            <option value="">Select Building Name</option>
          </select>
        </div>
      </div>
    </div>
    <table>
      <thead>
        <tr>
          <th style="width:8%">Sl. No.</th>
          <th style="width:14%">BOQ NO.</th>
          <th style="width:28%">BOQ DESCRIPTION</th>
          <th style="width:30%">CIVIL DEPENDENCY</th>
          <th style="width:20%">Front required By</th>
          <th class="act-col">Act</th>
        </tr>
      </thead>
      <tbody id="rowsBody">
        {body_rows}
      </tbody>
    </table>
    <div class="footer-guide screen-only">
      <b>DRT guide:</b> Select BOQ No., BOQ description comes separately, then fill civil dependency and front required by date.
      <div class="footer-guide-grid">
        <div class="footer-guide-item">1. Select uploaded BOQ line</div>
        <div class="footer-guide-item">2. Check BOQ description auto-filled</div>
        <div class="footer-guide-item">3. Enter civil dependency and required date</div>
      </div>
    </div>
  </div>
  <div id="printPages" class="print-pages"></div>
  <script>
    const BOQ_MAP = {json.dumps(boq_map, ensure_ascii=False)};
    const BOQ_CATALOG = {json.dumps(catalog, ensure_ascii=False)};
    const OPTIONS_HTML = {json.dumps(options_html)};
    const body = document.getElementById('rowsBody');
    const PRINT_META = {{
      projectTitle: {json.dumps(project_title)},
      packageLine: {json.dumps(package_line)},
      defaultPackageLine: {json.dumps(package_line)},
      blockLine: {json.dumps(block_line)},
      defaultBlockLine: {json.dumps(block_line)},
      preparedLine: {json.dumps(prepared_line)},
      defaultPreparedLine: {json.dumps(prepared_line)},
      civilLine: "",
      defaultCivilLine: "",
      mepLine: "",
      defaultMepLine: "",
      bandTitle: "BUILDING / BOQ WISE DEPENDENCY REGISTER"
    }};
    const AUTO_PRINT = {json.dumps(bool(auto_print))};
    const PRINT_MODE = {json.dumps((print_mode or '').strip().lower())};

    function nextSr() {{
      return Array.from(body.querySelectorAll('tr.data-row')).length + 1;
    }}

    function wireRow(row) {{
      const select = row.querySelector('.boq-select');
      const desc = row.querySelector('.boq-desc-input');
      select.addEventListener('change', () => {{
        const item = BOQ_MAP[select.value] || {{}};
        desc.value = item.desc || '';
      }});
    }}

    function setSaveStatus(text, kind = '') {{
      const box = document.getElementById('saveStatus');
      if (!box) return;
      box.innerHTML = text || '';
      box.className = 'save-status screen-only' + (kind ? ` ${{kind}}` : '');
    }}

    function currentPackageName() {{
      const el = document.getElementById('packagePicker');
      return el ? el.value.trim() : '';
    }}

    function currentPreparedBy() {{
      const el = document.getElementById('preparedByPicker');
      return el ? el.value.trim() : '';
    }}

    function currentCivilIncharge() {{
      const el = document.getElementById('civilPicker');
      return el ? el.value.trim() : '';
    }}

    function currentMepIncharge() {{
      const el = document.getElementById('mepPicker');
      return el ? el.value.trim() : '';
    }}

    function syncHeaderFields() {{
      return;
    }}

    function fillRowData(row, item = {{}}) {{
      if (!row) return;
      const select = row.querySelector('.boq-select');
      const desc = row.querySelector('.boq-desc-input');
      const dependency = row.querySelector('.dependency-input');
      const dateInput = row.querySelector('.date-input');
      const boqNo = String(item.boqNo || '').trim();
      const auto = BOQ_MAP[boqNo] || {{}};
      if (select) select.value = boqNo;
      if (desc) desc.value = String(item.boqDesc || auto.desc || '').trim();
      if (dependency) dependency.value = String(item.dependency || '').trim();
      if (dateInput) dateInput.value = String(item.reqDate || item.date || '').trim();
    }}

    function addRow(prefill = {{}}) {{
      const tr = document.createElement('tr');
      tr.className = 'data-row';
      tr.innerHTML = `
        <td class="sr">${{nextSr()}}</td>
        <td><select class="boq-select"><option value=""></option>${{OPTIONS_HTML}}</select></td>
        <td class="left"><textarea class="boq-desc-input" rows="2" placeholder="BOQ DESCRIPTION"></textarea></td>
        <td class="left"><textarea class="dependency-input" rows="2" placeholder="CIVIL DEPENDENCY"></textarea></td>
        <td><input class="date-input" type="text" placeholder="DD-MMM-YY"></td>
        <td class="act-col"><button type="button" class="row-btn danger" onclick="removeRow(this)">Remove</button></td>
      `;
      body.appendChild(tr);
      wireRow(tr);
      fillRowData(tr, prefill);
      renumberRows();
      return tr;
    }}

    function removeRow(btn) {{
      const rows = body.querySelectorAll('tr.data-row');
      if (rows.length <= 1) {{
        rows[0].querySelector('.boq-select').value = '';
        rows[0].querySelector('.boq-desc-input').value = '';
        rows[0].querySelector('.dependency-input').value = '';
        rows[0].querySelector('.date-input').value = '';
      }} else {{
        btn.closest('tr').remove();
      }}
      renumberRows();
    }}

    function clearRows() {{
      const rows = Array.from(body.querySelectorAll('tr.data-row'));
      rows.slice(1).forEach(row => row.remove());
      const first = body.querySelector('tr.data-row');
      if (first) {{
        first.querySelector('.boq-select').value = '';
        first.querySelector('.boq-desc-input').value = '';
        first.querySelector('.dependency-input').value = '';
        first.querySelector('.date-input').value = '';
      }}
      renumberRows();
    }}

    function renumberRows() {{
      Array.from(body.querySelectorAll('tr.data-row')).forEach((row, idx) => {{
        row.querySelector('.sr').textContent = idx + 1;
        row.classList.remove('print-hide');
      }});
    }}

    function usedRowData() {{
      return Array.from(body.querySelectorAll('tr.data-row')).map((row) => {{
        const boqNo = row.querySelector('.boq-select').value.trim();
        const boqDesc = row.querySelector('.boq-desc-input').value.trim();
        const dependency = row.querySelector('.dependency-input').value.trim();
        const reqDate = row.querySelector('.date-input').value.trim();
        return {{
          boqNo,
          boqDesc,
          dependency,
          reqDate,
          used: !!(boqNo || boqDesc || dependency || reqDate),
        }};
      }}).filter(item => item.used);
    }}

    function chunkRows(items, size) {{
      const out = [];
      for (let i = 0; i < items.length; i += size) out.push(items.slice(i, i + size));
      return out;
    }}

    function fillBoqNameOptions() {{
      const boqPicker = document.getElementById('boqNamePicker');
      const buildingPicker = document.getElementById('buildingPicker');
      if (!boqPicker) return;
      const building = buildingPicker ? buildingPicker.value.trim().toUpperCase() : '';
      const filtered = BOQ_CATALOG.filter(item => {{
        const itemBuilding = String(item.building || '').trim().toUpperCase();
        return !building || itemBuilding === building;
      }});
      boqPicker.innerHTML = '<option value="">Select Building Name</option>' + filtered.map(item => {{
        const label = [item.boqNo || '', item.desc || ''].filter(Boolean).join(' - ');
        return `<option value="${{item.boqNo}}">${{label}}</option>`;
      }}).join('');
    }}

    function applyBuildingSelection() {{
      fillBoqNameOptions();
    }}

    function currentBlockArea() {{
      const buildingPicker = document.getElementById('buildingPicker');
      const building = buildingPicker ? buildingPicker.value.trim() : '';
      return building || PRINT_META.defaultBlockLine || '';
    }}

    function currentBuildingName() {{
      const buildingPicker = document.getElementById('buildingPicker');
      return buildingPicker ? buildingPicker.value.trim() : '';
    }}

    function collectSavePayload() {{
      return {{
        project: PRINT_META.projectTitle,
        packageName: currentPackageName(),
        blockArea: currentBlockArea(),
        preparedBy: currentPreparedBy(),
        civilPackageIncharge: currentCivilIncharge(),
        mepIncharge: currentMepIncharge(),
        buildingName: currentBuildingName(),
        rows: usedRowData().map(item => ({{
          boqNo: item.boqNo || '',
          boqDesc: item.boqDesc || '',
          dependency: item.dependency || '',
          reqDate: item.reqDate || '',
        }})),
      }};
    }}

    async function saveRegister() {{
      const payload = collectSavePayload();
      if (!payload.rows.length) {{
        setSaveStatus('No filled row to save yet. Add BOQ and civil dependency first.', 'warn');
        return;
      }}
      setSaveStatus('Saving DRT on server...', 'warn');
      try {{
        const res = await fetch('/api/boq-dependency-register-save', {{
          method: 'POST',
          headers: {{ 'Content-Type': 'application/json' }},
          body: JSON.stringify(payload),
        }});
        const data = await res.json().catch(() => ({{}}));
        if (!res.ok || !data.ok) throw new Error(data.detail || data.error || 'Save failed');
        const stamp = data.updatedAt ? ` Saved at ${{data.updatedAt}}` : ' Saved.';
        setSaveStatus(`DRT saved on server.${{stamp}}`, 'ok');
      }} catch (err) {{
        setSaveStatus(`Save failed: ${{err.message || err}}`, 'err');
      }}
    }}

    function applySavedRecord(record = {{}}) {{
      const packagePicker = document.getElementById('packagePicker');
      const buildingPicker = document.getElementById('buildingPicker');
      const preparedByPicker = document.getElementById('preparedByPicker');
      const civilPicker = document.getElementById('civilPicker');
      const mepPicker = document.getElementById('mepPicker');
      const savedPackage = String(record.packageName || '').trim();
      const savedBuilding = String(record.buildingName || '').trim();
      const savedBlock = String(record.blockArea || '').trim();
      const savedPrepared = String(record.preparedBy || '').trim();
      const savedCivil = String(record.civilPackageIncharge || '').trim();
      const savedMep = String(record.mepIncharge || '').trim();
      if (packagePicker) packagePicker.value = savedPackage;
      if (buildingPicker) {{
        buildingPicker.value = savedBuilding || savedBlock || '';
      }}
      if (preparedByPicker) preparedByPicker.value = savedPrepared;
      if (civilPicker) civilPicker.value = savedCivil;
      if (mepPicker) mepPicker.value = savedMep;
      fillBoqNameOptions();
      clearRows();
      const rows = Array.isArray(record.rows) && record.rows.length ? record.rows : [];
      const first = body.querySelector('tr.data-row');
      if (rows.length) {{
        if (first) fillRowData(first, rows[0]);
        rows.slice(1).forEach(item => addRow(item));
      }} else if (first) {{
        fillRowData(first, {{}});
      }}
      renumberRows();
    }}

    async function loadSavedRegister(silent = false) {{
      const params = new URLSearchParams({{
        project: PRINT_META.projectTitle,
        packageName: currentPackageName(),
        blockArea: currentBlockArea(),
        preparedBy: currentPreparedBy(),
      }});
      if (!silent) setSaveStatus('Loading saved DRT from server...', 'warn');
      try {{
        const res = await fetch(`/api/boq-dependency-register-load?${{params.toString()}}`);
        const data = await res.json().catch(() => ({{}}));
        if (!res.ok || !data.ok) throw new Error(data.detail || data.error || 'Load failed');
        if (!data.exists || !data.record) {{
          if (!silent) setSaveStatus('No saved DRT found yet for this project/block.', 'warn');
          return;
        }}
        applySavedRecord(data.record);
        const stamp = data.record.updatedAt ? ` Last saved: ${{data.record.updatedAt}}` : '';
        setSaveStatus(`Saved DRT loaded.${{stamp}}`, 'ok');
      }} catch (err) {{
        if (!silent) setSaveStatus(`Load failed: ${{err.message || err}}`, 'err');
      }}
    }}

    function addSelectedBoq() {{
      const boqPicker = document.getElementById('boqNamePicker');
      if (!boqPicker || !boqPicker.value) return;
      const boqNo = boqPicker.value.trim();
      const item = BOQ_MAP[boqNo] || {{}};
      const row = addRow({{ boqNo, boqDesc: item.desc || '' }});
      row.querySelector('.boq-select').value = boqNo;
      row.querySelector('.boq-desc-input').value = item.desc || '';
      const dep = row.querySelector('.dependency-input');
      boqPicker.value = '';
      if (dep) dep.focus();
    }}

    function printHeaderHtml() {{
      const livePackageLine = currentPackageName() || PRINT_META.defaultPackageLine || '___________________________________________';
      const liveBlockLine = currentBlockArea() || PRINT_META.defaultBlockLine || '_____________________________________________';
      const livePreparedLine = currentPreparedBy() || PRINT_META.defaultPreparedLine || '_____________________________________________';
      const liveCivilLine = currentCivilIncharge() || PRINT_META.defaultCivilLine || '______________________________________________';
      const liveMepLine = currentMepIncharge() || PRINT_META.defaultMepLine || '______________________________________________';
      return `
        <div class="title">SHAPOORJI PALLONJI AND COMPANY PRIVATE LIMITED</div>
        <div class="title">${{PRINT_META.projectTitle}}</div>
        <div class="title">BOQ WISE DEPENDENCY AS ON __________________</div>
        <div class="sub">PACKAGE NAME - ${{livePackageLine}}</div>
        <div class="sub">BLOCK / AREA - ${{liveBlockLine}}</div>
        <div class="sub">PREPARED BY - ${{livePreparedLine}}</div>
        <div class="sub">CIVIL PACKAGE INCHARGE - ${{liveCivilLine}}</div>
        <div class="sub">MEP INCHARGE - ${{liveMepLine}}</div>
        <div class="band">${{PRINT_META.bandTitle}}</div>
      `;
    }}

    function downloadDrtExcel() {{
      const params = new URLSearchParams({{
        project: PRINT_META.projectTitle,
        packageName: currentPackageName(),
        blockArea: currentBlockArea(),
        preparedBy: currentPreparedBy(),
        civilPackageIncharge: currentCivilIncharge(),
        mepIncharge: currentMepIncharge(),
      }});
      window.location.href = `/api/boq-dependency-register-template?${{params.toString()}}`;
      setSaveStatus('DRT - EXCEL DOWNLOAD started.', 'ok');
    }}

    function buildPrintPages() {{
      const wrap = document.getElementById('printPages');
      if (!wrap) return;
      const items = usedRowData();
      const rows = items.length ? items : [{{ boqNo: '', boqDesc: '', dependency: '', reqDate: '', used: true }}];
      const pages = chunkRows(rows, 9);
      const total = pages.length || 1;
      wrap.innerHTML = pages.map((pageRows, idx) => {{
        const rowsHtml = pageRows.map((item, rowIdx) => `
          <tr>
            <td>${{idx * 9 + rowIdx + 1}}</td>
            <td>${{item.boqNo}}</td>
            <td class="left">${{item.boqDesc}}</td>
            <td class="left">${{item.dependency}}</td>
            <td>${{item.reqDate}}</td>
          </tr>
        `).join('');
        return `
          <section class="print-page">
            ${{printHeaderHtml()}}
            <table class="print-table">
              <thead>
                <tr>
                  <th style="width:8%">Sl. No.</th>
                  <th style="width:14%">BOQ NO.</th>
                  <th style="width:28%">BOQ DESCRIPTION</th>
                  <th style="width:30%">CIVIL DEPENDENCY</th>
                  <th style="width:20%">Front required By</th>
                </tr>
              </thead>
              <tbody>${{rowsHtml}}</tbody>
            </table>
            <div class="print-footer">Page ${{idx + 1}} of ${{total}}</div>
          </section>
        `;
      }}).join('');
    }}

    function clearPrintPages() {{
      const wrap = document.getElementById('printPages');
      if (wrap) wrap.innerHTML = '';
    }}

    function normalizeRowsForPrint() {{
      const rows = Array.from(body.querySelectorAll('tr.data-row'));
      let shown = 0;
      rows.forEach((row) => {{
        const boq = row.querySelector('.boq-select').value.trim();
        const desc = row.querySelector('.boq-desc-input').value.trim();
        const dep = row.querySelector('.dependency-input').value.trim();
        const date = row.querySelector('.date-input').value.trim();
        const used = boq || desc || dep || date;
        row.classList.toggle('print-hide', !used);
        if (used) {{
          shown += 1;
          row.querySelector('.sr').textContent = shown;
        }}
      }});
      if (!shown && rows[0]) {{
        rows[0].classList.remove('print-hide');
        rows[0].querySelector('.sr').textContent = 1;
      }}
    }}

    function restoreRows() {{
      renumberRows();
      clearPrintPages();
    }}

    function printRegister() {{
      normalizeRowsForPrint();
      buildPrintPages();
      setTimeout(() => window.print(), 60);
    }}

    function downloadPdf() {{
      setSaveStatus('DRT - PDF: use Save as PDF in the print dialog.', 'warn');
      printRegister();
    }}

    window.addEventListener('beforeprint', normalizeRowsForPrint);
    window.addEventListener('afterprint', restoreRows);
    Array.from(body.querySelectorAll('tr.data-row')).forEach(wireRow);
    const buildingPicker = document.getElementById('buildingPicker');
    const packagePicker = document.getElementById('packagePicker');
    const boqPicker = document.getElementById('boqNamePicker');
    const preparedByPicker = document.getElementById('preparedByPicker');
    const civilPicker = document.getElementById('civilPicker');
    const mepPicker = document.getElementById('mepPicker');
    if (packagePicker) packagePicker.addEventListener('input', syncHeaderFields);
    if (buildingPicker) {{
      buildingPicker.addEventListener('change', applyBuildingSelection);
      buildingPicker.addEventListener('input', applyBuildingSelection);
    }}
    if (boqPicker) boqPicker.addEventListener('change', addSelectedBoq);
    if (preparedByPicker) preparedByPicker.addEventListener('input', syncHeaderFields);
    if (civilPicker) civilPicker.addEventListener('input', syncHeaderFields);
    if (mepPicker) mepPicker.addEventListener('input', syncHeaderFields);
    fillBoqNameOptions();
    renumberRows();
    (async function initDrtPage() {{
      syncHeaderFields();
      await loadSavedRegister(true);
      if (AUTO_PRINT) {{
        setTimeout(() => {{
          if (PRINT_MODE === 'pdf') {{
            downloadPdf();
          }} else {{
            setSaveStatus('DRT - PRINT OUT opened.', 'warn');
            printRegister();
          }}
        }}, 250);
      }}
    }})();
  </script>
</body>
</html>"""


@app.get("/api/boq-dependency-register-template")
async def get_boq_dependency_register_template(
    project: str = "APU BHOPAL",
    packageName: str = "",
    blockArea: str = "",
    preparedBy: str = "",
    civilPackageIncharge: str = "",
    mepIncharge: str = "",
):
    file_bytes = _build_compact_boq_register_bytes(
        project,
        packageName,
        blockArea,
        preparedBy,
        civilPackageIncharge,
        mepIncharge,
    )
    filename = "BOQ_Wise_Dependency_Register_Template.xlsx"
    return StreamingResponse(
        io.BytesIO(file_bytes),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@app.post("/api/boq-dependency-register-save")
async def save_boq_dependency_register(payload: BoqDependencyRegisterPayload):
    project = (_boq_dependency_clean(payload.project) or "APU BHOPAL").upper()
    package_name = _boq_dependency_clean(payload.packageName).upper()
    block_area = _boq_dependency_clean(payload.blockArea).upper()
    prepared_by = _boq_dependency_clean(payload.preparedBy).upper()
    civil_incharge = _boq_dependency_clean(payload.civilPackageIncharge).upper()
    mep_incharge = _boq_dependency_clean(payload.mepIncharge).upper()
    building_name = _boq_dependency_clean(payload.buildingName).upper()
    boq_desc_map = {
        str(item.get("boqNo") or "").strip().upper(): str(item.get("desc") or "").strip()
        for item in _compact_boq_catalog()
    }
    rows: List[Dict[str, str]] = []
    for item in payload.rows or []:
        boq_no = str(item.boqNo or "").strip().upper()
        boq_desc = re.sub(r"\s+", " ", str(item.boqDesc or boq_desc_map.get(boq_no, "")).strip())
        dependency = re.sub(r"\s+", " ", str(item.dependency or "").strip())
        req_date = str(item.reqDate or "").strip().upper()
        if boq_no or boq_desc or dependency or req_date:
            rows.append(
                {
                    "boqNo": boq_no,
                    "boqDesc": boq_desc,
                    "dependency": dependency,
                    "reqDate": req_date,
                }
            )
    key = _boq_dependency_register_key(project, package_name, block_area or building_name, prepared_by)
    db = _boq_dependency_register_db()
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M IST")
    db["registers"][key] = {
        "key": key,
        "project": project,
        "packageName": package_name,
        "blockArea": block_area or building_name,
        "preparedBy": prepared_by,
        "civilPackageIncharge": civil_incharge,
        "mepIncharge": mep_incharge,
        "buildingName": building_name,
        "rows": rows,
        "updatedAt": now,
    }
    write_json(BOQ_DEPENDENCY_REGISTERS_FILE, db)
    return {"ok": True, "key": key, "savedRows": len(rows), "updatedAt": now}


@app.get("/api/boq-dependency-register-load")
async def load_boq_dependency_register(
    project: str = "APU BHOPAL",
    packageName: str = "",
    blockArea: str = "",
    preparedBy: str = "",
):
    project_clean = (_boq_dependency_clean(project) or "APU BHOPAL").upper()
    package_clean = _boq_dependency_clean(packageName).upper()
    block_clean = _boq_dependency_clean(blockArea).upper()
    prepared_clean = _boq_dependency_clean(preparedBy).upper()
    key = _boq_dependency_register_key(project_clean, package_clean, block_clean, prepared_clean)
    db = _boq_dependency_register_db()
    regs = db.get("registers", {})
    record = regs.get(key)
    if not record:
        candidates = []
        for item in regs.values():
            if not isinstance(item, dict):
                continue
            same_project = str(item.get("project") or "").strip().upper() == project_clean
            same_block = not block_clean or str(item.get("blockArea") or "").strip().upper() == block_clean
            if same_project and same_block:
                candidates.append(item)
        if candidates:
            candidates.sort(key=lambda item: str(item.get("updatedAt") or ""), reverse=True)
            record = candidates[0]
    return {"ok": True, "exists": bool(record), "record": record or None}


@app.get("/api/boq-dependency-register-print", response_class=HTMLResponse)
async def get_boq_dependency_register_print(
    project: str = "APU BHOPAL",
    packageName: str = "",
    blockArea: str = "",
    preparedBy: str = "",
    autoPrint: int = 0,
    printMode: str = "",
):
    return HTMLResponse(
        content=_build_compact_boq_register_print_html(
            project,
            packageName,
            blockArea,
            preparedBy,
            auto_print=bool(autoPrint),
            print_mode=printMode,
        ),
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Pragma": "no-cache",
            "Expires": "0",
        },
    )


# --- DOCX GENERATION / UPLOAD ---
def _build_dpr_docx_bytes(date: str, name: str = "Madan Mohan Tiwari", area: str = "CSS / OWC / UGT / 2C") -> bytes:
    day_data = read_json(get_day_path(date), {"entries": {}, "manpower": [], "photos": []})
    tomorrow_plan_date = _pvsa_add_days(date, 1)

    doc = Document()
    doc.add_heading('DAILY PROGRESS REPORT (DPR)', 0)
    doc.add_paragraph('SPCL - APU Bhopal Project').alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph(f'Date: {date}   |   Area: {area}').alignment = WD_ALIGN_PARAGRAPH.CENTER

    sections = {
        "work": "TODAY'S WORK DONE",
        "planning": f"PLANNING FOR NEXT DAY - {tomorrow_plan_date}",
        "matrecv": "MATERIAL RECEIVED",
        "matreq": "MATERIAL REQUIRED",
        "remarks": "ADDITIONAL REMARK / DEPENDENCY IF ANY"
    }

    for key, title in sections.items():
        doc.add_heading(title, level=1)
        items = day_data.get("entries", {}).get(key, [])
        if not items:
            doc.add_paragraph("NIL", style='Normal')
            continue

        table = doc.add_table(rows=1, cols=4)
        table.style = 'Table Grid'
        hdr_cells = table.rows[0].cells
        hdr_cells[0].text = 'Sr.'
        hdr_cells[1].text = 'Description'
        hdr_cells[2].text = 'Qty'
        hdr_cells[3].text = 'Location'

        for i, item in enumerate(items):
            if not isinstance(item, dict):
                item = {"desc": str(item)}
            row_cells = table.add_row().cells
            row_cells[0].text = str(i + 1)
            row_cells[1].text = str(item.get("desc", ""))
            row_cells[2].text = str(item.get("qty", ""))
            row_cells[3].text = str(item.get("location", ""))

    target = io.BytesIO()
    doc.save(target)
    return target.getvalue()


@app.get("/api/docx/{date}")
async def generate_docx(date: str, name: str = "Madan Mohan Tiwari", area: str = "CSS / OWC / UGT / 2C"):
    logger.info(f"Generating DOCX for {date} - Area: {area}")
    try:
        target = io.BytesIO(_build_dpr_docx_bytes(date, name, area))
        target.seek(0)
        filename = f"DPR_{date}.docx"
        logger.info(f"DOCX generated successfully for {date}")
        return StreamingResponse(target, media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document", headers={"Content-Disposition": f"attachment; filename={filename}"})
    except Exception as e:
        logger.error(f"Error generating DOCX: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"DOCX Generation Failed: {str(e)}")


@app.get("/api/upload-config")
async def get_upload_config():
    vals = _read_env_values()
    return {
        "ok": True,
        "sendToDriveApi": "/api/send-to-drive/{date}",
        "technicalUploadApi": "/api/technical-upload",
        "photoBase64Api": "/api/photo-base64/{date}",
        "fileBase64Api": "/api/file-base64/{date}",
        "driveWebhookConfigured": bool(vals.get("N8N_WEBHOOK_URL")),
        "driveFolderConfigured": bool(vals.get("GOOGLE_DRIVE_FOLDER_ID")),
        "technicalStorage": TECH_DIR,
        "documentStorage": DOCS_DIR,
        "photoStorage": PHOTOS_DIR,
        "dayDataStorage": DAYS_DIR,
    }


@app.post("/api/send-to-drive/{date}")
async def send_dpr_to_drive(date: str, payload: Optional[Dict[str, Any]] = Body(None)):
    payload = payload or {}
    vals = _read_env_values()
    webhook_url = (vals.get("N8N_WEBHOOK_URL") or "").strip()
    if not webhook_url:
        raise HTTPException(status_code=400, detail="N8N_WEBHOOK_URL is missing in System Master.")
    if not webhook_url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="N8N_WEBHOOK_URL must start with http:// or https://.")

    officer = str(payload.get("officerName") or "Madan Mohan Tiwari")
    area = str(payload.get("area") or "CSS / OWC / UGT / 2C")
    folder_id = vals.get("GOOGLE_DRIVE_FOLDER_ID") or str(payload.get("folderId") or "")
    safe_area = re.sub(r"[^A-Za-z0-9._-]+", "_", area).strip("_") or "APU"
    file_name = safe_filename(payload.get("fileName"), f"DPR_{date}_{safe_area}.docx")
    day_data = read_json(get_day_path(date), {"entries": {}, "manpower": [], "photos": []})
    docx_bytes = _build_dpr_docx_bytes(date, officer, area)

    webhook_payload = {
        "source": "APU-DPR",
        "date": date,
        "officerName": officer,
        "area": area,
        "folderId": folder_id,
        "fileName": file_name,
        "mimeType": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "fileSize": len(docx_bytes),
        "docxBase64": base64.b64encode(docx_bytes).decode("ascii"),
        "dprData": payload.get("dprData") or day_data.get("entries", {}),
        "dayData": day_data,
    }

    request = urllib.request.Request(
        webhook_url,
        data=json.dumps(webhook_payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "APU-DPR/5.0"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            status = getattr(response, "status", response.getcode())
            response.read(2048)
        return {
            "ok": True,
            "status": status,
            "fileName": file_name,
            "folderIdConfigured": bool(folder_id),
        }
    except urllib.error.HTTPError as e:
        logger.error("Drive upload webhook HTTP error %s", e.code)
        raise HTTPException(status_code=502, detail=f"Upload webhook failed with HTTP {e.code}.")
    except urllib.error.URLError as e:
        logger.error("Drive upload webhook connection error: %s", e.reason)
        raise HTTPException(status_code=502, detail="Upload webhook connection failed.")
    except Exception as e:
        logger.error("Drive upload failed: %s", str(e), exc_info=True)
        raise HTTPException(status_code=500, detail="Drive upload failed.")


@app.get("/api/jmr")
async def get_jmr_records(includeAuto: bool = True, month: Optional[str] = None, start: Optional[str] = None, end: Optional[str] = None):
    if month or start or end:
        rng = _month_range(month, start, end)
        start, end = rng["start"], rng["end"]
    saved = _saved_jmr_filtered(start, end)
    if not includeAuto:
        return saved
    auto = _auto_jmr_from_dpr(start, end, saved)
    return {**auto, **saved}


@app.head("/api/jmr")
async def head_jmr_records():
    return JSONResponse(content={}, status_code=204)


@app.post("/api/jmr")
async def save_jmr_record(payload: Dict[str, Any] = Body(...)):
    db = read_json(JMR_FILE, {})
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M IST")
    rec_id = str(payload.get("id") or f"JMR_{int(datetime.datetime.now().timestamp() * 1000)}")
    payload["id"] = rec_id
    payload["createdAt"] = payload.get("createdAt") or now
    db[rec_id] = payload
    write_json(JMR_FILE, db)
    return {"ok": True, "id": rec_id, "record": payload}


@app.delete("/api/jmr/{rec_id}")
async def delete_jmr_record(rec_id: str):
    if str(rec_id).startswith("AUTO_DPR_"):
        raise HTTPException(status_code=403, detail="Auto JMR comes from DPR/PVSA work. Edit the original DPR work entry instead.")
    db = read_json(JMR_FILE, {})
    if rec_id not in db:
        raise HTTPException(status_code=404, detail="JMR record not found")
    del db[rec_id]
    write_json(JMR_FILE, db)
    return {"ok": True}


@app.get("/api/jmr-template")
async def get_jmr_template():
    if not os.path.exists(JMR_TEMPLATE_FILE):
        raise HTTPException(status_code=404, detail="JMR template not available on server")
    return FileResponse(
        JMR_TEMPLATE_FILE,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename="JMR Format, APU.xlsx",
    )


@app.head("/api/jmr-template")
async def head_jmr_template():
    if not os.path.exists(JMR_TEMPLATE_FILE):
        raise HTTPException(status_code=404, detail="JMR template not available on server")
    return JSONResponse(
        content=None,
        headers={"Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
    )


# --- FINAL REPORTS ---
@app.get("/api/final-dpr-list")
async def list_final_dprs():
    if not os.path.exists(FINAL_DIR): return []
    files = [f for f in os.listdir(FINAL_DIR) if f.endswith(".docx")]
    return sorted(files, reverse=True)

# --- WORK TRACKER ---
try:
    from worktracker_router import router as worktracker_router
    app.include_router(worktracker_router)
    logger.info("WorkTracker router loaded")
except Exception as exc:
    logger.error("WorkTracker router failed to load: %s", exc, exc_info=True)

# --- MADAN AI: Rust service proxy ---
# The browser talks to this same-origin FastAPI app. Rust remains loopback-only
# on the server, so mobile browsers never try to connect to their own localhost.
MADAN_AI_RUST_BASE_URL = os.getenv("MADAN_AI_RUST_URL", "http://127.0.0.1:3101").rstrip("/")

async def _madan_ai_rust_request(endpoint: str, payload: Optional[Dict[str, Any]] = None):
    encoded = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        if len(encoded) > 32 * 1024:
            raise HTTPException(status_code=413, detail="Request is too large for Madan AI.")
        headers["Content-Type"] = "application/json"

    def _send():
        request = urllib.request.Request(
            MADAN_AI_RUST_BASE_URL + "/" + endpoint.lstrip("/"),
            data=encoded,
            headers=headers,
            method="POST" if encoded is not None else "GET",
        )
        try:
            with urllib.request.urlopen(request, timeout=6) as response:
                raw = response.read().decode("utf-8", "replace")
                try:
                    return response.status, json.loads(raw) if raw else {}
                except Exception:
                    return response.status, {"detail": raw[:1000]}
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", "replace")
            try:
                body = json.loads(raw) if raw else {}
            except Exception:
                body = {"detail": raw[:1000]}
            return exc.code, body
        except (urllib.error.URLError, TimeoutError) as exc:
            logger.warning("Madan AI Rust service unavailable: %s", str(exc))
            return 503, {"detail": "Madan AI Rust service is unavailable. Check the apu-madan-ai-rust service."}
        except Exception:
            logger.exception("Madan AI Rust proxy request failed")
            return 502, {"detail": "Madan AI Rust service request failed."}

    loop = asyncio.get_running_loop()
    status_code, result = await loop.run_in_executor(None, _send)
    if status_code >= 400:
        detail = result.get("detail", result) if isinstance(result, dict) else result
        raise HTTPException(status_code=status_code, detail=detail)
    return result


@app.get("/api/madan-ai/health")
async def madan_ai_rust_health():
    return await _madan_ai_rust_request("health")


@app.get("/api/madan-ai/config")
async def madan_ai_rust_config():
    return await _madan_ai_rust_request("api/config")


@app.post("/api/madan-ai/analyse")
async def madan_ai_rust_analyse(payload: Dict[str, Any] = Body(...)):
    return await _madan_ai_rust_request("api/analyse", payload)


@app.post("/api/madan-ai/dpr-draft")
async def madan_ai_rust_dpr_draft(payload: Dict[str, Any] = Body(...)):
    return await _madan_ai_rust_request("api/dpr-draft", payload)


@app.post("/api/madan-ai/water-flow")
async def madan_ai_rust_water_flow(payload: Dict[str, Any] = Body(...)):
    return await _madan_ai_rust_request("api/water-flow", payload)


# --- STATIC FILES ---
@app.get("/", response_class=HTMLResponse)
async def get_root_html():
    return await get_app_html()

@app.get("/favicon.ico")
async def favicon():
    return JSONResponse(content={}, status_code=204)


@app.head("/favicon.ico")
async def head_favicon():
    return JSONResponse(content={}, status_code=204)

app.mount("/photos", StaticFiles(directory=PHOTOS_DIR), name="photos")
app.mount("/", StaticFiles(directory=BASE_DIR, html=True), name="static")

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=3000)

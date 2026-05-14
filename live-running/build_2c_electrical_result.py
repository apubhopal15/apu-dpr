#!/usr/bin/env python3
"""
Build the persistent APU 2C Electrical final result on the server.

This script is intended to run from /home/ubuntu/apu-dpr after a source zip is
uploaded. It reuses the server's existing DB schedule and CAD parsers from
main.py, then writes JSON, XLSX, and HTML outputs under data/final_results.
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import math
import os
import sys
import traceback
import zipfile
from collections import defaultdict
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from openpyxl.utils import get_column_letter


PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import main  # noqa: E402  Reuse the live app parsing functions.


def now_ist() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M IST")


def load_manifest(source_dir: Path) -> dict:
    path = source_dir / "manifest.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def clean_number(value) -> float:
    try:
        if value in (None, ""):
            return 0.0
        return float(str(value).replace(",", "").strip())
    except Exception:
        return 0.0


def db_sheet_by_name(wb, names):
    wanted = {" ".join(str(n).split()).strip().lower() for n in names}
    for ws in wb.worksheets:
        cleaned = " ".join(str(ws.title).split()).strip().lower()
        if cleaned in wanted:
            return ws
    for ws in wb.worksheets:
        cleaned = " ".join(str(ws.title).split()).strip().lower()
        if any(name in cleaned for name in wanted):
            return ws
    return None


def recompute_db_summary(db_result: dict) -> dict:
    qty_cols = db_result.get("qtyColumns") or []
    rows = [r for r in db_result.get("rows") or [] if not r.get("isTotal")]
    quantities = {c.get("key"): 0.0 for c in qty_cols}
    for row in rows:
        row_qty = row.get("quantities") or {}
        for c in qty_cols:
            key = c.get("key")
            quantities[key] += clean_number(row_qty.get(key))

    def bucket_total(bucket: str) -> float:
        return sum(quantities.get(c.get("key"), 0.0) for c in qty_cols if c.get("bucket") == bucket)

    locations = sorted({str(r.get("location") or "").strip() for r in rows if str(r.get("location") or "").strip()})
    total_db = bucket_total("DB")
    total_incomer = bucket_total("INCOMER")
    total_outgoing = bucket_total("OUTGOING")
    return {
        "dbRows": len(rows),
        "locationCount": len(locations),
        "locations": locations,
        "totalDb": total_db,
        "totalIncomer": total_incomer,
        "totalOutgoing": total_outgoing,
        "totalItems": total_db + total_incomer + total_outgoing,
        "quantities": quantities,
    }


def db_qty_key(label: str, letter: str) -> str:
    base = main._db_slug(label) if hasattr(main, "_db_slug") else "".join(ch if ch.isalnum() else "_" for ch in label.lower())
    return f"{base}_{letter.lower()}"


def complete_db_bucket(col: int) -> str:
    if 7 <= col <= 33:
        return "DB"
    if col == 34:
        return "DB_TOTAL"
    if 35 <= col <= 49:
        return "INCOMER"
    if 50 <= col <= 55 or col == 64:
        return "OUTGOING_C_CURVE"
    if 56 <= col <= 63:
        return "OUTGOING_D_CURVE"
    return "GENERAL"


def build_complete_db_columns(ws) -> list[dict]:
    columns = [
        {"key": "location", "label": "Location", "group": "", "bucket": "META", "letter": "B", "index": 2},
        {"key": "floor", "label": "Floor", "group": "", "bucket": "META", "letter": "C", "index": 3},
        {"key": "dbName", "label": "DB Name", "group": "", "bucket": "META", "letter": "D", "index": 4},
        {"key": "dbType", "label": "DB Type", "group": "", "bucket": "META", "letter": "E", "index": 5},
    ]
    max_col = min(ws.max_column or 64, 90)
    last_by_row = {2: "", 3: "", 4: "", 5: ""}
    for col in range(7, max_col + 1):
        parts = []
        for row in (2, 3, 4, 5):
            val = main._excel_cell_text(ws.cell(row, col).value)
            if val:
                last_by_row[row] = val
            elif row in (2, 3):
                val = last_by_row.get(row, "")
            if val and (not parts or parts[-1] != val):
                parts.append(val)
        letter = get_column_letter(col)
        label = " ".join(parts).strip() or f"Column {letter}"
        columns.append({
            "key": db_qty_key(label, letter),
            "label": label,
            "group": parts[0] if parts else "",
            "rating": parts[-1] if parts else "",
            "bucket": complete_db_bucket(col),
            "letter": letter,
            "index": col,
        })
    return columns


def sum_cols(row, qty_columns, bucket):
    return sum(clean_number(row["quantities"].get(c["key"])) for c in qty_columns if c.get("bucket") == bucket)


def parse_complete_db_schedule_sheet(ws) -> dict:
    columns = build_complete_db_columns(ws)
    qty_columns = [c for c in columns if c.get("bucket") != "META"]
    db_cols = [c for c in qty_columns if c.get("bucket") == "DB"]
    db_total_cols = [c for c in qty_columns if c.get("bucket") == "DB_TOTAL"]
    detail_rows = []
    gfc_rows = []
    current_location = ""
    current_floor = ""

    for row_num in range(6, (ws.max_row or 6) + 1):
        raw_location = main._excel_cell_text(ws.cell(row_num, 2).value)
        raw_floor = main._excel_cell_text(ws.cell(row_num, 3).value)
        if raw_location:
            current_location = raw_location
        if raw_floor and "TOTAL" not in raw_floor.upper() and "AS PER GFC" not in raw_floor.upper():
            current_floor = raw_floor
        location = raw_location or current_location
        floor = raw_floor or current_floor
        db_name = main._excel_cell_text(ws.cell(row_num, 4).value)
        db_type = main._excel_cell_text(ws.cell(row_num, 5).value)
        row_label = " ".join([location, floor, db_name, db_type]).upper()
        quantities = {c["key"]: clean_number(ws.cell(row_num, c["index"]).value) for c in qty_columns}
        numeric_total = sum(quantities.values())
        if not row_label.strip() or numeric_total == 0:
            continue
        if "TOTAL" in row_label:
            continue

        row = {
            "row": row_num,
            "location": location,
            "boqNo": "",
            "floor": current_floor if "AS PER GFC" in row_label else floor,
            "dbName": db_name,
            "dbType": db_type,
            "quantities": quantities,
            "isTotal": False,
            "isGfcSummary": "AS PER GFC" in row_label,
        }
        db_total_from_total_col = sum_cols(row, db_total_cols, "DB_TOTAL")
        db_total_from_breakdown = sum(clean_number(row["quantities"].get(c["key"])) for c in db_cols)
        row["dbTotal"] = db_total_from_total_col or db_total_from_breakdown
        row["dbBreakdownTotal"] = db_total_from_breakdown
        row["incomerTotal"] = sum_cols(row, qty_columns, "INCOMER")
        row["outgoingCCurveRaw"] = sum_cols(row, qty_columns, "OUTGOING_C_CURVE")
        row["outgoingDCurveRaw"] = sum_cols(row, qty_columns, "OUTGOING_D_CURVE")
        is_udb = "UDB" in f"{db_name} {db_type}".upper()
        row["isUdb"] = is_udb
        row["udbDCurveShift"] = row["outgoingCCurveRaw"] if is_udb else 0
        row["outgoingCCurve"] = row["outgoingCCurveRaw"] - row["udbDCurveShift"]
        row["outgoingDCurve"] = row["outgoingDCurveRaw"] + row["udbDCurveShift"]
        row["outgoingTotal"] = row["outgoingCCurve"] + row["outgoingDCurve"]
        row["rowTotal"] = row["dbTotal"] + row["incomerTotal"] + row["outgoingTotal"]
        row["curveRule"] = "UDB outgoing MCB counted as D-curve" if is_udb else ""
        if row["isGfcSummary"]:
            gfc_rows.append(row)
        elif db_name:
            detail_rows.append(row)

    def summarize(rows):
        locations = sorted({r["location"] for r in rows if r.get("location")})
        out_c_raw = sum(clean_number(r.get("outgoingCCurveRaw")) for r in rows)
        out_d_raw = sum(clean_number(r.get("outgoingDCurveRaw")) for r in rows)
        udb_shift = sum(clean_number(r.get("udbDCurveShift")) for r in rows)
        total_db = sum(clean_number(r.get("dbTotal")) for r in rows)
        total_incomer = sum(clean_number(r.get("incomerTotal")) for r in rows)
        total_out_c = out_c_raw - udb_shift
        total_out_d = out_d_raw + udb_shift
        total_out = total_out_c + total_out_d
        return {
            "dbRows": len(rows),
            "locationCount": len(locations),
            "locations": locations,
            "totalDb": total_db,
            "totalIncomer": total_incomer,
            "totalOutgoing": total_out,
            "totalItems": total_db + total_incomer + total_out,
            "totalOutgoingCCurve": total_out_c,
            "totalOutgoingDCurve": total_out_d,
            "totalOutgoingCCurveRaw": out_c_raw,
            "totalOutgoingDCurveRaw": out_d_raw,
            "udbDCurveShift": udb_shift,
            "udbRows": sum(1 for r in rows if r.get("isUdb")),
        }

    grand_total = {
        "row": None,
        "location": "GRAND TOTAL",
        "boqNo": "",
        "floor": "",
        "dbName": "Calculated from complete D&B schedule detail rows",
        "dbType": "",
        "quantities": {},
        "isTotal": True,
    }
    summary = summarize(detail_rows)
    grand_total.update({
        "dbTotal": summary["totalDb"],
        "incomerTotal": summary["totalIncomer"],
        "outgoingCCurve": summary["totalOutgoingCCurve"],
        "outgoingDCurve": summary["totalOutgoingDCurve"],
        "outgoingTotal": summary["totalOutgoing"],
        "rowTotal": summary["totalItems"],
    })
    return {
        "sourceSheet": ws.title,
        "mode": "complete_d_b_schedule",
        "basis": "Detail DB rows from D & B Schedule _2C. TOTAL and As per GFC Drawing summary rows are excluded from final totals to avoid double counting.",
        "curveRule": "All UDB outgoing MCB quantities are counted as D-curve, even where the workbook places them under C-curve columns.",
        "columns": columns,
        "qtyColumns": qty_columns,
        "rows": detail_rows + [grand_total],
        "detailRows": detail_rows,
        "gfcSummaryRows": gfc_rows,
        "grandTotal": grand_total,
        "summary": summary,
        "gfcSummary": summarize(gfc_rows),
    }


def parse_db_schedule(workbook_path: Path) -> dict:
    wb = load_workbook(workbook_path, data_only=True, read_only=False)
    schedule_sheet = db_sheet_by_name(wb, ["D & B Schedule _2C", "D&B Schedule", "DB Schedule", "D and B Schedule"])
    if schedule_sheet is None:
        content = workbook_path.read_bytes()
        parsed = main.parse_db_schedule_workbook(content)
    else:
        parsed = parse_complete_db_schedule_sheet(schedule_sheet)
        qty_sheet = db_sheet_by_name(wb, ["DB QTY DETAIL"])
        if qty_sheet is not None:
            parsed["dbQtyDetailReference"] = main.parse_db_qty_detail_sheet(qty_sheet)
    parsed["fileName"] = workbook_path.name
    parsed["parsedAt"] = now_ist()
    parsed["recomputedSummary"] = parsed.get("summary") or recompute_db_summary(parsed)
    return parsed


def parse_dxf_file(path: Path, rel_path: str, drawing_scale: str = "1000") -> dict:
    result = fast_parse_dxf_file(path, drawing_scale)
    result["sourcePath"] = rel_path
    result["building"] = rel_path.split("/", 1)[0] if "/" in rel_path else ""
    result["fileSize"] = path.stat().st_size
    return result


def iter_dxf_pairs(path: Path):
    with path.open("rb") as f:
        while True:
            code = f.readline()
            if not code:
                break
            value = f.readline()
            if not value:
                break
            yield (
                code.decode("latin-1", "ignore").strip(),
                value.decode("latin-1", "ignore").strip(),
            )


def first_pair(pairs, code, default=""):
    code = str(code)
    for c, value in pairs:
        if c == code:
            return value
    return default


def values_for(pairs, code):
    code = str(code)
    return [value for c, value in pairs if c == code]


def fast_parse_dxf_file(path: Path, drawing_scale: str = "1000") -> dict:
    """Streaming DXF counter for very large text DXFs.

    The live app parser is excellent for normal-size files, but these drawings
    are multi-GB uncompressed as a set. This parser intentionally counts the
    core QTO entities without loading a whole file into memory.
    """
    scale = clean_number(drawing_scale) or 1000.0
    block_counts = {}
    text_counts = {}
    layer_lengths = {}
    entity_type_counts = defaultdict(int)
    layer_names = set()
    positions = []
    section = ""
    expect_section_name = False
    current = None

    def add_length(layer, raw_len, segments=1):
        if raw_len <= 0:
            return
        rec = layer_lengths.setdefault(layer or "0", {
            "layer": layer or "0",
            "rawLength": 0.0,
            "segments": 0,
            "category": main._cad_category(layer or ""),
        })
        rec["rawLength"] += raw_len
        rec["segments"] += max(1, int(segments or 1))

    def finalize(ent):
        if not ent:
            return
        etype = ent.get("type", "").upper()
        pairs = ent.get("pairs") or []
        layer = first_pair(pairs, "8", "0") or "0"
        layer_names.add(layer)

        if etype == "INSERT":
            raw_name = main._excel_cell_text(first_pair(pairs, "2", "UNKNOWN_BLOCK"))
            row_count = max(1, int(clean_number(first_pair(pairs, "70", "1")) or 1))
            col_count = max(1, int(clean_number(first_pair(pairs, "71", "1")) or 1))
            qty = row_count * col_count
            key = f"{raw_name}||{layer}"
            rec = block_counts.setdefault(key, {
                "name": raw_name,
                "rawName": raw_name,
                "layer": layer,
                "qty": 0,
                "attrs": {},
                "category": main._cad_category(f"{raw_name} {layer}"),
            })
            rec["qty"] += max(1, qty)
            try:
                positions.append({
                    "name": raw_name,
                    "layer": layer,
                    "x": clean_number(first_pair(pairs, "10", "0")),
                    "y": clean_number(first_pair(pairs, "20", "0")),
                })
            except Exception:
                pass

        elif etype in {"TEXT", "MTEXT"}:
            text = main._cad_clean_text(" ".join(values_for(pairs, "1") + values_for(pairs, "3")))
            if main._cad_significant_text(text):
                key = f"{text}||{layer}"
                rec = text_counts.setdefault(key, {
                    "text": text,
                    "layer": layer,
                    "qty": 0,
                    "category": main._cad_category(f"{text} {layer}"),
                })
                rec["qty"] += 1

        elif etype == "LINE":
            pts = [
                (clean_number(first_pair(pairs, "10", "0")), clean_number(first_pair(pairs, "20", "0"))),
                (clean_number(first_pair(pairs, "11", "0")), clean_number(first_pair(pairs, "21", "0"))),
            ]
            add_length(layer, main._cad_length(pts), 1)

        elif etype == "LWPOLYLINE":
            pts = []
            x = None
            for c, value in pairs:
                if c == "10":
                    x = clean_number(value)
                elif c == "20" and x is not None:
                    pts.append((x, clean_number(value)))
                    x = None
            flags = int(clean_number(first_pair(pairs, "70", "0")) or 0)
            if pts:
                add_length(layer, main._cad_length(pts, closed=bool(flags & 1)), max(1, len(pts) - 1))

        elif etype == "ARC":
            radius = clean_number(first_pair(pairs, "40", "0"))
            start = clean_number(first_pair(pairs, "50", "0"))
            end = clean_number(first_pair(pairs, "51", "0"))
            span = (end - start) % 360
            add_length(layer, radius * math.radians(span), 1)

    for code, value in iter_dxf_pairs(path):
        up = value.upper()
        if expect_section_name and code == "2":
            section = up
            expect_section_name = False
            continue
        if code == "0" and up == "SECTION":
            finalize(current)
            current = None
            expect_section_name = True
            continue
        if code == "0" and up == "ENDSEC":
            finalize(current)
            current = None
            section = ""
            expect_section_name = False
            continue
        if section != "ENTITIES":
            continue
        if code == "0":
            finalize(current)
            current = None
            entity_type_counts[up] += 1
            if up in {"INSERT", "TEXT", "MTEXT", "LINE", "LWPOLYLINE", "ARC"}:
                current = {"type": up, "pairs": []}
            continue
        if current is not None:
            current["pairs"].append((code, value))
    finalize(current)

    qto_items = []
    sr = 1
    for rec in sorted(block_counts.values(), key=lambda r: (-r["qty"], r["category"], r["name"])):
        qto_items.append({
            "srNo": sr,
            "type": "EQUIPMENT",
            "category": rec["category"],
            "description": main._cad_description(rec["name"], rec.get("attrs"), rec["layer"]),
            "blockName": rec["name"],
            "rawBlockName": rec.get("rawName"),
            "layer": rec["layer"],
            "unit": "Nos.",
            "qty": rec["qty"],
            "remarks": f"streaming DXF block count from layer {rec['layer']}",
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
            "remarks": f"streaming DXF: {rec['segments']} segment(s), divisor scale {scale:g}",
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
            "remarks": f"streaming DXF text count from layer {rec['layer']}",
        })
        sr += 1

    return {
        "ok": True,
        "summary": {
            "fileName": path.name,
            "parser": "server-streaming-dxf",
            "totalBlocks": len(block_counts),
            "totalEquipment": sum(r["qty"] for r in block_counts.values()),
            "totalLayers": len(layer_lengths),
            "layerNames": sorted(layer_names),
            "textCount": sum(r["qty"] for r in text_counts.values()),
            "totalEntities": sum(entity_type_counts.values()),
            "entityTypes": dict(entity_type_counts),
            "parsedAt": now_ist(),
        },
        "qtoItems": qto_items,
        "positions": positions[:1000],
        "legendItems": [i for i in qto_items if i["type"] in {"EQUIPMENT", "TEXT"}][:500],
    }


def parse_dwg_file(path: Path, rel_path: str, drawing_scale: str = "1000") -> dict:
    result = main._cad_parse_saved_dwg(str(path), path.name, drawing_scale)
    if isinstance(result, dict):
        result["sourcePath"] = rel_path
        result["building"] = rel_path.split("/", 1)[0] if "/" in rel_path else ""
        result["fileSize"] = path.stat().st_size
    return result


def consolidate_cad(parsed_drawings: list[dict]) -> tuple[list[dict], list[dict], dict]:
    raw_rows = []
    grouped = {}
    category_totals = defaultdict(lambda: {"equipmentQty": 0.0, "lengthRm": 0.0, "textQty": 0.0, "rows": 0})
    for drawing in parsed_drawings:
        source_path = drawing.get("sourcePath", "")
        building = drawing.get("building", "")
        for item in drawing.get("qtoItems") or []:
            qty = clean_number(item.get("qty"))
            row = {
                "building": building,
                "sourcePath": source_path,
                "type": item.get("type", ""),
                "category": item.get("category", ""),
                "description": item.get("description", ""),
                "blockName": item.get("blockName", ""),
                "rawBlockName": item.get("rawBlockName", ""),
                "layer": item.get("layer", ""),
                "unit": item.get("unit", ""),
                "qty": qty,
                "remarks": item.get("remarks", ""),
            }
            raw_rows.append(row)
            key = (
                row["type"],
                row["category"],
                row["description"],
                row["blockName"],
                row["layer"],
                row["unit"],
            )
            rec = grouped.setdefault(
                key,
                {
                    "type": row["type"],
                    "category": row["category"],
                    "description": row["description"],
                    "blockName": row["blockName"],
                    "layer": row["layer"],
                    "unit": row["unit"],
                    "qty": 0.0,
                    "drawingCount": 0,
                    "drawings": set(),
                },
            )
            rec["qty"] += qty
            rec["drawings"].add(source_path)
            cat = category_totals[row["category"] or "GENERAL"]
            cat["rows"] += 1
            if row["type"] == "LENGTH":
                cat["lengthRm"] += qty
            elif row["type"] == "TEXT":
                cat["textQty"] += qty
            else:
                cat["equipmentQty"] += qty

    consolidated = []
    for rec in grouped.values():
        drawings = sorted(rec.pop("drawings"))
        rec["drawingCount"] = len(drawings)
        rec["drawings"] = "; ".join(drawings[:12]) + (" ..." if len(drawings) > 12 else "")
        consolidated.append(rec)
    consolidated.sort(key=lambda r: (r["category"], r["type"], -r["qty"], r["description"]))
    raw_rows.sort(key=lambda r: (r["building"], r["sourcePath"], r["category"], r["type"], r["description"]))

    category_rows = []
    for category, rec in sorted(category_totals.items()):
        category_rows.append({"category": category, **rec})
    return raw_rows, consolidated, {"categoryTotals": category_rows}


def sheet_setup(ws, freeze="A2"):
    ws.freeze_panes = freeze
    ws.sheet_view.showGridLines = False


def write_rows(ws, headers, rows, title=None):
    thin = Side(style="thin", color="D9E2F3")
    header_fill = PatternFill("solid", fgColor="1B3A6B")
    title_fill = PatternFill("solid", fgColor="F4F7FB")
    row_start = 1
    if title:
        ws.cell(1, 1, title)
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max(1, len(headers)))
        ws.cell(1, 1).font = Font(bold=True, size=13, color="1B3A6B")
        ws.cell(1, 1).fill = title_fill
        row_start = 3
    for col, header in enumerate(headers, 1):
        cell = ws.cell(row_start, col, header)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = Border(top=thin, left=thin, right=thin, bottom=thin)
    for r_idx, row in enumerate(rows, row_start + 1):
        for c_idx, header in enumerate(headers, 1):
            val = row.get(header, "")
            cell = ws.cell(r_idx, c_idx, val)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.border = Border(top=thin, left=thin, right=thin, bottom=thin)
    for col_idx, header in enumerate(headers, 1):
        max_len = len(str(header))
        for r in range(row_start + 1, min(ws.max_row, row_start + 80) + 1):
            max_len = max(max_len, len(str(ws.cell(r, col_idx).value or "")))
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max(max_len + 2, 10), 48)
    ws.auto_filter.ref = f"A{row_start}:{get_column_letter(len(headers))}{max(row_start, ws.max_row)}"


def export_xlsx(output_path: Path, result: dict):
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws.sheet_view.showGridLines = False
    title = "APU Bhopal - 2C Electrical Final Result"
    ws["A1"] = title
    ws["A1"].font = Font(bold=True, size=15, color="1B3A6B")
    ws["A2"] = f"Generated: {result['generatedAt']}"
    ws["A3"] = f"DB schedule: {result['dbSchedule'].get('fileName', '')}"
    summary = result["summary"]
    summary_rows = [
        ("DB Panels", summary["db"]["totalDb"]),
        ("Incomer / RCBO", summary["db"]["totalIncomer"]),
        ("Outgoing MCB", summary["db"]["totalOutgoing"]),
        ("Outgoing MCB C-Curve", summary["db"].get("totalOutgoingCCurve", "")),
        ("Outgoing MCB D-Curve", summary["db"].get("totalOutgoingDCurve", "")),
        ("UDB C-to-D Curve Shift", summary["db"].get("udbDCurveShift", "")),
        ("UDB Rows", summary["db"].get("udbRows", "")),
        ("DB Total Items", summary["db"]["totalItems"]),
        ("CAD Drawings Parsed", summary["cad"]["drawingsParsed"]),
        ("CAD QTO Rows", summary["cad"]["qtoRows"]),
        ("CAD Equipment Qty", summary["cad"]["equipmentQty"]),
        ("CAD Length Rm", summary["cad"]["lengthRm"]),
        ("Parse Errors", len(result.get("parseErrors") or [])),
    ]
    for idx, (label, value) in enumerate(summary_rows, 5):
        ws.cell(idx, 1, label).font = Font(bold=True)
        ws.cell(idx, 2, value)
    ws.column_dimensions["A"].width = 28
    ws.column_dimensions["B"].width = 18

    db = result["dbSchedule"]
    db_rows = []
    for row in db.get("rows") or []:
        db_rows.append({
            "Location": row.get("location", ""),
            "BOQ No.": row.get("boqNo", ""),
            "Floor": row.get("floor", ""),
            "DB Name": row.get("dbName", ""),
            "DB Type": row.get("dbType", ""),
            "DB Total": row.get("dbTotal", 0),
            "Incomer": row.get("incomerTotal", 0),
            "Outgoing C-Curve": row.get("outgoingCCurve", ""),
            "Outgoing D-Curve": row.get("outgoingDCurve", ""),
            "UDB Shift C to D": row.get("udbDCurveShift", ""),
            "Outgoing": row.get("outgoingTotal", 0),
            "Total": row.get("rowTotal", 0),
            "Curve Rule": row.get("curveRule", ""),
            "Total Row": "YES" if row.get("isTotal") else "",
            "Source Row": row.get("row", ""),
        })
    ws_db = wb.create_sheet("DB Rows")
    write_rows(ws_db, ["Location", "BOQ No.", "Floor", "DB Name", "DB Type", "DB Total", "Incomer", "Outgoing C-Curve", "Outgoing D-Curve", "UDB Shift C to D", "Outgoing", "Total", "Curve Rule", "Total Row", "Source Row"], db_rows, "Complete DB/MCB Schedule Rows")
    sheet_setup(ws_db, "A4")

    qty_headers = ["Location", "BOQ No.", "Floor", "DB Name"] + [c.get("label") or c.get("key") for c in db.get("qtyColumns") or []]
    qty_rows = []
    for row in db.get("rows") or []:
        rec = {
            "Location": row.get("location", ""),
            "BOQ No.": row.get("boqNo", ""),
            "Floor": row.get("floor", ""),
            "DB Name": row.get("dbName", ""),
        }
        for c in db.get("qtyColumns") or []:
            rec[c.get("label") or c.get("key")] = row.get("quantities", {}).get(c.get("key"), 0)
        qty_rows.append(rec)
    ws_qty = wb.create_sheet("DB Qty Detail")
    write_rows(ws_qty, qty_headers, qty_rows, "Complete DB Quantity Detail")
    sheet_setup(ws_qty, "E4")

    gfc_rows = []
    for row in db.get("gfcSummaryRows") or []:
        gfc_rows.append({
            "Location": row.get("location", ""),
            "Floor": row.get("floor", ""),
            "DB Total": row.get("dbTotal", 0),
            "Incomer": row.get("incomerTotal", 0),
            "Outgoing C-Curve Raw": row.get("outgoingCCurveRaw", 0),
            "Outgoing D-Curve Raw": row.get("outgoingDCurveRaw", 0),
            "Outgoing Total": row.get("outgoingTotal", 0),
            "Source Row": row.get("row", ""),
        })
    ws_gfc = wb.create_sheet("GFC Summary Rows")
    write_rows(ws_gfc, ["Location", "Floor", "DB Total", "Incomer", "Outgoing C-Curve Raw", "Outgoing D-Curve Raw", "Outgoing Total", "Source Row"], gfc_rows, "As per GFC Drawing Rows (reference only, not included in final totals)")
    sheet_setup(ws_gfc, "A4")

    drawing_rows = []
    for d in result.get("cadDrawings") or []:
        s = d.get("summary") or {}
        drawing_rows.append({
            "Building": d.get("building", ""),
            "Source Path": d.get("sourcePath", ""),
            "Parser": s.get("parser", ""),
            "QTO Rows": len(d.get("qtoItems") or []),
            "Equipment Qty": s.get("totalEquipment", 0),
            "Block Groups": s.get("totalBlocks", 0),
            "Length Layers": s.get("totalLayers", 0),
            "Text Count": s.get("textCount", 0),
            "Entities": s.get("totalEntities", 0),
        })
    ws_draw = wb.create_sheet("CAD Drawings")
    write_rows(ws_draw, list(drawing_rows[0].keys()) if drawing_rows else ["Building", "Source Path"], drawing_rows, "CAD Drawing Parse Summary")
    sheet_setup(ws_draw, "A4")

    ws_cons = wb.create_sheet("CAD Consolidated")
    cons_rows = [{k.title().replace("_", " "): v for k, v in r.items()} for r in result.get("cadConsolidated") or []]
    cons_headers = list(cons_rows[0].keys()) if cons_rows else ["Type", "Category", "Description", "Qty"]
    write_rows(ws_cons, cons_headers, cons_rows, "Consolidated CAD QTO")
    sheet_setup(ws_cons, "A4")

    ws_raw = wb.create_sheet("CAD Raw QTO")
    raw_rows = [{k.title().replace("_", " "): v for k, v in r.items()} for r in result.get("cadRawRows") or []]
    raw_headers = list(raw_rows[0].keys()) if raw_rows else ["Building", "Source Path", "Type", "Category", "Description", "Qty"]
    write_rows(ws_raw, raw_headers, raw_rows, "Raw CAD QTO Rows")
    sheet_setup(ws_raw, "A4")

    issue_rows = []
    for item in result.get("excludedSources") or []:
        issue_rows.append({"Kind": "Excluded", "Path": item.get("path", ""), "Reason": item.get("reason", "")})
    for item in result.get("parseErrors") or []:
        issue_rows.append({"Kind": "Parse Error", "Path": item.get("path", ""), "Reason": item.get("error", "")})
    ws_issues = wb.create_sheet("Source Notes")
    write_rows(ws_issues, ["Kind", "Path", "Reason"], issue_rows, "Source Notes / Parse Issues")
    sheet_setup(ws_issues, "A4")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(output_path)


def export_html(output_path: Path, result: dict, xlsx_name: str, json_name: str):
    summary = result["summary"]
    db = summary["db"]
    cad = summary["cad"]
    category_rows = result.get("cadCategoryTotals") or []

    def card(label, value):
        return f"<div class='card'><div class='label'>{html.escape(label)}</div><div class='value'>{html.escape(str(value))}</div></div>"

    cats = "".join(
        "<tr>"
        f"<td>{html.escape(str(r.get('category', '')))}</td>"
        f"<td>{r.get('equipmentQty', 0)}</td>"
        f"<td>{round(r.get('lengthRm', 0), 2)}</td>"
        f"<td>{r.get('textQty', 0)}</td>"
        f"<td>{r.get('rows', 0)}</td>"
        "</tr>"
        for r in category_rows
    )
    top_drawings = sorted(
        result.get("cadDrawings") or [],
        key=lambda d: len(d.get("qtoItems") or []),
        reverse=True,
    )[:25]
    drawings = "".join(
        "<tr>"
        f"<td>{html.escape(str(d.get('building', '')))}</td>"
        f"<td>{html.escape(str(d.get('sourcePath', '')))}</td>"
        f"<td>{len(d.get('qtoItems') or [])}</td>"
        f"<td>{html.escape(str((d.get('summary') or {}).get('parser', '')))}</td>"
        "</tr>"
        for d in top_drawings
    )
    errors = "".join(
        f"<li><b>{html.escape(str(e.get('path', '')))}</b>: {html.escape(str(e.get('error', '')))}</li>"
        for e in result.get("parseErrors") or []
    ) or "<li>No parser errors recorded.</li>"

    output_path.write_text(
        f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>APU 2C Electrical Final Result</title>
  <style>
    body {{ margin:0; font-family: Arial, sans-serif; color:#1d2733; background:#f6f8fb; }}
    header {{ background:#173b6d; color:#fff; padding:24px 28px; }}
    h1 {{ margin:0 0 6px; font-size:24px; }}
    main {{ padding:24px 28px; max-width:1280px; margin:auto; }}
    .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:12px; margin:18px 0 24px; }}
    .card {{ background:#fff; border:1px solid #dbe4ef; border-radius:8px; padding:14px; }}
    .label {{ color:#5c6b7a; font-size:12px; font-weight:700; text-transform:uppercase; }}
    .value {{ color:#173b6d; font-size:26px; font-weight:800; margin-top:6px; }}
    section {{ background:#fff; border:1px solid #dbe4ef; border-radius:8px; padding:18px; margin:16px 0; overflow:auto; }}
    h2 {{ margin:0 0 12px; font-size:18px; color:#173b6d; }}
    table {{ border-collapse:collapse; width:100%; font-size:13px; }}
    th, td {{ border:1px solid #dbe4ef; padding:8px 10px; vertical-align:top; }}
    th {{ background:#eef4fb; text-align:left; }}
    a {{ color:#0b66c3; font-weight:700; }}
    .links a {{ margin-right:18px; }}
  </style>
</head>
<body>
  <header>
    <h1>APU Bhopal - 2C Electrical Final Result</h1>
    <div>Generated {html.escape(result['generatedAt'])} | Source: {html.escape(result.get('sourceName', ''))}</div>
  </header>
  <main>
    <p class="links">
      <a href="/data/final_results/{html.escape(xlsx_name)}">Download Excel Result</a>
      <a href="/data/final_results/{html.escape(json_name)}">Download JSON Result</a>
    </p>
    <div class="grid">
      {card('DB Panels', db['totalDb'])}
      {card('Incomer / RCBO', db['totalIncomer'])}
      {card('Outgoing MCB', db['totalOutgoing'])}
      {card('MCB C-Curve', db.get('totalOutgoingCCurve', ''))}
      {card('MCB D-Curve', db.get('totalOutgoingDCurve', ''))}
      {card('UDB C-to-D Shift', db.get('udbDCurveShift', ''))}
      {card('DB Total Items', db['totalItems'])}
      {card('CAD Drawings Parsed', cad['drawingsParsed'])}
      {card('CAD QTO Rows', cad['qtoRows'])}
      {card('CAD Equipment Qty', cad['equipmentQty'])}
      {card('CAD Length Rm', round(cad['lengthRm'], 2))}
    </div>
    <section>
      <h2>DB / MCB Basis</h2>
      <p>{html.escape(str(result.get('dbSchedule', {}).get('basis', '')))}</p>
      <p>{html.escape(str(result.get('dbSchedule', {}).get('curveRule', '')))}</p>
    </section>
    <section>
      <h2>CAD Category Totals</h2>
      <table><thead><tr><th>Category</th><th>Equipment Qty</th><th>Length Rm</th><th>Text Qty</th><th>Rows</th></tr></thead><tbody>{cats}</tbody></table>
    </section>
    <section>
      <h2>Top Parsed Drawings</h2>
      <table><thead><tr><th>Building</th><th>Source Path</th><th>QTO Rows</th><th>Parser</th></tr></thead><tbody>{drawings}</tbody></table>
    </section>
    <section>
      <h2>Notes</h2>
      <ul>{errors}</ul>
      <p>Excluded duplicate/test DXF sources are listed inside the Excel workbook on the Source Notes sheet.</p>
    </section>
  </main>
</body>
</html>
""",
        encoding="utf-8",
    )


def db_summary_payload(db_summary: dict) -> dict:
    return {
        "totalDb": db_summary.get("totalDb", 0),
        "totalIncomer": db_summary.get("totalIncomer", 0),
        "totalOutgoing": db_summary.get("totalOutgoing", 0),
        "totalItems": db_summary.get("totalItems", 0),
        "totalOutgoingCCurve": db_summary.get("totalOutgoingCCurve", 0),
        "totalOutgoingDCurve": db_summary.get("totalOutgoingDCurve", 0),
        "totalOutgoingCCurveRaw": db_summary.get("totalOutgoingCCurveRaw", 0),
        "totalOutgoingDCurveRaw": db_summary.get("totalOutgoingDCurveRaw", 0),
        "udbDCurveShift": db_summary.get("udbDCurveShift", 0),
        "udbRows": db_summary.get("udbRows", 0),
        "dbRows": db_summary.get("dbRows", 0),
        "locations": db_summary.get("locations", []),
    }


def save_result_files(out_dir: Path, name: str, result: dict):
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / f"{name}.json"
    xlsx_path = out_dir / f"{name}.xlsx"
    html_path = PROJECT_ROOT / "2c-electrical-final.html"
    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    export_xlsx(xlsx_path, result)
    export_html(html_path, result, xlsx_path.name, json_path.name)
    return json_path, xlsx_path, html_path


def main_cli():
    parser = argparse.ArgumentParser()
    parser.add_argument("--zip", help="Uploaded source zip")
    parser.add_argument("--workbook", help="Standalone DB schedule workbook path")
    parser.add_argument("--reuse-cad-json", help="Existing result JSON whose CAD calculation should be reused")
    parser.add_argument("--out-dir", default=str(PROJECT_ROOT / "data" / "final_results"))
    parser.add_argument("--name", default="2c_electrical_final_result")
    parser.add_argument(
        "--skip-dwg",
        action="store_true",
        help="Do not attempt DWG conversion. DWG-only files are reported as parse notes.",
    )
    parser.add_argument(
        "--reuse-extracted",
        action="store_true",
        help="Reuse data/final_results/2c_electrical_sources if already extracted.",
    )
    args = parser.parse_args()

    out_dir = Path(args.out_dir).resolve()

    if args.reuse_cad_json:
        if not args.workbook:
            raise SystemExit("--workbook is required with --reuse-cad-json")
        existing_path = Path(args.reuse_cad_json).resolve()
        workbook_path = Path(args.workbook).resolve()
        result = json.loads(existing_path.read_text(encoding="utf-8"))
        db_result = parse_db_schedule(workbook_path)
        db_summary = db_result.get("summary") or db_result.get("recomputedSummary") or {}
        result["ok"] = True
        result["sourceName"] = f"{result.get('sourceName', existing_path.name)} + {workbook_path.name}"
        result["generatedAt"] = now_ist()
        result["dbSchedule"] = db_result
        result.setdefault("summary", {})
        result["summary"]["db"] = db_summary_payload(db_summary)
        result.setdefault("notes", [])
        result["notes"].append("DB/MCB recalculated from complete D&B schedule; UDB outgoing MCB counted as D-curve.")
        json_path, xlsx_path, html_path = save_result_files(out_dir, args.name, result)
        print(json.dumps({
            "ok": True,
            "json": str(json_path),
            "xlsx": str(xlsx_path),
            "html": str(html_path),
            "summary": result["summary"],
            "parseErrors": result.get("parseErrors", []),
        }, ensure_ascii=False, indent=2))
        return

    if not args.zip:
        raise SystemExit("--zip is required unless --reuse-cad-json is used")
    source_zip = Path(args.zip).resolve()
    source_dir = out_dir / "2c_electrical_sources"
    if args.reuse_extracted and (source_dir / "manifest.json").exists():
        pass
    elif source_dir.exists():
        import shutil

        shutil.rmtree(source_dir)
        source_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(source_zip, "r") as zf:
            zf.extractall(source_dir)
    else:
        source_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(source_zip, "r") as zf:
            zf.extractall(source_dir)

    manifest = load_manifest(source_dir)
    workbook_rel = manifest.get("workbook")
    if not workbook_rel:
        raise SystemExit("manifest.json must include workbook")
    workbook_path = source_dir / workbook_rel
    db_result = parse_db_schedule(workbook_path)

    parsed_drawings = []
    parse_errors = []
    for rec in manifest.get("includedDxf", []):
        rel = rec.get("path")
        try:
            parsed_drawings.append(parse_dxf_file(source_dir / rel, rel.replace("\\", "/")))
        except Exception as exc:
            parse_errors.append({"path": rel, "error": str(exc), "trace": traceback.format_exc()[-2000:]})

    for rec in manifest.get("includedDwgOnly", []):
        rel = rec.get("path")
        if args.skip_dwg:
            parse_errors.append({
                "path": rel,
                "error": "DWG-only source not parsed",
                "detail": "Skipped to avoid external DWG conversion. Upload/export DXF for this drawing to include it in calculated CAD QTO.",
            })
            continue
        try:
            result = parse_dwg_file(source_dir / rel, rel.replace("\\", "/"))
            if result and result.get("ok"):
                parsed_drawings.append(result)
            else:
                parse_errors.append({"path": rel, "error": (result or {}).get("error", "DWG parse failed"), "detail": (result or {}).get("instruction", "")})
        except Exception as exc:
            parse_errors.append({"path": rel, "error": str(exc), "trace": traceback.format_exc()[-2000:]})

    raw_rows, consolidated, cad_extra = consolidate_cad(parsed_drawings)
    length_rm = sum(clean_number(r.get("qty")) for r in raw_rows if r.get("type") == "LENGTH")
    equipment_qty = sum(clean_number(r.get("qty")) for r in raw_rows if r.get("type") == "EQUIPMENT")
    text_qty = sum(clean_number(r.get("qty")) for r in raw_rows if r.get("type") == "TEXT")
    db_summary = db_result.get("recomputedSummary") or db_result.get("summary") or {}
    result = {
        "ok": True,
        "sourceName": source_zip.name,
        "generatedAt": now_ist(),
        "manifest": manifest,
        "dbSchedule": db_result,
        "cadDrawings": parsed_drawings,
        "cadRawRows": raw_rows,
        "cadConsolidated": consolidated,
        "cadCategoryTotals": cad_extra["categoryTotals"],
        "excludedSources": manifest.get("excludedSources", []),
        "parseErrors": parse_errors,
        "summary": {
            "db": {
                **db_summary_payload(db_summary),
            },
            "cad": {
                "drawingsParsed": len(parsed_drawings),
                "qtoRows": len(raw_rows),
                "equipmentQty": equipment_qty,
                "lengthRm": length_rm,
                "textQty": text_qty,
                "consolidatedRows": len(consolidated),
            },
        },
    }

    json_path, xlsx_path, html_path = save_result_files(out_dir, args.name, result)
    print(json.dumps({
        "ok": True,
        "json": str(json_path),
        "xlsx": str(xlsx_path),
        "html": str(html_path),
        "summary": result["summary"],
        "parseErrors": parse_errors,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main_cli()

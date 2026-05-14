import io
import re
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter


def _text(value, default=""):
    if value is None:
        return default
    return re.sub(r"\s+", " ", str(value)).strip()


def _num(value):
    try:
        text = _text(value).replace(",", "")
        if not text or text == "-":
            return 0.0
        return float(text)
    except Exception:
        return 0.0


def _slug(value):
    text = re.sub(r"[^a-z0-9]+", "_", _text(value).lower()).strip("_")
    return text or "qty"


def _sheet_by_name(wb, names):
    wanted = {re.sub(r"\s+", " ", str(n)).strip().lower() for n in names}
    for ws in wb.worksheets:
        cleaned = re.sub(r"\s+", " ", ws.title).strip().lower()
        if cleaned in wanted:
            return ws
    for ws in wb.worksheets:
        cleaned = re.sub(r"\s+", " ", ws.title).strip().lower()
        if any(n in cleaned for n in wanted):
            return ws
    return None


def _bucket(col):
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


def _columns(ws):
    cols = [
        {"key": "location", "label": "Location", "group": "", "bucket": "META", "letter": "B", "index": 2},
        {"key": "floor", "label": "Floor", "group": "", "bucket": "META", "letter": "C", "index": 3},
        {"key": "dbName", "label": "DB Name", "group": "", "bucket": "META", "letter": "D", "index": 4},
        {"key": "dbType", "label": "DB Type", "group": "", "bucket": "META", "letter": "E", "index": 5},
    ]
    last = {2: "", 3: "", 4: "", 5: ""}
    for col in range(7, min(ws.max_column or 64, 90) + 1):
        parts = []
        for row in (2, 3, 4, 5):
            val = _text(ws.cell(row, col).value)
            if val:
                last[row] = val
            elif row in (2, 3):
                val = last.get(row, "")
            if val and (not parts or parts[-1] != val):
                parts.append(val)
        letter = get_column_letter(col)
        label = " ".join(parts).strip() or f"Column {letter}"
        cols.append({
            "key": f"{_slug(label)}_{letter.lower()}",
            "label": label,
            "group": parts[0] if parts else "",
            "rating": parts[-1] if parts else "",
            "bucket": _bucket(col),
            "letter": letter,
            "index": col,
        })
    return cols


def _sum_bucket(row, qty_cols, bucket):
    return sum(_num(row["quantities"].get(c["key"])) for c in qty_cols if c.get("bucket") == bucket)


def _summarize(rows):
    locations = sorted({r["location"] for r in rows if r.get("location")})
    out_c_raw = sum(_num(r.get("outgoingCCurveRaw")) for r in rows)
    out_d_raw = sum(_num(r.get("outgoingDCurveRaw")) for r in rows)
    udb_shift = sum(_num(r.get("udbDCurveShift")) for r in rows)
    total_db = sum(_num(r.get("dbTotal")) for r in rows)
    total_incomer = sum(_num(r.get("incomerTotal")) for r in rows)
    out_c = out_c_raw - udb_shift
    out_d = out_d_raw + udb_shift
    total_out = out_c + out_d
    return {
        "dbRows": len(rows),
        "locationCount": len(locations),
        "locations": locations,
        "totalDb": total_db,
        "totalIncomer": total_incomer,
        "totalOutgoing": total_out,
        "totalItems": total_db + total_incomer + total_out,
        "totalOutgoingCCurve": out_c,
        "totalOutgoingDCurve": out_d,
        "totalOutgoingCCurveRaw": out_c_raw,
        "totalOutgoingDCurveRaw": out_d_raw,
        "udbDCurveShift": udb_shift,
        "udbRows": sum(1 for r in rows if r.get("isUdb")),
    }


def parse_complete_db_schedule_sheet(ws):
    columns = _columns(ws)
    qty_cols = [c for c in columns if c.get("bucket") != "META"]
    db_cols = [c for c in qty_cols if c.get("bucket") == "DB"]
    db_total_cols = [c for c in qty_cols if c.get("bucket") == "DB_TOTAL"]
    detail_rows = []
    gfc_rows = []
    current_location = ""
    current_floor = ""

    for row_num in range(6, (ws.max_row or 6) + 1):
        raw_location = _text(ws.cell(row_num, 2).value)
        raw_floor = _text(ws.cell(row_num, 3).value)
        if raw_location:
            current_location = raw_location
        if raw_floor and "TOTAL" not in raw_floor.upper() and "AS PER GFC" not in raw_floor.upper():
            current_floor = raw_floor
        location = raw_location or current_location
        floor = raw_floor or current_floor
        db_name = _text(ws.cell(row_num, 4).value)
        db_type = _text(ws.cell(row_num, 5).value)
        row_label = " ".join([location, floor, db_name, db_type]).upper()
        quantities = {c["key"]: _num(ws.cell(row_num, c["index"]).value) for c in qty_cols}
        if not row_label.strip() or sum(quantities.values()) == 0:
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
        db_total_from_total_col = _sum_bucket(row, db_total_cols, "DB_TOTAL")
        db_total_from_breakdown = sum(_num(row["quantities"].get(c["key"])) for c in db_cols)
        row["dbTotal"] = db_total_from_total_col or db_total_from_breakdown
        row["dbBreakdownTotal"] = db_total_from_breakdown
        row["incomerTotal"] = _sum_bucket(row, qty_cols, "INCOMER")
        row["outgoingCCurveRaw"] = _sum_bucket(row, qty_cols, "OUTGOING_C_CURVE")
        row["outgoingDCurveRaw"] = _sum_bucket(row, qty_cols, "OUTGOING_D_CURVE")
        row["isUdb"] = "UDB" in f"{db_name} {db_type}".upper()
        row["udbDCurveShift"] = row["outgoingCCurveRaw"] if row["isUdb"] else 0
        row["outgoingCCurve"] = row["outgoingCCurveRaw"] - row["udbDCurveShift"]
        row["outgoingDCurve"] = row["outgoingDCurveRaw"] + row["udbDCurveShift"]
        row["outgoingTotal"] = row["outgoingCCurve"] + row["outgoingDCurve"]
        row["rowTotal"] = row["dbTotal"] + row["incomerTotal"] + row["outgoingTotal"]
        row["curveRule"] = "UDB outgoing MCB counted as D-curve" if row["isUdb"] else ""
        if row["isGfcSummary"]:
            gfc_rows.append(row)
        elif db_name:
            detail_rows.append(row)

    summary = _summarize(detail_rows)
    grand_total = {
        "row": None,
        "location": "GRAND TOTAL",
        "boqNo": "",
        "floor": "",
        "dbName": "Calculated from complete D&B schedule detail rows",
        "dbType": "",
        "quantities": {},
        "isTotal": True,
        "dbTotal": summary["totalDb"],
        "incomerTotal": summary["totalIncomer"],
        "outgoingCCurve": summary["totalOutgoingCCurve"],
        "outgoingDCurve": summary["totalOutgoingDCurve"],
        "outgoingTotal": summary["totalOutgoing"],
        "rowTotal": summary["totalItems"],
    }
    return {
        "sourceSheet": ws.title,
        "mode": "complete_d_b_schedule",
        "basis": "Detail DB rows from D & B Schedule _2C. TOTAL and As per GFC Drawing summary rows are excluded from final totals to avoid double counting.",
        "curveRule": "All UDB outgoing MCB quantities are counted as D-curve, even where the workbook places them under C-curve columns.",
        "columns": columns,
        "qtyColumns": qty_cols,
        "rows": detail_rows + [grand_total],
        "detailRows": detail_rows,
        "gfcSummaryRows": gfc_rows,
        "grandTotal": grand_total,
        "summary": summary,
        "gfcSummary": _summarize(gfc_rows),
    }


def parse_complete_db_schedule_workbook(content):
    wb = load_workbook(io.BytesIO(content), data_only=True)
    ws = _sheet_by_name(wb, ["D & B Schedule _2C", "D&B Schedule", "DB Schedule", "D and B Schedule"])
    if ws is None:
        return None
    parsed = parse_complete_db_schedule_sheet(ws)
    parsed["sheetNames"] = wb.sheetnames
    return parsed

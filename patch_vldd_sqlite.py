from pathlib import Path

path = Path("main.py")
text = path.read_text()

if "import sqlite3" not in text:
    text = text.replace("import re\n", "import re\nimport sqlite3\nimport uuid\n")

api = r'''
VLDD_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "vldd_records.sqlite3")
VLDD_MIN_DELETE_DAYS = 90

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

@app.delete("/api/vldd/records/{record_id}")
async def vldd_delete_record(record_id: str):
    conn = _vldd_db()
    row = conn.execute("SELECT * FROM vldd_records WHERE id=?", (record_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="Record not found")
    created = datetime.datetime.fromisoformat(row["created_at"])
    age_days = (datetime.datetime.now() - created).days
    if age_days < VLDD_MIN_DELETE_DAYS:
        conn.close()
        raise HTTPException(status_code=403, detail=f"Record cannot be deleted before {VLDD_MIN_DELETE_DAYS} days")
    conn.execute("DELETE FROM vldd_records WHERE id=?", (record_id,))
    conn.commit()
    conn.close()
    return {"ok": True}

'''

if "VLDD_DB_PATH" not in text:
    text = text.replace('@app.get("/vldd", response_class=HTMLResponse)', api + '\n@app.get("/vldd", response_class=HTMLResponse)', 1)

path.write_text(text)
print("VLDD sqlite API ready")

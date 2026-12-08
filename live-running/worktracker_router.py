"""
APU Work Tracker — Daily Task & Report Module
Integrated into FastAPI as a sub-router
SQLite-backed: tasks, daily reports, day plans
"""
import sqlite3, json, os
from datetime import date, datetime, timedelta
from typing import Optional, List, Any, Dict
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel
from ai_supervisor.health_monitor import collect_health

router = APIRouter(prefix="/worktracker", tags=["WorkTracker"])

# ── DB Path ───────────────────────────────────────────────────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH  = os.path.join(BASE_DIR, "data", "worktracker.db")

# ── Models ────────────────────────────────────────────────────────────────────
class TaskIn(BaseModel):
    text: str
    work_date: Optional[str] = None
    status: Optional[str] = "done"
    priority: Optional[str] = "med"
    note: Optional[str] = ""

class TaskUpdate(BaseModel):
    text: Optional[str] = None
    status: Optional[str] = None
    priority: Optional[str] = None
    note: Optional[str] = None

class ReportIn(BaseModel):
    report_date: Optional[str] = None
    accomplished: Optional[str] = ""
    going_on: Optional[str] = ""
    blockers: Optional[str] = ""
    learnings: Optional[str] = ""
    mood: Optional[str] = ""

class PlanIn(BaseModel):
    plan_date: Optional[str] = None
    tasks: Optional[List[Dict[str, Any]]] = []
    focus: Optional[str] = ""
    prep: Optional[str] = ""
    interview: Optional[str] = ""
    meetings: Optional[str] = ""

class AISummarizeIn(BaseModel):
    accomplished: Optional[str] = ""
    going_on: Optional[str] = ""
    blockers: Optional[str] = ""
    learnings: Optional[str] = ""
    mood: Optional[str] = ""

class AIPlanIn(BaseModel):
    today_done: Optional[str] = ""
    pending: Optional[str] = ""
    focus: Optional[str] = ""
    interview: Optional[str] = ""

class AIInterviewIn(BaseModel):
    mode: Optional[str] = "question"
    topic: Optional[str] = "MEP engineering"
    question: Optional[str] = ""
    answer: Optional[str] = ""
    history: Optional[List[Dict[str, str]]] = []

# ── DB Helpers ────────────────────────────────────────────────────────────────
def get_today_dpr():
    import datetime
    today = (datetime.datetime.utcnow() + datetime.timedelta(hours=5, minutes=30)).strftime("%Y-%m-%d")
    dpr_path = os.path.join(BASE_DIR, "data", "days", f"{today}.json")
    if os.path.exists(dpr_path):
        try:
            with open(dpr_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except:
            pass
    return None

def get_technical_context(limit: int = 3500) -> str:
    idx_path = os.path.join(BASE_DIR, "data", "technical_index.json")
    if not os.path.exists(idx_path):
        return "No uploaded technical specifications yet."
    try:
        with open(idx_path, "r", encoding="utf-8") as f:
            items = json.load(f)
    except Exception:
        return "Technical upload index could not be read."
    if not items:
        return "No uploaded technical specifications yet."
    parts = []
    for item in items[:8]:
        title = item.get("title") or item.get("filename") or "Technical file"
        category = item.get("category") or "General"
        notes = item.get("notes") or ""
        snippet = item.get("snippet") or ""
        block = f"{category} - {title}. Notes: {notes}. Extract: {snippet[:700]}"
        parts.append(block)
    return "\n".join(parts)[:limit]

def get_db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    con = get_db()
    con.executescript("""
    CREATE TABLE IF NOT EXISTS tasks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        work_date TEXT NOT NULL,
        text TEXT NOT NULL,
        status TEXT DEFAULT 'done',
        priority TEXT DEFAULT 'med',
        note TEXT DEFAULT '',
        created_at TEXT DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS daily_reports (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        report_date TEXT NOT NULL UNIQUE,
        accomplished TEXT DEFAULT '',
        going_on TEXT DEFAULT '',
        blockers TEXT DEFAULT '',
        learnings TEXT DEFAULT '',
        mood TEXT DEFAULT '',
        updated_at TEXT DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS day_plans (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        plan_date TEXT NOT NULL UNIQUE,
        tasks_json TEXT DEFAULT '[]',
        focus TEXT DEFAULT '',
        prep TEXT DEFAULT '',
        interview TEXT DEFAULT '',
        meetings TEXT DEFAULT '',
        updated_at TEXT DEFAULT (datetime('now'))
    );
    """)
    con.commit()
    con.close()

def get_streak():
    con = get_db()
    dates = [r[0] for r in con.execute(
        "SELECT report_date FROM daily_reports ORDER BY report_date DESC"
    ).fetchall()]
    con.close()
    streak = 0
    d = date.today()
    for _ in range(365):
        if str(d) in dates:
            streak += 1
            d -= timedelta(days=1)
        elif d < date.today():
            break
    return streak

def today_str():
    return str(date.today())

def tomorrow_str():
    return str(date.today() + timedelta(days=1))

# ── Init DB on import ─────────────────────────────────────────────────────────
init_db()

# ── AI Supervisor: read-only live health endpoint ──────────────────────────────
@router.get("/api/ai-supervisor/health", tags=["AI Supervisor"])
async def wt_ai_supervisor_health():
    """Return a read-only snapshot; this endpoint never restarts or changes services."""
    return collect_health(base_dir=BASE_DIR)

# ── HTML Pages ────────────────────────────────────────────────────────────────
TEMPLATES_DIR = os.path.join(BASE_DIR, "worktracker_templates")

def read_template(name: str) -> str:
    path = os.path.join(TEMPLATES_DIR, name)
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    return "<h1>Template not found</h1>"

@router.get("", response_class=HTMLResponse)
@router.get("/", response_class=HTMLResponse)
async def wt_index():
    con = get_db()
    total_reports = con.execute("SELECT COUNT(*) FROM daily_reports").fetchone()[0]
    total_tasks   = con.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
    con.close()
    html = read_template("index.html")
    html = html.replace("{{ total_reports }}", str(total_reports))
    html = html.replace("{{ total_tasks }}", str(total_tasks))
    html = html.replace("{{ streak }}", str(get_streak()))
    # Fix internal links to work under /worktracker prefix
    html = html.replace('href="/interview"', 'href="/worktracker/interview"')
    html = html.replace("fetch('/api/", "fetch('/worktracker/api/")
    return HTMLResponse(html)

@router.get("/interview", response_class=HTMLResponse)
async def wt_interview():
    html = read_template("interview.html")
    html = html.replace("fetch('/api/", "fetch('/worktracker/api/")
    return HTMLResponse(html)

# ── Tasks API ─────────────────────────────────────────────────────────────────
@router.get("/api/tasks")
async def wt_get_tasks(date: Optional[str] = None):
    d = date or today_str()
    con = get_db()
    rows = con.execute(
        "SELECT * FROM tasks WHERE work_date=? ORDER BY created_at", (d,)
    ).fetchall()
    con.close()
    return [dict(r) for r in rows]

@router.post("/api/tasks")
async def wt_add_task(task: TaskIn):
    con = get_db()
    cur = con.execute(
        "INSERT INTO tasks (work_date,text,status,priority,note) VALUES (?,?,?,?,?)",
        (task.work_date or today_str(), task.text, task.status, task.priority, task.note)
    )
    con.commit()
    row = con.execute("SELECT * FROM tasks WHERE id=?", (cur.lastrowid,)).fetchone()
    con.close()
    return dict(row)

@router.put("/api/tasks/{tid}")
async def wt_update_task(tid: int, update: TaskUpdate):
    fields = {k: v for k, v in update.model_dump().items() if v is not None}
    if fields:
        sql = "UPDATE tasks SET " + ", ".join(f"{k}=?" for k in fields) + " WHERE id=?"
        con = get_db()
        con.execute(sql, list(fields.values()) + [tid])
        con.commit()
        con.close()
    return {"ok": True}

@router.delete("/api/tasks/{tid}")
async def wt_delete_task(tid: int):
    con = get_db()
    con.execute("DELETE FROM tasks WHERE id=?", (tid,))
    con.commit()
    con.close()
    return {"ok": True}

# ── Report API ────────────────────────────────────────────────────────────────
@router.get("/api/report")
async def wt_get_report(date: Optional[str] = None):
    d = date or today_str()
    con = get_db()
    row = con.execute("SELECT * FROM daily_reports WHERE report_date=?", (d,)).fetchone()
    con.close()
    return dict(row) if row else None

@router.post("/api/report")
async def wt_save_report(report: ReportIn):
    d = report.report_date or today_str()
    con = get_db()
    con.execute("""
        INSERT INTO daily_reports (report_date,accomplished,going_on,blockers,learnings,mood,updated_at)
        VALUES (?,?,?,?,?,?,datetime('now'))
        ON CONFLICT(report_date) DO UPDATE SET
            accomplished=excluded.accomplished, going_on=excluded.going_on,
            blockers=excluded.blockers, learnings=excluded.learnings,
            mood=excluded.mood, updated_at=excluded.updated_at
    """, (d, report.accomplished, report.going_on, report.blockers, report.learnings, report.mood))
    con.commit()
    con.close()
    return {"ok": True}

# ── Plan API ──────────────────────────────────────────────────────────────────
@router.get("/api/plan")
async def wt_get_plan(date: Optional[str] = None):
    d = date or tomorrow_str()
    con = get_db()
    row = con.execute("SELECT * FROM day_plans WHERE plan_date=?", (d,)).fetchone()
    con.close()
    if not row:
        return None
    r = dict(row)
    r["tasks"] = json.loads(r.pop("tasks_json", "[]"))
    return r

@router.post("/api/plan")
async def wt_save_plan(plan: PlanIn):
    d = plan.plan_date or tomorrow_str()
    con = get_db()
    con.execute("""
        INSERT INTO day_plans (plan_date,tasks_json,focus,prep,interview,meetings,updated_at)
        VALUES (?,?,?,?,?,?,datetime('now'))
        ON CONFLICT(plan_date) DO UPDATE SET
            tasks_json=excluded.tasks_json, focus=excluded.focus,
            prep=excluded.prep, interview=excluded.interview,
            meetings=excluded.meetings, updated_at=excluded.updated_at
    """, (d, json.dumps(plan.tasks or []), plan.focus, plan.prep, plan.interview, plan.meetings))
    con.commit()
    con.close()
    return {"ok": True}

# ── History & Stats ───────────────────────────────────────────────────────────
@router.get("/api/history")
async def wt_history():
    con = get_db()
    reports = con.execute(
        "SELECT * FROM daily_reports ORDER BY report_date DESC LIMIT 30"
    ).fetchall()
    result = []
    for r in reports:
        r = dict(r)
        tasks = con.execute(
            "SELECT status FROM tasks WHERE work_date=?", (r["report_date"],)
        ).fetchall()
        r["done_count"]  = sum(1 for t in tasks if t["status"] == "done")
        r["total_tasks"] = len(tasks)
        next_day = str(date.fromisoformat(r["report_date"]) + timedelta(days=1))
        plan = con.execute("SELECT id FROM day_plans WHERE plan_date=?", (next_day,)).fetchone()
        r["has_plan"] = plan is not None
        result.append(r)
    total_reports = con.execute("SELECT COUNT(*) FROM daily_reports").fetchone()[0]
    total_tasks   = con.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
    con.close()
    return {"reports": result, "streak": get_streak(),
            "total_reports": total_reports, "total_tasks": total_tasks}

@router.get("/api/stats")
async def wt_stats():
    today = today_str()
    con = get_db()
    stats = {
        "streak":         get_streak(),
        "total_reports":  con.execute("SELECT COUNT(*) FROM daily_reports").fetchone()[0],
        "total_tasks":    con.execute("SELECT COUNT(*) FROM tasks").fetchone()[0],
        "today_done":     con.execute("SELECT COUNT(*) FROM tasks WHERE work_date=? AND status='done'", (today,)).fetchone()[0],
        "today_blocked":  con.execute("SELECT COUNT(*) FROM tasks WHERE work_date=? AND status='blocked'", (today,)).fetchone()[0],
        "today_progress": con.execute("SELECT COUNT(*) FROM tasks WHERE work_date=? AND status='progress'", (today,)).fetchone()[0],
    }
    con.close()
    return stats

# ── AI: Summarize ─────────────────────────────────────────────────────────────
@router.post("/api/ai/summarize")
async def wt_ai_summarize(data: AISummarizeIn):
    try:
        import google.generativeai as genai
        genai.configure(api_key=os.getenv("GEMINI_API_KEY") or os.getenv("GEMINI_KEY", ""))
        model = genai.GenerativeModel("gemini-1.5-flash")
        prompt = (
            f"You are a professional work coach. Write a clean 3-4 sentence end-of-day summary "
            f"for a standup/manager update. No bullet points.\n"
            f"Accomplished: {data.accomplished or 'none'}\n"
            f"In progress: {data.going_on or 'none'}\n"
            f"Blockers: {data.blockers or 'none'}\n"
            f"Learnings: {data.learnings or 'none'}\n"
            f"Mood: {data.mood or 'not specified'}"
        )
        resp = model.generate_content(prompt)
        return {"summary": resp.text}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ── AI: Plan Suggestions ──────────────────────────────────────────────────────
@router.post("/api/ai/plan")
async def wt_ai_plan(data: AIPlanIn):
    try:
        import google.generativeai as genai
        genai.configure(api_key=os.getenv("GEMINI_API_KEY") or os.getenv("GEMINI_KEY", ""))
        model = genai.GenerativeModel("gemini-1.5-flash")
        prompt = (
            f"You are a productivity coach. Give 5 specific actionable suggestions for tomorrow. "
            f"Format as numbered list. One sentence each.\n"
            f"Today completed: {data.today_done or 'not specified'}\n"
            f"Pending: {data.pending or 'none'}\n"
            f"Tomorrow focus: {data.focus or 'not set'}\n"
            f"Interview prep: {data.interview or 'none'}"
        )
        resp = model.generate_content(prompt)
        return {"suggestions": resp.text}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ── AI: Interview Coach ────────────────────────────────────────────────────────
@router.post("/api/ai/interview")
async def wt_ai_interview(data: AIInterviewIn):
    try:
        dpr = get_today_dpr()
        tech_context = get_technical_context()
        dpr_context = "No actual DPR entries logged today yet."
        if dpr:
            work_done = dpr.get("entries", {}).get("work", [])
            if work_done:
                work_str = " | ".join([f"{w.get('desc', '')} (Qty: {w.get('qty', '')} {w.get('unit', '')}, Loc: {w.get('location', '')})" for w in work_done])
                dpr_context = f"Here is what the engineer reported doing today in their DPR: [{work_str}]"
            else:
                dpr_context = "The engineer submitted a DPR today but there are no 'work done' entries."
                
        if data.mode == "question":
            history_tail = ""
            if data.history:
                last_items = data.history[-4:]
                history_tail = " Recent conversation: " + " | ".join([f"{x.get('role','')}: {x.get('content','')}" for x in last_items])
            if data.topic == "Today's DPR Work":
                prompt = f"You are the General Manager / Project Director of an MEP construction company interviewing a site engineer. Use simple spoken English with Indian site terminology. {dpr_context}. Uploaded technical project data: {tech_context}.{history_tail} Ask ONE sharp practical question about today's actual work, safety, quality, manpower, material, drawing, measurement, or next action. If no work is reported, ask why the DPR is empty. Keep it under 35 words. Return only the question."
            else:
                prompt = f"You are the General Manager / Project Director of an MEP construction company interviewing a site engineer on {data.topic}. Use simple spoken English with Indian site terminology. {dpr_context}. Uploaded technical project data: {tech_context}.{history_tail} Ask ONE sharp practical question that checks field knowledge, sequence, safety, quality, or documentation. Keep it under 35 words. Return only the question."
        elif data.mode == "feedback":
            prompt = f"You are the General Manager reviewing a site engineer interview answer. Be strict, useful, and easy to speak aloud. Format exactly as four short lines:\nScore: X/10\nResult: correct / partial / weak, with one reason.\nMissing: the most important site detail missed.\nBetter answer: one concise model answer.\nContext: {dpr_context}\nUploaded technical project data: {tech_context}\nQuestion: {data.question}\nAnswer: {data.answer}"
        else:
            prompt = f"You are the General Manager. Ask one natural follow-up question regarding {data.topic}. Keep it under 25 words. Context: {dpr_context}. Uploaded technical project data: {tech_context}."
        import requests
        
        anthropic_key = os.getenv("ANTHROPIC_API_KEY")
        kimi_key = os.getenv("MOONSHOT_API_KEY") or os.getenv("KIMI_API_KEY")
        groq_key = os.getenv("GROQ_API_KEY") or os.getenv("GROQ_KEY")
        gemini_key = os.getenv("GEMINI_API_KEY") or os.getenv("GEMINI_KEY", "")
        
        text = "Error: No valid AI API key found."
        
        try:
            if anthropic_key:
                url = "https://api.anthropic.com/v1/messages"
                headers = {"x-api-key": anthropic_key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
                payload = {"model": "claude-3-haiku-20240307", "max_tokens": 300, "messages": [{"role": "user", "content": prompt}]}
                res = requests.post(url, headers=headers, json=payload, timeout=15)
                if res.status_code == 200:
                    text = res.json()["content"][0]["text"]
                    return {"text": text}
                    
            if kimi_key:
                url = "https://api.moonshot.cn/v1/chat/completions"
                headers = {"Authorization": f"Bearer {kimi_key}", "Content-Type": "application/json"}
                payload = {"model": "moonshot-v1-8k", "messages": [{"role": "user", "content": prompt}]}
                res = requests.post(url, headers=headers, json=payload, timeout=15)
                if res.status_code == 200:
                    text = res.json()["choices"][0]["message"]["content"]
                    return {"text": text}
                    
            if groq_key:
                url = "https://api.groq.com/openai/v1/chat/completions"
                headers = {"Authorization": f"Bearer {groq_key}", "Content-Type": "application/json"}
                payload = {"model": "llama3-8b-8192", "messages": [{"role": "user", "content": prompt}]}
                res = requests.post(url, headers=headers, json=payload, timeout=15)
                if res.status_code == 200:
                    text = res.json()["choices"][0]["message"]["content"]
                    return {"text": text}
                    
            if gemini_key:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={gemini_key}"
                payload = {"contents": [{"parts": [{"text": prompt}]}]}
                res = requests.post(url, json=payload, timeout=15)
                if res.status_code == 200:
                    res_data = res.json()
                    text = res_data["candidates"][0]["content"]["parts"][0]["text"]
                    return {"text": text}
                    
            text = "Error: All AI providers failed or returned invalid responses."
        except Exception as api_e:
            text = f"API Error: {str(api_e)}"
            
        return {"text": text}
    except Exception as e:
        import traceback; traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

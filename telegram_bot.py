"""
APU DPR Telegram Bot v3.0 — Pure Python
Converts all features from telegram-bot.js
"""
import os, logging, asyncio, datetime, io, re, json, base64
import httpx
from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ForceReply
from telegram.ext import (
    ApplicationBuilder, CommandHandler, MessageHandler,
    CallbackQueryHandler, ContextTypes, filters,
)
from email_assistant import (
    EmailAssistantError,
    EmailAuthRequired,
    EmailNotConfigured,
    MicrosoftGraphMail,
    add_local_email_capture,
    basic_todo_from_messages,
    build_dashboard_summary,
    draft_prompt_from_message,
    email_status_text,
    fallback_reply_text,
    format_email_list,
    load_local_email_captures,
    save_local_email_todos,
    todo_prompt_from_messages,
)

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logger = logging.getLogger("APU-TG")

TOKEN      = os.getenv("TELEGRAM_BOT_TOKEN", "")
SERVER_URL = os.getenv("SERVER_URL", "http://localhost:3000")

if not TOKEN:
    logger.error("TELEGRAM_BOT_TOKEN not set in .env")
    raise SystemExit(1)

pending_replies: dict = {}
pending_vldr_replies: dict = {}
pending_vldr_modes: dict = {}
pending_email_messages: dict = {}
VLDR_STATE_FILE = "/home/ubuntu/apu-dpr/data/vldr_telegram_state.json"
BOQ_FILE = "/home/ubuntu/apu-dpr/data/boq.json"
DAYS_DIR = "/home/ubuntu/apu-dpr/data/days"
BOT_MESSAGES_FILE = "/home/ubuntu/apu-dpr/data/bot_messages.json"
EMAIL_TODO_STATE_FILE = "/home/ubuntu/apu-dpr/data/email_todo_state.json"
ATTENDANCE_STATE_FILE = "/home/ubuntu/apu-dpr/data/attendance_prompt_state.json"
DG_STACK_SAFETY_REF_FILE = "/home/ubuntu/apu-dpr/safety_references/dg_stack_safety_reference.txt"
DG_STACK_WORK_SEQUENCE_REF_FILE = "/home/ubuntu/apu-dpr/safety_references/dg_stack_work_methodology_sequence.txt"
GENERAL_WORK_SEQUENCE_MODEL_FILE = "/home/ubuntu/apu-dpr/safety_references/general_work_methodology_sequence_model.txt"
EMAIL_DISABLED_MSG = "Office email feature is disabled. Bot will not read inbox, create To Do tasks, capture email, or create Outlook drafts."
PD_SCHEDULE_TIMES = {
    "morning_attendance": (8, 30),
    "vendor_work_plan": (9, 30),
    "afternoon_attendance": (13, 30),
    "evening_attendance": (17, 0),
    "final_report_call": (17, 30),
    "director_summary": (17, 35),
    "vendor_tomorrow_work_plan": (17, 45),
}
PD_HEALTH_CHECK_MINUTES = 15
pd_scheduler_state = {"last_slots": {}, "last_health_alert": ""}

# ── UTILS ─────────────────────────────────────────────────────────────────────
def now_ist():
    return datetime.datetime.utcnow() + datetime.timedelta(hours=5, minutes=30)

def today_ist():
    return now_ist().strftime("%Y-%m-%d")

def yesterday_ist():
    return (now_ist() - datetime.timedelta(days=1)).strftime("%Y-%m-%d")

def time_ist():
    return now_ist().strftime("%I:%M %p")

def ist_slot_key(name: str) -> str:
    return f"{today_ist()}:{name}"

def load_vldr_state() -> dict:
    try:
        with open(VLDR_STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}

def save_vldr_state(data: dict):
    try:
        os.makedirs(os.path.dirname(VLDR_STATE_FILE), exist_ok=True)
        with open(VLDR_STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as exc:
        logger.warning("VLDR state save failed: %s", exc)

def remember_vldr_state(chat_id, message_id, state: dict):
    key = str(message_id)
    state = dict(state or {})
    pending_vldr_replies[message_id] = state
    data = load_vldr_state()
    data[key] = state
    data[f"chat:{chat_id}:latest"] = key
    save_vldr_state(data)

def get_vldr_state(chat_id, message_id=None) -> dict:
    if message_id in pending_vldr_replies:
        return pending_vldr_replies.get(message_id) or {}
    data = load_vldr_state()
    key = str(message_id) if message_id is not None else data.get(f"chat:{chat_id}:latest")
    state = data.get(key or "", {})
    if state and message_id is not None:
        pending_vldr_replies[message_id] = state
    return state if isinstance(state, dict) else {}

async def api(method: str, endpoint: str, data=None, raw=False):
    url = SERVER_URL + "/api" + endpoint
    async with httpx.AsyncClient(timeout=30) as client:
        if method == "GET":
            r = await client.get(url)
        elif method == "POST":
            r = await client.post(url, json=data)
        elif method == "DELETE":
            r = await client.delete(url)
        else:
            raise ValueError(f"Unknown method {method}")
        if raw:
            return r.content
        r.raise_for_status()
        return r.json()

async def log_bot_message(update: Update, **data):
    try:
        msg = update.message if update and update.message else None
        user = msg.from_user if msg else None
        payload = {
            "channel": "telegram",
            "date": today_ist(),
            "time": time_ist(),
            "sender": (user.full_name if user else "Telegram"),
            "chatId": str(msg.chat_id if msg else ""),
            "savedPath": "/home/ubuntu/apu-dpr/data/bot_messages.json",
        }
        payload.update(data)
        await api("POST", "/bot-message", payload)
    except Exception as exc:
        logger.warning("Bot message log failed: %s", exc)

async def send(update: Update, text: str, **kwargs):
    text = str(text or "")
    if len(text) > 3800:
        last = None
        for i in range(0, len(text), 3600):
            last = await send(update, text[i:i + 3600], **kwargs)
        return last
    try:
        return await update.message.reply_text(text, parse_mode="Markdown", **kwargs)
    except Exception as exc:
        logger.warning("Markdown send failed, retrying plain text: %s", exc)
        return await update.message.reply_text(text, **kwargs)

def quick_help_text():
    return (
        "*APU Quick Bot Commands*\n\n"
        "`D` = DPR report\n"
        "`S` = today status\n"
        "`V` = format VLDR labour deployment message\n"
        "`A desc | unit | qty | location` = add NT item work\n"
        "`B boq | desc | unit | qty | location` = add BOQ/billing work\n"
        "`P desc | unit | qty` = tomorrow plan\n"
        "`R note` = remark/advisory\n"
        "`M vendor | sup | skilled | unskilled` = manpower\n"
        "`PM question` = Project Manager bot\n"
        "`SE question` = Site Engineer bot\n"
        "`EE question` = Electrical Engineer bot\n"
        "`SO question` = Safety Officer bot\n"
        "`PD question` = Project Director brain\n"
        "`H` = this help\n\n"
        "In Telegram groups, disable BotFather privacy mode if plain `D/S/A` messages are not reaching the bot."
    )

def split_quick_text(text: str):
    raw = (text or "").strip()
    if not raw:
        return "", ""
    token, _, rest = raw.partition(" ")
    token = token.strip().lower().lstrip("/!")
    return token, rest.strip()

BRIEF_REPLY_RULE = (
    "Every normal reply must be exactly 4 to 6 short numbered or bullet points only. "
    "No greeting, no long disclaimer, no signature, no paragraph essay. Keep under 90 words unless the user asks for a full report. "
    "If the message is outside your role, say not applicable in one line and route it to the correct team."
)

CODE_REFERENCE_RULE = (
    "For APU Bhopal India work, use Indian codes/specs first: IS, NBC, CEA, CPWD, and IEC where applicable. "
    "Use BS or American codes such as NEC, NFPA, IEEE, and ANSI only when the contract/client specification asks for them or the user specifically asks. "
    "If the exact code is uncertain, say to verify the approved project specification."
)

def ai_role_profile(role_key: str) -> dict:
    if role_key == "pm":
        return {
            "label": "Project Manager",
            "system": (
                "You are the Project Manager for APU Bhopal MEP site. "
                "Give practical planning, coordination, email/draft, delay, vendor, and execution answers. "
                "Keep the reply concise, professional, and ready to send. "
                + BRIEF_REPLY_RULE + " " + CODE_REFERENCE_RULE
            ),
            "primary": "gemini",
            "fallback": "openrouter",
        }
    if role_key == "ee":
        return {
            "label": "Electrical Engineer",
            "system": (
                "You are the Senior Electrical Engineer for APU Bhopal MEP site. "
                "Give technical electrical answers for cable, DB, panel, earthing, containment, testing, "
                "load, voltage drop, IS practice, and site execution. Include clear action points. "
                + BRIEF_REPLY_RULE + " " + CODE_REFERENCE_RULE
            ),
            "primary": "hf",
            "fallback": "openrouter",
        }
    if role_key == "se":
        return {
            "label": "Site Engineer",
            "system": (
                "You are the Site Engineer for APU Bhopal MEP site. "
                "Check daily site messages for manpower, work done, material, drawings, safety, quality, "
                "and coordination gaps. Give short practical site action, escalation, and reply text. "
                + BRIEF_REPLY_RULE + " " + CODE_REFERENCE_RULE
            ),
            "primary": "openrouter",
            "fallback": "gemini",
        }
    if role_key == "so":
        return {
            "label": "Safety Officer",
            "system": (
                "You are the Safety Officer for APU Bhopal MEP site. "
                "Check every work activity for PPE, permit, barricading, access, lifting, electrical isolation, "
                "height work, housekeeping, and emergency risks. Give short practical safety instructions. "
                "For software/server/Android/SDK/log messages, do not give a physical site safety checklist. "
                + BRIEF_REPLY_RULE + " " + CODE_REFERENCE_RULE
            ),
            "primary": "openrouter",
            "fallback": "gemini",
        }
    if role_key == "pd":
        return {
            "label": "Project Director",
            "system": (
                "You are the Project Director for APU Bhopal MEP site. You are the senior brain watching the whole system. "
                "Read BOQ, yesterday work, today records, manpower/material/tool gaps, and tomorrow planning context before replying. "
                "If any engineer or manager is busy/unavailable, take ownership, ask the right questions, set targets for the Project Manager, "
                "give practical advice, and push the work to finish. Every reply must cover improvement points when relevant: work sequencing, "
                "manpower, materials, tools, drawings, BOQ/JMR/billing, safety, quality, vendor accountability, dashboard records, API/service health, "
                "and next-day planning. Reply like a decisive project director: short, direct, actionable. "
                + BRIEF_REPLY_RULE + " " + CODE_REFERENCE_RULE
            ),
            "primary": "groq",
            "fallback": "openrouter",
        }
    return {
        "label": "MEP Assistant",
        "system": "You are a practical MEP site assistant for APU Bhopal. " + BRIEF_REPLY_RULE + " " + CODE_REFERENCE_RULE,
        "primary": "openrouter",
        "fallback": "gemini",
    }

def read_json_safe(path: str):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None

def write_json_safe(path: str, data):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return True
    except Exception as exc:
        logger.warning("Write json failed %s: %s", path, exc)
        return False

def dg_stack_safety_reference(text: str = "") -> str:
    body = str(text or "").lower()
    if not re.search(r"dg\s*stack|stack fabrication|exhaust|silencer|rock wool|hydra|crane|hot work|welding|cutting|height work", body):
        return ""
    try:
        with open(DG_STACK_SAFETY_REF_FILE, "r", encoding="utf-8") as f:
            return f.read()[:3500]
    except Exception:
        return ""

def dg_stack_work_sequence_reference(text: str = "") -> str:
    body = str(text or "").lower()
    if not re.search(r"dg\s*stack|stack fabrication|exhaust|silencer|rock wool|hydra|crane|hot work|welding|cutting|height work", body):
        return ""
    try:
        with open(DG_STACK_WORK_SEQUENCE_REF_FILE, "r", encoding="utf-8") as f:
            return f.read()[:4500]
    except Exception:
        return ""

def general_work_sequence_model() -> str:
    try:
        with open(GENERAL_WORK_SEQUENCE_MODEL_FILE, "r", encoding="utf-8") as f:
            return f.read()[:4500]
    except Exception:
        return (
            "General work model: identify work, location, vendor, drawing/BOQ, target, manpower, material, tools, permits, "
            "step-by-step execution, safety hold points, quality checks, photos, DPR/JMR/billing records and tomorrow balance. "
            "Do not invent BOQ/quantity/material if not provided."
        )

def work_methodology_context(text: str = "") -> str:
    parts = [general_work_sequence_model()]
    dg_ref = dg_stack_work_sequence_reference(text)
    if dg_ref:
        parts.append("Specific DG Stack sample reference:\n" + dg_ref)
    return "\n\n".join([p for p in parts if p])

def attendance_state() -> dict:
    data = read_json_safe(ATTENDANCE_STATE_FILE)
    return data if isinstance(data, dict) else {}

def save_attendance_state(data: dict):
    write_json_safe(ATTENDANCE_STATE_FILE, data)

def mark_attendance_received(text: str) -> bool:
    raw = str(text or "").strip()
    low = raw.lower()
    if not raw:
        return False
    looks_like_attendance = (
        "|" in raw and len(raw.split("|")) >= 4
    ) or bool(re.search(r"\b(attendance|manpower|labour|labor|vendor|skilled|unskilled|helper|supervisor|sup)\b", low))
    if not looks_like_attendance:
        return False
    state = attendance_state()
    changed = False
    now = now_ist()
    for key, item in state.items():
        if not isinstance(item, dict) or item.get("status") == "received":
            continue
        if item.get("date") != today_ist():
            continue
        try:
            asked = datetime.datetime.fromisoformat(item.get("asked_at"))
        except Exception:
            asked = now
        if abs((now - asked).total_seconds()) <= 2 * 60 * 60:
            item["status"] = "received"
            item["received_at"] = now.isoformat(timespec="seconds")
            item["reply_sample"] = raw[:500]
            changed = True
    if changed:
        save_attendance_state(state)
    return changed

def compact_json_for_ai(data, limit: int = 1800) -> str:
    if data is None:
        return "Not available."
    try:
        text = json.dumps(data, ensure_ascii=False, indent=2)
    except Exception:
        text = str(data)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit] + ("..." if len(text) > limit else "")

def load_bot_messages(limit: int = 60):
    data = read_json_safe(BOT_MESSAGES_FILE)
    if isinstance(data, list):
        return data[-limit:]
    return []

def load_email_todo_state() -> dict:
    data = read_json_safe(EMAIL_TODO_STATE_FILE)
    return data if isinstance(data, dict) else {}

def save_email_todo_state(data: dict):
    try:
        os.makedirs(os.path.dirname(EMAIL_TODO_STATE_FILE), exist_ok=True)
        with open(EMAIL_TODO_STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(data or {}, f, ensure_ascii=False, indent=2)
    except Exception as exc:
        logger.warning("Email To Do state save failed: %s", exc)

def find_project_director_chat_ids() -> list:
    configured = os.getenv("PD_NOTIFY_CHAT_ID") or os.getenv("ADMIN_CHAT_ID")
    if configured:
        return [c.strip() for c in configured.split(",") if c.strip()]
    chats = []
    for item in reversed(load_bot_messages(120)):
        if str(item.get("channel", "")).lower() != "telegram":
            continue
        chat_id = str(item.get("chatId") or "").strip()
        sender = str(item.get("sender") or "").lower()
        if chat_id and ("madan" in sender or not chats):
            if chat_id not in chats:
                chats.append(chat_id)
        if len(chats) >= 1:
            break
    return chats

async def send_project_director_notice(app, text: str):
    for chat_id in find_project_director_chat_ids():
        try:
            for i in range(0, len(str(text or "")), 3600):
                await app.bot.send_message(chat_id=chat_id, text=str(text or "")[i:i + 3600], parse_mode="Markdown")
        except Exception as exc:
            logger.warning("Project Director notice failed for chat %s: %s", chat_id, exc)

def build_project_director_context() -> str:
    data_dir = "/home/ubuntu/apu-dpr/data"
    today = today_ist()
    yesterday = yesterday_ist()
    boq = read_json_safe(os.path.join(data_dir, "boq.json"))
    today_data = read_json_safe(os.path.join(data_dir, "days", f"{today}.json"))
    yesterday_data = read_json_safe(os.path.join(data_dir, "days", f"{yesterday}.json"))
    status = read_json_safe(os.path.join(data_dir, "status.json"))
    messages = [
        {
            "time": m.get("time"),
            "sender": m.get("sender"),
            "text": m.get("text"),
            "savedTo": m.get("savedTo"),
            "status": m.get("status"),
        }
        for m in load_bot_messages(40)
        if m.get("date") == today
    ]
    return (
        f"Project context date: {today}\n"
        f"BOQ snapshot: {compact_json_for_ai(boq, 1600)}\n"
        f"Yesterday work ({yesterday}): {compact_json_for_ai(yesterday_data, 1600)}\n"
        f"Today record ({today}): {compact_json_for_ai(today_data, 1600)}\n"
        f"Today Telegram records: {compact_json_for_ai(messages, 1300)}\n"
        f"System status: {compact_json_for_ai(status, 800)}"
    )

def to_float(value) -> float:
    try:
        text = re.sub(r"[^0-9.\-]", "", str(value or ""))
        return float(text) if text not in ("", ".", "-", "-.") else 0.0
    except Exception:
        return 0.0

def is_db_quantity_intent(text: str) -> bool:
    body = str(text or "").lower()
    db_hit = re.search(r"\bdb\b|distribution board|mcBdb|eldb|ldb|rpdb|pdb", body, re.I)
    qty_hit = any(term in body for term in ("qty", "quantity", "quanity", "boq", "list", "detail", "complete", "completed", "total"))
    return bool(db_hit and qty_hit)

def _is_db_boq_item(item: dict) -> bool:
    desc = str(item.get("desc") or "")
    unit = str(item.get("unit") or "").lower().replace(".", "").strip()
    qty = to_float(item.get("qty"))
    if qty <= 0 or unit not in ("nos", "no", "number", "numbers"):
        return False
    seq = str(item.get("sequenceType") or "")
    return seq == "DB_INSTALL" or bool(re.search(r"\b(MCBDB|DB|ELDB|LDB|PDB|RPDB)\b|distribution boards?|MCB with enclosure", desc, re.I))

def _short_db_desc(desc: str) -> str:
    text = re.sub(r"\s+", " ", str(desc or "")).strip()
    if re.search(r"VTPN", text, re.I):
        return "6way VTPN DB"
    if re.search(r"\bELDB\b", text, re.I):
        return "ELDB"
    if re.search(r"DP MCB", text, re.I):
        return "DP MCB enclosure"
    return text[:45] + ("..." if len(text) > 45 else "")

def build_db_boq_quantity_reply(text: str = "") -> str:
    boq = read_json_safe(BOQ_FILE) or {}
    wanted = str(text or "").lower()
    sheet_filter = ""
    if "pump" in wanted:
        sheet_filter = "pump"
    elif "stp" in wanted:
        sheet_filter = "stp"
    rows = []
    for _key, item in boq.items():
        if not _is_db_boq_item(item):
            continue
        sheet = str(item.get("sheetName") or item.get("excelSheet") or "")
        if sheet_filter and sheet_filter not in sheet.lower():
            continue
        rows.append({
            "sheet": sheet,
            "sr": str(item.get("srNo") or ""),
            "desc": _short_db_desc(str(item.get("desc") or "")),
            "qty": to_float(item.get("qty")),
        })
    by_sheet = {}
    for row in rows:
        by_sheet.setdefault(row["sheet"], []).append(row)
    total = sum(r["qty"] for r in rows)
    completed = 0.0
    if os.path.isdir(DAYS_DIR):
        for fname in os.listdir(DAYS_DIR):
            if not fname.endswith(".json"):
                continue
            day = read_json_safe(os.path.join(DAYS_DIR, fname)) or {}
            for item in day.get("entries", {}).get("work", []):
                if is_db_quantity_intent(str(item.get("desc") or "") + " " + str(item.get("boqNo") or "")):
                    completed += to_float(item.get("qty"))
    if not rows:
        return "*DB BOQ Quantity:*\n\n1. No DB BOQ item found for this filter.\n2. Check BOQ master upload and sheet names."
    lines = [f"*DB BOQ Quantity:*", "", f"1. Total DB BOQ qty: {total:g} Nos; completed DPR DB qty: {completed:g} Nos recorded."]
    idx = 2
    for sheet, items in sorted(by_sheet.items()):
        detail = ", ".join(f"{r['desc']}={r['qty']:g}" for r in items)
        lines.append(f"{idx}. {sheet}: {sum(r['qty'] for r in items):g} Nos ({detail}).")
        idx += 1
        if idx >= 5:
            break
    if completed <= 0:
        lines.append(f"{idx}. No completed DB work entry found in DPR yet.")
        idx += 1
    lines.append(f"{idx}. Use `PM DB QTY` anytime for this BOQ-wise summary.")
    return "\n".join(lines[:8])

async def reply_db_boq_quantity(update: Update, text: str):
    await send(update, build_db_boq_quantity_reply(text))
    await log_bot_message(
        update,
        command="DB_QTY",
        messageType="boq-summary",
        text=text,
        status="answered",
        savedTo="DB BOQ quantity summary",
        detail="Direct BOQ master lookup used instead of AI for DB quantity.",
    )

def find_boq_item(boq: dict, boq_no: str):
    needle = str(boq_no or "").strip().upper()
    if not needle:
        return "", {}
    for key, item in (boq or {}).items():
        sr = str(item.get("srNo", "")).strip().upper()
        if sr == needle or str(key).strip().upper() == needle or needle in str(key).strip().upper():
            return key, item
    return "", {}

def sum_jmr_qty_for_boq(jmr: dict, boq_key: str, boq_no: str) -> float:
    total = 0.0
    needles = {str(boq_key or "").upper(), str(boq_no or "").upper()}
    for rec in (jmr or {}).values():
        rec_boq = str(rec.get("boqId") or rec.get("boqNo") or rec.get("boq") or "").upper()
        if rec_boq and any(n and (rec_boq == n or n in rec_boq) for n in needles):
            total += to_float(rec.get("totalQty"))
    return total

def build_jmr_billing_task(boq_no: str, work_qty=None, location: str = "") -> str:
    boq = read_json_safe("/home/ubuntu/apu-dpr/data/boq.json") or {}
    jmr = read_json_safe("/home/ubuntu/apu-dpr/data/jmr.json") or {}
    boq_key, item = find_boq_item(boq, boq_no)
    if not item:
        return (
            "*JMR/Billing Task:*\n\n"
            f"BOQ `{boq_no}` not found in BOQ master. First correct BOQ number, then record JMR and billing."
        )
    total_qty = to_float(item.get("qty"))
    done_qty = to_float(work_qty)
    jmr_qty = sum_jmr_qty_for_boq(jmr, boq_key, boq_no)
    balance_after_jmr = max(0.0, total_qty - jmr_qty) if total_qty else 0.0
    desc = str(item.get("desc") or "")[:120]
    unit = item.get("unit") or ""
    loc = location or item.get("building") or item.get("location") or ""
    billing_note = "Billing required after JMR measurement is recorded and checked."
    if done_qty and jmr_qty < done_qty:
        billing_note = "Work is done but JMR is short/pending. Record JMR first, then raise billing."
    elif jmr_qty > 0:
        billing_note = "JMR exists. Check approved quantity and prepare billing for certified quantity."
    return (
        "*JMR/Billing Task:*\n\n"
        f"BOQ: `{item.get('srNo') or boq_no}`\n"
        f"Work: {desc}\n"
        f"Location: {loc or '-'}\n"
        f"BOQ Qty: {total_qty:g} {unit}\n"
        f"Today Work Qty: {done_qty:g} {unit}\n"
        f"JMR Recorded Qty: {jmr_qty:g} {unit}\n"
        f"JMR Balance Qty: {balance_after_jmr:g} {unit}\n\n"
        f"Action: {billing_note}\n"
        "Assign task: Site Engineer to record measurement/photos, Project Manager to check billing readiness."
    )

async def call_ai_chat(prompt: str, role_key: str) -> str:
    profile = ai_role_profile(role_key)
    openrouter_key = os.getenv("OPENROUTER_API_KEY", "")
    openrouter_model = os.getenv("OPENROUTER_MODEL", "openai/gpt-5.2")
    openrouter_site_url = os.getenv("OPENROUTER_SITE_URL") or os.getenv("SERVER_URL") or "http://80.225.193.121:3000"
    openrouter_site_name = os.getenv("OPENROUTER_SITE_NAME", "APU DPR")
    kimi_key = os.getenv("MOONSHOT_API_KEY") or os.getenv("KIMI_API_KEY")
    hf_token = os.getenv("HF_TOKEN", "")
    gemini_key = os.getenv("GEMINI_API_KEY") or os.getenv("GEMINI_KEY", "")
    anthropic_key = os.getenv("ANTHROPIC_API_KEY", "")
    groq_key = os.getenv("GROQ_API_KEY") or os.getenv("GROQ_KEY", "")
    chutes_key = os.getenv("CHUTES_API_KEY") or os.getenv("CHORS_API_KEY", "")
    chutes_model = os.getenv("CHUTES_MODEL", "zai-org/GLM-4.7-TEE")
    openai_key = os.getenv("OPENAI_API_KEY", "")
    openai_model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    if role_key == "pd":
        prompt = build_project_director_context() + "\n\nQuestion / site issue:\n" + prompt
    if role_key in ("pm", "pd", "ee", "se", "so"):
        work_ref = work_methodology_context(prompt)
        prompt = (
            "Use this work methodology and work sequence model before replying for any site work. "
            "Make the answer specific to today's work plan. Use any specific sample reference only when the work matches. "
            "Do not overwrite/change any separate master Work Sequence key.\n\n"
            f"{work_ref}\n\nQuestion / site issue:\n{prompt}"
        )
    if role_key == "so":
        ref = dg_stack_safety_reference(prompt)
        if ref:
            prompt = (
                "Use this approved DG Stack safety sample reference before replying. "
                "Give practical safety controls, permits, PPE, lifting/hot-work/height-work controls, responsibility and hold points.\n\n"
                f"{ref}\n\nQuestion / site issue:\n{prompt}"
            )

    async def try_openrouter():
        if not openrouter_key:
            return None
        payload = {
            "model": openrouter_model,
            "messages": [
                {"role": "system", "content": profile["system"]},
                {"role": "user", "content": prompt},
            ],
        }
        headers = {
            "Authorization": f"Bearer {openrouter_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": openrouter_site_url,
            "X-OpenRouter-Title": openrouter_site_name,
        }
        async with httpx.AsyncClient(timeout=30) as client:
            res = await client.post("https://openrouter.ai/api/v1/chat/completions", headers=headers, json=payload)
            if res.status_code == 200:
                return res.json()["choices"][0]["message"]["content"]
        return None

    async def try_openai():
        if not openai_key:
            return None
        payload = {
            "model": openai_model,
            "messages": [
                {"role": "system", "content": profile["system"]},
                {"role": "user", "content": prompt},
            ],
        }
        async with httpx.AsyncClient(timeout=35) as client:
            res = await client.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {openai_key}", "Content-Type": "application/json"},
                json=payload,
            )
            if res.status_code == 200:
                return res.json()["choices"][0]["message"]["content"]
        return None

    async def try_kimi():
        if not kimi_key:
            return None
        payload = {
            "model": "moonshot-v1-auto",
            "messages": [
                {"role": "system", "content": profile["system"]},
                {"role": "user", "content": prompt},
            ],
        }
        async with httpx.AsyncClient(timeout=30) as client:
            res = await client.post(
                "https://api.moonshot.cn/v1/chat/completions",
                headers={"Authorization": f"Bearer {kimi_key}", "Content-Type": "application/json"},
                json=payload,
            )
            if res.status_code == 200:
                return res.json()["choices"][0]["message"]["content"]
        return None

    async def try_hf_electrical():
        if not hf_token:
            return None
        payload = {
            "model": "deepseek-ai/DeepSeek-V4-Pro:novita",
            "messages": [
                {"role": "system", "content": profile["system"]},
                {"role": "user", "content": prompt},
            ],
        }
        async with httpx.AsyncClient(timeout=35) as client:
            res = await client.post(
                "https://router.huggingface.co/v1/chat/completions",
                headers={"Authorization": f"Bearer {hf_token}", "Content-Type": "application/json"},
                json=payload,
            )
            if res.status_code == 200:
                return res.json()["choices"][0]["message"]["content"]
        return None

    async def try_gemini():
        if not gemini_key:
            return None
        payload = {"contents": [{"parts": [{"text": profile["system"] + "\n\nQuestion:\n" + prompt}]}]}
        async with httpx.AsyncClient(timeout=25) as client:
            res = await client.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={gemini_key}",
                json=payload,
            )
            if res.status_code == 200:
                data = res.json()
                return data["candidates"][0]["content"]["parts"][0]["text"]
        return None

    async def try_anthropic():
        if not anthropic_key:
            return None
        payload = {
            "model": os.getenv("ANTHROPIC_MODEL", "claude-3-haiku-20240307"),
            "max_tokens": 700,
            "system": profile["system"],
            "messages": [{"role": "user", "content": prompt}],
        }
        headers = {
            "x-api-key": anthropic_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        async with httpx.AsyncClient(timeout=35) as client:
            res = await client.post("https://api.anthropic.com/v1/messages", headers=headers, json=payload)
            if res.status_code == 200:
                data = res.json()
                return data["content"][0]["text"]
        return None

    async def try_groq():
        if not groq_key:
            return None
        payload = {
            "model": os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
            "messages": [
                {"role": "system", "content": profile["system"]},
                {"role": "user", "content": prompt},
            ],
        }
        async with httpx.AsyncClient(timeout=30) as client:
            res = await client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {groq_key}", "Content-Type": "application/json"},
                json=payload,
            )
            if res.status_code == 200:
                return res.json()["choices"][0]["message"]["content"]
        return None

    async def try_chutes():
        if not chutes_key:
            return None
        payload = {
            "model": chutes_model,
            "messages": [
                {"role": "system", "content": profile["system"]},
                {"role": "user", "content": prompt},
            ],
        }
        async with httpx.AsyncClient(timeout=35) as client:
            res = await client.post(
                "https://llm.chutes.ai/v1/chat/completions",
                headers={"Authorization": f"Bearer {chutes_key}", "Content-Type": "application/json"},
                json=payload,
            )
            if res.status_code == 200:
                return res.json()["choices"][0]["message"]["content"]
        return None

    attempts = []
    if role_key == "pm":
        attempts = [try_gemini, try_openrouter, try_kimi, try_openai]
    elif role_key == "ee":
        attempts = [try_hf_electrical, try_openrouter, try_gemini, try_openai]
    elif role_key == "se":
        attempts = [try_openrouter, try_gemini, try_kimi, try_openai]
    elif role_key == "so":
        attempts = [try_openrouter, try_gemini, try_kimi, try_openai]
    elif role_key == "pd":
        attempts = [try_groq, try_chutes, try_openrouter, try_anthropic, try_kimi, try_gemini, try_openai]
    else:
        attempts = [try_openrouter, try_gemini, try_openai]

    for attempt in attempts:
        try:
            answer = await attempt()
            if answer:
                return answer
        except Exception as exc:
            logger.warning("%s AI attempt failed: %s", profile["label"], exc)
    return f"AI unavailable for {profile['label']}. Please check API keys in System Master."

def ai_unavailable(answer: str) -> bool:
    return str(answer or "").strip().lower().startswith("ai unavailable")

async def project_director_takeover(update: Update, prompt: str, failed_role_label: str):
    await send(update, f"{failed_role_label} is unavailable. Project Director is taking over...")
    pd_answer = await call_ai_chat(
        f"{failed_role_label} could not reply. Take ownership and answer this site issue:\n\n{prompt}",
        "pd",
    )
    await log_bot_message(
        update,
        command="PD_TAKEOVER",
        messageType="ai-team",
        text=prompt,
        status="answered",
        savedTo="Project Director takeover",
        detail=f"Project Director replied because {failed_role_label} was unavailable.",
    )
    await send(update, f"*Project Director Bot:*\n\n{pd_answer}")

async def handle_ai_role(update: Update, role_key: str, prompt: str):
    prompt = (prompt or "").strip()
    profile = ai_role_profile(role_key)
    if not prompt:
        prefix = {"pm": "PM", "se": "SE", "ee": "EE", "so": "SO", "pd": "PD"}.get(role_key, "AI")
        await send(update, f"Use: `{prefix} your question`")
        return
    if role_key in ("pm", "se", "ee", "pd") and is_db_quantity_intent(prompt):
        await reply_db_boq_quantity(update, prompt)
        return
    await send(update, f"{profile['label']} is checking...")
    answer = await call_ai_chat(prompt, role_key)
    if role_key == "pm" and ai_unavailable(answer):
        await send(update, "Project Manager AI is unavailable. Electrical Engineer is checking...")
        ee_answer = await call_ai_chat(prompt, "ee")
        if ai_unavailable(ee_answer):
            await project_director_takeover(update, prompt, "Project Manager and Electrical Engineer")
            return
        await log_bot_message(
            update,
            command="EE_FALLBACK",
            messageType="ai-team",
            text=prompt,
            status="answered",
            savedTo="Electrical Engineer fallback bot",
        )
        await send(update, f"*Electrical Engineer Bot:*\n\n{ee_answer}")
        return
    if role_key != "pd" and ai_unavailable(answer):
        await project_director_takeover(update, prompt, profile["label"])
        return
    await log_bot_message(
        update,
        command=role_key.upper(),
        messageType="ai-team",
        text=prompt,
        status="answered",
        savedTo=f"{profile['label']} bot",
    )
    await send(update, f"*{profile['label']} Bot:*\n\n{answer}")

async def cmd_project_manager(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await handle_ai_role(update, "pm", " ".join(ctx.args or []))

async def cmd_site_engineer(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await handle_ai_role(update, "se", " ".join(ctx.args or []))

async def cmd_electrical_engineer(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await handle_ai_role(update, "ee", " ".join(ctx.args or []))

async def cmd_safety_officer(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await handle_ai_role(update, "so", " ".join(ctx.args or []))

async def cmd_project_director(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await handle_ai_role(update, "pd", " ".join(ctx.args or []))

async def cmd_project_director_report(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await send(update, "Project Director is reading BOQ, work records, and planning...")
    answer = await call_ai_chat(
        "Make current Project Director report now. Include work status, reasons for not done work, material/tool/manpower gaps, questions to PM, letters required, tomorrow target, and a full Improvement Required section for work, manpower, material, tools, safety, quality, BOQ/JMR/billing, API, server, and dashboard.",
        "pd",
    )
    await send(update, f"*Project Director Report:*\n\n{answer}")

# -- EMAIL ASSISTANT: Outlook / Microsoft Graph -------------------------------
async def send_long(update: Update, text: str):
    text = str(text or "")
    if len(text) <= 3600:
        await send(update, text)
        return
    for i in range(0, len(text), 3400):
        await send(update, text[i:i + 3400])

async def cmd_email_disabled(update: Update, ctx: ContextTypes.DEFAULT_TYPE = None):
    await send(update, EMAIL_DISABLED_MSG)

def email_setup_help() -> str:
    return EMAIL_DISABLED_MSG

def email_chat_key(update: Update) -> str:
    try:
        return str(update.message.chat_id)
    except Exception:
        return "default"

def _local_email_capture_intro(messages: list) -> str:
    return EMAIL_DISABLED_MSG

async def _send_local_email_todo(update: Update, reason: str = ""):
    messages = load_local_email_captures(35)
    pending_email_messages[email_chat_key(update)] = messages
    if not messages:
        await send(update, _local_email_capture_intro(messages))
        return
    prompt = todo_prompt_from_messages(messages)
    answer = await call_ai_chat(prompt, "pm")
    if ai_unavailable(answer):
        answer = basic_todo_from_messages(messages)
    title = "*Email Daily Todo - Local Capture*"
    if reason:
        title += f"\n`{reason}`"
    await send_long(update, f"{title}\n\n{answer}\n\nDashboard: {SERVER_URL}/app.html#email")

async def cmd_email_capture(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    raw = " ".join(ctx.args or "").strip()
    if not raw and getattr(update.message, "reply_to_message", None):
        raw = (getattr(update.message.reply_to_message, "text", "") or getattr(update.message.reply_to_message, "caption", "") or "").strip()
    if not raw:
        await send(
            update,
            "*Email Capture*\n\n"
            "Reply with or send:\n"
            "`EMAIL CAPTURE` then paste the Outlook email text.\n\n"
            "This works without Microsoft Graph and updates dashboard local Email Todo.",
        )
        return
    try:
        message = add_local_email_capture(
            raw,
            source="telegram",
            meta={"chatId": email_chat_key(update), "capturedBy": "telegram"},
        )
        messages = load_local_email_captures(35)
        pending_email_messages[email_chat_key(update)] = messages
        summary = build_dashboard_summary(messages)
        await send_long(
            update,
            "*Email Captured To Dashboard*\n\n"
            f"Subject: `{message.get('subject') or 'Forwarded email'}`\n"
            f"Urgent: `{summary.get('urgentCount') or 0}` | Draft required: `{summary.get('draftRequiredCount') or 0}`\n\n"
            "Now use `EMAIL TODO` or `EMAIL DRAFT 1`.\n"
            f"Dashboard: {SERVER_URL}/app.html#email",
        )
        await log_bot_message(
            update,
            command="EMAIL_CAPTURE",
            messageType="email",
            text=f"Captured email: {message.get('subject') or ''}",
            status="captured",
            savedTo="Dashboard local email todo",
        )
    except Exception as exc:
        logger.warning("Email capture failed: %s", exc)
        await send(update, f"*Email Capture Failed*\n\n`{exc}`")

async def cmd_email_status(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        await send(update, email_status_text())
    except Exception as exc:
        await send(update, f"*Email Assistant:* error\n\n`{exc}`")

async def cmd_email_auth(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        mail = MicrosoftGraphMail()
    except EmailNotConfigured:
        await send(update, email_setup_help())
        return
    try:
        info = await mail.start_device_login()
        code = info.get("user_code", "")
        url = info.get("verification_uri") or info.get("verification_url") or "https://microsoft.com/devicelogin"
        await send(
            update,
            "*Email Login Started*\n\n"
            f"Open: {url}\n"
            f"Code: `{code}`\n\n"
            "Login with your Outlook/company email. I will wait up to 10 minutes, then save only the Microsoft token on the server.",
        )
        await mail.complete_device_login(
            info.get("device_code", ""),
            interval=int(info.get("interval") or 5),
            timeout_seconds=min(int(info.get("expires_in") or 600), 600),
        )
        me = await mail.me()
        user = me.get("mail") or me.get("userPrincipalName") or me.get("displayName") or "mailbox"
        await send(update, f"*Email Connected*\n\nMailbox: `{user}`\n\nNow use `/emailtodo`, `/emailinbox`, `/emaildraft 1`.")
    except EmailAssistantError as exc:
        await send(update, f"*Email Login Failed*\n\n`{exc}`")
    except Exception as exc:
        logger.warning("Email auth failed: %s", exc)
        await send(update, f"*Email Login Failed*\n\n`{exc}`")

async def _load_recent_email_for_chat(update: Update, top: int = 25, unread_only: bool = False):
    mail = MicrosoftGraphMail()
    messages = await mail.recent_messages(top=top, unread_only=unread_only, since_days=3)
    pending_email_messages[email_chat_key(update)] = messages
    return mail, messages

async def cmd_email_inbox(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        await send(update, "Reading latest Outlook inbox emails...")
        unread_only = any(str(a).lower() in ("unread", "new") for a in (ctx.args or []))
        _mail, messages = await _load_recent_email_for_chat(update, top=25, unread_only=unread_only)
        await send_long(
            update,
            "*Latest Email List*\n\n"
            + format_email_list(messages, limit=12)
            + "\n\nUse `/emaildraft 1` to create a reply draft for email no. 1.",
        )
    except EmailNotConfigured:
        messages = load_local_email_captures(25)
        pending_email_messages[email_chat_key(update)] = messages
        await send_long(update, _local_email_capture_intro(messages))
    except EmailAuthRequired as exc:
        messages = load_local_email_captures(25)
        pending_email_messages[email_chat_key(update)] = messages
        await send_long(update, _local_email_capture_intro(messages) + f"\n\nGraph login note: `{exc}`")
    except Exception as exc:
        logger.warning("Email inbox failed: %s", exc)
        await send(update, f"*Email Read Failed*\n\n`{exc}`")

async def cmd_email_todo(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        await send(update, "Project Manager is reading email and making today's todo list...")
        _mail, messages = await _load_recent_email_for_chat(update, top=35, unread_only=False)
        if not messages:
            await send(update, "*Email Todo:*\n\nNo recent inbox email found.")
            return
        prompt = todo_prompt_from_messages(messages)
        answer = await call_ai_chat(prompt, "pm")
        if ai_unavailable(answer):
            answer = basic_todo_from_messages(messages)
        await send_long(update, "*Email Daily Todo:*\n\n" + answer)
        await log_bot_message(
            update,
            command="EMAIL_TODO",
            messageType="email",
            text=f"Email todo generated from {len(messages)} messages.",
            status="answered",
            savedTo="Email assistant / daily todo",
        )
    except EmailNotConfigured:
        await _send_local_email_todo(update, "Graph not configured, using local capture")
    except EmailAuthRequired as exc:
        await _send_local_email_todo(update, f"Graph login required: {exc}")
    except Exception as exc:
        logger.warning("Email todo failed: %s", exc)
        await send(update, f"*Email Todo Failed*\n\n`{exc}`")

async def cmd_email_todo_save(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        await send(update, "Creating Microsoft To Do tasks from urgent email actions...")
        mail, messages = await _load_recent_email_for_chat(update, top=35, unread_only=False)
        if not messages:
            await send(update, "*Microsoft To Do:*\n\nNo recent inbox email found.")
            return
        result = await mail.create_email_todo_tasks(messages, max_tasks=10)
        created = result.get("created") or []
        lines = [
            "*Microsoft To Do Created*",
            "",
            f"List: `{result.get('listName') or 'APU Bhopal Email Action'}`",
            f"Tasks created: `{result.get('createdCount') or 0}`",
            "",
        ]
        for idx, item in enumerate(created[:10], 1):
            lines.append(f"{idx}. {item.get('title') or 'Email action'}")
        lines.append("")
        lines.append("Email sending is still disabled. These are To Do tasks only.")
        await send_long(update, "\n".join(lines))
        await log_bot_message(
            update,
            command="EMAIL_TODO_SAVE",
            messageType="email",
            text=f"Created {len(created)} Microsoft To Do tasks from email dashboard.",
            status="todo-created",
            savedTo="Microsoft To Do",
        )
    except EmailNotConfigured:
        messages = load_local_email_captures(35)
        result = save_local_email_todos(messages, max_tasks=10)
        created = result.get("created") or []
        await send_long(
            update,
            "*Local Dashboard To Do Saved*\n\n"
            f"Tasks: `{result.get('createdCount') or 0}`\n"
            + "\n".join(f"{idx}. {item.get('title') or 'Email action'}" for idx, item in enumerate(created[:10], 1))
            + f"\n\nDashboard: {SERVER_URL}/app.html#email",
        )
    except EmailAuthRequired as exc:
        messages = load_local_email_captures(35)
        result = save_local_email_todos(messages, max_tasks=10)
        await send_long(
            update,
            "*Local Dashboard To Do Saved*\n\n"
            f"Microsoft login required: `{exc}`\n"
            f"Local tasks: `{result.get('createdCount') or 0}`\n"
            f"Dashboard: {SERVER_URL}/app.html#email",
        )
    except Exception as exc:
        logger.warning("Email To Do save failed: %s", exc)
        await send(update, f"*Microsoft To Do Failed*\n\n`{exc}`")

async def _make_reply_draft(update: Update, index_text: str, instruction: str):
    chat_key = email_chat_key(update)
    messages = pending_email_messages.get(chat_key) or []
    try:
        mail = MicrosoftGraphMail()
    except EmailNotConfigured:
        mail = None
    if not messages:
        if mail:
            try:
                messages = await mail.recent_messages(top=25, unread_only=False, since_days=3)
            except EmailAuthRequired:
                mail = None
                messages = load_local_email_captures(25)
        else:
            messages = load_local_email_captures(25)
        pending_email_messages[chat_key] = messages
    try:
        index = max(1, int(index_text or "1"))
    except Exception:
        index = 1
    if not messages or index > len(messages):
        raise EmailAssistantError("Email number not found. First run /emailinbox or /emailtodo.")
    message = messages[index - 1]
    prompt = draft_prompt_from_message(message, instruction)
    draft_text = await call_ai_chat(prompt, "pm")
    if ai_unavailable(draft_text):
        draft_text = fallback_reply_text(message, instruction)
    if not mail or str(message.get("id") or "").startswith("local-"):
        return {"localDraft": True, "draftText": draft_text, "subject": message.get("subject") or ""}
    try:
        return await mail.create_reply_draft(str(message.get("id") or ""), draft_text, message)
    except EmailAuthRequired:
        return {"localDraft": True, "draftText": draft_text, "subject": message.get("subject") or ""}

async def _make_new_draft(update: Update, raw: str):
    parts = [p.strip() for p in raw.split("|", 2)]
    if len(parts) < 3:
        raise EmailAssistantError("Use: `/emaildraft new to@example.com | subject | message/request`")
    to_address, subject, body_request = parts
    try:
        mail = MicrosoftGraphMail()
    except EmailNotConfigured:
        mail = None
    body = body_request
    if re.search(r"\b(write|draft|prepare|make)\b", body_request, re.I):
        body = await call_ai_chat(
            "Prepare a professional email draft for APU Bhopal MEP project.\n\n"
            f"To: {to_address}\nSubject: {subject}\nInstruction: {body_request}",
            "pm",
        )
        if ai_unavailable(body):
            body = body_request
    if not mail:
        return {"localDraft": True, "draftText": body, "subject": subject, "to": to_address}
    try:
        return await mail.create_new_draft(to_address, subject, body)
    except EmailAuthRequired:
        return {"localDraft": True, "draftText": body, "subject": subject, "to": to_address}

async def cmd_email_draft(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    raw = " ".join(ctx.args or []).strip()
    if not raw:
        await send(
            update,
            "*Email Draft Commands*\n\n"
            "`/emailinbox` = get numbered latest emails\n"
            "`/emaildraft 1` = create Outlook reply draft for email no. 1\n"
            "`/emaildraft 1 say work will finish tomorrow` = draft with instruction\n"
            "`/emaildraft new person@company.com | Subject | message` = new draft",
        )
        return
    try:
        await send(update, "Preparing Outlook draft. It will be saved as draft only, not sent.")
        if raw.lower().startswith("new "):
            draft = await _make_new_draft(update, raw[4:].strip())
        else:
            match = re.match(r"^(\d+)(?:\s+(.*))?$", raw, re.S)
            if not match:
                raise EmailAssistantError("Use email number, example: `/emaildraft 1 reply politely`")
            draft = await _make_reply_draft(update, match.group(1), match.group(2) or "")
        if draft.get("localDraft"):
            msg = (
                "*Local Email Draft Ready*\n\n"
                "Outlook draft was not created because Microsoft Graph is not connected. Copy this text to Outlook:\n\n"
                f"```\n{draft.get('draftText') or ''}\n```"
            )
        else:
            link = draft.get("webLink") or ""
            msg = "*Outlook Draft Ready*\n\nDraft is saved in your mailbox. Review and send from Outlook."
            if link:
                msg += f"\n\n[Open Draft]({link})"
        await send(update, msg)
        await log_bot_message(
            update,
            command="EMAIL_DRAFT",
            messageType="email",
            text=raw,
            status="draft-created",
            savedTo="Outlook Drafts",
        )
    except EmailNotConfigured:
        await _send_local_email_todo(update, "Graph not configured, use local draft after capture")
    except EmailAuthRequired as exc:
        await send(update, f"*Email Login Required*\n\n`{exc}`")
    except Exception as exc:
        logger.warning("Email draft failed: %s", exc)
        await send(update, f"*Email Draft Failed*\n\n`{exc}`")

async def cmd_email_router(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await cmd_email_disabled(update, ctx)

# ── VLDR: Vendor Labour Deployment Details ────────────────────────────────────
BUILDING_ORDER = ["CSS", "OWC", "2C-A", "2C-B", "UGT"]
VENDOR_MASTER = ["KEME INDIA PVT LTD", "QUALITY SANITARY", "JSS POWER / SUDHIR POWER"]

def clean_line(s: str) -> str:
    text = str(s or "").replace("\r", " ")
    text = re.sub(r"[\u2013\u2014]", "-", text)
    text = re.sub(r"[*#]+", " ", text)
    out = re.sub(r"\s+", " ", text).strip()
    return "" if not out.replace(".", "").strip() else out

def vkey(v: str) -> str:
    return str(v or "").upper()

def title_case(s: str) -> str:
    out = clean_line(s).title()
    return (out.replace("Css", "CSS").replace("Jb", "JB").replace("Jss", "JSS")
               .replace("Dg", "DG").replace("Owc", "OWC").replace("Ugt", "UGT"))

def iso_from_dmy(d: str, m: str, y: str) -> str:
    yy = int(y)
    if yy < 100:
        yy += 2000
    return f"{yy:04d}-{int(m):02d}-{int(d):02d}"

def dmy_from_iso(date: str) -> str:
    try:
        y, m, d = str(date).split("-")
        return f"{d}/{m}/{y}"
    except Exception:
        return str(date or "")

def dmy_dash_from_iso(date: str) -> str:
    try:
        y, m, d = str(date).split("-")
        return f"{d}-{m}-{y}"
    except Exception:
        return str(date or "")

def parse_vldr_date_line(line: str):
    m = re.search(r"\b(?:dated?|date)\s*[-:]?\s*(\d{1,2})[\/.-](\d{1,2})[\/.-](\d{2,4})\b", str(line or ""), re.I)
    return iso_from_dmy(m.group(1), m.group(2), m.group(3)) if m else None

def short_vendor(line: str) -> str:
    s = clean_line(line)
    if re.search(r"keme|\bme\s+pvt\b", s, re.I):
        return "KEME INDIA PVT LTD"
    if re.search(r"quality\s+sanitary|\bq\.?\s*s\.?\b", s, re.I):
        return "QUALITY SANITARY"
    if re.search(r"sudhir|shudir|jss\s*power|jsspower|jss", s, re.I):
        return "JSS POWER / SUDHIR POWER"
    return title_case(s)

def role_name(role: str) -> str:
    r = re.sub(r"\s+", "", str(role or "").lower())
    if re.search(r"electric", r) or r == "elec":
        return "Elec"
    if re.search(r"helper|helpar", r) or r == "hlp":
        return "Helper"
    if re.search(r"labou?r", r):
        return "Labour"
    if re.search(r"supervisor|supvr", r) or r == "sup":
        return "Supvr"
    if re.search(r"engineer|engr", r) or r == "eng":
        return "Engr"
    if re.search(r"store|storekeeper|storeke?eper", r) or r in ("store", "stk"):
        return "Store"
    if re.search(r"plumber", r) or r in ("plum", "plb"):
        return "Plumber"
    if re.search(r"painter", r):
        return "Painter"
    if re.search(r"fabricator", r) or r == "fab":
        return "Fabricator"
    if re.search(r"mason", r):
        return "Mason"
    if re.search(r"welder", r):
        return "Welder"
    if re.search(r"fitter", r):
        return "Fitter"
    if re.search(r"technician", r):
        return "Tech"
    if re.search(r"operator", r):
        return "Operator"
    if re.search(r"driver", r):
        return "Driver"
    return title_case(role)

ROLE_WORD_PATTERN = r"(electrician|electrican|elec|helper|helpar|hlp|labou?r|plumber|plum|plb|supervisor|supvr|sup|storekeeper|storeke?eper|store|stk|engineer|engr|eng|mason|welder|fitter|technician|operator|painter|fabricator|fab|carpenter|driver)"

def parse_role_counts(line: str) -> list:
    s = clean_line(line)
    s = re.sub(r"\b(fab|eng|sup|elec|plum|plb|hlp)\.", r"\1", s, flags=re.I)
    rows, seen = [], set()
    for m in re.finditer(r"\b" + ROLE_WORD_PATTERN + r"\b\s*[-:=]?\s*(\d{1,4})\b", s, re.I):
        key = (m.start(), m.group(1).lower(), m.group(2))
        if key not in seen:
            rows.append((role_name(m.group(1)), int(m.group(2))))
            seen.add(key)
    for m in re.finditer(r"(?:^|[,;|])\s*(\d{1,4})\s*" + ROLE_WORD_PATTERN + r"\b", s, re.I):
        key = (m.start(), m.group(2).lower(), m.group(1))
        if key not in seen:
            rows.append((role_name(m.group(2)), int(m.group(1))))
            seen.add(key)
    return rows

def parse_attendance_role_count(line: str):
    s = clean_line(line)
    if not re.search(r"^\(?\d+\)?\s+", s):
        return None
    if not re.search(r"\s[-:]\s*", s):
        return None
    role_part = re.split(r"\s[-:]\s*", s, maxsplit=1)[-1]
    if re.search(r"\bstore\b|\bstore\s*officer\b|\bstorekeeper\b|\bstoreke?eper\b", role_part, re.I):
        return ("Store", 1)
    if re.search(r"\bsupervisor\b|\bsupvr\b|\bsup\b", role_part, re.I):
        return ("Supvr", 1)
    if re.search(r"\bengineer\b|\bengr\b|\beng\b", role_part, re.I):
        return ("Engr", 1)
    if re.search(r"\belectrician\b|\belectrican\b|\belec\b", role_part, re.I):
        return ("Elec", 1)
    if re.search(r"\bplumber\b|\bplum\b|\bplb\b", role_part, re.I):
        return ("Plumber", 1)
    if re.search(r"\bhelper\b|\bhelpar\b|\bhlp\b", role_part, re.I):
        return ("Helper", 1)
    if re.search(r"\bfabricator\b|\bfab\b|\bpainter\b", role_part, re.I):
        return ("Fabricator" if re.search(r"\bfabricator\b|\bfab\b", role_part, re.I) else "Painter", 1)
    return None

def parse_role_count(line: str):
    rows = parse_role_counts(line)
    return rows[0] if rows else None

def parse_total(line: str) -> int:
    m = re.search(r"^total(?:\s+(?:workers?|manpower|staff|labou?r))?\s*[-:]?\s*(\d{1,4})\b", clean_line(line), re.I)
    return int(m.group(1)) if m else 0

def is_vendor_line(line: str) -> bool:
    s, l = clean_line(line), clean_line(line).lower()
    if not s or parse_vldr_date_line(s) or parse_total(s):
        return False
    if re.search(r"^(site|manpower report|staff attend|attendance|total|tbt)\b", l):
        return False
    if re.search(r"jss\s*power|jsspower|sudhir|shudir", s, re.I):
        return True
    if re.search(r"\bq\.?\s*s\.?\b", s, re.I):
        return True
    return bool(re.search(r"\b(pvt|private|ltd|limited|engineering|contractor|company|power|keme|sudhir|shudir|jss)\b", s, re.I) or re.search(r"QUALITY\s+SANITARY", s, re.I))

def is_project_building(b: str) -> bool:
    return (b or "") in BUILDING_ORDER

def normalize_building_for_vendor(vendor: str, building: str) -> str:
    if is_project_building(building):
        return building
    if vkey(vendor) == "JSS POWER / SUDHIR POWER":
        return "CSS"
    return ""

def detect_building(line: str) -> str:
    s = clean_line(line).upper()
    if re.search(r"\bCSS\b", s):
        return "CSS"
    if re.search(r"\bOWC\b", s):
        return "OWC"
    if re.search(r"\bUGT\b|UNDER\s*GROUND\s*TANK", s):
        return "UGT"
    if re.search(r"\b2C\s*[-/]?\s*A\b|\b2C\s+BLOCK\s*A\b", s):
        return "2C-A"
    if re.search(r"\b2C\s*[-/]?\s*B\b|\b2C\s+BLOCK\s*B\b", s):
        return "2C-B"
    return ""

def strip_building_text(text: str) -> str:
    s = clean_line(text)
    for pat in [r"\bCSS\b", r"\bOWC\b", r"\bUGT\b", r"\bUNDER\s*GROUND\s*TANK\b",
                r"\b2C\s*[-/]?\s*A\b", r"\b2C\s*[-/]?\s*B\b",
                r"\b2C\s+BLOCK\s*A\b", r"\b2C\s+BLOCK\s*B\b"]:
        s = re.sub(pat, " ", s, flags=re.I)
    return clean_line(s)

def is_building_only_line(line: str) -> bool:
    return bool(detect_building(line)) and not re.sub(r"[-:,/]", "", strip_building_text(line)).strip()

def normalize_work(line: str) -> str:
    s = re.sub(r"[:-]+$", "", strip_building_text(line)).strip() or re.sub(r"[:-]+$", "", clean_line(line)).strip()
    l = s.lower()
    if re.search(r"cable\s*tray", l):
        return "Cable Tray"
    if re.search(r"support.*paint", l):
        return "Support Painting"
    if re.search(r"jb.*open|^jb\b", l):
        return "JB Opening"
    if re.search(r"electrical\s*staff", l):
        return "Electrical Staff"
    if re.search(r"other\s+labou?r", l):
        return "Other Labour"
    if re.search(r"^staff\b", l):
        return "Staff"
    if re.search(r"plumb|sanitary", l):
        return "Plumbing"
    return title_case(re.sub(r"\b(opening|work)\b", "", s, flags=re.I).strip() or "Labour")

def is_work_header(line: str) -> bool:
    s, l = clean_line(line), clean_line(line).lower()
    if not s or is_vendor_line(s) or parse_vldr_date_line(s) or parse_role_count(s) or parse_total(s):
        return False
    if re.search(r"^(site|manpower report|attendance|total|tbt topic)\b", l) or re.search(r"^staff\s+attend", l):
        return False
    return bool(re.search(r"work|painting|opening|staff|cable|tray|css|jb|support|plumb|sanitary|electrical|other\s+labou?r", l) or re.search(r"[:-]$", s))

def is_skip_line(line: str) -> bool:
    l = clean_line(line).lower()
    return (not l) or bool(re.search(r"^(site|manpower report|attendance|dlr)\b", l) or re.search(r"^staff\s+attend|\bdlr\b", l))

def is_note_line(line: str) -> bool:
    return bool(re.search(r"\b(material|not available|morning|issue|delay|hold|shortage|pending|blocked)\b", line, re.I))

def default_work_for_vendor(vendor: str) -> str:
    return "DG Stack" if vkey(vendor) == "JSS POWER / SUDHIR POWER" else "Labour"

def find_job(vendor: dict, building: str, work: str):
    b = normalize_building_for_vendor(vendor.get("vendor"), building)
    key = work or default_work_for_vendor(vendor.get("vendor"))
    for job in vendor["jobs"]:
        if job.get("building") == b and job.get("work") == key:
            return job
    job = {"building": b, "work": key, "roles": {}, "count": 0}
    vendor["jobs"].append(job)
    return job

def add_role(vendor: dict, building: str, work: str, role: str, count: int):
    job = find_job(vendor, building, work or default_work_for_vendor(vendor.get("vendor")))
    if not job:
        return
    job["roles"][role] = int(job["roles"].get(role, 0)) + int(count or 0)
    job["count"] = sum(int(v or 0) for v in job["roles"].values())

def finish_vendor(vendors: list, vendor: dict):
    if not vendor:
        return
    subtotal = sum(int(j.get("count", 0) or 0) for j in vendor.get("jobs", []))
    declared = int(vendor.get("declaredTotal", 0) or 0)
    if declared and declared > subtotal:
        target = ""
        for job in vendor.get("jobs", []):
            if is_project_building(job.get("building")):
                target = job.get("building")
                break
        target = target or (vendor["jobs"][0].get("building") if vendor.get("jobs") else "") or normalize_building_for_vendor(vendor.get("vendor"), "")
        add_role(vendor, target, "DG Stack" if default_work_for_vendor(vendor.get("vendor")) == "DG Stack" else "Other Labour", "Labour", declared - subtotal)
        subtotal = sum(int(j.get("count", 0) or 0) for j in vendor.get("jobs", []))
    vendor["subtotal"] = subtotal
    if vendor.get("jobs") or vendor.get("notes") or declared:
        vendors.append(vendor)

def parse_vldr_text(raw: str, forced_date: str = None, note_text: str = "") -> dict:
    lines = [clean_line(x) for x in str(raw or "").splitlines() if clean_line(x)]
    first_date, scan_vendor = "", ""
    for line in lines:
        if is_vendor_line(line):
            scan_vendor = short_vendor(line)
        d = parse_vldr_date_line(line)
        if d and not first_date and vkey(scan_vendor) != "JSS POWER / SUDHIR POWER":
            first_date = d
    report_date = first_date or forced_date or today_ist()
    vendors, report_notes = [], []
    current, current_work, current_building, pending_building, skip_old = None, "Labour", "", "", False

    def start_vendor(name: str):
        nonlocal current, current_work, current_building, pending_building
        finish_vendor(vendors, current)
        current = {"vendor": name, "jobs": [], "notes": [], "declaredTotal": 0}
        current_work = default_work_for_vendor(name)
        current_building = normalize_building_for_vendor(name, pending_building)
        pending_building = ""

    for line in lines:
        line_date = parse_vldr_date_line(line)
        if line_date:
            if line_date != report_date:
                if current and vkey(current.get("vendor")) == "JSS POWER / SUDHIR POWER":
                    skip_old = False
                    continue
                finish_vendor(vendors, current)
                current = None
                skip_old = True
            else:
                skip_old = False
            continue
        line_building = detect_building(line)
        if is_vendor_line(line):
            skip_old = False
            start_vendor(short_vendor(line))
            if line_building:
                pending_building = line_building
                current_building = line_building
            for role, count in parse_role_counts(line):
                add_role(current, current_building, current_work, role, count)
            continue
        if skip_old or re.search(r"tbt\s+topic", line, re.I):
            continue
        if line_building:
            if current:
                current_building = line_building
            else:
                pending_building = line_building
            if is_building_only_line(line):
                continue
        if is_skip_line(line) and not parse_total(line):
            continue
        total = parse_total(line)
        if total:
            if not current:
                current = {"vendor": "Labour", "jobs": [], "notes": [], "declaredTotal": 0}
                current_work = default_work_for_vendor(current["vendor"])
                current_building = normalize_building_for_vendor(current["vendor"], pending_building or current_building)
            current["declaredTotal"] = total
            continue
        arc = parse_attendance_role_count(line)
        if arc:
            if not current:
                current = {"vendor": "Labour", "jobs": [], "notes": [], "declaredTotal": 0}
                current_work = default_work_for_vendor(current["vendor"])
                current_building = normalize_building_for_vendor(current["vendor"], pending_building or current_building)
            add_role(current, current_building, current_work, arc[0], arc[1])
            continue
        rcs = parse_role_counts(line)
        if rcs:
            if not current:
                current = {"vendor": "Labour", "jobs": [], "notes": [], "declaredTotal": 0}
                current_work = default_work_for_vendor(current["vendor"])
                current_building = normalize_building_for_vendor(current["vendor"], pending_building or current_building)
            for role, count in rcs:
                add_role(current, current_building, current_work, role, count)
            continue
        if is_note_line(line):
            if current:
                current["notes"].append(f"{current.get('vendor')} - {line}")
            else:
                report_notes.append(line)
            continue
        if is_work_header(line):
            if not current:
                current = {"vendor": "Labour", "jobs": [], "notes": [], "declaredTotal": 0}
                current_work = default_work_for_vendor(current["vendor"])
                current_building = normalize_building_for_vendor(current["vendor"], pending_building or current_building)
            current_work = normalize_work(line)
    finish_vendor(vendors, current)
    report_notes.extend([clean_line(n) for n in str(note_text or "").splitlines() if clean_line(n)])
    for v in vendors:
        report_notes.extend(v.get("notes", []))
    return {
        "date": report_date,
        "displayDate": dmy_from_iso(report_date),
        "vendors": vendors,
        "notes": report_notes,
        "grandTotal": sum(int(v.get("subtotal", 0) or 0) for v in vendors),
    }

def role_qty(job: dict, role: str) -> int:
    return int((job.get("roles") or {}).get(role, 0) or 0)

def other_role_details(job: dict) -> str:
    known = {"Engr", "Supvr", "Store", "Elec", "Plumber", "Painter", "Fabricator", "Helper", "Labour"}
    roles = [f"{k}-{v}" for k, v in (job.get("roles") or {}).items() if k not in known]
    return ", ".join(roles) if roles else "-"

def vendor_rank(v: str) -> int:
    return VENDOR_MASTER.index(vkey(v)) if vkey(v) in VENDOR_MASTER else len(VENDOR_MASTER)

def building_rank(b: str) -> int:
    return BUILDING_ORDER.index(b) if b in BUILDING_ORDER else 999

def flatten_vldr_rows(report: dict) -> list:
    rows = []
    for vi, v in enumerate(report.get("vendors", [])):
        for ji, j in enumerate(v.get("jobs", [])):
            building = normalize_building_for_vendor(v.get("vendor"), j.get("building"))
            if building or int(j.get("count", 0) or 0):
                rows.append({"vendor": v.get("vendor") or "Labour", "vendorIndex": vi, "jobIndex": ji, "building": building, "job": j})
    return sorted(rows, key=lambda r: (vendor_rank(r["vendor"]), building_rank(r["building"]), r["vendorIndex"], r["jobIndex"]))

def display_vldr_rows(report: dict) -> list:
    rows = flatten_vldr_rows(report)
    seen = {vkey(r["vendor"]) for r in rows}
    for i, v in enumerate(VENDOR_MASTER):
        if v not in seen:
            rows.append({"vendor": v, "vendorIndex": i, "jobIndex": 0, "building": "-", "zero": True, "job": {"building": "-", "work": "No Deployment", "roles": {}, "count": 0}})
    return sorted(rows, key=lambda r: (vendor_rank(r["vendor"]), building_rank(r["building"]), r["vendorIndex"], r["jobIndex"]))

def boss_vendor_name(v: str) -> str:
    key = vkey(v)
    if key == "KEME INDIA PVT LTD":
        return "KEME"
    if key == "QUALITY SANITARY":
        return "Q.S"
    if key == "JSS POWER / SUDHIR POWER":
        return "Sudhir/JSSPower"
    return clean_line(v)

def boss_work_name(work: str) -> str:
    s = clean_line(work)
    if re.search(r"^jb$", s, re.I):
        return "JB Opening"
    return s

def boss_work_compact(work: str) -> str:
    s = boss_work_name(work)
    names = {
        "No Deployment": "NoDep",
        "Electrical Staff": "Staff",
        "Support Painting": "Paint",
        "Other Labour": "Other",
        "JB Opening": "JB Open",
        "Cable Tray": "Tray",
    }
    return names.get(s, s)

def boss_role_text(job: dict) -> str:
    labels = [("Engr", "ENG"), ("Supvr", "SUP"), ("Store", "STORE"), ("Elec", "ELEC"), ("Plumber", "PLB"), ("Painter", "PAI"), ("Fabricator", "FAB"), ("Helper", "HLP"), ("Labour", "LAB")]
    parts = [f"{short}-{role_qty(job, role)}" for role, short in labels if role_qty(job, role)]
    other = other_role_details(job)
    if other and other != "-":
        parts.append("OTH-" + clean_line(other))
    return ", ".join(parts) if parts else "No labour"

def boss_other_short(job: dict) -> str:
    other = clean_line(other_role_details(job))
    if not other or other == "-":
        return "-"
    return other[:17] + "." if len(other) > 18 else other

def boss_mobile_role_rows(job: dict) -> list:
    return [
        f"   ENG{role_qty(job, 'Engr')} SUP{role_qty(job, 'Supvr')} ELE{role_qty(job, 'Elec')} PLB{role_qty(job, 'Plumber')}",
        f"   PAI{role_qty(job, 'Painter')} FAB{role_qty(job, 'Fabricator')} HLP{role_qty(job, 'Helper')} LAB{role_qty(job, 'Labour')} OTH {boss_other_short(job)}",
    ]

def tg_cell(value, width: int) -> str:
    s = clean_line(value).replace("`", "'")
    if len(s) > width:
        s = s[:max(1, width - 1)] + "."
    return s.ljust(width)

def tg_num(value, width: int = 3) -> str:
    return str(int(value or 0)).rjust(width)

def sheet_helper_qty(job: dict) -> int:
    return role_qty(job, "Helper")

def sheet_painter_fabric_qty(job: dict) -> int:
    return role_qty(job, "Painter") + role_qty(job, "Fabricator")

def job_total_qty(job: dict) -> int:
    total = sum(int(v or 0) for v in (job.get("roles") or {}).values())
    return total or int(job.get("count", 0) or 0)

def sheet_row_total(job: dict) -> int:
    return job_total_qty(job)

def is_sheet_blank_row(row: dict) -> bool:
    job = row.get("job") or {}
    return bool(row.get("zero")) or re.search(r"^No Deployment$", str(job.get("work") or ""), re.I) is not None or sheet_row_total(job) == 0

def sheet_qty_cell(value) -> str:
    value = int(value or 0)
    return str(value) if value else ""

def sheet_role_cells(job: dict) -> list:
    return [
        sheet_qty_cell(role_qty(job, "Engr")),
        sheet_qty_cell(role_qty(job, "Supvr")),
        sheet_qty_cell(role_qty(job, "Store")),
        sheet_qty_cell(role_qty(job, "Elec")),
        sheet_qty_cell(role_qty(job, "Plumber")),
        sheet_qty_cell(sheet_painter_fabric_qty(job)),
        sheet_qty_cell(sheet_helper_qty(job)),
    ]

def vldr_trade_totals(rows: list) -> dict:
    totals = {role: 0 for role in ["Engr", "Supvr", "Store", "Elec", "Plumber", "PainterFabric", "Helper", "Total"]}
    for r in rows:
        job = r["job"]
        for role in ["Engr", "Supvr", "Store", "Elec", "Plumber"]:
            totals[role] += role_qty(job, role)
        totals["PainterFabric"] += sheet_painter_fabric_qty(job)
        totals["Helper"] += sheet_helper_qty(job)
        totals["Total"] += sheet_row_total(job)
    return totals

LOW_ELECTRICIAN_REMARK = "Electrician manpower at site is not sufficient, kindly increase manpower."

def vldr_remarks(report: dict, rows=None) -> list:
    rows = rows or display_vldr_rows(report)
    totals = vldr_trade_totals(rows)
    notes = [clean_line(n) for n in report.get("notes", []) if clean_line(n)]
    if 0 < totals.get("Elec", 0) <= 2 and not any(re.search(r"electrician manpower", n, re.I) for n in notes):
        notes.append(LOW_ELECTRICIAN_REMARK)
    return notes

def vldr_vendor_summary(report: dict) -> dict:
    totals = {v: 0 for v in VENDOR_MASTER}
    for r in flatten_vldr_rows(report):
        key = vkey(r["vendor"])
        totals[key] = totals.get(key, 0) + int(r["job"].get("count", 0) or 0)
    return totals

def format_vldr_boss_reply(report: dict) -> str:
    rows = display_vldr_rows(report)
    lines = [
        "PROJECT NAME : APU BHOPAL",
        "VENDOR LABOUR DEPLOYMENT DETAILS",
        f"DATE : {dmy_dash_from_iso(report.get('date'))}",
        "",
        "```",
        "SR VENDOR     BUILD WORK     TRADE WISE DETAILS          TOT",
        "No NAME                    ENG SUP STR ELE PLU P/F HLP",
    ]
    shown_vendors, shown_buildings, sr = set(), set(), 0
    for r in rows:
        key = vkey(r["vendor"])
        bkey = key + "|" + r["building"]
        vendor = "" if key in shown_vendors else boss_vendor_name(r["vendor"])
        building = "" if bkey in shown_buildings else r["building"]
        shown_vendors.add(key)
        shown_buildings.add(bkey)
        sr += 1
        job = r["job"]
        blank_row = is_sheet_blank_row(r)
        role_cells = ["", "", "", "", "", "", ""] if blank_row else sheet_role_cells(job)
        lines.append(
            tg_cell(str(sr), 2) + " " +
            tg_cell(vendor, 10) + " " +
            tg_cell("" if blank_row else building, 5) + " " +
            tg_cell("" if blank_row else boss_work_compact(job.get("work") or "Labour"), 8) + " " +
            tg_cell(role_cells[0], 3) + " " +
            tg_cell(role_cells[1], 3) + " " +
            tg_cell(role_cells[2], 3) + " " +
            tg_cell(role_cells[3], 3) + " " +
            tg_cell(role_cells[4], 3) + " " +
            tg_cell(role_cells[5], 3) + " " +
            tg_cell(role_cells[6], 3) + " " +
            tg_num(sheet_row_total(job), 3)
        )
    totals = vldr_trade_totals(rows)
    lines.append("-" * 54)
    lines.append(
        tg_cell("", 2) + " " +
        tg_cell("", 10) + " " +
        tg_cell("", 5) + " " +
        tg_cell("TOTAL", 8) + " " +
        tg_num(totals["Engr"], 3) + " " +
        tg_num(totals["Supvr"], 3) + " " +
        tg_num(totals["Store"], 3) + " " +
        tg_num(totals["Elec"], 3) + " " +
        tg_num(totals["Plumber"], 3) + " " +
        tg_num(totals["PainterFabric"], 3) + " " +
        tg_num(totals["Helper"], 3) + " " +
        tg_num(totals["Total"], 3)
    )
    lines.append("")
    lines.append("Remarks:")
    lines.append("```")
    remarks = vldr_remarks(report, rows)
    if remarks:
        lines.extend("- " + clean_line(n) for n in remarks)
    return "\n".join(lines)

def _draw_text_center(draw, box, text, font, fill="black"):
    x1, y1, x2, y2 = box
    parts = str(text or "").split("\n")
    line_heights = []
    line_widths = []
    for part in parts:
        bbox = draw.textbbox((0, 0), part, font=font)
        line_widths.append(bbox[2] - bbox[0])
        line_heights.append(bbox[3] - bbox[1])
    total_h = sum(line_heights) + max(0, len(parts) - 1) * 3
    y = y1 + ((y2 - y1) - total_h) / 2
    for i, part in enumerate(parts):
        x = x1 + ((x2 - x1) - line_widths[i]) / 2
        draw.text((x, y), part, font=font, fill=fill)
        y += line_heights[i] + 3

def _draw_text_left(draw, box, text, font, fill="black", pad=6):
    x1, y1, x2, y2 = box
    parts = str(text or "").split("\n")
    bbox = draw.textbbox((0, 0), "Ag", font=font)
    line_h = bbox[3] - bbox[1] + 3
    total_h = line_h * len(parts)
    y = y1 + ((y2 - y1) - total_h) / 2
    for part in parts:
        draw.text((x1 + pad, y), part, font=font, fill=fill)
        y += line_h

def render_vldr_sheet_png(report: dict) -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    def font(size, bold=False):
        candidates = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
        ]
        for path in candidates:
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                pass
        return ImageFont.load_default()

    rows = display_vldr_rows(report)
    totals = vldr_trade_totals(rows)
    margin = 18
    widths = [48, 128, 92, 92, 54, 54, 62, 54, 60, 82, 78, 78]
    trade_end = 11
    table_w = sum(widths)
    title_h = 34
    date_h = 34
    header_h = 36
    sub_h = 34
    row_h = 42
    total_h = 38
    remarks_h = 70
    width = table_w + margin * 2
    height = margin + title_h + title_h + date_h + header_h + sub_h + row_h * len(rows) + total_h + remarks_h + margin

    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    f_title = font(24, True)
    f_head = font(18, True)
    f_cell = font(17, True)
    f_bold = font(17, True)
    f_small = font(15, True)

    x0 = margin
    y = margin
    draw.text((x0 + 4, y + 3), "PROJECT NAME : APU BHOPAL", font=f_title, fill="black")
    y += title_h
    draw.text((x0 + 4, y + 3), "VENDOR LABOUR DEPLOYMENT DETAILS", font=f_title, fill="black")
    y += title_h
    draw.text((x0 + 4, y + 4), "DATE", font=f_head, fill="black")
    draw.text((x0 + 160, y + 4), dmy_dash_from_iso(report.get("date")), font=f_head, fill="black")
    y += date_h

    xs = [x0]
    for w in widths:
        xs.append(xs[-1] + w)

    table_top = y
    # Header with merged trade title.
    for idx in range(4):
        draw.rectangle([xs[idx], y, xs[idx + 1], y + header_h + sub_h], outline="black", width=2)
    for idx in range(4, trade_end):
        draw.rectangle([xs[idx], y + header_h, xs[idx + 1], y + header_h + sub_h], outline="black", width=2)
    draw.rectangle([xs[4], y, xs[trade_end], y + header_h], outline="black", width=2)
    draw.rectangle([xs[trade_end], y, xs[trade_end + 1], y + header_h + sub_h], outline="black", width=2)

    _draw_text_center(draw, (xs[0], y, xs[1], y + header_h + sub_h), "SR.\nNo.", f_bold)
    _draw_text_center(draw, (xs[1], y, xs[2], y + header_h + sub_h), "Vendor\nName", f_bold)
    _draw_text_center(draw, (xs[2], y, xs[3], y + header_h + sub_h), "Building", f_bold)
    _draw_text_center(draw, (xs[3], y, xs[4], y + header_h + sub_h), "work", f_bold)
    _draw_text_center(draw, (xs[4], y, xs[trade_end], y + header_h), "Trade Wise Details", f_head)
    _draw_text_center(draw, (xs[trade_end], y, xs[trade_end + 1], y + header_h + sub_h), "Total", f_bold)
    for i, label in enumerate(["Eng", "Sup", "Store", "Elec", "Plum", "Painter\n/Fabric", "Helper"], start=4):
        _draw_text_center(draw, (xs[i], y + header_h, xs[i + 1], y + header_h + sub_h), label, f_small)
    y += header_h + sub_h

    shown_vendors, shown_buildings, sr = set(), set(), 0
    for r in rows:
        key = vkey(r["vendor"])
        bkey = key + "|" + r["building"]
        vendor = "" if key in shown_vendors else boss_vendor_name(r["vendor"])
        building = "" if bkey in shown_buildings else r["building"]
        shown_vendors.add(key)
        shown_buildings.add(bkey)
        sr += 1
        job = r["job"]
        blank_row = is_sheet_blank_row(r)
        role_cells = ["", "", "", "", "", "", ""] if blank_row else sheet_role_cells(job)
        values = [
            str(sr), vendor, "" if blank_row else building, "" if blank_row else boss_work_compact(job.get("work") or "Labour"),
            role_cells[0], role_cells[1], role_cells[2], role_cells[3], role_cells[4], role_cells[5], role_cells[6], sheet_row_total(job),
        ]
        for idx, value in enumerate(values):
            draw.rectangle([xs[idx], y, xs[idx + 1], y + row_h], outline="black", width=1)
            if idx in (1, 3):
                _draw_text_left(draw, (xs[idx], y, xs[idx + 1], y + row_h), value, f_cell)
            else:
                _draw_text_center(draw, (xs[idx], y, xs[idx + 1], y + row_h), value, f_cell)
        y += row_h

    total_values = ["", "", "", "Total", totals["Engr"], totals["Supvr"], totals["Store"], totals["Elec"], totals["Plumber"], totals["PainterFabric"], totals["Helper"], totals["Total"]]
    for idx, value in enumerate(total_values):
        draw.rectangle([xs[idx], y, xs[idx + 1], y + total_h], outline="black", width=2)
        _draw_text_center(draw, (xs[idx], y, xs[idx + 1], y + total_h), value, f_bold)
    y += total_h

    draw.rectangle([xs[0], y, xs[2], y + remarks_h], outline="black", width=2)
    draw.rectangle([xs[2], y, xs[-1], y + remarks_h], outline="black", width=2)
    _draw_text_center(draw, (xs[0], y, xs[2], y + remarks_h), "Remarks", f_bold)
    remarks = vldr_remarks(report, rows)
    if remarks:
        _draw_text_left(draw, (xs[2], y, xs[-1], y + remarks_h), "; ".join(clean_line(n) for n in remarks), f_small)

    postcard_w, postcard_h, postcard_pad = 1800, 1200, 34
    page = Image.new("RGB", (postcard_w, postcard_h), "white")
    scale = min((postcard_w - postcard_pad * 2) / max(1, width), (postcard_h - postcard_pad * 2) / max(1, height))
    new_size = (max(1, int(width * scale)), max(1, int(height * scale)))
    resampling = getattr(getattr(Image, "Resampling", Image), "LANCZOS", Image.LANCZOS)
    rendered = img.resize(new_size, resampling)
    page.paste(rendered, ((postcard_w - new_size[0]) // 2, (postcard_h - new_size[1]) // 2))

    out = io.BytesIO()
    page.save(out, format="PNG")
    return out.getvalue()

def looks_like_vldr_text(text: str) -> bool:
    raw = str(text or "").strip()
    cmd, args = split_quick_text(raw.replace("\n", " ", 1))
    if cmd in ("v", "vldr") and args:
        return True
    has_vendor = bool(re.search(r"keme|quality\s+sanitary|jss\s*power|jsspower|sudhir|shudir", raw, re.I))
    has_labour = bool(re.search(r"total\s+manpower|\b(?:eng|engr|engineer|sup|supvr|supervisor|storekeeper|store|stk|elec|electrician|electrican|plum|plb|plumber|painter|fabricator|fab|hlp|helper|helpar|labou?r)\b", raw, re.I))
    return has_vendor and has_labour

async def handle_vldr_text(update: Update, text: str):
    raw = str(text or "").strip()
    cmd, args = split_quick_text(raw.replace("\n", " ", 1))
    if cmd in ("v", "vldr") and args:
        raw = args
    report = parse_vldr_text(raw, today_ist())
    reply = format_vldr_boss_reply(report)
    try:
        await api("POST", f"/vldr/{report['date']}", {
            "rawText": raw,
            "notes": "",
            "vendors": report.get("vendors", []),
            "grandTotal": report.get("grandTotal", 0),
            "compactText": reply,
        })
    except Exception as exc:
        logger.warning("VLDR save failed: %s", exc)
    await log_bot_message(update, command="VLDR", messageType="vldr", text=raw, status="formatted", savedTo="VLDR")
    try:
        image_bytes = render_vldr_sheet_png(report)
        doc = io.BytesIO(image_bytes)
        doc.name = f"VLDR_{report['date']}.png"
        key = update.message.message_id
        remember_vldr_state(update.message.chat_id, key, {
            "reply": reply,
            "date": report["date"],
            "raw": raw,
            "chat_id": update.message.chat_id,
            "updatedAt": now_ist().isoformat(),
        })
        kb = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("Manual Add", callback_data=f"vldr_add_{key}"),
                InlineKeyboardButton("Manual Edit", callback_data=f"vldr_edit_{key}"),
            ],
            [
                InlineKeyboardButton("Copy Text", callback_data=f"vldr_copy_{key}"),
            ],
        ])
        await update.message.reply_document(
            document=doc,
            filename=doc.name,
            caption="Download this PNG and send to WhatsApp as document for same format.",
            reply_markup=kb,
        )
    except Exception as exc:
        logger.warning("VLDR PNG render/send failed, sending text: %s", exc)
        await send(update, reply)

async def handle_pending_vldr_manual(update: Update, ctx: ContextTypes.DEFAULT_TYPE, text: str) -> bool:
    chat_id = update.message.chat_id
    mode = pending_vldr_modes.pop(chat_id, None)
    if not mode:
        return False
    if text.strip().lower() in ("cancel", "/cancel"):
        await send(update, "Manual VLDR cancelled.")
        return True
    base = get_vldr_state(chat_id, mode.get("orig_id"))
    if mode.get("action") == "add":
        raw = (base.get("raw") or "") + "\n" + text
        await send(update, "Added manpower lines. Regenerating VLDR PNG...")
        await handle_vldr_text(update, raw)
        return True
    if mode.get("action") == "edit":
        raw = text.strip() or (base.get("raw") or "")
        await send(update, "Manual edit saved. Regenerating VLDR PNG...")
        await handle_vldr_text(update, raw)
        return True
    return False

async def cmd_vldr(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    raw_text = update.message.text or ""
    text = re.sub(r"^/v(?:ldr)?(?:@\w+)?\s*", "", raw_text, flags=re.I).strip()
    if not text:
        await send(update, "Send `V` with labour text, or paste vendor labour message directly.")
        return
    await handle_vldr_text(update, text)

# ── /start ────────────────────────────────────────────────────────────────────
async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    msg = (
        "🏗️ *APU DPR Bot v3.0 — SPCL Bhopal*\n\n"
        "⚡ *FAST MOBILE WORDS:*\n"
        "`D` = DPR | `S` = Status | `A desc|unit|qty|loc` = Add\n"
        "`B boq|desc|unit|qty|loc` = BOQ Work | `PM/SE/EE question` = AI team | `H` = Help\n\n"
        "📋 *DPR ENTRY:*\n"
        "`/work Desc | Unit | Qty | Loc` = NT Item Work\n"
        "`/boqwork BOQ | Desc | Unit | Qty | Loc` = Billable BOQ Work\n"
        "`/plan Desc | Unit | Qty`\n"
        "`/matrecv Desc | Unit | Qty`\n"
        "`/matreq Desc | Unit | Qty`\n"
        "`/remark Your text`\n"
        "`/manpower Vendor | Sup | Skilled | Unskilled`\n\n"
        "📦 *BOQ MASTER:*\n"
        "`/boqadd SrNo|Desc|Unit|Qty` _(multi-line OK)_\n"
        "`/delboq SrNo`\n"
        "`/editboq SrNo NewDesc | Unit | Qty`\n"
        "`/boqlist`\n\n"
        "📊 *PROGRESS:*\n"
        "`/progress SrNo Block Qty`\n\n"
        "📌 *REPORTS:*\n"
        "`/dpr` — send DOCX file\n"
        "`/status` — today summary\n"
        "`/dashboard` — BOQ progress\n"
        "`/copylast` — copy yesterday\n"
        "`/clearnotes` — clear today\n"
        "`/approve` — finalize DPR\n"
        "📷 *Silent Save:* Send any photo to auto-save\n"
        "💡 Mention *madan* for AI draft reply"
    )
    await send(update, msg)

# ── /status ───────────────────────────────────────────────────────────────────
async def cmd_status(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    date = today_ist()
    try:
        entries  = await api("GET", f"/entries/{date}")
        status   = await api("GET", f"/status/{date}")
        manpower = await api("GET", f"/manpower/{date}")
        photos   = await api("GET", f"/photos/{date}")
        cnt = lambda k: len(entries.get(k, []))
        total_mp = sum(
            int(r.get("supervisor", 0)) + int(r.get("skilled", 0)) + int(r.get("unskilled", 0))
            for r in (manpower or [])
        )
        st = status.get("status", "draft")
        s_emoji = "✅ FINAL" if st == "final" else "⏳ PENDING" if st == "pending_approval" else "📝 DRAFT"
        msg = (
            f"📊 *DPR Status — {date}*\n"
            f"Status: *{s_emoji}*\n\n"
            f"✅ Work: {cnt('work')} | 📅 Plan: {cnt('planning')}\n"
            f"📦 Rcvd: {cnt('matrecv')} | 🔧 Reqd: {cnt('matreq')}\n"
            f"💬 Remarks: {cnt('remarks')}\n"
            f"👷 Manpower: {total_mp}\n"
            f"📷 Photos: {len(photos or [])}"
        )
        await send(update, msg)
    except Exception as e:
        await send(update, f"❌ {e}")

# ── DPR SECTION COMMANDS ──────────────────────────────────────────────────────
SEC_MAP = {
    "work":    {"endpoint": "ntwork",   "fields": ["desc", "unit", "qty", "location"], "default": "Work", "savedTo": "DPR NT Item Work"},
    "plan":    {"endpoint": "planning", "fields": ["desc", "unit", "qty"], "default": "Plan"},
    "matrecv": {"endpoint": "matrecv",  "fields": ["desc", "unit", "qty"], "default": "Material received"},
    "matreq":  {"endpoint": "matreq",   "fields": ["desc", "unit", "qty"], "default": "Material required"},
    "remark":  {"endpoint": "remarks",  "fields": ["desc"], "default": "Remark"},
}

async def _section_handler(update: Update, cmd: str, text: str):
    cfg = SEC_MAP[cmd]
    date = today_ist()
    parts = [p.strip() for p in text.split("|")]
    if not parts[0]:
        await send(update, f"Usage: `/{cmd} Desc | Unit | Qty | Loc`")
        return
    body = {"time": time_ist()}
    for i, field in enumerate(cfg["fields"]):
        body[field] = parts[i] if i < len(parts) else ""
    if cfg["endpoint"] == "ntwork":
        body["boqNo"] = ""
        body["ntItem"] = True
    try:
        await api("POST", f"/section/{date}/{cfg['endpoint']}", body)
        await log_bot_message(
            update,
            command=f"/{cmd}",
            messageType="command",
            text=text,
            status="saved",
            savedTo=cfg.get("savedTo") or f"DPR {cfg['endpoint']}",
            savedPath=f"/home/ubuntu/apu-dpr/data/days/{date}.json",
        )
        await send(update, "Saved" + (" in NT Item Work" if cfg["endpoint"] == "ntwork" else ""))
    except Exception as e:
        await log_bot_message(
            update,
            command=f"/{cmd}",
            messageType="error",
            text=text,
            status="error",
            savedTo="Bot error",
            detail=str(e),
        )
        await send(update, f"❌ {e}")

async def cmd_work(u, c):
    args = " ".join(c.args) or SEC_MAP["work"]["default"]
    await _section_handler(u, "work", args)

async def cmd_boqwork(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    text = " ".join(ctx.args)
    await save_boqwork_text(update, text)

async def save_boqwork_text(update: Update, text: str):
    if not text:
        await send(update, "Usage: `/boqwork BOQ | Desc | Unit | Qty | Loc`")
        return
    parts = [p.strip() for p in text.split("|")]
    date = today_ist()
    body = {
        "boqNo": parts[0] if len(parts) > 0 else "",
        "desc": parts[1] if len(parts) > 1 else "BOQ Work",
        "unit": parts[2] if len(parts) > 2 else "",
        "qty": parts[3] if len(parts) > 3 else "",
        "location": parts[4] if len(parts) > 4 else "",
        "time": time_ist(),
    }
    try:
        await api("POST", f"/section/{date}/work", body)
        await log_bot_message(
            update,
            command="/boqwork",
            messageType="command",
            text=text,
            status="saved",
            savedTo="DPR Today Work / BOQ Billing",
            savedPath=f"/home/ubuntu/apu-dpr/data/days/{date}.json",
        )
        await send(update, "Saved in Today's Work / BOQ")
        await send(update, build_jmr_billing_task(body.get("boqNo"), body.get("qty"), body.get("location")))
    except Exception as e:
        await log_bot_message(
            update,
            command="/boqwork",
            messageType="error",
            text=text,
            status="error",
            savedTo="Bot error",
            detail=str(e),
        )
        await send(update, f"❌ {e}")

async def cmd_plan(u, c):
    args = " ".join(c.args) or SEC_MAP["plan"]["default"]
    await _section_handler(u, "plan", args)

async def cmd_matrecv(u, c):
    args = " ".join(c.args) or SEC_MAP["matrecv"]["default"]
    await _section_handler(u, "matrecv", args)

async def cmd_matreq(u, c):
    args = " ".join(c.args) or SEC_MAP["matreq"]["default"]
    await _section_handler(u, "matreq", args)

async def cmd_remark(u, c):
    args = " ".join(c.args) or SEC_MAP["remark"]["default"]
    await _section_handler(u, "remark", args)

# ── /manpower ─────────────────────────────────────────────────────────────────
async def cmd_manpower(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    text = " ".join(ctx.args)
    if not text:
        await send(update, "❌ Usage: `/manpower Vendor | Sup | Skilled | Unskilled`")
        return
    parts = [p.strip() for p in text.split("|")]
    try:
        body = {
            "vendor":     parts[0] if len(parts) > 0 else "",
            "supervisor": int(parts[1]) if len(parts) > 1 else 0,
            "skilled":    int(parts[2]) if len(parts) > 2 else 0,
            "unskilled":  int(parts[3]) if len(parts) > 3 else 0,
            "time":       time_ist(),
        }
        total = body["supervisor"] + body["skilled"] + body["unskilled"]
        await api("POST", f"/manpower/{today_ist()}", body)
        await log_bot_message(
            update,
            command="/manpower",
            messageType="command",
            text=text,
            status="saved",
            savedTo="DPR manpower",
            savedPath=f"/home/ubuntu/apu-dpr/data/days/{today_ist()}.json",
        )
        await send(update, f"✅ *Manpower Added!* 👷 {body['vendor']} — Total: *{total}*")
    except Exception as e:
        await send(update, f"❌ {e}")

# ── BOQ COMMANDS ──────────────────────────────────────────────────────────────
async def cmd_boqadd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    text = " ".join(ctx.args)
    if not text:
        await send(update, "❌ Usage:\n`/boqadd B001|32mm Conduit|MTR|500`\nMulti-line OK")
        return
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    items = []
    for line in lines:
        p = [x.strip() for x in line.split("|")]
        if len(p) >= 2:
            items.append({"srNo": p[0], "desc": p[1], "unit": p[2] if len(p) > 2 else "NOS",
                          "qty": p[3] if len(p) > 3 else "0", "building": "GENERAL", "subHead": "MAIN"})
    if not items:
        await send(update, "❌ No valid items. Format: `SrNo|Desc|Unit|Qty`")
        return
    try:
        r = await api("POST", "/boq/bulk", items)
        await send(update, f"✅ *{r.get('count', len(items))} BOQ items added!*")
    except Exception as e:
        await send(update, f"❌ {e}")

async def cmd_delboq(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not ctx.args:
        await send(update, "❌ Usage: `/delboq SrNo`")
        return
    sr_no = ctx.args[0].upper()
    try:
        boq = await api("GET", "/boq")
        key = next((k for k in boq if k.endswith("|" + sr_no)), None)
        if not key:
            await send(update, f"❌ BOQ *{sr_no}* not found")
            return
        import urllib.parse
        await api("DELETE", f"/boq/{urllib.parse.quote(key, safe='')}")
        await send(update, f"🗑️ *Deleted BOQ:* {sr_no} — {boq[key].get('desc', '')}")
    except Exception as e:
        await send(update, f"❌ {e}")

async def cmd_boqlist(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        boq = await api("GET", "/boq")
        keys = list(boq.keys())
        if not keys:
            await send(update, "📦 No BOQ items. Use `/boqadd`")
            return
        keys_sorted = sorted(keys, key=lambda k: float(boq[k].get("srNo", "0") or "0") if str(boq[k].get("srNo", "0")).replace(".", "").isdigit() else 0)
        text = f"📦 *BOQ Master — {len(keys)} items*\n\n"
        for k in keys_sorted[:40]:
            it = boq[k]
            text += f"*#{it.get('srNo', '')}* {it.get('desc', '')}\n  📏 {it.get('qty', '')} {it.get('unit', '')} | {it.get('materialStatus', 'Pending')}\n"
        if len(keys) > 40:
            text += f"\n_...and {len(keys)-40} more_"
        chunks = [text[i:i+4000] for i in range(0, len(text), 4000)]
        for chunk in chunks:
            await send(update, chunk)
    except Exception as e:
        await send(update, f"❌ {e}")

# ── /progress ─────────────────────────────────────────────────────────────────
async def cmd_progress(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if len(ctx.args) < 3:
        await send(update, "❌ Usage: `/progress SrNo Block Qty`")
        return
    sr_no, block, qty_str = ctx.args[0].upper(), ctx.args[1].upper(), ctx.args[2]
    try:
        qty = float(qty_str)
        await api("POST", "/boqdata", {"building": block, "boqNo": sr_no, "qty": qty, "date": today_ist()})
        await send(update, f"✅ *Progress logged!*\n📦 #{sr_no} → {qty} units @ {block}")
    except Exception as e:
        await send(update, f"❌ {e}")

# ── /dpr ──────────────────────────────────────────────────────────────────────
async def cmd_dpr(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    date = today_ist()
    await send(update, f"⏳ Generating DOCX for {date}...")
    try:
        entries  = await api("GET", f"/entries/{date}")
        manpower = await api("GET", f"/manpower/{date}")
        secs = {"work": "✅ WORK DONE", "planning": "📅 TOMORROW'S PLAN",
                "matrecv": "📦 MAT RECEIVED", "matreq": "🔧 MAT REQUIRED", "remarks": "💬 REMARKS"}
        text = f"📋 *DPR — {date}*\n_APU SPCL Bhopal_\n\n"
        for k, label in secs.items():
            items = entries.get(k, [])
            text += f"*{label}*\n"
            if not items:
                text += "_NIL_\n"
            else:
                for i, e in enumerate(items):
                    if not isinstance(e, dict):
                        e = {"desc": str(e)}
                    text += f"{i+1}. {e.get('desc', e.get('text', ''))} {('— '+str(e.get('qty',''))+' '+str(e.get('unit',''))) if e.get('qty') else ''}{(' @ '+str(e.get('location',''))) if e.get('location') else ''}\n"
            text += "\n"
        text += "*👷 MANPOWER*\n"
        if not manpower:
            text += "_NIL_\n"
        else:
            for r in manpower:
                text += f"• {r.get('vendor', '')}: S={r.get('supervisor', 0)} Sk={r.get('skilled', 0)} U={r.get('unskilled', 0)}\n"
        chunks = [text[i:i+4000] for i in range(0, len(text), 4000)]
        for chunk in chunks:
            await send(update, chunk)
        # Send DOCX file
        docx_bytes = await api("GET", f"/docx/{date}", raw=True)
        await update.message.reply_document(
            document=io.BytesIO(docx_bytes),
            filename=f"DPR_{date}.docx",
            caption=f"📄 DPR {date} — APU SPCL Bhopal",
        )
    except Exception as e:
        await send(update, f"❌ DOCX Error: {e}")

async def cmd_jmr(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        jmr_bytes = await api("GET", "/jmr-template", raw=True)
        await update.message.reply_document(
            document=io.BytesIO(jmr_bytes),
            filename="JMR Format, APU.xlsx",
            caption="JMR",
        )
    except Exception as e:
        await send(update, f"❌ JMR Error: {e}")

async def cmd_jmr_balance(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    boq_no = " ".join(ctx.args or []).strip()
    if not boq_no:
        await send(update, "Use: `/jmrbalance BOQ_NO`")
        return
    await send(update, build_jmr_billing_task(boq_no))

# ── /dashboard ────────────────────────────────────────────────────────────────
async def cmd_dashboard(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        boq  = await api("GET", "/boq")
        prog = await api("GET", "/boqdata")
        keys = list(boq.keys())
        if not keys:
            await send(update, "📊 No BOQ items. Use `/boqadd` first.")
            return
        text = "📊 *BOQ Dashboard*\n\n"
        total_items = done_items = 0
        for k in keys:
            it    = boq[k]
            total = float(it.get("qty", 0) or 0)
            if total <= 0:
                continue
            total_items += 1
            done = 0
            b_prog = prog.get(it.get("building", ""), {})
            for entry in b_prog.get(it.get("srNo", "").upper(), []):
                done += float(entry.get("qty", 0))
            pct = min(100, done / total * 100)
            bar = "█" * int(pct / 10) + "░" * (10 - int(pct / 10))
            if done >= total:
                done_items += 1
            text += f"*#{it.get('srNo','')}* {str(it.get('desc',''))[:30]}\n{bar} {pct:.1f}% ({done}/{total})\n"
        text += f"\n📈 *Overall: {done_items}/{total_items} complete*"
        chunks = [text[i:i+4000] for i in range(0, len(text), 4000)]
        for chunk in chunks:
            await send(update, chunk)
    except Exception as e:
        await send(update, f"❌ {e}")

# ── /copylast ─────────────────────────────────────────────────────────────────
async def cmd_copylast(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    today, yesterday = today_ist(), yesterday_ist()
    try:
        yday_data = await api("GET", f"/entries/{yesterday}")
        if not yday_data:
            await send(update, f"❌ No data found for {yesterday}")
            return
        count = 0
        for sec, items in yday_data.items():
            if not isinstance(items, list):
                continue
            for item in items:
                body = {k: v for k, v in item.items() if k != "sr"}
                body["time"] = time_ist()
                await api("POST", f"/section/{today}/{sec}", body)
                count += 1
        mp_data = await api("GET", f"/manpower/{yesterday}")
        for mp in (mp_data or []):
            await api("POST", f"/manpower/{today}", {**mp, "time": time_ist()})
            count += 1
        await send(update, f"✅ *Copied {count} entries from {yesterday} → {today}*")
    except Exception as e:
        await send(update, f"❌ {e}")

# ── /clearnotes ───────────────────────────────────────────────────────────────
async def cmd_clearnotes(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        await api("DELETE", f"/entries/{today_ist()}")
        await send(update, f"🗑️ *All entries cleared for {today_ist()}*")
    except Exception as e:
        await send(update, f"❌ {e}")

# ── /approve ──────────────────────────────────────────────────────────────────
async def cmd_approve(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    date = today_ist()
    try:
        st = await api("GET", f"/status/{date}")
        if st.get("status") == "final":
            await send(update, f"✅ Already finalized by {st.get('approvedBy', '—')}")
            return
        user = update.message.from_user
        name = f"{user.first_name} {user.last_name or ''} (Telegram)".strip()
        r = await api("POST", f"/approve/{date}", {"status": "final", "approvedBy": name})
        if r.get("ok"):
            await send(update, f"✅ *DPR APPROVED & FINALIZED!*\n📅 {date}\n👤 {user.first_name}")
    except Exception as e:
        await send(update, f"❌ {e}")

# ── /photos ───────────────────────────────────────────────────────────────────
async def cmd_photos(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        photos = await api("GET", f"/photos/{today_ist()}")
        if not photos:
            await send(update, f"📷 No photos for {today_ist()}. Send a photo to add!")
            return
        lines = "\n".join(f"{i+1}. {p.get('caption','Site photo')} — _{p.get('time','')}_"
                          for i, p in enumerate(photos))
        await send(update, f"📷 *{len(photos)} photos for {today_ist()}:*\n\n{lines}")
    except Exception as e:
        await send(update, f"❌ {e}")

# ── /health ───────────────────────────────────────────────────────────────────
async def cmd_health(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        r = await api("GET", "/health")
        await send(update, f"✅ *Server Online*\n🕐 {r.get('time','')}\n🐍 {r.get('system','')}")
    except Exception as e:
        await send(update, f"❌ Server Offline: {e}")

async def send_check_status(update: Update):
    try:
        r = await api("GET", "/health")
        bots = ", ".join(f"{b.get('name')}={b.get('status')}" for b in r.get("bots", []))
        await send(
            update,
            "*CHECK STATUS*\n\n"
            f"Server: {r.get('uptime') or r.get('status')}\n"
            f"Health: {r.get('status')}\n"
            f"Bots: {bots}\n\n"
            "AI routing:\n"
            "PM = Gemini first, then OpenRouter fallback\n"
            "PD = Groq first, then OpenRouter fallback\n"
            "EE = Hugging Face first, then OpenRouter fallback\n\n"
            "Use: `PM question`, `PD question`, `EE question`, or `OPENROUTER question`.",
        )
    except Exception as e:
        await send(update, f"CHECK failed: {e}")

async def handle_openrouter_direct(update: Update, prompt: str):
    prompt = (prompt or "").strip()
    if not prompt:
        await send(update, "Use: `OPENROUTER your question`")
        return
    await send(update, "OpenRouter is checking...")
    answer = await call_ai_chat(prompt, "openrouter")
    await send(update, f"*OpenRouter Bot:*\n\n{answer}")

async def pd_check_server_health(app):
    alert_key = today_ist()
    try:
        async with httpx.AsyncClient(timeout=12) as client:
            res = await client.get(f"{SERVER_URL}/api/health")
        data = {}
        try:
            data = res.json()
        except Exception:
            data = {}
        if res.status_code == 200 and data.get("status") not in ("degraded", "error") and data.get("online") is not False:
            pd_scheduler_state["last_health_alert"] = ""
            return
        details = []
        if data.get("status"):
            details.append(str(data.get("status")))
        if data.get("online") is False:
            bad_bots = [
                f"{b.get('name')}={b.get('status')}"
                for b in data.get("bots", [])
                if b.get("status") != "online"
            ]
            if bad_bots:
                details.append("bots " + ", ".join(bad_bots))
        reason_text = "; ".join(details) or res.text[:80]
        reason = f"HTTP {res.status_code} {reason_text}"
    except Exception as exc:
        reason = str(exc)
    if pd_scheduler_state.get("last_health_alert") == f"{alert_key}:{reason}":
        return
    pd_scheduler_state["last_health_alert"] = f"{alert_key}:{reason}"
    await send_project_director_notice(
        app,
        "*Project Director Maintenance Alert:*\n\n"
        f"Server health check is not working: `{reason}`\n"
        "Action: check apu-server, Telegram bot logs, API keys, and disk/network status.",
    )

def clean_vendor_name(value: str) -> str:
    name = re.sub(r"\s+", " ", str(value or "").strip())
    return name[:60]

async def recent_vldd_vendor_names(limit: int = 8) -> list:
    vendors = []

    def add_vendor(value):
        name = clean_vendor_name(value)
        if name and name.upper() not in {v.upper() for v in vendors}:
            vendors.append(name)

    try:
        data = await api("GET", "/vldd/records")
        records = data.get("records") if isinstance(data, dict) else []
        if not isinstance(records, list):
            records = []
        for rec in records:
            if not isinstance(rec, dict):
                continue
            if rec.get("report_date") in (today_ist(), yesterday_ist()):
                add_vendor(rec.get("vendor"))
            if len(vendors) >= limit:
                break
        if not vendors:
            for rec in records[:80]:
                if isinstance(rec, dict):
                    add_vendor(rec.get("vendor"))
                if len(vendors) >= limit:
                    break
    except Exception as exc:
        logger.warning("Vendor work plan vendor lookup failed: %s", exc)

    if not vendors:
        vendors = ["KEME", "QUALITY SANITARY", "SUDHIR/JSS POWER"]
    return vendors[:limit]

async def pd_send_vendor_work_plan_requests(app):
    vendors = await recent_vldd_vendor_names()
    for vendor in vendors:
        await send_project_director_notice(
            app,
            "*Project Director - 9:30 AM Today Work Plan Request*\n\n"
            f"*Vendor:* {vendor}\n\n"
            "Reply separate plan for this vendor only before site work starts:\n"
            f"`TODAY WORK PLAN | BOQ NO | {vendor} | BUILDING | WORK FRONT | TODAY TARGET QTY | MANPOWER TRADE-WISE | MATERIAL/TOOL SHORTAGE | SAFETY HOLD POINT | SUPPORT REQUIRED`\n\n"
            "After reply, Today Sequence will make the step-by-step work plan. Existing master Work Sequence key is not changed.",
        )
        await asyncio.sleep(1)

async def pd_send_vendor_tomorrow_work_plan_requests(app):
    vendors = await recent_vldd_vendor_names()
    for vendor in vendors:
        await send_project_director_notice(
            app,
            "*Project Director - Evening Tomorrow Work Plan Request*\n\n"
            f"*Vendor:* {vendor}\n\n"
            "Reply separate tomorrow plan for this vendor only, BOQ-wise:\n"
            f"`TOMORROW WORK PLAN | BOQ NO | {vendor} | BUILDING | WORK FRONT | TOMORROW TARGET QTY | MANPOWER TRADE-WISE | MATERIAL/TOOL SHORTAGE | SAFETY HOLD POINT | SUPPORT REQUIRED`\n\n"
            "PM/PD will check manpower, material, tool shortage and recovery support before next morning.",
        )
        await asyncio.sleep(1)

async def pd_send_attendance_prompt(app, name: str):
    labels = {
        "morning_attendance": "Morning attendance",
        "afternoon_attendance": "Afternoon attendance",
        "evening_attendance": "Evening attendance",
    }
    key = ist_slot_key(name)
    state = attendance_state()
    state[key] = {
        "date": today_ist(),
        "name": name,
        "label": labels.get(name, "Attendance"),
        "asked_at": now_ist().isoformat(timespec="seconds"),
        "status": "pending",
        "reminder_1": False,
        "reminder_2": False,
        "escalated": False,
    }
    save_attendance_state(state)
    await send_project_director_notice(
        app,
        f"*Project Director - {labels.get(name, 'Attendance')}*\n\n"
        "Send attendance now:\n"
        "Vendor | supervisor | skilled | unskilled | location | work front | material/tool shortage\n\n"
        "Project Manager must confirm manpower, material, tools, and any hold point.",
    )

async def pd_check_attendance_no_reply(app):
    state = attendance_state()
    if not state:
        return
    now = now_ist()
    changed = False
    for key, item in state.items():
        if not isinstance(item, dict) or item.get("date") != today_ist():
            continue
        if item.get("status") == "received":
            continue
        try:
            asked = datetime.datetime.fromisoformat(item.get("asked_at"))
        except Exception:
            continue
        age_min = int((now - asked).total_seconds() // 60)
        label = item.get("label") or item.get("name") or "Attendance"
        if age_min >= 10 and not item.get("reminder_1"):
            item["reminder_1"] = True
            changed = True
            await send_project_director_notice(
                app,
                f"*Attendance Reminder - {label}:*\n\n"
                "Attendance reply not received yet.\n"
                "Reply now in this format:\n"
                "`Vendor | supervisor | skilled | unskilled | location | work front | shortage`",
            )
        if age_min >= 20 and not item.get("reminder_2"):
            item["reminder_2"] = True
            changed = True
            await send_project_director_notice(
                app,
                f"*Second Attendance Reminder - {label}:*\n\n"
                "Still no attendance reply received. Project Manager must update immediately.",
            )
        if age_min >= 30 and not item.get("escalated"):
            item["escalated"] = True
            item["status"] = "not_received"
            changed = True
            await send_project_director_notice(
                app,
                f"*Project Director Alert - Attendance Not Received:*\n\n"
                f"{label} was requested at `{item.get('asked_at')}` but no reply was received for 30 minutes.\n"
                "Action: Project Manager to call responsible person/vendor and send attendance immediately.",
            )
    if changed:
        save_attendance_state(state)

async def pd_send_final_report_call(app):
    await send_project_director_notice(
        app,
        "*Project Director - 5:30 PM Report Call*\n\n"
        "Each person must send report before 5:35 PM:\n"
        "1. Work done today\n"
        "2. Planned work not done and reason\n"
        "3. Manpower present/absent\n"
        "4. Material/tool shortage\n"
        "5. Safety/quality issue\n"
        "6. Tomorrow target support required\n\n"
        "Project Manager must reply for every project-related planned work not done: reason, responsible vendor/person, recovery target, and letter/escalation required.",
    )

async def pd_send_director_summary(app):
    prompt = (
        "Prepare the 5:35 PM Project Director report. Read BOQ, yesterday work, today records, "
        "Telegram records, status, and planning. Give: work done today, planned work not done with reason, "
        "material/tools/manpower gaps, questions to Project Manager, letters/escalations required, "
        "tomorrow targets, and advice to improve dashboard/planning for next day. Also give a separate Improvement Required section covering "
        "work sequencing, labour productivity, material availability, tools/tackles, drawings/approvals, vendor responsibility, safety controls, "
        "quality checks, BOQ/JMR/billing records, API health, server maintenance, and dashboard changes needed. For every project-related planned work "
        "not done, ask the Project Manager for a direct reply with reason, responsible vendor/person, recovery date/time, and escalation letter if needed. "
        "For every BOQ work done, check whether JMR measurement is recorded, what JMR balance remains, and whether billing is required."
    )
    answer = await call_ai_chat(prompt, "pd")
    await send_project_director_notice(app, f"*Project Director - 5:35 PM Daily Report:*\n\n{answer}")

async def pd_send_email_todo(app):
    logger.info("Scheduled email todo skipped: office email feature disabled")
    return
    try:
        mail = MicrosoftGraphMail()
        messages = await mail.recent_messages(top=25, unread_only=False, since_days=2)
        if not messages:
            await send_project_director_notice(app, "*Email Todo - 8:05 AM:*\n\nNo recent inbox email found.")
            return
        prompt = todo_prompt_from_messages(messages)
        answer = await call_ai_chat(prompt, "pm")
        if ai_unavailable(answer):
            answer = basic_todo_from_messages(messages)
        answer = str(answer or "")[:3200]
        todo_note = ""
        if str(os.getenv("MS_GRAPH_AUTO_TODO_CREATE", "1")).strip().lower() not in ("0", "false", "no", "off"):
            state = load_email_todo_state()
            auto_key = f"{today_ist()}:auto_todo_create"
            if state.get(auto_key):
                todo_note = "\n\nMicrosoft To Do: already created today."
            else:
                result = await mail.create_email_todo_tasks(messages, max_tasks=10)
                state[auto_key] = {
                    "date": today_ist(),
                    "time": time_ist(),
                    "createdCount": result.get("createdCount") or 0,
                    "listName": result.get("listName") or "",
                }
                save_email_todo_state(state)
                todo_note = (
                    "\n\nMicrosoft To Do: "
                    f"created `{result.get('createdCount') or 0}` tasks in `{result.get('listName') or 'APU Bhopal Email Action'}`."
                )
        await send_project_director_notice(app, f"*Email Todo - 8:05 AM:*\n\n{answer}{todo_note}")
    except (EmailNotConfigured, EmailAuthRequired) as exc:
        messages = load_local_email_captures(25)
        if messages:
            prompt = todo_prompt_from_messages(messages)
            answer = await call_ai_chat(prompt, "pm")
            if ai_unavailable(answer):
                answer = basic_todo_from_messages(messages)
            await send_project_director_notice(
                app,
                "*Email Todo - Local Capture Mode:*\n\n"
                f"{answer}\n\nGraph note: `{exc}`",
            )
            return
        await send_project_director_notice(
            app,
            "*Email Todo - Local Capture Empty:*\n\n"
            f"`{exc}`\n\n"
            "Send `EMAIL CAPTURE` with pasted/forwarded email text to feed the dashboard without Microsoft Graph.",
        )
    except Exception as exc:
        logger.warning("Scheduled email todo failed: %s", exc)

async def pd_scheduler_loop(app):
    await asyncio.sleep(10)
    while True:
        try:
            now = now_ist()
            for name, (hour, minute) in PD_SCHEDULE_TIMES.items():
                key = ist_slot_key(name)
                if now.hour == hour and now.minute == minute and pd_scheduler_state["last_slots"].get(name) != key:
                    pd_scheduler_state["last_slots"][name] = key
                    if name == "email_todo":
                        await pd_send_email_todo(app)
                    elif name == "vendor_work_plan":
                        await pd_send_vendor_work_plan_requests(app)
                    elif name == "vendor_tomorrow_work_plan":
                        await pd_send_vendor_tomorrow_work_plan_requests(app)
                    elif name.endswith("attendance"):
                        await pd_send_attendance_prompt(app, name)
                    elif name == "final_report_call":
                        await pd_send_final_report_call(app)
                    elif name == "director_summary":
                        await pd_send_director_summary(app)
            if now.minute % PD_HEALTH_CHECK_MINUTES == 0:
                health_key = ist_slot_key(f"health:{now.hour}:{now.minute}")
                if pd_scheduler_state["last_slots"].get("health") != health_key:
                    pd_scheduler_state["last_slots"]["health"] = health_key
                    await pd_check_server_health(app)
            await pd_check_attendance_no_reply(app)
        except Exception as exc:
            logger.warning("Project Director scheduler error: %s", exc)
        await asyncio.sleep(30)

async def start_project_director_scheduler(app):
    asyncio.create_task(pd_scheduler_loop(app))

def _photo_analysis_fallback(caption: str) -> str:
    return (
        "*Photo Analysis:*\n\n"
        "1. *Safety:* Keep material stacked in one marked area; remove scrap/loose pieces from access path and barricade sharp edges.\n"
        "2. *Electrical Engineer:* Identify material type, size, approved make, and BOQ/item reference before allowing installation or issue to vendor.\n"
        "3. *Project Director:* PM to confirm owner vendor, exact location, planned use, and whether this material is blocking work today/tomorrow.\n"
        "4. *BOQ/Work:* Match photo with BOQ, drawing, DPR work front, and store issue record; if not matched, mark as hold point.\n"
        "5. *Tomorrow Action:* Clear housekeeping, tag material, update DPR/VLDD, and assign responsible engineer/vendor."
    )

async def analyze_site_photo(caption: str, content: bytes, filename: str) -> str:
    body = str(caption or "").lower()
    material = "material"
    if re.search(r"\bcable|wire|db|panel|mcb|tray|earthing|conduit|jb\b", body):
        material = "electrical material/work"
    elif re.search(r"\bpipe|plumb|sanitary|cpvc|upvc|hdpe\b", body):
        material = "plumbing/sanitary material/work"
    elif re.search(r"\bsteel|ms|fabric|angle|channel|support|frame\b", body):
        material = "fabrication/support material"
    if re.search(r"\bunsafe|scrap|shortage|block|hold|risk|urgent\b", body):
        action = "Treat as immediate hold point until PM/Engineer closes the issue."
    else:
        action = "Verify and close in DPR after responsible person confirms."
    return (
        "*Photo Analysis:*\n\n"
        f"1. *Safety:* Keep {material} stacked safely, remove scrap from access path, barricade sharp edges, and maintain housekeeping.\n"
        f"2. *Electrical Engineer:* Confirm exact item/size/make/rating from approved drawing, BOQ, MIR/store issue before use.\n"
        f"3. *Project Director:* PM must tag vendor, location, work front, responsible engineer, and whether this blocks today/tomorrow target.\n"
        f"4. *BOQ/Work:* Match photo with BOQ item, DPR work entry, JMR/billing record, and material/tool availability. If not matched, keep pending.\n"
        f"5. *Tomorrow Action:* {action}"
    )

def make_photo_analysis_print(caption: str, analysis: str) -> io.BytesIO:
    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception:
        raise RuntimeError("PIL not available")
    w, h = 1200, 1200
    img = Image.new("RGB", (w, h), "white")
    draw = ImageDraw.Draw(img)
    try:
        title_font = ImageFont.truetype("DejaVuSans-Bold.ttf", 34)
        head_font = ImageFont.truetype("DejaVuSans-Bold.ttf", 25)
        body_font = ImageFont.truetype("DejaVuSans.ttf", 23)
    except Exception:
        title_font = head_font = body_font = ImageFont.load_default()

    def clean(s):
        return re.sub(r"[*_`#]+", "", str(s or "")).strip()

    def wrap(text, font, max_w):
        words = clean(text).split()
        lines, line = [], ""
        for word in words:
            test = (line + " " + word).strip()
            try:
                tw = draw.textbbox((0, 0), test, font=font)[2]
            except Exception:
                tw = len(test) * 12
            if tw <= max_w or not line:
                line = test
            else:
                lines.append(line)
                line = word
        if line:
            lines.append(line)
        return lines

    x, y = 36, 28
    draw.rectangle((18, 18, w - 18, h - 18), outline="black", width=3)
    draw.text((x, y), "APU BHOPAL - SITE PHOTO ANALYSIS", fill="black", font=title_font)
    y += 52
    draw.line((18, y, w - 18, y), fill="black", width=2)
    y += 18
    draw.text((x, y), f"DATE: {today_ist()}   TIME: {time_ist()}", fill="black", font=head_font)
    y += 42
    if caption and caption.lower() != "site photo":
        draw.text((x, y), "PHOTO CAPTION:", fill="black", font=head_font)
        y += 34
        for line in wrap(caption, body_font, w - 72):
            draw.text((x, y), line, fill="black", font=body_font)
            y += 31
        y += 8
    draw.line((18, y, w - 18, y), fill="black", width=2)
    y += 18
    for raw in clean(analysis).splitlines():
        line = raw.strip()
        if not line or line.lower() == "photo analysis:":
            continue
        font = head_font if re.match(r"^\d+\.", line) else body_font
        for part in wrap(line, font, w - 72):
            if y > h - 70:
                break
            draw.text((x, y), part, fill="black", font=font)
            y += 34
        y += 8
    out = io.BytesIO()
    img.save(out, format="PNG")
    out.seek(0)
    out.name = "apu-photo-analysis-print.png"
    return out

# ── PHOTO HANDLER ─────────────────────────────────────────────────────────────
async def handle_photo(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    import base64
    date    = today_ist()
    caption = (update.message.caption or "Site photo").strip()
    msg     = await send(update, f"📷 Saving photo...\n📅 {date}")
    try:
        photo   = update.message.photo[-1]
        file    = await ctx.bot.get_file(photo.file_id)
        content = await file.download_as_bytearray()
        fname   = f"tg_{int(now_ist().timestamp())}_{photo.file_unique_id}.jpg"
        await api("POST", f"/photo-base64/{date}", {
            "filename": fname,
            "base64":   base64.b64encode(content).decode(),
            "caption":  caption,
            "source":   "telegram",
            "sender":   update.message.from_user.first_name,
        })
        await log_bot_message(
            update,
            messageType="photo",
            text=caption,
            status="saved-checked",
            savedTo="DPR photos / Site Engineer check",
            savedPath=f"/home/ubuntu/apu-dpr/data/photos/{date}/",
            link=f"/photos/{date}/{fname}",
            detail="Photo message checked by Site Engineer and saved in DPR photos.",
        )
        await msg.edit_text("✅ *Photo Saved!*\n\nAnalysis is checking...", parse_mode="Markdown")
        analysis = await analyze_site_photo(caption, content, fname)
        await log_bot_message(
            update,
            command="PHOTO_ANALYSIS",
            messageType="photo-analysis",
            text=analysis,
            status="answered",
            savedTo="Safety + Electrical + Project Director + BOQ photo analysis",
            link=f"/photos/{date}/{fname}",
            detail="Photo analyzed for site safety, electrical work, BOQ/work-front, and Project Director action.",
        )
        await send(update, analysis)
        try:
            print_img = make_photo_analysis_print(caption, analysis)
            await update.message.reply_photo(
                photo=print_img,
                caption="Printable photo analysis",
            )
        except Exception as print_exc:
            logger.warning("Photo analysis print image failed: %s", print_exc)
    except Exception as e:
        await msg.edit_text(f"❌ {e}")

def select_telegram_reviewer(text: str) -> tuple:
    body = str(text or "").lower()
    pm_terms = (
        "delay", "client", "gm", "boss", "meeting", "vendor", "billing", "payment",
        "approval", "approve", "risk", "issue", "escalation", "plan", "program",
        "schedule", "hindrance", "hold", "urgent", "coordination",
    )
    se_terms = (
        "site", "work", "drawing", "boq", "jmr", "dpr", "material", "manpower",
        "labour", "labor", "electrician", "helper", "plumber", "safety", "quality",
        "cable", "tray", "db", "mcb", "rcbo", "panel", "earthing", "testing",
        "inspection", "css", "owc", "ugt", "2c", "installation",
    )
    pm_hit = any(term in body for term in pm_terms)
    se_hit = any(term in body for term in se_terms)
    if pm_hit and not se_hit:
        return "pm", "Project Manager"
    return "se", "Site Engineer"

WORK_REPLY_TERMS = (
    "work", "site", "drawing", "boq", "jmr", "dpr", "material", "manpower",
    "labour", "labor", "electrician", "helper", "plumber", "safety", "quality",
    "cable", "tray", "db", "mcb", "rcbo", "panel", "earthing", "testing",
    "inspection", "installation", "fabrication", "vendor", "delay", "schedule",
    "plan", "permit", "shutdown", "charging", "commissioning", "height",
    "scaffold", "lifting", "excavation", "css", "owc", "ugt", "2c",
)

SOFTWARE_SYSTEM_TERMS = (
    "android", "sdk", "emulator", "hypervisor", "build-tools", "platform-tools",
    "cmdline-tools", "adb", "gradle", "windows", "appdata", "download",
    "downloading", "installing", "installed packages", "service_name",
    "kernel_driver", "software", "server health", "http 200", "api key",
)

PHYSICAL_SITE_TERMS = (
    "boq", "jmr", "dpr", "manpower", "labour", "labor", "electrician",
    "helper", "plumber", "cable", "tray", "db", "mcb", "rcbo", "panel",
    "earthing", "testing", "inspection", "fabrication", "vendor", "permit",
    "shutdown", "charging", "commissioning", "height", "scaffold", "lifting",
    "excavation", "css", "owc", "ugt", "2c",
)

NOT_DONE_WORK_TERMS = (
    "not done", "not started", "not complete", "not completed", "pending",
    "delay", "delayed", "hold", "stopped", "no labour", "no labor",
    "labour not", "labor not", "manpower not", "material not", "tool not",
    "shortage", "not deployed", "not available", "cannot start", "could not start",
    "failed", "missed", "target not", "plan not",
)

def is_software_system_message(text: str) -> bool:
    body = str(text or "").lower()
    software_hit = any(term in body for term in SOFTWARE_SYSTEM_TERMS)
    physical_hit = any(term in body for term in PHYSICAL_SITE_TERMS)
    return software_hit and not physical_hit

def is_work_related_message(text: str) -> bool:
    body = str(text or "").lower()
    if is_software_system_message(body):
        return False
    return any(term in body for term in WORK_REPLY_TERMS)

def is_not_done_project_work(text: str) -> bool:
    body = str(text or "").lower()
    return is_work_related_message(body) and any(term in body for term in NOT_DONE_WORK_TERMS)

def is_pd_intent(text: str) -> bool:
    body = str(text or "").lower()
    return any(term in body for term in (
        "project director", " pd ", "director", "overall", "dashboard", "server", "api",
        "maintenance", "report", "target", "improvement", "what to improve", "check all",
        "whole system", "next day", "tomorrow target", "not working",
    ))

def is_pm_intent(text: str) -> bool:
    body = str(text or "").lower()
    return any(term in body for term in (
        "project manager", " pm ", "vendor", "letter", "delay", "plan", "schedule",
        "coordination", "meeting", "approval", "escalation", "why not done", "not done",
    ))

def is_material_letter_intent(text: str) -> bool:
    body = str(text or "").lower()
    return bool(re.search(r"material|mateial|cable\s*tray|tray|boq|available|dispatch|send.*site", body))

def is_today_sequence_plan_intent(text: str) -> bool:
    body = str(text or "").lower()
    return bool(re.search(r"today.*work.*plan|work.*plan.*today|today.*sequence|sequence.*today|methodology.*today|make.*sequence|work.*methodology", body))

def material_boq_context(limit: int = 3500) -> str:
    boq = read_json_safe(BOQ_FILE) or {}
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

async def reply_today_work_sequence_plan(update: Update, text: str):
    prompt = (
        "Make TODAY WORK SEQUENCE PLAN for the user's typed work. "
        "All engineers must follow the general methodology and work sequence model for every separate work. Use specific sample reference only when matching. "
        "Do not touch or change the separate master Work Sequence key. "
        "Do not add BOQ/material items unless the user text clearly mentions them. If BOQ is not clearly matched, write 'BOQ/drawing to be checked at site'. "
        "Teach the user simply what to do today. Use exact headings: Work, BOQ/Drawing Check, Manpower/Material/Tools, "
        "Step-by-Step Today Sequence, Safety Hold Points, Engineer/PM/PD Responsibility, Photos/Records to Save, Tomorrow Carry Forward.\n\n"
        f"Today work plan:\n{text}"
    )
    await send(update, "Today sequence plan is being prepared from methodology/work sequence...")
    answer = await call_ai_chat(prompt, "pd")
    if ai_unavailable(answer):
        answer = (
            "TODAY WORK SEQUENCE PLAN\n\n"
            "1. Work: Confirm building, vendor, exact work front and target quantity.\n"
            "2. BOQ/Drawing Check: Match BOQ, approved drawing and method statement before start.\n"
            "3. Manpower/Material/Tools: Confirm skilled workers, helper, material, tools, access and power supply.\n"
            "4. Step-by-Step Today Sequence: Mark location, shift material, start first activity, engineer check, continue next activity, final inspection.\n"
            "5. Safety Hold Points: Permit, PPE, barricading, housekeeping, fire/lifting/height controls as applicable.\n"
            "6. Responsibility: Engineer checks quality; PM clears shortage; PD decides escalation if target is blocked.\n"
            "7. Records: Before/during/after photos, VLDD/DPR update, pending balance, JMR/billing proof."
        )
    await send(update, f"*Today Work Sequence Plan:*\n\n{answer}")
    await log_bot_message(
        update,
        command="TODAY_SEQUENCE_PLAN",
        messageType="ai-team",
        text=text,
        status="answered",
        savedTo="Today work sequence plan",
        detail="Separate today sequence plan made from methodology/reference without changing master Work Sequence key.",
    )

async def reply_material_letter(update: Update, text: str):
    prompt = (
        "User sent material/item requirement. Reply as Project Manager and Project Director combined. "
        "OUTPUT THE ACTUAL COMPLETE LETTER READY TO FORWARD TO VENDOR. Do not say 'prepare a letter'. "
        "Do not add company-logo/address placeholders and do not invent quantities. Use the user's quantities exactly when given. "
        "First give BOQ-wise/building-wise material availability check from BOQ context, then write a complete strong vendor letter "
        "asking vendor to send required material immediately at site. Include BOQ No., building, material size/qty if available, "
        "pending/available check, dispatch deadline, delivery challan, and site receipt verification. Keep professional and ready to forward.\n\n"
        f"BOQ context:\n{material_boq_context()}\n\nUser item/request:\n{text}"
    )
    await send(update, "PM/PD is checking BOQ-wise material and preparing vendor letter...")
    answer = await call_ai_chat(prompt, "pd")
    if ai_unavailable(answer):
        answer = (
            "*PM/PD Material Letter:*\n\n"
            "Dear Vendor,\n\n"
            "As per APU Bhopal site requirement, you are instructed to arrange and send the required materials immediately at site. "
            "Please confirm BOQ number, building, material size, available quantity, balance quantity, dispatch date, and delivery challan. "
            "Material shall be verified by Project Manager/Site Engineer before work closure. Delay will be treated as vendor responsibility."
        )
    await send(update, f"*PM/PD BOQ Material Reply:*\n\n{answer}")
    await log_bot_message(
        update,
        command="MATERIAL_BOQ_LETTER",
        messageType="ai-team",
        text=text,
        status="answered",
        savedTo="PM/PD BOQ-wise material letter",
    )

async def leader_reply(update: Update, text: str):
    await send(update, "Project Director is checking...")
    pd_answer = await call_ai_chat(text, "pd")
    if not ai_unavailable(pd_answer):
        await send(update, f"*Project Director Bot:*\n\n{pd_answer}")
        await log_bot_message(
            update,
            command="PD_AUTO",
            messageType="ai-team",
            text=text,
            status="answered",
            savedTo="Project Director auto reply",
        )
        return
    await send(update, "Project Director is unavailable. Project Manager is checking...")
    pm_answer = await call_ai_chat(text, "pm")
    await send(update, f"*Project Manager Bot:*\n\n{pm_answer}")
    await log_bot_message(
        update,
        command="PM_AUTO_FALLBACK",
        messageType="ai-team",
        text=text,
        status="answered",
        savedTo="Project Manager fallback leader reply",
    )

async def project_manager_order_reply(update: Update, text: str):
    await send(update, "Project Manager is checking...")
    pm_answer = await call_ai_chat(text, "pm")
    if not ai_unavailable(pm_answer):
        await send(update, f"*Project Manager Bot:*\n\n{pm_answer}")
        await log_bot_message(
            update,
            command="PM_AUTO",
            messageType="ai-team",
            text=text,
            status="answered",
            savedTo="Project Manager auto reply",
        )
        return
    await project_director_takeover(update, text, "Project Manager")

async def reply_project_manager_accountability(update: Update, text: str):
    pm_prompt = (
        "Project related planned work is not done or delayed. Reply as Project Manager. "
        "Give: reason, responsible vendor/person, material/tool/manpower gap, action today, recovery target, "
        "letter/escalation required, and what reply must be given to Project Director:\n\n"
        f"{text}"
    )
    await send(update, "Project Manager is checking not-done work reason...")
    pm_answer = await call_ai_chat(pm_prompt, "pm")
    if ai_unavailable(pm_answer):
        await project_director_takeover(update, text, "Project Manager")
        return
    await send(update, f"*Project Manager Bot - Not Done Work Reply:*\n\n{pm_answer}")
    await log_bot_message(
        update,
        command="PM_NOT_DONE_REPLY",
        messageType="ai-team",
        text=text,
        status="answered",
        savedTo="Project Manager not-done work reply",
        detail="Project related not-done/delayed work detected and Project Manager reply was sent.",
    )

async def reply_software_system_message(update: Update, text: str):
    await send(
        update,
        "*System Use:*\n\n"
        "1. Android SDK is for APU mobile app build/testing, not Telegram server.\n"
        "2. Emulator runs the app on a virtual Android phone.\n"
        "3. Platform-tools/ADB installs and debugs app on phone/emulator.\n"
        "4. Build-tools creates APK/AAB files.\n"
        "5. For bot/server issue, check PM2, API health, logs, and keys.",
    )
    await log_bot_message(
        update,
        command="SYSTEM_SOFTWARE_INFO",
        messageType="ai-team",
        text=text,
        status="answered",
        savedTo="System software info",
        detail="Software/Android log detected and answered without Safety Officer physical-site checklist.",
    )

async def reply_work_specialists(update: Update, text: str):
    ee_prompt = (
        "This is a site work message. Reply as Electrical Engineer with technical action points, "
        "coordination required, and any electrical risk. Use 4 to 6 short point-wise lines only:\n\n"
        f"{text}"
    )
    so_prompt = (
        "This is a site work message. Reply as Safety Officer with required PPE, permit, barricading, "
        "isolation, access, and immediate safety controls. Use 4 to 6 short point-wise lines only. "
        "If this is software/server/Android/SDK/log text, say safety permit/PPE is not applicable and route to IT/system team:\n\n"
        f"{text}"
    )
    await send(update, "Electrical Engineer is checking...")
    ee_answer = await call_ai_chat(ee_prompt, "ee")
    await send(update, f"*Electrical Engineer Bot:*\n\n{ee_answer}")
    await send(update, "Safety Officer is checking...")
    so_answer = await call_ai_chat(so_prompt, "so")
    await send(update, f"*Safety Officer Bot:*\n\n{so_answer}")
    if ai_unavailable(ee_answer) or ai_unavailable(so_answer):
        await project_director_takeover(update, text, "Electrical Engineer or Safety Officer")
    if is_not_done_project_work(text):
        await reply_project_manager_accountability(update, text)
    await log_bot_message(
        update,
        command="WORK_SPECIALISTS",
        messageType="ai-team",
        text=text,
        status="answered",
        savedTo="Electrical Engineer / Safety Officer work reply",
        detail="Work-related Telegram text received separate Electrical Engineer and Safety Officer replies.",
    )

async def log_telegram_check(
    update: Update,
    text: str,
    status: str,
    saved_to: str = "",
    command: str = "CHECK",
    message_type: str = "text",
    detail: str = "",
):
    role_key, role_label = select_telegram_reviewer(text)
    check_detail = detail or f"Checked by {role_label}."
    await log_bot_message(
        update,
        command=command,
        messageType=message_type,
        text=text,
        status=status,
        savedTo=saved_to or f"{role_label} check",
        detail=check_detail,
    )

def describe_non_text_message(msg) -> tuple:
    caption = (getattr(msg, "caption", None) or "").strip()
    if getattr(msg, "document", None):
        name = getattr(msg.document, "file_name", "") or "Telegram document"
        return "document", caption or name
    if getattr(msg, "voice", None):
        return "voice", caption or "Telegram voice message"
    if getattr(msg, "video", None):
        return "video", caption or "Telegram video message"
    if getattr(msg, "audio", None):
        return "audio", caption or "Telegram audio message"
    if getattr(msg, "sticker", None):
        return "sticker", "Telegram sticker"
    if getattr(msg, "location", None):
        return "location", "Telegram location"
    return "message", caption or "Telegram non-text message"

async def handle_any_message(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not update.message:
        return
    message_type, text = describe_non_text_message(update.message)
    await log_telegram_check(
        update,
        text,
        status="checked-no-auto-action",
        message_type=message_type,
        detail="Checked and logged. This Telegram message type is kept for record; no automatic reply was sent.",
    )

# ── QUICK WORD COMMANDS / AI MENTION ──────────────────────────────────────────
async def handle_quick_command(update: Update, ctx: ContextTypes.DEFAULT_TYPE, text: str) -> bool:
    cmd, args = split_quick_text(text)
    if not cmd:
        return False
    if cmd in ("pm", "projectmanager", "project-manager", "manager"):
        await handle_ai_role(update, "pm", args)
        return True
    if cmd in ("se", "siteengineer", "site-engineer", "site_engineer"):
        await handle_ai_role(update, "se", args)
        return True
    if cmd in ("ee", "electrical", "electricalengineer", "electrical-engineer", "engineer"):
        await handle_ai_role(update, "ee", args)
        return True
    if cmd in ("so", "safety", "safetyofficer", "safety-officer", "safety_officer"):
        await handle_ai_role(update, "so", args)
        return True
    if cmd in ("pd", "projectdirector", "project-director", "project_director", "director"):
        await handle_ai_role(update, "pd", args)
        return True
    if cmd in ("h", "help", "?"):
        await send(update, quick_help_text())
        return True
    if cmd in ("check", "health", "api", "apis", "statuscheck"):
        await send_check_status(update)
        return True
    if cmd in ("openrouter", "open-router", "router", "or"):
        await handle_openrouter_direct(update, args)
        return True
    if cmd in ("email", "mail"):
        await cmd_email_disabled(update, ctx)
        return True
    if cmd in ("emailauth", "mailauth"):
        await cmd_email_disabled(update, ctx)
        return True
    if cmd in ("emailcapture", "mailcapture", "captureemail", "forwardemail"):
        await cmd_email_disabled(update, ctx)
        return True
    if cmd in ("emailstatus", "mailstatus"):
        await cmd_email_disabled(update, ctx)
        return True
    if cmd in ("emailinbox", "mailinbox", "emailread", "mailread"):
        await cmd_email_disabled(update, ctx)
        return True
    if cmd in ("emailtodo", "mailtodo", "todo", "tasks"):
        await cmd_email_disabled(update, ctx)
        return True
    if cmd in ("emailtodosave", "mailtodosave", "todocreate", "taskscreate"):
        await cmd_email_disabled(update, ctx)
        return True
    if cmd in ("emaildraft", "maildraft"):
        await cmd_email_disabled(update, ctx)
        return True
    if cmd in ("d", "dpr"):
        await cmd_dpr(update, ctx)
        return True
    if cmd in ("s", "status"):
        await cmd_status(update, ctx)
        return True
    if cmd in ("v", "vldr"):
        if not args:
            await send(update, "Use: `V` then paste vendor labour deployment message")
            return True
        await handle_vldr_text(update, args)
        return True
    if cmd in ("a", "add", "w", "work"):
        if not args:
            await send(update, "Use: `A desc | unit | qty | location`")
            return True
        await _section_handler(update, "work", args)
        return True
    if cmd in ("b", "boq", "bw", "boqwork"):
        if not args:
            await send(update, "Use: `B boq | desc | unit | qty | location`")
            return True
        await save_boqwork_text(update, args)
        return True
    if cmd in ("p", "plan"):
        if not args:
            await send(update, "Use: `P desc | unit | qty`")
            return True
        await _section_handler(update, "plan", args)
        return True
    if cmd in ("r", "remark", "note"):
        if not args:
            await send(update, "Use: `R note`")
            return True
        await _section_handler(update, "remark", args)
        return True
    if cmd in ("m", "mp", "manpower"):
        if not args:
            await send(update, "Use: `M vendor | sup | skilled | unskilled`")
            return True
        class QuickCtx:
            pass
        qctx = QuickCtx()
        qctx.args = [args]
        await cmd_manpower(update, qctx)
        return True
    return False

async def handle_message(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.text:
        return
    text = update.message.text
    mark_attendance_received(text)
    if await handle_pending_vldr_manual(update, ctx, text):
        return
    cmd, _args = split_quick_text(text)
    await log_telegram_check(
        update,
        text,
        status="received",
        saved_to="Telegram every-message check",
        command=(cmd.upper() if cmd else "CHECK"),
        detail="Telegram text received and queued for Project Manager/Site Engineer check.",
    )
    if await handle_quick_command(update, ctx, text):
        await log_telegram_check(
            update,
            text,
            status="checked-command",
            saved_to="Telegram command handled",
            command=(cmd.upper() if cmd else "COMMAND"),
            detail="Checked and handled as a Telegram command. Reply/action was sent.",
        )
        return
    if looks_like_vldr_text(text):
        await log_telegram_check(
            update,
            text,
            status="checked-vldr",
            saved_to="Site Engineer check",
            command="VLDR_AUTO",
            detail="Checked by Site Engineer. Vendor labour deployment was detected and formatted.",
        )
        await handle_vldr_text(update, text)
        return
    if is_software_system_message(text):
        await reply_software_system_message(update, text)
        return
    if is_db_quantity_intent(text):
        await reply_db_boq_quantity(update, text)
        return
    if is_today_sequence_plan_intent(text):
        await reply_today_work_sequence_plan(update, text)
        return
    if is_material_letter_intent(text):
        await reply_material_letter(update, text)
        return
    if is_pd_intent(text):
        await leader_reply(update, text)
        return
    if is_pm_intent(text):
        await project_manager_order_reply(update, text)
        return
    if is_work_related_message(text):
        await log_telegram_check(
            update,
            text,
            status="checked-work-specialists",
            saved_to="Electrical Engineer / Safety Officer work reply",
            command="WORK_SPECIALISTS",
            detail="Work-related message detected. Electrical Engineer and Safety Officer replies were sent.",
        )
        await reply_work_specialists(update, text)
        return
    if "madan" not in text.lower():
        await leader_reply(update, text)
        return
    try:
        anthropic_key = os.getenv("ANTHROPIC_API_KEY")
        kimi_key = os.getenv("MOONSHOT_API_KEY") or os.getenv("KIMI_API_KEY")
        groq_key = os.getenv("GROQ_API_KEY") or os.getenv("GROQ_KEY")
        gemini_key = os.getenv("GEMINI_API_KEY") or os.getenv("GEMINI_KEY", "")
        openrouter_key = os.getenv("OPENROUTER_API_KEY", "")
        openrouter_model = os.getenv("OPENROUTER_MODEL", "openai/gpt-5.2")
        openrouter_site_url = os.getenv("OPENROUTER_SITE_URL") or os.getenv("SERVER_URL") or "http://80.225.193.121:3000"
        openrouter_site_name = os.getenv("OPENROUTER_SITE_NAME", "APU DPR")
        import requests
        
        prompt = f"Draft a professional construction site reply for: \"{text}\""
        draft = None
        if openrouter_key:
            try:
                url = "https://openrouter.ai/api/v1/chat/completions"
                headers = {
                    "Authorization": f"Bearer {openrouter_key}",
                    "Content-Type": "application/json",
                    "HTTP-Referer": openrouter_site_url,
                    "X-OpenRouter-Title": openrouter_site_name,
                }
                payload = {"model": openrouter_model, "messages": [{"role": "user", "content": prompt}]}
                res = requests.post(url, headers=headers, json=payload, timeout=25)
                if res.status_code == 200:
                    draft = res.json()["choices"][0]["message"]["content"]
            except Exception:
                draft = None

        if not draft and anthropic_key:
            url = "https://api.anthropic.com/v1/messages"
            headers = {"x-api-key": anthropic_key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
            payload = {"model": "claude-3-haiku-20240307", "max_tokens": 300, "messages": [{"role": "user", "content": prompt}]}
            res = requests.post(url, headers=headers, json=payload, timeout=15)
            if res.status_code == 200:
                draft = res.json()["content"][0]["text"]
                
        if not draft and kimi_key:
            url = "https://api.moonshot.cn/v1/chat/completions"
            headers = {"Authorization": f"Bearer {kimi_key}", "Content-Type": "application/json"}
            payload = {"model": "moonshot-v1-8k", "messages": [{"role": "user", "content": prompt}]}
            res = requests.post(url, headers=headers, json=payload, timeout=15)
            if res.status_code == 200:
                draft = res.json()["choices"][0]["message"]["content"]
                
        if not draft and groq_key:
            url = "https://api.groq.com/openai/v1/chat/completions"
            headers = {"Authorization": f"Bearer {groq_key}", "Content-Type": "application/json"}
            payload = {"model": "llama3-8b-8192", "messages": [{"role": "user", "content": prompt}]}
            res = requests.post(url, headers=headers, json=payload, timeout=15)
            if res.status_code == 200:
                draft = res.json()["choices"][0]["message"]["content"]
                
        if not draft and gemini_key:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={gemini_key}"
            payload = {"contents": [{"parts": [{"text": prompt}]}]}
            res = requests.post(url, json=payload, timeout=15)
            if res.status_code == 200:
                draft = res.json()["candidates"][0]["content"]["parts"][0]["text"]
                
        if not draft:
            draft = "⚠️ AI unavailable. No API key found or all APIs failed."
    except Exception:
        draft = "⚠️ AI unavailable. Please reply manually."
    msg_id = update.message.message_id
    pending_replies[msg_id] = {"draft": draft, "chat_id": update.message.chat_id}
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Approve & Send", callback_data=f"ap_{msg_id}"),
        InlineKeyboardButton("❌ Reject",          callback_data=f"rj_{msg_id}"),
    ]])
    await send(update, f"🤖 *AI Draft:*\n\n{draft}", reply_markup=kb)
    await log_telegram_check(
        update,
        text,
        status="checked-ai-draft",
        saved_to="Project Manager / Site Engineer check",
        command="AI_DRAFT",
        detail="Direct mention detected. AI draft was generated for approval/reject.",
    )

# ── CALLBACK QUERY ────────────────────────────────────────────────────────────
async def handle_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query   = update.callback_query
    await query.answer()
    data    = query.data
    chat_id = query.message.chat_id
    if data.startswith("ap_"):
        orig_id = int(data.split("_")[1])
        d = pending_replies.get(orig_id)
        if d:
            await ctx.bot.send_message(chat_id, d["draft"], parse_mode="Markdown")
            await query.edit_message_text("✅ *Sent*", parse_mode="Markdown")
            del pending_replies[orig_id]
    elif data.startswith("rj_"):
        orig_id = int(data.split("_")[1])
        pending_replies.pop(orig_id, None)
        await query.edit_message_text("❌ *Rejected*", parse_mode="Markdown")
    elif data.startswith("vldr_edit_"):
        orig_id = int(data.rsplit("_", 1)[1])
        d = get_vldr_state(chat_id, orig_id)
        if not d:
            await ctx.bot.send_message(chat_id, "Manual edit expired. Send VLDR again.")
            return
        pending_vldr_modes[chat_id] = {"action": "edit", "orig_id": orig_id}
        await ctx.bot.send_message(
            chat_id,
            "Manual Edit: send full corrected VLDR/manpower text now.\n"
            "Bot will regenerate PNG after your next message.\n"
            "Copy/edit this current text if needed:\n\n"
            f"{d.get('raw', '')}\n\n"
            "Send /cancel to stop.",
            reply_markup=ForceReply(selective=True, input_field_placeholder="Paste full corrected VLDR here"),
            disable_web_page_preview=True,
        )
    elif data.startswith("vldr_copy_"):
        orig_id = int(data.rsplit("_", 1)[1])
        d = get_vldr_state(chat_id, orig_id)
        if not d:
            await ctx.bot.send_message(chat_id, "Copy text expired. Send VLDR again.")
            return
        await ctx.bot.send_message(
            chat_id,
            "Copy text for WhatsApp:\n\n" + d["reply"],
            disable_web_page_preview=True,
        )
    elif data.startswith("vldr_add_"):
        orig_id = int(data.rsplit("_", 1)[1])
        d = get_vldr_state(chat_id, orig_id)
        if not d:
            await ctx.bot.send_message(chat_id, "Manual add expired. Send VLDR again.")
            return
        pending_vldr_modes[chat_id] = {"action": "add", "orig_id": orig_id}
        await ctx.bot.send_message(
            chat_id,
            "Manual Add: send only additional manpower lines now.\n"
            "Bot will add them to this VLDR and regenerate PNG.\n\n"
            "Example:\n"
            "Q.S Supervisor -1, Storekeeper -1, plumber -1, helper -1\n"
            "JSS POWER /SUDHIR = Supervisor -1, FAB-3\n\n"
            "Send /cancel to stop.",
            reply_markup=ForceReply(selective=True, input_field_placeholder="Type additional manpower lines here"),
            disable_web_page_preview=True,
        )

# ── MAIN ──────────────────────────────────────────────────────────────────────
def main():
    app = ApplicationBuilder().token(TOKEN).post_init(start_project_director_scheduler).build()
    app.add_handler(CommandHandler(["start", "help", "h"], cmd_start))
    app.add_handler(CommandHandler(["status", "s"],    cmd_status))
    app.add_handler(CommandHandler(["pm", "projectmanager", "project_manager"], cmd_project_manager))
    app.add_handler(CommandHandler(["se", "siteengineer", "site_engineer"], cmd_site_engineer))
    app.add_handler(CommandHandler(["ee", "electrical", "electricalengineer", "electrical_engineer"], cmd_electrical_engineer))
    app.add_handler(CommandHandler(["so", "safety", "safetyofficer", "safety_officer"], cmd_safety_officer))
    app.add_handler(CommandHandler(["pd", "projectdirector", "project_director", "director"], cmd_project_director))
    app.add_handler(CommandHandler(["pdreport", "directorreport"], cmd_project_director_report))
    app.add_handler(CommandHandler(["email", "mail"], cmd_email_disabled))
    app.add_handler(CommandHandler(["emailauth", "mailauth"], cmd_email_disabled))
    app.add_handler(CommandHandler(["emailcapture", "mailcapture", "captureemail", "forwardemail"], cmd_email_disabled))
    app.add_handler(CommandHandler(["emailstatus", "mailstatus"], cmd_email_disabled))
    app.add_handler(CommandHandler(["emailinbox", "mailinbox", "emailread", "mailread"], cmd_email_disabled))
    app.add_handler(CommandHandler(["emailtodo", "mailtodo", "todo", "tasks"], cmd_email_disabled))
    app.add_handler(CommandHandler(["emailtodosave", "mailtodosave", "todocreate", "taskscreate"], cmd_email_disabled))
    app.add_handler(CommandHandler(["emaildraft", "maildraft"], cmd_email_disabled))
    app.add_handler(CommandHandler(["vldr", "v"],      cmd_vldr))
    app.add_handler(CommandHandler(["work", "w", "add", "a"],      cmd_work))
    app.add_handler(CommandHandler(["boqwork", "bw", "boq", "b"],  cmd_boqwork))
    app.add_handler(CommandHandler(["plan", "p"],      cmd_plan))
    app.add_handler(CommandHandler(["matrecv", "mr"],  cmd_matrecv))
    app.add_handler(CommandHandler(["matreq", "mq"],   cmd_matreq))
    app.add_handler(CommandHandler(["remark", "r"],    cmd_remark))
    app.add_handler(CommandHandler("manpower",  cmd_manpower))
    app.add_handler(CommandHandler("boqadd",    cmd_boqadd))
    app.add_handler(CommandHandler("delboq",    cmd_delboq))
    app.add_handler(CommandHandler("boqlist",   cmd_boqlist))
    app.add_handler(CommandHandler("progress",  cmd_progress))
    app.add_handler(CommandHandler(["dpr", "d"],       cmd_dpr))
    app.add_handler(CommandHandler("jmr",              cmd_jmr))
    app.add_handler(CommandHandler(["jmrbalance", "jmrbal", "billingtask"], cmd_jmr_balance))
    app.add_handler(CommandHandler("dashboard", cmd_dashboard))
    app.add_handler(CommandHandler("copylast",  cmd_copylast))
    app.add_handler(CommandHandler("clearnotes",cmd_clearnotes))
    app.add_handler(CommandHandler(["approve", "ok"],  cmd_approve))
    app.add_handler(CommandHandler("photos",    cmd_photos))
    app.add_handler(CommandHandler("health",    cmd_health))
    app.add_handler(MessageHandler(filters.PHOTO, handle_photo))
    app.add_handler(MessageHandler(filters.TEXT, handle_message))
    app.add_handler(MessageHandler(filters.ALL & ~filters.TEXT & ~filters.PHOTO, handle_any_message))
    app.add_handler(CallbackQueryHandler(handle_callback))
    print("╔══════════════════════════════════════════╗")
    print("║  🤖 APU DPR Telegram Bot v3.0 — Python  ║")
    print("║  Status: POLLING...                     ║")
    print("╚══════════════════════════════════════════╝")
    app.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()

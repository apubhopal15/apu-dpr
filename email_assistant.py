import datetime
import json
import os
import re
import time
import hashlib
from typing import Any, Dict, List, Optional

import httpx


GRAPH_ROOT = "https://graph.microsoft.com/v1.0"
DEFAULT_SCOPES = "offline_access User.Read Mail.ReadWrite Tasks.ReadWrite"
TOKEN_SKEW_SECONDS = 120
LOCAL_CAPTURE_LIMIT = 200


class EmailAssistantError(Exception):
    pass


class EmailNotConfigured(EmailAssistantError):
    pass


class EmailAuthRequired(EmailAssistantError):
    pass


def _utc_now() -> datetime.datetime:
    return datetime.datetime.utcnow().replace(tzinfo=datetime.timezone.utc)


def _parse_graph_datetime(value: str) -> Optional[datetime.datetime]:
    if not value:
        return None
    text = value.replace("Z", "+00:00")
    try:
        return datetime.datetime.fromisoformat(text)
    except Exception:
        return None


def _strip_for_text(value: Any, limit: int = 500) -> str:
    text = str(value or "")
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > limit:
        return text[: limit - 3].rstrip() + "..."
    return text


def _sender_name(message: Dict[str, Any]) -> str:
    sender = message.get("from") or {}
    addr = sender.get("emailAddress") or {}
    name = addr.get("name") or ""
    email = addr.get("address") or ""
    if name and email:
        return f"{name} <{email}>"
    return name or email or "Unknown sender"


def _sender_email(message: Dict[str, Any]) -> str:
    sender = message.get("from") or {}
    addr = sender.get("emailAddress") or {}
    return str(addr.get("address") or "").strip()


def _local_capture_file() -> str:
    return os.getenv(
        "LOCAL_EMAIL_CAPTURE_FILE",
        "/home/ubuntu/apu-dpr/data/local_email_capture.json",
    )


def _local_todo_file() -> str:
    return os.getenv(
        "LOCAL_EMAIL_TODO_FILE",
        "/home/ubuntu/apu-dpr/data/local_email_todo.json",
    )


def _read_json_list(path: str) -> List[Dict[str, Any]]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _write_json(path: str, data: Any) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _first_header_value(text: str, names: tuple) -> str:
    for line in str(text or "").splitlines():
        line = line.strip()
        for name in names:
            match = re.match(rf"^{re.escape(name)}\s*[:\-]\s*(.+)$", line, re.I)
            if match:
                return match.group(1).strip()
    return ""


def _clean_sender(value: str) -> Dict[str, str]:
    text = _strip_for_text(value, 160)
    match = re.search(r"([A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,})", text, re.I)
    email = match.group(1) if match else ""
    name = text
    if email:
        name = re.sub(r"<?" + re.escape(email) + r">?", "", text).strip(" -<>") or email
    return {"name": name or "Telegram Email Capture", "address": email}


def parse_local_email_text(raw_text: str, source: str = "telegram") -> Dict[str, Any]:
    text = str(raw_text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        raise EmailAssistantError("Email text is empty.")
    subject = _first_header_value(text, ("subject", "sub"))
    sender_raw = _first_header_value(text, ("from", "sender"))
    date_raw = _first_header_value(text, ("date", "sent", "received"))
    if not subject:
        for line in text.splitlines():
            clean = line.strip()
            if clean and not re.match(r"^(from|to|cc|date|sent|received)\s*[:\-]", clean, re.I):
                subject = clean[:140]
                break
    sender = _clean_sender(sender_raw or _first_header_value(text, ("reply-to",)))
    digest = hashlib.sha1((text[:2000] + str(time.time())).encode("utf-8", "ignore")).hexdigest()[:14]
    received = _utc_now().isoformat().replace("+00:00", "Z")
    preview = _strip_for_text(text, 1200)
    return {
        "id": f"local-{digest}",
        "subject": subject or "Forwarded email / Outlook item",
        "from": {"emailAddress": sender},
        "receivedDateTime": received,
        "bodyPreview": preview,
        "isRead": False,
        "importance": "normal",
        "webLink": "",
        "source": source,
        "capturedAt": received,
        "originalDate": date_raw,
        "rawText": text[:8000],
    }


def add_local_email_capture(raw_text: str, source: str = "telegram", meta: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    message = parse_local_email_text(raw_text, source)
    if meta:
        message["meta"] = meta
    path = _local_capture_file()
    rows = _read_json_list(path)
    rows.insert(0, message)
    _write_json(path, rows[:LOCAL_CAPTURE_LIMIT])
    return message


def load_local_email_captures(limit: int = 50) -> List[Dict[str, Any]]:
    rows = _read_json_list(_local_capture_file())
    return rows[: max(1, min(int(limit or 50), LOCAL_CAPTURE_LIMIT))]


def clear_local_email_captures() -> int:
    rows = _read_json_list(_local_capture_file())
    _write_json(_local_capture_file(), [])
    return len(rows)


def save_local_email_todos(messages: List[Dict[str, Any]], max_tasks: int = 10) -> Dict[str, Any]:
    summary = build_dashboard_summary(messages)
    todo_items = (summary.get("todo") or [])[: max(1, min(int(max_tasks or 10), 50))]
    created = []
    for idx, item in enumerate(todo_items, 1):
        title = f"Email #{item.get('index')}: {item.get('task') or 'Review email'}"
        created.append({
            "id": f"local-task-{idx}",
            "title": title,
            "subject": item.get("subject") or "",
            "from": item.get("from") or "",
            "risk": item.get("risk") or "Normal",
        })
    payload = {
        "updatedAt": _utc_now().isoformat().replace("+00:00", "Z"),
        "listName": "Dashboard Local Email Todo",
        "createdCount": len(created),
        "created": created,
        "summary": summary,
    }
    _write_json(_local_todo_file(), payload)
    return payload


class MicrosoftGraphMail:
    def __init__(self):
        self.tenant_id = os.getenv("MS_GRAPH_TENANT_ID", "common")
        self.client_id = os.getenv("MS_GRAPH_CLIENT_ID", "").strip()
        self.client_secret = os.getenv("MS_GRAPH_CLIENT_SECRET", "").strip()
        self.user_email = (
            os.getenv("MS_GRAPH_USER_EMAIL")
            or os.getenv("MS_GRAPH_LOGIN_HINT")
            or ""
        ).strip()
        self.scopes = os.getenv("MS_GRAPH_SCOPES", DEFAULT_SCOPES).strip() or DEFAULT_SCOPES
        self.token_file = os.getenv(
            "MS_GRAPH_TOKEN_FILE",
            "/home/ubuntu/apu-dpr/data/ms_graph_token.json",
        )
        if not self.client_id:
            raise EmailNotConfigured("MS_GRAPH_CLIENT_ID is missing.")

    def _device_url(self) -> str:
        return f"https://login.microsoftonline.com/{self.tenant_id}/oauth2/v2.0/devicecode"

    def _token_url(self) -> str:
        return f"https://login.microsoftonline.com/{self.tenant_id}/oauth2/v2.0/token"

    def _load_token(self) -> Dict[str, Any]:
        try:
            with open(self.token_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save_token(self, data: Dict[str, Any]) -> None:
        data = dict(data or {})
        if data.get("expires_in"):
            data["expires_at"] = int(time.time()) + int(data.get("expires_in") or 0)
        os.makedirs(os.path.dirname(self.token_file), exist_ok=True)
        with open(self.token_file, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        try:
            os.chmod(self.token_file, 0o600)
        except Exception:
            pass

    def _token_alive(self, data: Dict[str, Any]) -> bool:
        return bool(data.get("access_token")) and float(data.get("expires_at") or 0) > time.time() + TOKEN_SKEW_SECONDS

    async def start_device_login(self) -> Dict[str, Any]:
        form = {"client_id": self.client_id, "scope": self.scopes}
        if self.user_email:
            form["login_hint"] = self.user_email
        async with httpx.AsyncClient(timeout=25) as client:
            res = await client.post(self._device_url(), data=form)
        if res.status_code != 200:
            raise EmailAssistantError(f"Microsoft login start failed: HTTP {res.status_code} {res.text[:180]}")
        return res.json()

    async def complete_device_login(self, device_code: str, interval: int = 5, timeout_seconds: int = 600) -> Dict[str, Any]:
        start = time.time()
        wait_for = max(2, int(interval or 5))
        while time.time() - start < timeout_seconds:
            form = {
                "client_id": self.client_id,
                "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                "device_code": device_code,
            }
            if self.client_secret:
                form["client_secret"] = self.client_secret
            async with httpx.AsyncClient(timeout=25) as client:
                res = await client.post(self._token_url(), data=form)
            if res.status_code == 200:
                data = res.json()
                self._save_token(data)
                return data
            data = {}
            try:
                data = res.json()
            except Exception:
                pass
            err = data.get("error")
            if err == "authorization_pending":
                await _sleep(wait_for)
                continue
            if err == "slow_down":
                wait_for += 5
                await _sleep(wait_for)
                continue
            raise EmailAssistantError(data.get("error_description") or f"Microsoft login failed: HTTP {res.status_code}")
        raise EmailAssistantError("Microsoft login timed out. Run /emailauth again.")

    async def refresh_access_token(self, refresh_token: str) -> Dict[str, Any]:
        form = {
            "client_id": self.client_id,
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "scope": self.scopes,
        }
        if self.client_secret:
            form["client_secret"] = self.client_secret
        async with httpx.AsyncClient(timeout=25) as client:
            res = await client.post(self._token_url(), data=form)
        if res.status_code != 200:
            raise EmailAuthRequired("Email login expired. Run /emailauth again.")
        data = res.json()
        self._save_token(data)
        return data

    async def access_token(self) -> str:
        data = self._load_token()
        if self._token_alive(data):
            return str(data["access_token"])
        refresh_token = data.get("refresh_token")
        if refresh_token:
            data = await self.refresh_access_token(refresh_token)
            return str(data["access_token"])
        raise EmailAuthRequired("Email is not connected. Run /emailauth first.")

    async def _request(self, method: str, path: str, json_body: Optional[Dict[str, Any]] = None, params: Optional[Dict[str, Any]] = None):
        token = await self.access_token()
        url = GRAPH_ROOT + path
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        async with httpx.AsyncClient(timeout=35) as client:
            res = await client.request(method, url, headers=headers, json=json_body, params=params)
        if res.status_code >= 400:
            raise EmailAssistantError(f"Microsoft Graph error HTTP {res.status_code}: {res.text[:240]}")
        if res.status_code == 204 or not res.content:
            return {}
        return res.json()

    async def me(self) -> Dict[str, Any]:
        return await self._request("GET", "/me", params={"$select": "displayName,mail,userPrincipalName"})

    async def recent_messages(self, top: int = 25, unread_only: bool = False, since_days: int = 2) -> List[Dict[str, Any]]:
        top = max(1, min(int(top or 25), 50))
        data = await self._request(
            "GET",
            "/me/mailFolders/inbox/messages",
            params={
                "$top": str(top),
                "$orderby": "receivedDateTime desc",
                "$select": "id,subject,from,receivedDateTime,bodyPreview,isRead,importance,webLink",
            },
        )
        values = data.get("value") if isinstance(data, dict) else []
        cutoff = _utc_now() - datetime.timedelta(days=max(1, int(since_days or 2)))
        out = []
        for msg in values or []:
            if unread_only and bool(msg.get("isRead")):
                continue
            dt = _parse_graph_datetime(msg.get("receivedDateTime") or "")
            if dt and dt < cutoff:
                continue
            out.append(msg)
        return out

    async def create_new_draft(self, to_address: str, subject: str, body_text: str) -> Dict[str, Any]:
        if not to_address:
            raise EmailAssistantError("To email address is required.")
        payload = {
            "subject": subject or "APU Bhopal update",
            "body": {"contentType": "Text", "content": body_text or ""},
            "toRecipients": [{"emailAddress": {"address": to_address}}],
        }
        return await self._request("POST", "/me/messages", json_body=payload)

    async def create_reply_draft(self, message_id: str, body_text: str, fallback_message: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if not message_id:
            raise EmailAssistantError("Message id is required.")
        try:
            draft = await self._request("POST", f"/me/messages/{message_id}/createReply", json_body={})
            draft_id = draft.get("id")
            if draft_id:
                updated = await self._request(
                    "PATCH",
                    f"/me/messages/{draft_id}",
                    json_body={"body": {"contentType": "Text", "content": body_text or ""}},
                )
                if isinstance(updated, dict) and updated:
                    draft.update(updated)
            return draft
        except EmailAssistantError:
            if not fallback_message:
                raise
            sender = _sender_email(fallback_message)
            subject = "RE: " + str(fallback_message.get("subject") or "APU Bhopal update")
            return await self.create_new_draft(sender, subject, body_text)

    async def todo_lists(self) -> List[Dict[str, Any]]:
        data = await self._request("GET", "/me/todo/lists", params={"$top": "50"})
        values = data.get("value") if isinstance(data, dict) else []
        return values or []

    async def ensure_todo_list(self, display_name: str = "APU Bhopal Email Action") -> Dict[str, Any]:
        wanted = str(display_name or "APU Bhopal Email Action").strip()
        for item in await self.todo_lists():
            if str(item.get("displayName") or "").strip().lower() == wanted.lower():
                return item
        return await self._request("POST", "/me/todo/lists", json_body={"displayName": wanted})

    async def create_todo_task(
        self,
        list_id: str,
        title: str,
        body_text: str = "",
        due_date: Optional[datetime.date] = None,
        importance: str = "normal",
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "title": title[:250] if title else "APU email action",
            "importance": importance if importance in ("low", "normal", "high") else "normal",
        }
        if body_text:
            payload["body"] = {"content": body_text[:4000], "contentType": "text"}
        if due_date:
            payload["dueDateTime"] = {
                "dateTime": due_date.isoformat() + "T18:00:00",
                "timeZone": "India Standard Time",
            }
        return await self._request("POST", f"/me/todo/lists/{list_id}/tasks", json_body=payload)

    async def create_checklist_item(self, list_id: str, task_id: str, display_name: str) -> Dict[str, Any]:
        return await self._request(
            "POST",
            f"/me/todo/lists/{list_id}/tasks/{task_id}/checklistItems",
            json_body={"displayName": display_name[:250] if display_name else "Check and close"},
        )

    async def create_email_todo_tasks(self, messages: List[Dict[str, Any]], max_tasks: int = 10) -> Dict[str, Any]:
        summary = build_dashboard_summary(messages)
        task_items = summary.get("todo") or []
        todo_list = await self.ensure_todo_list()
        list_id = todo_list.get("id") or ""
        created = []
        today = datetime.datetime.utcnow().date()
        for item in task_items[:max_tasks]:
            title = f"Email #{item.get('index')}: {item.get('task') or 'Review email'}"
            body = (
                f"Subject: {item.get('subject') or ''}\n"
                f"From: {item.get('from') or ''}\n"
                f"Risk: {item.get('risk') or 'Normal'}\n\n"
                "Action: Review email, prepare reply/draft if required, confirm responsible person and target closure."
            )
            importance = "high" if str(item.get("risk") or "").lower() == "high" else "normal"
            task = await self.create_todo_task(list_id, title, body, today, importance)
            task_id = task.get("id") or ""
            if task_id:
                for step in [
                    "Read original email",
                    "Check site/project responsibility",
                    "Prepare Outlook draft if reply is required",
                    "Confirm target date/time",
                    "Close after reply/action",
                ]:
                    await self.create_checklist_item(list_id, task_id, step)
            created.append({"id": task_id, "title": title, "webLink": task.get("webLink") or ""})
        return {
            "listId": list_id,
            "listName": todo_list.get("displayName") or "",
            "createdCount": len(created),
            "created": created,
        }


async def _sleep(seconds: int) -> None:
    import asyncio

    await asyncio.sleep(seconds)


def email_status_text(configured_only: bool = False) -> str:
    try:
        mail = MicrosoftGraphMail()
    except EmailNotConfigured:
        return (
            "*Email Assistant: Not configured*\n\n"
            "Set `MS_GRAPH_CLIENT_ID` and optional `MS_GRAPH_USER_EMAIL` in server `.env`, then run `/emailauth` from Telegram.\n"
            "Use Microsoft Graph with scopes: `offline_access User.Read Mail.ReadWrite Tasks.ReadWrite`."
        )
    if configured_only:
        return f"*Email Assistant:* configured for tenant `{mail.tenant_id}`."
    token = mail._load_token()
    if mail._token_alive(token) or token.get("refresh_token"):
        account = f"\nAccount hint: `{mail.user_email}`" if mail.user_email else ""
        return "*Email Assistant:* configured and login token is present." + account
    account = f"\nAccount hint: `{mail.user_email}`" if mail.user_email else ""
    return "*Email Assistant:* configured, but login is pending. Run `/emailauth`." + account


def format_email_list(messages: List[Dict[str, Any]], limit: int = 10) -> str:
    if not messages:
        return "No recent inbox email found."
    lines = []
    for idx, msg in enumerate(messages[:limit], 1):
        received = str(msg.get("receivedDateTime") or "").replace("T", " ")[:16]
        read_state = "read" if msg.get("isRead") else "unread"
        lines.append(
            f"{idx}. {received} | {read_state} | {_sender_name(msg)}\n"
            f"   Subject: {_strip_for_text(msg.get('subject'), 140)}\n"
            f"   Preview: {_strip_for_text(msg.get('bodyPreview'), 220)}"
        )
    return "\n".join(lines)


def messages_for_ai(messages: List[Dict[str, Any]], limit: int = 15) -> str:
    if not messages:
        return "No recent inbox emails."
    blocks = []
    for idx, msg in enumerate(messages[:limit], 1):
        blocks.append(
            f"[{idx}]\n"
            f"From: {_sender_name(msg)}\n"
            f"Received: {msg.get('receivedDateTime') or ''}\n"
            f"Read: {'yes' if msg.get('isRead') else 'no'}\n"
            f"Importance: {msg.get('importance') or 'normal'}\n"
            f"Subject: {_strip_for_text(msg.get('subject'), 180)}\n"
            f"Preview: {_strip_for_text(msg.get('bodyPreview'), 500)}"
        )
    return "\n\n".join(blocks)


def basic_todo_from_messages(messages: List[Dict[str, Any]]) -> str:
    if not messages:
        return "*Email Todo:*\n\nNo recent inbox email found."
    urgent_words = ("urgent", "immediate", "today", "delay", "hold", "approval", "pending", "site", "material", "drawing")
    lines = ["*Email Todo - Rule Based Fallback*"]
    urgent = []
    normal = []
    for idx, msg in enumerate(messages[:15], 1):
        text = f"{msg.get('subject') or ''} {msg.get('bodyPreview') or ''}".lower()
        item = (
            f"{idx}. Reply/check: {_strip_for_text(msg.get('subject'), 110)}\n"
            f"   From: {_sender_name(msg)}\n"
            f"   Action: confirm requirement, responsible person, and target time."
        )
        if any(word in text for word in urgent_words):
            urgent.append(item)
        else:
            normal.append(item)
    if urgent:
        lines.append("\nUrgent / project risk:")
        lines.extend(urgent[:8])
    if normal:
        lines.append("\nNormal follow-up:")
        lines.extend(normal[:8])
    return "\n".join(lines)


URGENT_EMAIL_WORDS = (
    "urgent", "immediate", "today", "delay", "hold", "approval", "pending", "site",
    "material", "drawing", "rfi", "resend", "action", "required", "meeting",
    "minutes", "client", "consultant", "variation", "payment", "bill", "safety",
)


def email_importance_score(message: Dict[str, Any]) -> int:
    text = f"{message.get('subject') or ''} {message.get('bodyPreview') or ''}".lower()
    score = 0
    if not message.get("isRead"):
        score += 2
    if str(message.get("importance") or "").lower() == "high":
        score += 3
    for word in URGENT_EMAIL_WORDS:
        if word in text:
            score += 1
    return score


def email_action_label(message: Dict[str, Any]) -> str:
    text = f"{message.get('subject') or ''} {message.get('bodyPreview') or ''}".lower()
    if any(w in text for w in ("approval", "approve", "hold", "clearance")):
        return "Approval / blocker check"
    if any(w in text for w in ("rfi", "drawing", "submit", "resend", "attached")):
        return "Document / RFI reply"
    if any(w in text for w in ("material", "vendor", "supply", "shortage")):
        return "Material / vendor follow-up"
    if any(w in text for w in ("meeting", "minutes", "mom", "review")):
        return "Meeting action points"
    if any(w in text for w in ("bill", "payment", "jmr", "measurement")):
        return "Billing / JMR follow-up"
    return "Review and reply if required"


def message_dashboard_item(message: Dict[str, Any], index: int) -> Dict[str, Any]:
    score = email_importance_score(message)
    return {
        "index": index,
        "id": message.get("id") or "",
        "subject": _strip_for_text(message.get("subject"), 180),
        "from": _sender_name(message),
        "fromEmail": _sender_email(message),
        "receivedDateTime": message.get("receivedDateTime") or "",
        "preview": _strip_for_text(message.get("bodyPreview"), 420),
        "isRead": bool(message.get("isRead")),
        "importance": message.get("importance") or "normal",
        "score": score,
        "urgent": score >= 3,
        "action": email_action_label(message),
        "webLink": message.get("webLink") or "",
    }


def build_dashboard_summary(messages: List[Dict[str, Any]]) -> Dict[str, Any]:
    items = [message_dashboard_item(msg, i + 1) for i, msg in enumerate(messages)]
    urgent = [item for item in items if item["urgent"]]
    urgent.sort(key=lambda x: (x["score"], x["receivedDateTime"]), reverse=True)
    draft_required = [
        item for item in items
        if item["urgent"] or any(w in f"{item['subject']} {item['preview']}".lower() for w in ("reply", "action", "resend", "approval", "pending", "rfi", "required"))
    ]
    todo_lines = []
    for item in (urgent[:8] + [x for x in draft_required if x not in urgent][:6]):
        todo_lines.append({
            "index": item["index"],
            "task": item["action"],
            "subject": item["subject"],
            "from": item["from"],
            "risk": "High" if item["score"] >= 5 else "Medium" if item["score"] >= 3 else "Normal",
        })
    return {
        "total": len(items),
        "unread": len([x for x in items if not x["isRead"]]),
        "urgentCount": len(urgent),
        "draftRequiredCount": len(draft_required),
        "items": items,
        "urgent": urgent[:12],
        "draftRequired": draft_required[:12],
        "todo": todo_lines,
    }


def fallback_reply_text(message: Dict[str, Any], instruction: str = "") -> str:
    subject = _strip_for_text(message.get("subject"), 160)
    instruction = _strip_for_text(instruction, 260)
    action = email_action_label(message)
    body = [
        "Dear Sir,",
        "",
        f"Noted regarding {subject or 'the below matter'}.",
        "",
        f"We are checking this under: {action}.",
        "We will confirm the responsible person, required support, and target closure timeline after site verification.",
    ]
    if instruction:
        body.extend(["", f"Specific note: {instruction}"])
    body.extend(["", "Regards,", "APU Bhopal MEP Team"])
    return "\n".join(body)


def draft_prompt_from_message(message: Dict[str, Any], instruction: str = "") -> str:
    instruction = instruction.strip() or "Prepare a short professional acknowledgement and ask for any missing details needed to close the matter."
    return (
        "Prepare a professional email reply draft for APU Bhopal MEP project. "
        "Do not send the email. Keep it concise, respectful, and action-oriented. "
        "Include responsibility, target date/time, and required support only when supported by the email.\n\n"
        f"Instruction: {instruction}\n\n"
        f"Original email:\nFrom: {_sender_name(message)}\n"
        f"Subject: {_strip_for_text(message.get('subject'), 180)}\n"
        f"Preview: {_strip_for_text(message.get('bodyPreview'), 900)}"
    )


def todo_prompt_from_messages(messages: List[Dict[str, Any]]) -> str:
    return (
        "Read these latest inbox emails and make today's APU Bhopal project todo list. "
        "Act as Project Manager first, with Project Director discipline. "
        "Do not invent facts. For every task give: action, responsible person/party if visible, due time/date if visible, and risk if pending. "
        "Sections required: 1) Urgent before noon, 2) Draft/reply required, 3) Approval/blocker, 4) Material/vendor/site follow-up, 5) No-action/archive.\n\n"
        + messages_for_ai(messages)
    )

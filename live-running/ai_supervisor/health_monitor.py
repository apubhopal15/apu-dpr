"""Read-only APU host/app health probes. No service control or writes."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


DEFAULT_APP_HEALTH_URL = "http://127.0.0.1:3000/api/health"
EXPECTED_PM2 = ("apu-server", "apu-telegram", "apu-whatsapp")


def _http_probe(url: str, timeout: float = 3.0) -> dict[str, Any]:
    request = urllib.request.Request(url, headers={"User-Agent": "APU-ReadOnly-Health-Monitor"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = int(response.status)
            return {"status": "online" if 200 <= status < 300 else "degraded",
                    "http_status": status}
    except urllib.error.HTTPError as exc:
        return {"status": "degraded", "http_status": int(exc.code)}
    except Exception as exc:
        return {"status": "unreachable", "detail": type(exc).__name__}


def _pm2_probe(timeout: float = 5.0) -> dict[str, Any]:
    try:
        raw = subprocess.check_output(["pm2", "jlist"], timeout=timeout, stderr=subprocess.DEVNULL)
        processes = json.loads(raw.decode("utf-8", "replace"))
        by_name = {str(p.get("name")): p for p in processes if isinstance(p, dict)}
        result = {}
        for name in EXPECTED_PM2:
            item = by_name.get(name)
            if not item:
                result[name] = {"status": "missing"}
                continue
            env = item.get("pm2_env") or {}
            status = str(env.get("status") or "unknown")
            result[name] = {
                "status": status,
                "restart_count": int(env.get("restart_time") or 0),
                "uptime_ms": int(env.get("pm_uptime") or 0),
            }
        return {"status": "ok" if all(v["status"] in ("online", "stopped") for v in result.values()) else "degraded",
                "processes": result}
    except FileNotFoundError:
        return {"status": "unavailable", "detail": "pm2 command not found"}
    except subprocess.TimeoutExpired:
        return {"status": "timeout", "detail": "pm2 jlist exceeded timeout"}
    except Exception as exc:
        return {"status": "error", "detail": type(exc).__name__}


def _memory_probe(proc_meminfo: str = "/proc/meminfo") -> dict[str, Any]:
    try:
        values = {}
        for line in Path(proc_meminfo).read_text(encoding="utf-8").splitlines():
            key, _, rest = line.partition(":")
            parts = rest.strip().split()
            if parts and parts[0].isdigit():
                values[key] = int(parts[0]) * 1024
        total = values["MemTotal"]
        available = values.get("MemAvailable", values.get("MemFree", 0))
        used_pct = round((total - available) * 100 / total, 1) if total else None
        return {"status": "ok", "total_bytes": total, "available_bytes": available, "used_percent": used_pct}
    except Exception as exc:
        return {"status": "unavailable", "detail": type(exc).__name__}


def _disk_probe(path: str) -> dict[str, Any]:
    try:
        usage = shutil.disk_usage(path)
        pct = round(usage.used * 100 / usage.total, 1) if usage.total else None
        return {"status": "ok", "path": path, "total_bytes": usage.total,
                "free_bytes": usage.free, "used_percent": pct}
    except Exception as exc:
        return {"status": "unavailable", "detail": type(exc).__name__}


def _backup_probe(path: str | None, max_age_hours: float = 30.0) -> dict[str, Any]:
    if not path:
        return {"status": "not_configured", "detail": "Set APU_BACKUP_STATUS_FILE to a backup status marker file."}
    try:
        marker = Path(path)
        if not marker.is_file():
            return {"status": "missing", "detail": "Backup status marker not found."}
        age_hours = max(0.0, (time.time() - marker.stat().st_mtime) / 3600)
        return {"status": "fresh" if age_hours <= max_age_hours else "stale",
                "age_hours": round(age_hours, 2), "max_age_hours": max_age_hours}
    except Exception as exc:
        return {"status": "unavailable", "detail": type(exc).__name__}


def collect_health(
    *,
    app_health_url: str | None = None,
    base_dir: str | None = None,
    backup_status_file: str | None = None,
) -> dict[str, Any]:
    """Collect a single read-only health snapshot. Never restarts or modifies services."""
    root = base_dir or os.getenv("APU_APP_BASE_DIR") or str(Path(__file__).resolve().parents[1])
    app = _http_probe(app_health_url or os.getenv("APU_APP_HEALTH_URL") or DEFAULT_APP_HEALTH_URL)
    pm2 = _pm2_probe()
    memory = _memory_probe()
    disk = _disk_probe(root)
    backup = _backup_probe(backup_status_file if backup_status_file is not None
                            else os.getenv("APU_BACKUP_STATUS_FILE"))

    alerts = []
    if app["status"] != "online":
        alerts.append("APU application health endpoint is not responding normally.")
    if pm2["status"] != "ok":
        alerts.append("One or more expected PM2 processes are missing or not online.")
    if memory.get("used_percent") is not None and memory["used_percent"] >= 92:
        alerts.append("Memory usage is critically high (92% or above).")
    elif memory.get("used_percent") is not None and memory["used_percent"] >= 80:
        alerts.append("Memory usage is high (80% or above).")
    if disk.get("used_percent") is not None and disk["used_percent"] >= 95:
        alerts.append("Disk usage is critically high (95% or above).")
    elif disk.get("used_percent") is not None and disk["used_percent"] >= 85:
        alerts.append("Disk usage is high (85% or above).")
    if backup["status"] in ("missing", "stale"):
        alerts.append("Backup status marker is missing or stale.")
    return {
        "monitor": "apu-read-only-health-monitor",
        "mode": "read_only",
        "app": app,
        "pm2": pm2,
        "memory": memory,
        "disk": disk,
        "backup": backup,
        "alerts": alerts,
        "actions_taken": [],
        "note": "This monitor reports status only. It does not restart, repair, deploy, or modify anything.",
    }

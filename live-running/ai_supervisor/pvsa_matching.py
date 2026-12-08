"""Conservative BOQ identity matching for DPR/PVSA aggregation.

Never picks the first of several BOQ rows sharing the same BOQ number.
"""
from __future__ import annotations

import re
from typing import Any, Mapping


def _norm(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip().casefold()


def resolve_pvsa_identity(boq_db: Mapping[str, Mapping[str, Any]], item: Mapping[str, Any]) -> tuple[str, str | None]:
    """Return (stable identity, master key). Ambiguous rows remain explicitly unmapped."""
    boq_no = _norm(item.get("boqNo")).upper()
    if not boq_no:
        return "", None

    explicit_key = str(item.get("boqKey") or item.get("boq_key") or item.get("masterKey") or "").strip()
    if explicit_key and explicit_key in boq_db:
        master = boq_db[explicit_key]
        if _norm(master.get("srNo")).upper() == boq_no:
            return f"{boq_no}|{explicit_key}", explicit_key

    candidates = [
        (str(key), master)
        for key, master in boq_db.items()
        if _norm(master.get("srNo")).upper() == boq_no
    ]
    building = _norm(item.get("building"))
    subhead = _norm(item.get("subHead") or item.get("subhead"))
    desc = _norm(item.get("desc") or item.get("text"))
    unit = _norm(item.get("unit"))

    if building:
        candidates = [(key, m) for key, m in candidates if _norm(m.get("building")) == building]
    if subhead:
        narrowed = [(key, m) for key, m in candidates if _norm(m.get("subHead")) == subhead]
        if narrowed:
            candidates = narrowed
    if desc:
        narrowed = [(key, m) for key, m in candidates if _norm(m.get("desc")) == desc]
        if narrowed:
            candidates = narrowed
    if unit:
        narrowed = [(key, m) for key, m in candidates if _norm(m.get("unit")) == unit]
        if narrowed:
            candidates = narrowed

    if len(candidates) == 1:
        key, _ = candidates[0]
        return f"{boq_no}|{key}", key

    # Preserve distinct work fronts without falsely assigning a master BOQ row.
    fallback = "|".join((boq_no, "UNMAPPED", building, desc, unit))
    return fallback, None


def build_data_quality_alerts(pvsa_items: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Create read-only flags for unresolved BOQ mappings and quantity overruns."""
    alerts: list[dict[str, Any]] = []
    for item in pvsa_items:
        if not isinstance(item, Mapping):
            continue
        boq_no = str(item.get("boqNo") or "").strip()
        building = str(item.get("building") or "").strip()
        if item.get("boqMappingStatus") != "matched":
            alerts.append({
                "type": "boq_mapping_unresolved",
                "severity": "warning",
                "boqNo": boq_no,
                "building": building,
                "description": str(item.get("desc") or ""),
                "message": "BOQ identity is unmapped or ambiguous; verify the master BOQ mapping.",
            })
        try:
            boq_qty = float(item.get("boqQty") or 0)
            balance = float(item.get("balance") or 0)
        except (TypeError, ValueError):
            continue
        if boq_qty > 0 and balance < 0:
            alerts.append({
                "type": "cumulative_quantity_overrun",
                "severity": "warning",
                "boqNo": boq_no,
                "building": building,
                "description": str(item.get("desc") or ""),
                "boqQty": boq_qty,
                "cumulativeAchievedQty": round(boq_qty - balance, 3),
                "overrunQty": round(-balance, 3),
                "message": "Cumulative achieved quantity exceeds the master BOQ quantity; verify measurement and approval.",
            })
    return alerts

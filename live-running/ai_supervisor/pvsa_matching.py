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

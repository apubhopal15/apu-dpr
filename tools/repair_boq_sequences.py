import json
import os
import sys


BASE_DIR = sys.argv[1] if len(sys.argv) > 1 else os.getcwd()
BOQ_PATH = sys.argv[2] if len(sys.argv) > 2 else os.path.join(BASE_DIR, "data", "boq.json")
sys.path.insert(0, BASE_DIR)

import main  # noqa: E402


def text(v):
    return str(v or "").strip()


def has_conduit_sequence(item):
    seq = item.get("sequence") or []
    first = text((seq[0] if seq else {}).get("step")).lower()
    joined = " | ".join(text(s.get("step")).lower() for s in seq if isinstance(s, dict))
    return "conduit laying" in first or "junction box" in joined or "light fitting installation" in joined


def all_pending(item):
    seq = item.get("sequence") or []
    if not seq:
        return True
    return all(text(s.get("status") if isinstance(s, dict) else "").lower() in ("", "pending") for s in seq)


def repair():
    with open(BOQ_PATH, "r", encoding="utf-8") as f:
        db = json.load(f)
    original = json.loads(json.dumps(db))

    changed = []
    standard_refresh_types = {"DG_SET", "ACOUSTIC_ENCLOSURE", "PANEL"}
    for key, item in db.items():
        if not isinstance(item, dict):
            continue
        context = " ".join(
            [
                text(item.get("section")),
                text(item.get("subHead")),
                text(item.get("sheetName")),
                text(item.get("excelSheet")),
                text(item.get("fileName")),
            ]
        )
        new_type, new_seq = main.build_boq_auto_sequence(text(item.get("desc")), context, text(item.get("srNo")))
        old_type = text(item.get("sequenceType")) or "LIGHTING"
        if new_type == old_type:
            if new_type in standard_refresh_types:
                meta = main.build_boq_sequence_meta(text(item.get("desc")), context, new_type)
                standard_before = {
                    "sequenceKeyTools": item.get("sequenceKeyTools", ""),
                    "sequenceImportantNotes": item.get("sequenceImportantNotes", ""),
                    "sequenceStandards": item.get("sequenceStandards", ""),
                    "sequenceRemarks": item.get("sequenceRemarks", ""),
                }
                if any(text(standard_before.get(k)) != text(v) for k, v in meta.items()):
                    item["sequenceKeyTools"] = meta["sequenceKeyTools"]
                    item["sequenceImportantNotes"] = meta["sequenceImportantNotes"]
                    item["sequenceStandards"] = meta["sequenceStandards"]
                    item["sequenceRemarks"] = meta["sequenceRemarks"]
                    changed.append(
                        {
                            "key": key,
                            "srNo": item.get("srNo"),
                            "desc": item.get("desc"),
                            "oldType": old_type,
                            "newType": new_type,
                            "standardUpdated": True,
                        }
                    )
            continue
        if old_type != "LIGHTING" and not (has_conduit_sequence(item) or all_pending(item)):
            continue
        if new_type == "LIGHTING":
            continue
        meta = main.build_boq_sequence_meta(text(item.get("desc")), context, new_type)
        item["sequenceType"] = new_type
        item["sequence"] = new_seq
        item["sequenceKeyTools"] = meta["sequenceKeyTools"]
        item["sequenceImportantNotes"] = meta["sequenceImportantNotes"]
        item["sequenceStandards"] = meta["sequenceStandards"]
        item["sequenceRemarks"] = meta["sequenceRemarks"]
        changed.append(
            {
                "key": key,
                "srNo": item.get("srNo"),
                "desc": item.get("desc"),
                "oldType": old_type,
                "newType": new_type,
            }
        )

    if changed:
        backup = BOQ_PATH + ".bak_seq_repair"
        if not os.path.exists(backup):
            with open(backup, "w", encoding="utf-8") as f:
                json.dump(original, f, ensure_ascii=False, indent=2)
        with open(BOQ_PATH, "w", encoding="utf-8") as f:
            json.dump(db, f, ensure_ascii=False, indent=2)

    print(json.dumps({"changed": len(changed), "items": changed[:50]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    repair()

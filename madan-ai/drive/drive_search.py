"""Search the local metadata inventory created by drive_indexer.py.

This searches file metadata only. It does not fetch or alter Drive content.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

DEFAULT_INDEX = Path(__file__).with_name("drive_index.json")

def search(index: dict[str, Any], query: str, limit: int = 20) -> list[dict[str, Any]]:
    terms = [t.casefold() for t in re.findall(r"[\w.-]+", query, flags=re.UNICODE) if t.strip()]
    if not terms:
        return []
    results = []
    for item in index.get("files", []):
        name = str(item.get("name", ""))
        path = str(item.get("relativePath", name))
        mime = str(item.get("mimeType", ""))
        haystack = f"{name} {path} {mime}".casefold()
        matched = [term for term in terms if term in haystack]
        if not matched:
            continue
        score = sum(3 if term in name.casefold() else 1 for term in matched)
        if all(term in haystack for term in terms):
            score += 5
        results.append({
            "name": name,
            "path": path,
            "mimeType": mime,
            "modifiedTime": item.get("modifiedTime"),
            "webViewLink": item.get("webViewLink"),
            "fileId": item.get("id"),
            "score": score,
            "matchedTerms": matched,
        })
    return sorted(results, key=lambda x: (-x["score"], x["path"].casefold()))[:max(1, limit)]

def main() -> None:
    parser = argparse.ArgumentParser(description="Search Madan AI's local Google Drive metadata index.")
    parser.add_argument("query", help="Words from a drawing number, file name, building, or document type")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--index", type=Path, default=DEFAULT_INDEX)
    args = parser.parse_args()
    if not args.index.is_file():
        raise SystemExit(f"Index not found: {args.index}. Run drive_indexer.py after Google authorization.")
    data = json.loads(args.index.read_text(encoding="utf-8"))
    hits = search(data, args.query, args.limit)
    if not hits:
        print("No matching file metadata found.")
        return
    for n, hit in enumerate(hits, 1):
        print(f"{n}. {hit['path']} [{hit['mimeType']}]")
        if hit.get("webViewLink"):
            print(f"   {hit['webViewLink']}")
        print(f"   score={hit['score']} | matched={', '.join(hit['matchedTerms'])}")

if __name__ == "__main__":
    main()

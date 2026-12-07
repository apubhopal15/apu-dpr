"""Search locally extracted Google Drive document text."""
from __future__ import annotations
import argparse, json, re
from pathlib import Path
DEFAULT_INDEX = Path(__file__).with_name("drive_text_index.json")

def search(items, query, limit=20):
    terms = [x.casefold() for x in re.findall(r"[\w.-]+", query, flags=re.UNICODE) if x.strip()]
    if not terms: return []
    hits = []
    for item in items:
        body = str(item.get("text", ""))
        haystack = (str(item.get("name", "")) + " " + str(item.get("path", "")) + " " + body).casefold()
        matched = [t for t in terms if t in haystack]
        if not matched: continue
        score = sum(4 if t in str(item.get("name", "")).casefold() else 1 for t in matched)
        if all(t in haystack for t in terms): score += 5
        positions = [haystack.find(t) for t in matched if haystack.find(t) >= 0]
        pos = min(positions) if positions else 0
        snippet = body[max(0, pos - len(str(item.get("name", ""))) - 100):][:400].replace("\n", " ")
        hits.append({"name": item.get("name"), "path": item.get("path"), "status": item.get("status"),
                     "webViewLink": item.get("webViewLink"), "score": score, "snippet": snippet})
    return sorted(hits, key=lambda x: (-x["score"], str(x["path"]).casefold()))[:max(1, limit)]

def main():
    p = argparse.ArgumentParser(description="Search extracted Drive document text.")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--index", type=Path, default=DEFAULT_INDEX)
    a = p.parse_args()
    if not a.index.is_file(): raise SystemExit("Text index missing. Run drive_content.py first.")
    data = json.loads(a.index.read_text(encoding="utf-8"))
    hits = search(data.get("items", []), a.query, a.limit)
    if not hits:
        print("No matching extracted text found. The document may be unsupported or scanned.")
        return
    for i, hit in enumerate(hits, 1):
        print(f"{i}. {hit['path']} [{hit.get('status')}]")
        if hit.get("webViewLink"): print("   " + hit["webViewLink"])
        if hit.get("snippet"): print("   " + hit["snippet"])

if __name__ == "__main__": main()

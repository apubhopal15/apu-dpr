from fastapi import APIRouter, Body, HTTPException

from ..services.groq_client import groq_analyze

router = APIRouter()


@router.post("/analyze-text")
async def analyze_text(payload: dict = Body(...)):
    text = str(payload.get("text") or "").strip()
    role = str(payload.get("role") or "Project Director").strip()
    if not text:
        raise HTTPException(status_code=400, detail="text required")
    return {"ok": True, "role": role, "answer": await groq_analyze(text, role)}

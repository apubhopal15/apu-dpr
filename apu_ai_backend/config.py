import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.getenv("APU_DATA_DIR", BASE_DIR / "data"))
UPLOAD_DIR = DATA_DIR / "uploads"

GROQ_API_KEY = os.getenv("GROQ_API_KEY") or os.getenv("GROQ_KEY") or ""
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

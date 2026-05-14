import os
from dotenv import load_dotenv

try:
    import requests
except Exception as exc:
    requests = None
    print(f"REQUESTS_IMPORT_ERROR={exc}")

load_dotenv()

KEYS = [
    "TELEGRAM_BOT_TOKEN",
    "ANTHROPIC_API_KEY",
    "OPENROUTER_API_KEY",
    "OPENROUTER_MODEL",
    "OPENROUTER_SITE_URL",
    "MOONSHOT_API_KEY",
    "KIMI_API_KEY",
    "HF_TOKEN",
    "GEMINI_API_KEY",
    "GEMINI_KEY",
    "GROQ_API_KEY",
    "GROQ_KEY",
]

print("CONFIGURED")
for key in KEYS:
    value = os.getenv(key, "").strip()
    extra = ""
    if key == "OPENROUTER_MODEL" and value:
        extra = f" model={value}"
    print(f"{key}={'SET' if value else 'MISSING'}{extra}")

print("LOCAL_HEALTH")
if requests:
    for url in ["http://127.0.0.1:3000/health", "http://127.0.0.1:3000/api/health"]:
        try:
            res = requests.get(url, timeout=8)
            body = res.text[:140].replace("\n", " ")
            print(f"{url} {res.status_code} {body}")
        except Exception as exc:
            print(f"{url} ERR {str(exc)[:140]}")

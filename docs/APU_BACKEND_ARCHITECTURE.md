# APU Oracle Backend Deployment Architecture

## Purpose

APU server runs one FastAPI backend for DPR, VLDD, BOQ, OCR, PDF reading, DXF reading, Telegram bot, SQLite records, print reports, and AI analysis.

## Server Layout

```text
/home/ubuntu/apu-dpr/
  main.py                         # Current production FastAPI app
  telegram_bot.py                 # Current production Telegram bot
  .env                            # API keys and runtime settings
  requirements.txt                # Current app dependencies
  requirements-ai.txt             # AI/OCR/PDF/DXF dependencies
  venv/                           # Python virtual environment used by PM2
  data/
    vldd_records.sqlite3          # VLDD SQLite records
    days/                         # DPR day JSON records
    photos/                       # Telegram/site photos
    boq.json                      # BOQ master
    attendance_prompt_state.json  # Attendance prompt tracking
  apu_ai_backend/                 # Clean skeleton for next modular backend
    main.py
    config.py
    routers/
      ai.py
      documents.py
      drawings.py
    services/
      groq_client.py
      pdf_service.py
      ocr_service.py
      dxf_service.py
  docs/
    APU_BACKEND_ARCHITECTURE.md
```

## Runtime Process

```text
Mobile APK/Web App
  -> http://80.225.193.121:3000/vldd
  -> FastAPI main.py
  -> SQLite/JSON/data/photos
  -> Telegram bot print/image/reply

Telegram Bot
  -> Saves DPR/photo/attendance
  -> Calls FastAPI APIs
  -> Sends analysis and printable report image
```

## Install Commands Used On Oracle Server

```bash
cd /home/ubuntu/apu-dpr

# Python packages inside actual production venv
venv/bin/python -m pip install --upgrade groq PyMuPDF pytesseract

# Tesseract OCR binary
sudo apt-get update
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y tesseract-ocr tesseract-ocr-eng

# Verify
venv/bin/python - <<'PY'
mods=['fastapi','uvicorn','groq','fitz','pytesseract','ezdxf']
for m in mods:
    mod=__import__(m)
    print(m, getattr(mod,'__version__','ok'))
PY
tesseract --version | head -1
```

## PM2 Services

```bash
pm2 show apu-server
pm2 show apu-telegram
pm2 restart apu-server --update-env
pm2 restart apu-telegram --update-env
pm2 logs apu-server --lines 100
pm2 logs apu-telegram --lines 100
```

## Required Environment Keys

```bash
GROQ_API_KEY=...
GROQ_MODEL=llama-3.3-70b-versatile
SERVER_URL=http://80.225.193.121:3000
TELEGRAM_BOT_TOKEN=...
TELEGRAM_CHAT_ID=...
```

## API Skeleton Endpoints

```text
POST /ai/analyze-text       # Groq text analysis
POST /documents/pdf-text    # Extract PDF text with PyMuPDF
POST /documents/ocr-image   # OCR image using Tesseract
POST /drawings/dxf-summary  # Read DXF with ezdxf
GET  /health                # Health check
```

## Important Rule

Production is still `main.py` and `telegram_bot.py`. The `apu_ai_backend/` folder is a clean modular skeleton for the next version. It is safe and does not replace the running app until intentionally wired into PM2.

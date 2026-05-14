# APU DPR Live Project

Live source snapshot for the APU DPR dashboard, Telegram bot, work tracker, AI assistants, and supporting web tools running on the Oracle server.

## Live PM2 Processes

The production server currently runs from `/home/ubuntu/apu-dpr`:

```bash
pm2 describe apu-server
pm2 describe apu-telegram
```

`apu-telegram` runs:

```bash
/home/ubuntu/apu-dpr/venv/bin/python telegram_bot.py
```

`apu-server` runs:

```bash
/home/ubuntu/apu-dpr/venv/bin/uvicorn main:app --host 0.0.0.0 --port 3000
```

## Setup

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Fill `.env` with real values on the server only. Do not commit `.env`, runtime data, generated DPR files, databases, caches, or service-account JSON.

## Start

```bash
pm2 start ecosystem.config.js
pm2 restart all
```

## Notes

Runtime folders such as `data/`, `downloads/`, `final-dpr/`, `.wwebjs_cache/`, `venv/`, and logs are intentionally ignored. Keep production secrets in `.env`.

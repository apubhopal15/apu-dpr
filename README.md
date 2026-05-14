# APU DPR Repository

This repository is organized into two clear areas:

## `live-running/`

Production source snapshot from the running Oracle server app at `/home/ubuntu/apu-dpr`.

Use this folder for real project work:

- `main.py`
- `telegram_bot.py`
- `ecosystem.config.js`
- dashboard HTML files
- work tracker files
- backend helpers
- `.env.example`

## `garbage/`

Old or legacy code kept only for reference, not for active production changes.

Current archive:

- `garbage/legacy-node-dpr-bot/`

## Safety

Secrets and runtime data are not committed:

- `.env`
- server data folders
- databases
- logs
- generated DPR files
- cache folders
- virtual environments

For active development, open `live-running/`.

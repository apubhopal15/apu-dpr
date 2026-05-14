# APU DPR Bot

Telegram bot for Shapoorji Pallonji APU DPR entries, BOQ progress, DPR DOCX generation, Google Drive upload, Google Sheet logging, and Gemini photo analysis.

## Setup

1. Install dependencies:

```bash
npm install
```

2. Create `.env` from `.env.example` and fill the real values.
3. Keep `credentials.json` in the project folder on the server. Do not commit it.
4. Start the bot:

```bash
npm start
```

For PM2:

```bash
pm2 start index.js --name dpr-bot
pm2 restart dpr-bot
```

## Prompt

The photo analysis prompt is controlled by `PHOTO_ANALYSIS_PROMPT` in `.env`.
Paste the final system prompt there when updating production.

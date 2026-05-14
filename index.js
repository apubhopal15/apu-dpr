// ============================================================
//  SHAPOORJI PALLONJI — APU DPR BOT v2
//  Author : Madan Mohan Tiwari | Dy. Manager MEP
//  Format : Exact SPICL DPR Format with 5 Sections
// ============================================================

'use strict';

require('dotenv').config();

const fs          = require('fs');
const path        = require('path');
const TelegramBot = require('node-telegram-bot-api');
const { google }  = require('googleapis');
const { GoogleSpreadsheet } = require('google-spreadsheet');
const { JWT }     = require('google-auth-library');
const fetch       = (...a) => import('node-fetch').then(({ default: f }) => f(...a));
const {
  Document, Packer, Paragraph, TextRun,
  Table, TableRow, TableCell,
  WidthType, AlignmentType, HeadingLevel,
  BorderStyle, ShadingType
} = require('docx');

// ─────────────────────────────────────────
//  CONFIG
// ─────────────────────────────────────────
function requiredEnv(...names) {
  for (const name of names) {
    const value = process.env[name];
    if (value) return value;
  }
  throw new Error(`Missing required environment variable: ${names.join(' or ')}`);
}

function optionalEnv(...names) {
  for (const name of names) {
    const value = process.env[name];
    if (value) return value;
  }
  return undefined;
}

const BOT_TOKEN        = requiredEnv('BOT_TOKEN', 'TELEGRAM_TOKEN');
const ADMIN_CHAT_ID    = requiredEnv('ADMIN_CHAT_ID');
const GROUP_CHAT_ID    = requiredEnv('GROUP_CHAT_ID');
const SHEET_ID         = requiredEnv('SHEET_ID');
const DRIVE_FOLDER_ID  = requiredEnv('DRIVE_FOLDER_ID');
const GEMINI_API_KEY   = requiredEnv('GEMINI_API_KEY');
const CREDS_FILE       = optionalEnv('GOOGLE_CREDS_FILE') || path.join(__dirname, 'credentials.json');
const PHOTO_ANALYSIS_PROMPT = optionalEnv('PHOTO_ANALYSIS_PROMPT', 'SYSTEM_PROMPT') || `You are a construction MEP expert. Analyze this site photo.
Reply in this format:
WORK TYPE: ...
LOCATION: ...
STATUS: ...
SAFETY: ...
DPR ENTRY: ...`;
// ─────────────────────────────────────────

const bot = new TelegramBot(BOT_TOKEN, { polling: true });

// ─── FILE PATHS ──────────────────────────
const BOQ_FILE        = path.join(__dirname, 'boq.json');
const DATA_FILE       = path.join(__dirname, 'data.json');
const ENTRY_FILE      = path.join(__dirname, 'entries.json');
const PHOTO_LOG_FILE  = path.join(__dirname, 'photo_log.json');
const PHOTOS_BASE_DIR = path.join(__dirname, 'photos');

if (!fs.existsSync(PHOTOS_BASE_DIR)) fs.mkdirSync(PHOTOS_BASE_DIR);

// ─── DPR SECTIONS ────────────────────────
// entries.json structure:
// {
//   "2026-04-19": {
//     "work":     [ {sr, desc, unit, qty, time, by}, ... ],
//     "planning": [ {sr, desc, unit, qty, time, by}, ... ],
//     "matrecv":  [ {sr, desc, unit, qty, time, by}, ... ],
//     "matreq":   [ {sr, desc, unit, qty, time, by}, ... ],
//     "remarks":  [ {sr, desc, unit, qty, time, by}, ... ]
//   }
// }

const SECTIONS = {
  work:     "TODAY'S WORK DONE",
  planning: "PLANNING OF TOMORROW'S",
  matrecv:  "MATERIAL RECEIVED",
  matreq:   "MATERIAL REQUIRED",
  remarks:  "ADDITIONAL REMARK / DEPENDENCY IF ANY"
};

const SECTION_CMDS = {
  '/work':     'work',
  '/planning': 'planning',
  '/matrecv':  'matrecv',
  '/matreq':   'matreq',
  '/remarks':  'remarks'
};

// ─── IN-MEMORY ───────────────────────────
function safeReadJSON(f) {
  try { return JSON.parse(fs.readFileSync(f, 'utf8')); }
  catch { return {}; }
}

let BOQ      = safeReadJSON(BOQ_FILE);
let boqData  = safeReadJSON(DATA_FILE);
let entries  = safeReadJSON(ENTRY_FILE);
let photoLog = safeReadJSON(PHOTO_LOG_FILE);
let awaitingConfirmation = false;

// ─── SAVE HELPERS ────────────────────────
function saveBOQ()      { fs.writeFileSync(BOQ_FILE,       JSON.stringify(BOQ,      null, 2)); }
function saveData()     { fs.writeFileSync(DATA_FILE,      JSON.stringify(boqData,  null, 2)); }
function saveEntries()  { fs.writeFileSync(ENTRY_FILE,     JSON.stringify(entries,  null, 2)); }
function savePhotoLog() { fs.writeFileSync(PHOTO_LOG_FILE, JSON.stringify(photoLog, null, 2)); }

// ─── DATE / TIME ─────────────────────────
function todayStr() {
  const d = new Date();
  const dd = String(d.getDate()).padStart(2,'0');
  const mm = String(d.getMonth()+1).padStart(2,'0');
  const yyyy = d.getFullYear();
  return `${yyyy}-${mm}-${dd}`;
}
function displayDate(dateStr) {
  return dateStr.split('-').reverse().join('.');  // DD.MM.YYYY
}
function nowTime() {
  return new Date().toLocaleTimeString('en-IN', { hour:'2-digit', minute:'2-digit', hour12:true });
}

// ─── ENTRY HELPERS ───────────────────────
function getDateEntries(date) {
  if (!entries[date]) entries[date] = { work:[], planning:[], matrecv:[], matreq:[], remarks:[] };
  return entries[date];
}

function addSectionEntry(date, section, item) {
  const e = getDateEntries(date);
  if (!e[section]) e[section] = [];
  item.sr = e[section].length + 1;
  e[section].push(item);
  saveEntries();
}

// ─── BOQ HELPERS ─────────────────────────
function addBOQProgress(building, boqNo, qty) {
  if (!BOQ[boqNo]) return `❌ BOQ ${boqNo} not found.`;
  if (!boqData[building]) boqData[building] = {};
  if (!boqData[building][boqNo]) boqData[building][boqNo] = [];
  boqData[building][boqNo].push({ date: todayStr(), qty });
  saveData();
  return `✅ ${building} | ${boqNo} | ${qty} ${BOQ[boqNo].unit} logged.`;
}

function bulkAddBOQ(text) {
  const lines = text.split('\n');
  let count = 0;
  for (const line of lines) {
    const p = line.split('|');
    if (p.length === 4) {
      BOQ[p[0].trim().toUpperCase()] = {
        desc: p[1].trim(), unit: p[2].trim().toUpperCase(), qty: parseFloat(p[3])
      };
      count++;
    }
  }
  if (count > 0) { saveBOQ(); return `✅ ${count} BOQ items added.`; }
  return null;
}

function parseSmartInput(text) {
  const t = text.toLowerCase().trim();
  if (t.includes('|')) return { type: 'bulk', text };

  const boqMatch = t.match(/\b(css|ugt|owc|abc|2c|general)\b.*?\b(b\d+)\b.*?(\d+(\.\d+)?)/i);
  if (boqMatch) return { type:'boq', building:boqMatch[1].toUpperCase(), boqNo:boqMatch[2].toUpperCase(), qty:parseFloat(boqMatch[3]) };

  const addMatch = t.match(/add\s+boq\s+(b\d+)\s+(.+?)\s+(mtr|rmt|nos|kg|sqm|cum|ls|rft)\s+(\d+)/i);
  if (addMatch) return { type:'boqadd', boqNo:addMatch[1].toUpperCase(), desc:addMatch[2].trim(), unit:addMatch[3].toUpperCase(), qty:parseFloat(addMatch[4]) };

  return null;
}

// ─── GOOGLE AUTH ─────────────────────────
function getGoogleAuth(scopes) {
  if (!fs.existsSync(CREDS_FILE)) return null;
  const c = safeReadJSON(CREDS_FILE);
  return new JWT({ email: c.client_email, key: c.private_key, scopes });
}

// ─── GOOGLE SHEET ────────────────────────
async function saveToSheet(row) {
  try {
    const auth = getGoogleAuth(['https://www.googleapis.com/auth/spreadsheets']);
    if (!auth) return;
    const doc = new GoogleSpreadsheet(SHEET_ID, auth);
    await doc.loadInfo();
    let sheet = doc.sheetsByTitle['DPR_LOG'];
    if (!sheet) sheet = await doc.addSheet({ title:'DPR_LOG', headerValues:['DATE','TIME','SECTION','SR','DESCRIPTION','UNIT','QTY','ADDED_BY'] });
    await sheet.addRow(row);
  } catch(e) { console.error('Sheet error:', e.message); }
}

// ─── GOOGLE DRIVE ────────────────────────
async function uploadToDrive(filePath, fileName) {
  try {
    const auth = getGoogleAuth(['https://www.googleapis.com/auth/drive']);
    if (!auth) return null;
    const drive = google.drive({ version:'v3', auth });
    const res = await drive.files.create({
      requestBody: { name: fileName, parents: [DRIVE_FOLDER_ID] },
      media: { mimeType:'application/vnd.openxmlformats-officedocument.wordprocessingml.document', body: fs.createReadStream(filePath) }
    });
    await drive.permissions.create({ fileId: res.data.id, requestBody: { role:'reader', type:'anyone' } });
    return `https://drive.google.com/file/d/${res.data.id}/view`;
  } catch(e) { console.error('Drive error:', e.message); return null; }
}

// ─── GEMINI VISION ───────────────────────
async function analyzeImage(imageBuffer) {
  try {
    const url = `https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key=${GEMINI_API_KEY}`;
    const body = { contents: [{ parts: [
      { inline_data: { mime_type:'image/jpeg', data: imageBuffer.toString('base64') } },
      { text: PHOTO_ANALYSIS_PROMPT }
    ]}]};
    const res = await fetch(url, { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body) });
    const data = await res.json();
    return data?.candidates?.[0]?.content?.parts?.[0]?.text || 'Analysis not available.';
  } catch(e) { return 'Photo analysis failed.'; }
}

// ─── PHOTO TO DISK ───────────────────────
function savePhotoToDisk(date, buf, idx) {
  const dir = path.join(PHOTOS_BASE_DIR, date);
  if (!fs.existsSync(dir)) fs.mkdirSync(dir, { recursive:true });
  const fp = path.join(dir, `photo_${date}_${String(idx).padStart(3,'0')}.jpg`);
  fs.writeFileSync(fp, buf);
  return fp;
}

// ═══════════════════════════════════════════
//  DPR DOCX GENERATOR — EXACT SPICL FORMAT
// ═══════════════════════════════════════════
function makeBorderStyle() {
  const b = { style: BorderStyle.SINGLE, size: 6, color: '000000' };
  return { top:b, bottom:b, left:b, right:b };
}

function headerCell(text, width) {
  return new TableCell({
    width: { size: width, type: WidthType.DXA },
    shading: { type: ShadingType.SOLID, fill: '1F4E79' },
    borders: makeBorderStyle(),
    children: [new Paragraph({
      alignment: AlignmentType.CENTER,
      children: [new TextRun({ text, bold:true, color:'FFFFFF', size:18 })]
    })]
  });
}

function dataCell(text, width, center=true) {
  return new TableCell({
    width: { size: width, type: WidthType.DXA },
    borders: makeBorderStyle(),
    children: [new Paragraph({
      alignment: center ? AlignmentType.CENTER : AlignmentType.LEFT,
      children: [new TextRun({ text: String(text||''), size:18 })]
    })]
  });
}

function sectionHeader(title) {
  return new Paragraph({
    spacing: { before:200, after:100 },
    children: [new TextRun({ text: title, bold:true, size:22, underline:{} })]
  });
}

function sectionTable(sectionEntries) {
  const headers = new TableRow({
    children: [
      headerCell('Sr.',   600),
      headerCell('Description / Particulars', 4500),
      headerCell('Unit',  800),
      headerCell('Qty',   800),
    ]
  });

  const rows = sectionEntries.length > 0
    ? sectionEntries.map((e, i) => new TableRow({
        children: [
          dataCell(String(e.sr || i+1), 600),
          dataCell(e.desc || e.text || '', 4500, false),
          dataCell(e.unit || '', 800),
          dataCell(e.qty != null ? String(e.qty) : '', 800),
        ]
      }))
    : [new TableRow({
        children: [
          dataCell('', 600),
          dataCell('—', 4500, false),
          dataCell('', 800),
          dataCell('', 800),
        ]
      })];

  return new Table({
    width: { size: 100, type: WidthType.PERCENTAGE },
    rows: [headers, ...rows]
  });
}

async function generateDPRDoc(date) {
  const e        = getDateEntries(date);
  const dispDate = displayDate(date);

  // BOQ Table rows
  const boqRows = [];
  let sr = 1;
  for (const building in boqData) {
    for (const boqNo in boqData[building]) {
      if (!BOQ[boqNo]) continue;
      let todayQty = 0, tillQty = 0;
      boqData[building][boqNo].forEach(r => {
        tillQty += r.qty;
        if (r.date === date) todayQty += r.qty;
      });
      boqRows.push([String(sr++), building, boqNo, BOQ[boqNo].desc, BOQ[boqNo].unit,
        String(BOQ[boqNo].qty), String(todayQty), String(tillQty), String(BOQ[boqNo].qty - tillQty)]);
    }
  }

  // BOQ Table
  const boqHeader = new TableRow({
    children: [
      headerCell('Sr',      500),
      headerCell('Block',   800),
      headerCell('BOQ No',  800),
      headerCell('Description', 3000),
      headerCell('Unit',    700),
      headerCell('BOQ Qty', 700),
      headerCell('Today',   700),
      headerCell('Till Date',800),
      headerCell('Balance', 700),
    ]
  });

  const boqTableRows = boqRows.length > 0
    ? boqRows.map(r => new TableRow({
        children: r.map((v, i) => new TableCell({
          width: { size: [500,800,800,3000,700,700,700,800,700][i], type: WidthType.DXA },
          borders: makeBorderStyle(),
          children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text:v, size:18 })] })]
        }))
      }))
    : [new TableRow({
        children: Array(9).fill(0).map((_, i) => new TableCell({
          width: { size:[500,800,800,3000,700,700,700,800,700][i], type:WidthType.DXA },
          borders: makeBorderStyle(),
          children: [new Paragraph({ children:[new TextRun({text:'—',size:18})] })]
        }))
      })];

  const doc = new Document({
    sections: [{
      properties: {
        page: {
          margin: { top:720, bottom:720, left:900, right:900 }
        }
      },
      children: [

        // ── COMPANY HEADER ──
        new Paragraph({
          alignment: AlignmentType.CENTER,
          spacing: { after: 60 },
          children: [new TextRun({ text: 'SHAPOORJI PALLONJI AND COMPANY LIMITED', bold:true, size:26 })]
        }),
        new Paragraph({
          alignment: AlignmentType.CENTER,
          spacing: { after: 60 },
          children: [new TextRun({ text: 'DAILY PROGRESS REPORT ( MEP ) APU', bold:true, size:24 })]
        }),

        // ── META INFO ──
        new Table({
          width: { size:100, type:WidthType.PERCENTAGE },
          rows: [
            new TableRow({ children: [
              new TableCell({ borders: makeBorderStyle(), children: [new Paragraph({ children:[new TextRun({text:`NAME :- MADAN MOHAN TIWARI`, bold:true, size:20})] })] }),
              new TableCell({ borders: makeBorderStyle(), children: [new Paragraph({ children:[new TextRun({text:`DATE :- ${dispDate}`, bold:true, size:20})] })] }),
            ]}),
            new TableRow({ children: [
              new TableCell({ columnSpan:2, borders: makeBorderStyle(), children: [new Paragraph({ children:[new TextRun({text:`AREA :- CSS / OWC / UGT / 2C`, bold:true, size:20})] })] }),
            ]}),
          ]
        }),

        new Paragraph({ text:'', spacing:{ after:150 } }),

        // ── BOQ PROGRESS ──
        sectionHeader('BOQ PROGRESS :-'),
        new Table({
          width: { size:100, type:WidthType.PERCENTAGE },
          rows: [boqHeader, ...boqTableRows]
        }),

        new Paragraph({ text:'', spacing:{ after:150 } }),

        // ── TODAY'S WORK DONE ──
        sectionHeader("TODAY'S WORK DONE :-"),
        sectionTable(e.work || []),

        new Paragraph({ text:'', spacing:{ after:150 } }),

        // ── PLANNING OF TOMORROW'S ──
        sectionHeader("PLANNING OF TOMORROW'S :-"),
        sectionTable(e.planning || []),

        new Paragraph({ text:'', spacing:{ after:150 } }),

        // ── MATERIAL RECEIVED ──
        sectionHeader('MATERIAL RECEIVED :-'),
        sectionTable(e.matrecv || []),

        new Paragraph({ text:'', spacing:{ after:150 } }),

        // ── MATERIAL REQUIRED ──
        sectionHeader('MATERIAL REQUIRED :-'),
        sectionTable(e.matreq || []),

        new Paragraph({ text:'', spacing:{ after:150 } }),

        // ── REMARKS ──
        sectionHeader('ADDITIONAL REMARK / DEPENDENCY IF ANY :-'),
        sectionTable(e.remarks || []),

        new Paragraph({ text:'', spacing:{ after:300 } }),

        // ── SIGNATURE ──
        new Table({
          width: { size:100, type:WidthType.PERCENTAGE },
          rows: [new TableRow({ children: [
            new TableCell({ borders: makeBorderStyle(), children: [
              new Paragraph({ children:[new TextRun({text:'Signature: ____________________', size:20})] }),
            ]}),
            new TableCell({ borders: makeBorderStyle(), children: [
              new Paragraph({ children:[new TextRun({text:`Date: ${dispDate}`, size:20})] }),
            ]}),
          ]})]
        }),
      ]
    }]
  });

  const fileName = `DPR_${date}.docx`;
  const buffer = await Packer.toBuffer(doc);
  fs.writeFileSync(path.join(__dirname, fileName), buffer);
  return path.join(__dirname, fileName);
}

// ─── SEND DPR ────────────────────────────
async function sendDPR(chatId, date) {
  const filePath = await generateDPRDoc(date);
  const fileName = path.basename(filePath);

  await bot.sendDocument(chatId, fs.createReadStream(filePath), {}, {
    filename: fileName,
    contentType: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
  });

  const link = await uploadToDrive(filePath, fileName);
  if (link) {
    await bot.sendMessage(chatId, `📁 Drive Link:\n${link}`);
    await saveToSheet({ DATE:date, TIME:nowTime(), SECTION:'DPR_GENERATED', SR:'', DESCRIPTION:`DPR generated`, UNIT:'', QTY:'', ADDED_BY:'BOT' });
  }
}

// ─── FORMAT DPR TEXT (Telegram preview) ──
function formatDPRText(date) {
  const e = getDateEntries(date);
  const d = displayDate(date);
  let msg = `📋 *DAILY PROGRESS REPORT*\n`;
  msg += `📅 ${d} | APU Phase 2A, Bhopal\n`;
  msg += `👷 Madan Mohan Tiwari | Dy. Manager MEP\n`;
  msg += `━━━━━━━━━━━━━━━━━━━━\n\n`;

  for (const [key, title] of Object.entries(SECTIONS)) {
    const items = e[key] || [];
    msg += `*${title}:*\n`;
    if (items.length === 0) { msg += `  —\n`; }
    else items.forEach(i => { msg += `  ${i.sr}. ${i.desc}${i.unit?' ('+i.unit+')':''}${i.qty?' — '+i.qty:''}\n`; });
    msg += `\n`;
  }

  // BOQ Summary
  let boqLine = '';
  for (const b in boqData) {
    for (const n in boqData[b]) {
      if (!BOQ[n]) continue;
      let today = 0, till = 0;
      boqData[b][n].forEach(r => { till += r.qty; if (r.date === date) today += r.qty; });
      if (today > 0) boqLine += `  • ${b} ${n}: ${today} ${BOQ[n].unit} today\n`;
    }
  }
  if (boqLine) msg += `*BOQ Today:*\n${boqLine}\n`;
  msg += `━━━━━━━━━━━━━━━━━━━━`;
  return msg;
}

// ─── PHOTO LOG DOCX ──────────────────────
async function generatePhotoLogDoc(date) {
  const dayPhotos = photoLog[date] || [];
  const dispDate  = displayDate(date);
  const children  = [
    new Paragraph({ alignment:AlignmentType.CENTER, children:[new TextRun({text:'SITE PHOTO LOG',bold:true,size:32})] }),
    new Paragraph({ children:[new TextRun({text:`Project: APU Phase 2A, Bhopal | Date: ${dispDate}`,bold:true,size:20})] }),
    new Paragraph({ children:[new TextRun({text:`MEP In-charge: Madan Mohan Tiwari | Total Photos: ${dayPhotos.length}`,bold:true,size:20})] }),
    new Paragraph({ text:'', spacing:{after:200} })
  ];

  if (!dayPhotos.length) {
    children.push(new Paragraph({ text:'No photos recorded.' }));
  } else {
    dayPhotos.forEach((p, i) => {
      children.push(new Paragraph({ children:[new TextRun({text:`Photo ${i+1} — ${p.time}`,bold:true,size:22})], spacing:{before:200,after:80} }));
      if (p.caption) children.push(new Paragraph({ children:[new TextRun({text:`Caption: ${p.caption}`,size:18})] }));
      p.analysis.split('\n').filter(l=>l.trim()).forEach(line => {
        const ci = line.indexOf(':');
        children.push(new Paragraph({ spacing:{after:60}, children: ci>-1
          ? [new TextRun({text:line.substring(0,ci+1)+' ',bold:true,size:18}), new TextRun({text:line.substring(ci+1).trim(),size:18})]
          : [new TextRun({text:line,size:18})]
        }));
      });
      children.push(new Paragraph({ children:[new TextRun({text:`File: ${p.localFile}`,italics:true,color:'888888',size:16})], spacing:{after:150} }));
    });
  }
  children.push(new Paragraph({text:'',spacing:{after:300}}));
  children.push(new Paragraph({children:[new TextRun({text:'Madan Mohan Tiwari | Dy. Manager MEP | SPICL',bold:true,size:20})]}));

  const doc      = new Document({ sections:[{ children }] });
  const buffer   = await Packer.toBuffer(doc);
  const outPath  = path.join(__dirname, `PHOTO_LOG_${date}.docx`);
  fs.writeFileSync(outPath, buffer);
  return outPath;
}

// ═══════════════════════════════════════════
//  BOT HANDLERS
// ═══════════════════════════════════════════

// ── /start ───────────────────────────────
bot.onText(/\/start/, (msg) => {
  bot.sendMessage(msg.chat.id,
    `🏗️ *APU DPR Bot — SPICL Format*\n\n` +
    `*DPR Section Commands:*\n` +
    `/work Description | Unit | Qty\n` +
    `/planning Description | Unit | Qty\n` +
    `/matrecv Description | Unit | Qty\n` +
    `/matreq Description | Unit | Qty\n` +
    `/remarks Description\n\n` +
    `*Example:*\n` +
    `/work CSS Block cable pulling | MTR | 150\n` +
    `/matrecv 32mm HDPE Pipe | MTR | 500\n` +
    `/remarks Civil team not available for UGT area\n\n` +
    `*BOQ Progress:*\n` +
    `CSS B001 50 — log progress\n` +
    `add boq B001 HDPE Pipe MTR 500 — add BOQ\n` +
    `B001|HDPE Pipe|MTR|500 — bulk add\n\n` +
    `*DPR Commands:*\n` +
    `/viewdpr — Preview today's DPR\n` +
    `/senddpr — Generate & send .docx\n` +
    `/dashboard — BOQ % progress\n` +
    `/photolog — Today's photo log\n` +
    `/cleardpr — Clear today's entries\n\n` +
    `📷 Photo bhejo — auto analysis`,
    { parse_mode:'Markdown' }
  );
});

// ── SECTION COMMANDS ─────────────────────
// /work, /planning, /matrecv, /matreq, /remarks
// Format: /work Description | Unit | Qty
//     or: /remarks Just text

Object.entries(SECTION_CMDS).forEach(([cmd, section]) => {
  const regex = new RegExp(`^\\${cmd}\\s+(.+)`, 'i');
  bot.onText(regex, async (msg, match) => {
    const input = match[1].trim();
    const parts = input.split('|').map(p => p.trim());

    const item = {
      desc: parts[0] || input,
      unit: parts[1] || '',
      qty:  parts[2] || '',
      time: nowTime(),
      by:   msg.from.first_name
    };

    const date = todayStr();
    addSectionEntry(date, section, item);

    await saveToSheet({
      DATE: date, TIME: item.time, SECTION: SECTIONS[section],
      SR: '', DESCRIPTION: item.desc, UNIT: item.unit, QTY: item.qty, ADDED_BY: item.by
    });

    bot.sendMessage(msg.chat.id,
      `✅ *${SECTIONS[section]}*\n${item.desc}${item.unit?' | '+item.unit:''}${item.qty?' | '+item.qty:''}`,
      { parse_mode:'Markdown' }
    );
  });
});

// ── /viewdpr ─────────────────────────────
bot.onText(/\/viewdpr/, (msg) => {
  bot.sendMessage(msg.chat.id, formatDPRText(todayStr()), { parse_mode:'Markdown' });
});

// ── /senddpr ─────────────────────────────
bot.onText(/\/senddpr/, async (msg) => {
  await bot.sendMessage(msg.chat.id, '⏳ Generating DPR...');
  await sendDPR(msg.chat.id, todayStr());
});

// ── /cleardpr ────────────────────────────
bot.onText(/\/cleardpr/, (msg) => {
  const date = todayStr();
  entries[date] = { work:[], planning:[], matrecv:[], matreq:[], remarks:[] };
  saveEntries();
  bot.sendMessage(msg.chat.id, `🗑️ Today's DPR entries cleared.`);
});

// ── /dashboard ───────────────────────────
bot.onText(/\/dashboard/, (msg) => {
  let out = `📊 *BOQ DASHBOARD*\n\n`;
  let found = false;
  for (const b in boqData) {
    for (const n in boqData[b]) {
      if (!BOQ[n]) continue;
      let till = 0;
      boqData[b][n].forEach(e => till += e.qty);
      const pct = ((till/BOQ[n].qty)*100).toFixed(1);
      out += `${b} | ${n} | ${BOQ[n].desc}\n  → ${till}/${BOQ[n].qty} ${BOQ[n].unit} (${pct}%)\n\n`;
      found = true;
    }
  }
  if (!found) out += '_No BOQ data yet._';
  bot.sendMessage(msg.chat.id, out, { parse_mode:'Markdown' });
});

// ── /photolog ────────────────────────────
bot.onText(/\/photolog$/, async (msg) => {
  const date  = todayStr();
  const count = (photoLog[date]||[]).length;
  if (!count) { bot.sendMessage(msg.chat.id, `📷 No photos for today.`); return; }
  await bot.sendMessage(msg.chat.id, `⏳ Generating Photo Log (${count} photos)...`);
  const fp   = await generatePhotoLogDoc(date);
  const link = await uploadToDrive(fp, path.basename(fp));
  await bot.sendDocument(msg.chat.id, fs.createReadStream(fp), {}, { filename: path.basename(fp), contentType:'application/vnd.openxmlformats-officedocument.wordprocessingml.document' });
  if (link) bot.sendMessage(msg.chat.id, `📁 Drive Link:\n${link}`);
});

bot.onText(/\/photolog (\d{4}-\d{2}-\d{2})/, async (msg, match) => {
  const date  = match[1];
  const count = (photoLog[date]||[]).length;
  if (!count) { bot.sendMessage(msg.chat.id, `📷 No photos for ${displayDate(date)}.`); return; }
  const fp   = await generatePhotoLogDoc(date);
  const link = await uploadToDrive(fp, path.basename(fp));
  await bot.sendDocument(msg.chat.id, fs.createReadStream(fp), {}, { filename: path.basename(fp), contentType:'application/vnd.openxmlformats-officedocument.wordprocessingml.document' });
  if (link) bot.sendMessage(msg.chat.id, `📁 Drive Link:\n${link}`);
});

// ── PHOTO HANDLER ────────────────────────
bot.on('photo', async (msg) => {
  const chatId  = msg.chat.id;
  const caption = msg.caption || '';
  await bot.sendMessage(chatId, '📷 Analysing with Gemini...');
  try {
    const photo  = msg.photo[msg.photo.length-1];
    const link   = await bot.getFileLink(photo.file_id);
    const res    = await fetch(link);
    const buf    = Buffer.from(await res.arrayBuffer());
    const date   = todayStr();
    const idx    = (photoLog[date]||[]).length + 1;
    const local  = savePhotoToDisk(date, buf, idx);
    const analysis = await analyzeImage(buf);
    const dprMatch = analysis.match(/DPR ENTRY:\s*(.+)/i);
    const dprLine  = dprMatch ? dprMatch[1].trim() : analysis.split('\n')[0];
    const fullEntry = caption ? `${caption} | ${dprLine}` : dprLine;

    await bot.sendMessage(chatId,
      `🔍 *Analysis:*\n\`\`\`\n${analysis}\n\`\`\`\n\n📝 *DPR Entry:* ${fullEntry}\n\nReply *SAVE* or *SKIP*`,
      { parse_mode:'Markdown' }
    );

    if (!global.pendingPhoto) global.pendingPhoto = {};
    global.pendingPhoto[chatId] = { date, local, analysis, caption, dprEntry:fullEntry, time:nowTime(), by:msg.from.first_name };
  } catch(e) {
    console.error('Photo error:', e.message);
    bot.sendMessage(chatId, '❌ Photo analysis failed.');
  }
});

// ── GENERAL MESSAGE ──────────────────────
bot.on('message', async (msg) => {
  const chatId = msg.chat.id;
  const text   = msg.text;
  if (!text) return;

  // SAVE/SKIP photo
  if (global.pendingPhoto?.[chatId]) {
    const lc = text.toLowerCase().trim();
    if (lc === 'save') {
      const p = global.pendingPhoto[chatId];
      delete global.pendingPhoto[chatId];

      // Save in work section
      addSectionEntry(p.date, 'work', { desc: p.dprEntry, unit:'', qty:'', time:p.time, by:p.by });

      // Save in photo log
      if (!photoLog[p.date]) photoLog[p.date] = [];
      photoLog[p.date].push({ time:p.time, by:p.by, caption:p.caption, analysis:p.analysis, dprEntry:p.dprEntry, localFile:p.local });
      savePhotoLog();

      await saveToSheet({ DATE:p.date, TIME:p.time, SECTION:"TODAY'S WORK DONE", SR:'', DESCRIPTION:p.dprEntry, UNIT:'PHOTO', QTY:'', ADDED_BY:p.by });
      await bot.sendMessage(chatId, '✅ Saved in DPR (Work Done section) & Photo Log.');

      const fp   = await generatePhotoLogDoc(p.date);
      const link = await uploadToDrive(fp, path.basename(fp));
      await bot.sendDocument(chatId, fs.createReadStream(fp), {}, { filename:path.basename(fp), contentType:'application/vnd.openxmlformats-officedocument.wordprocessingml.document' });
      if (link) bot.sendMessage(chatId, `📁 Photo Log Drive Link:\n${link}`);
      return;
    }
    if (lc === 'skip') {
      const p = global.pendingPhoto[chatId];
      if (p.local && fs.existsSync(p.local)) fs.unlinkSync(p.local);
      delete global.pendingPhoto[chatId];
      bot.sendMessage(chatId, `🗑️ Discarded.`);
      return;
    }
  }

  // Confirmation for scheduled DPR
  if (awaitingConfirmation && ['ok','yes','send','/confirm'].includes(text.toLowerCase().trim())) {
    awaitingConfirmation = false;
    await sendDPR(GROUP_CHAT_ID, todayStr());
    bot.sendMessage(chatId, '✅ DPR sent to group!');
    return;
  }

  // Smart BOQ
  const smart = parseSmartInput(text);
  if (smart) {
    if (smart.type === 'bulk') {
      const r = bulkAddBOQ(text);
      if (r) { bot.sendMessage(chatId, r); return; }
    }
    if (smart.type === 'boqadd') {
      BOQ[smart.boqNo] = { desc:smart.desc, unit:smart.unit, qty:smart.qty };
      saveBOQ();
      bot.sendMessage(chatId, `✅ BOQ Added: ${smart.boqNo} | ${smart.desc} | ${smart.unit} | ${smart.qty}`);
      return;
    }
    if (smart.type === 'boq') {
      const r = addBOQProgress(smart.building, smart.boqNo, smart.qty);
      await saveToSheet({ DATE:todayStr(), TIME:nowTime(), SECTION:'BOQ', SR:'', DESCRIPTION:`${smart.building} ${smart.boqNo}`, UNIT:BOQ[smart.boqNo]?.unit||'', QTY:String(smart.qty), ADDED_BY:msg.from.first_name });
      bot.sendMessage(chatId, r);
      return;
    }
  }

  if (!text.startsWith('/')) {
    bot.sendMessage(chatId, `❓ Not understood. Use /start for commands.`);
  }
});

// ═══════════════════════════════════════════
//  SCHEDULER — 7:00 PM
// ═══════════════════════════════════════════
function msUntil(h, m) {
  const now = new Date(), t = new Date();
  t.setHours(h, m, 0, 0);
  if (t <= now) t.setDate(t.getDate()+1);
  return t - now;
}

function scheduleEOD() {
  setTimeout(async () => {
    awaitingConfirmation = true;
    const preview = formatDPRText(todayStr());
    bot.sendMessage(ADMIN_CHAT_ID,
      `${preview}\n\n⚠️ *Reply OK to send DPR to group.*\n_Auto-send in 10 min._`,
      { parse_mode:'Markdown' }
    );
    setTimeout(async () => {
      if (awaitingConfirmation) {
        awaitingConfirmation = false;
        await sendDPR(GROUP_CHAT_ID, todayStr());
        bot.sendMessage(ADMIN_CHAT_ID, '📤 DPR auto-sent.');
      }
    }, 10*60*1000);
    setTimeout(scheduleEOD, 24*60*60*1000);
  }, msUntil(19, 0));
}

scheduleEOD();

console.log('🚀 APU DPR Bot v2 — SPICL Format Running...');
console.log('Commands: /work /planning /matrecv /matreq /remarks /senddpr /viewdpr /dashboard');

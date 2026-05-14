/**
 * APU DPR Backend Server v3.0 — SPCL Bhopal
 * ✅ ONE FILE PER DAY (data/days/YYYY-MM-DD.json)
 * ✅ 7:00 PM IST → Pending Approval | 7:10 PM → Auto-Finalize
 * ✅ Photo upload from web + Telegram (base64)
 * ✅ Google Drive auto-sync (photos + DOCX)
 * ✅ Telegram Bot integration via telegram-bot.js
 */

require('dotenv').config();

const express  = require('express');
const cors     = require('cors');
const path     = require('path');
const fs       = require('fs');
const cron     = require('node-cron');

// ── DOCX import ───────────────────────────────────────────────────────────────
let docxLib = null;
try { docxLib = require('docx'); } catch(e) { console.warn('[WARN] docx library not found'); }

// ── Google Drive import (optional) ───────────────────────────────────────────
let googleDrive = null;
try {
  const { google } = require('googleapis');
  const SA_JSON = process.env.GOOGLE_SERVICE_ACCOUNT_JSON;
  if (SA_JSON && SA_JSON !== '') {
    const creds = JSON.parse(SA_JSON);
    const auth  = new google.auth.GoogleAuth({ credentials: creds, scopes: ['https://www.googleapis.com/auth/drive'] });
    googleDrive = google.drive({ version: 'v3', auth });
    console.log('[DRIVE] Google Drive connected ✅');
  } else {
    console.log('[DRIVE] No service account configured — Drive upload disabled');
  }
} catch(e) { console.warn('[DRIVE] Setup error:', e.message); }

const app  = express();
const PORT = process.env.PORT || 3000;

app.use((req, res, next) => {
  res.setHeader('Cache-Control', 'no-cache, no-store, must-revalidate');
  res.setHeader('Pragma', 'no-cache');
  res.setHeader('Expires', '0');
  next();
});

// ── DIRECTORIES ───────────────────────────────────────────────────────────────
const DATA_DIR      = path.join(__dirname, 'data', 'days');
const STATUS_FILE   = path.join(__dirname, 'data', 'status.json');
const FINAL_DPR_DIR = path.join(__dirname, 'final-dpr');
const PHOTO_BASE    = path.join(__dirname, 'data', 'photos');
const DOC_BASE      = path.join(__dirname, 'data', 'documents');
const JMR_DIR       = path.join(__dirname, 'data', 'jmr');
const BILL_DIR      = path.join(__dirname, 'data', 'billing');

[path.join(__dirname, 'data'), DATA_DIR, FINAL_DPR_DIR, PHOTO_BASE, DOC_BASE, JMR_DIR, BILL_DIR].forEach(d => {
  if (!fs.existsSync(d)) fs.mkdirSync(d, { recursive: true });
});

// ── WORK SEQUENCES TEMPLATES (CPWD/ISI Standard - MEP Only) ──────────────────
const WORK_SEQUENCES = {

  // ── ELECTRICAL ──────────────────────────────────────────────────────────────
  "HT_CABLE": [
    { step: "Cable Drum Receipt & Inspection", weight: 10, status: 'Pending' },
    { step: "Cable Route Marking & Trenching", weight: 15, status: 'Pending' },
    { step: "Sand Bedding & Brick Protection", weight: 15, status: 'Pending' },
    { step: "HT Cable Laying", weight: 25, status: 'Pending' },
    { step: "Straight-Through / End Termination (HV)", weight: 20, status: 'Pending' },
    { step: "Meggering & HV Test", weight: 10, status: 'Pending' },
    { step: "Route Markers & Documentation", weight: 5, status: 'Pending' }
  ],
  "CABLE_SUPPLY_LAYING": [
    { step: "Cable Supply", weight: 50, status: 'Pending' },
    { step: "Cable Laying", weight: 50, status: 'Pending' }
  ],
  "LT_CABLE": [
    { step: "Cable Drum Receipt & Inspection", weight: 5, status: 'Pending' },
    { step: "Tray / Conduit Route Inspection", weight: 10, status: 'Pending' },
    { step: "LT Cable Laying", weight: 45, status: 'Pending' },
    { step: "Glanding & Lugging", weight: 20, status: 'Pending' },
    { step: "Termination & Ferrule Marking", weight: 10, status: 'Pending' },
    { step: "Meggering & Continuity Test", weight: 10, status: 'Pending' }
  ],
  "CONTAINMENT": [
    { step: "Bracket / Hanger Fixing", weight: 25, status: 'Pending' },
    { step: "Cable Tray / Conduit Laying & Coupling", weight: 40, status: 'Pending' },
    { step: "Tee / Elbow / Reducer Fitting", weight: 15, status: 'Pending' },
    { step: "Earthing of Tray / Conduit", weight: 10, status: 'Pending' },
    { step: "Inspection & Snag Clearance", weight: 10, status: 'Pending' }
  ],
  "PANEL": [
    { step: "Panel Delivery & Inspection", weight: 10, status: 'Pending' },
    { step: "Base Frame Fabrication & Leveling", weight: 15, status: 'Pending' },
    { step: "Panel Erection & Bolting", weight: 25, status: 'Pending' },
    { step: "Busbar Coupling & Phase Identification", weight: 15, status: 'Pending' },
    { step: "Incoming / Outgoing Cable Termination", weight: 20, status: 'Pending' },
    { step: "Internal Wiring Check & Ferrule Marking", weight: 5, status: 'Pending' },
    { step: "High Voltage Test & Final Commissioning", weight: 10, status: 'Pending' }
  ],
  "TRANSFORMER": [
    { step: "Transformer Receipt & Pre-Erection Check", weight: 10, status: 'Pending' },
    { step: "Erection on Rails / Plinth", weight: 20, status: 'Pending' },
    { step: "Radiator, Buchholz & Bushing Fixing", weight: 20, status: 'Pending' },
    { step: "Oil Filling & Filtration (BDV Test)", weight: 20, status: 'Pending' },
    { step: "HT & LT Termination", weight: 15, status: 'Pending' },
    { step: "Auxiliary & Control Wiring", weight: 5, status: 'Pending' },
    { step: "Testing, Trial Run & Charging", weight: 10, status: 'Pending' }
  ],
  "SUBSTATION": [
    { step: "Equipment Delivery & TPI Inspection", weight: 5, status: 'Pending' },
    { step: "Incoming HT Panel (RMU/VCB) Erection", weight: 20, status: 'Pending' },
    { step: "Transformer Erection & Oil Filling", weight: 20, status: 'Pending' },
    { step: "LT MDB / PMDB Installation", weight: 15, status: 'Pending' },
    { step: "HT & LT Cable Termination", weight: 20, status: 'Pending' },
    { step: "Earthing, Earthmat & LA Connection", weight: 10, status: 'Pending' },
    { step: "Protection Relay Setting & Metering", weight: 5, status: 'Pending' },
    { step: "Trial Run, Energization & Documentation", weight: 5, status: 'Pending' }
  ],
  "DB_INSTALL": [
    { step: "DB Box Fixing & Dressing", weight: 25, status: 'Pending' },
    { step: "MCB / RCCB / RCBO Mounting", weight: 30, status: 'Pending' },
    { step: "Incoming & Outgoing Cable Termination", weight: 25, status: 'Pending' },
    { step: "Neutral Link & Earth Bar Connection", weight: 10, status: 'Pending' },
    { step: "Labeling, Testing & Hand-Over", weight: 10, status: 'Pending' }
  ],
  "EARTHING": [
    { step: "Route Marking & Pit Excavation", weight: 20, status: 'Pending' },
    { step: "GI Pipe / Plate / Copper Plate Placement", weight: 20, status: 'Pending' },
    { step: "Chemical / Charcoal / Salt Filling", weight: 30, status: 'Pending' },
    { step: "GI Flat / Strip Connection & Clamp Fixing", weight: 15, status: 'Pending' },
    { step: "Earth Resistance Test (< 1 Ohm)", weight: 10, status: 'Pending' },
    { step: "Inspection Chamber & Documentation", weight: 5, status: 'Pending' }
  ],
  "LIGHTING": [
    { step: "Conduit Laying & Junction Box Fixing", weight: 25, status: 'Pending' },
    { step: "Wire Pulling", weight: 25, status: 'Pending' },
    { step: "Switch / Socket Board Fixing", weight: 15, status: 'Pending' },
    { step: "Fixture / Luminaire Fixing", weight: 25, status: 'Pending' },
    { step: "Testing, Lux Level Check & Sign-Off", weight: 10, status: 'Pending' }
  ],
  "DG_SET": [
    { step: "DG Set Delivery & Inspection", weight: 10, status: 'Pending' },
    { step: "Anti-Vibration Mount & Base Plate Fixing", weight: 15, status: 'Pending' },
    { step: "Exhaust Pipe & Silencer Installation", weight: 15, status: 'Pending' },
    { step: "AMF Panel & Control Wiring", weight: 20, status: 'Pending' },
    { step: "LT Bus-Bar / Cable Termination", weight: 15, status: 'Pending' },
    { step: "Fuel Day-Tank & Piping", weight: 10, status: 'Pending' },
    { step: "Load Trial & Commissioning", weight: 15, status: 'Pending' }
  ],
  "UPS_SYSTEM": [
    { step: "UPS / Battery Bank Delivery & Inspection", weight: 10, status: 'Pending' },
    { step: "Equipment Placement & Rack Assembly", weight: 20, status: 'Pending' },
    { step: "Battery Inter-Connection & Charging", weight: 25, status: 'Pending' },
    { step: "Input / Output Cable Termination", weight: 20, status: 'Pending' },
    { step: "Bypass Switch & Control Wiring", weight: 15, status: 'Pending' },
    { step: "Load Test & Backup Test", weight: 10, status: 'Pending' }
  ],
  "BMS_SYSTEM": [
    { step: "BMS Panel & Controller Installation", weight: 20, status: 'Pending' },
    { step: "Field Device (Sensor / Actuator) Fixing", weight: 25, status: 'Pending' },
    { step: "Signal Cable Laying & Termination", weight: 25, status: 'Pending' },
    { step: "Network Configuration & Programming", weight: 20, status: 'Pending' },
    { step: "Point-to-Point Testing & Commissioning", weight: 10, status: 'Pending' }
  ],
  "STREET_POLE": [
    { step: "Pole Receipt & Inspection", weight: 10, status: 'Pending' },
    { step: "Pole Erection & Anchor Bolt Tightening", weight: 30, status: 'Pending' },
    { step: "Bracket & Luminaire Fixing", weight: 25, status: 'Pending' },
    { step: "Underground Cabling & Earthing", weight: 25, status: 'Pending' },
    { step: "Testing & Switching Trial", weight: 10, status: 'Pending' }
  ],

  // ── PHE (PLUMBING & SANITARY) ────────────────────────────────────────────────
  "PHE_PIPE": [
    { step: "Pipe Delivery & Inspection", weight: 5, status: 'Pending' },
    { step: "Marking, Chasing & Support Fixing", weight: 20, status: 'Pending' },
    { step: "Pipe Laying & Alignment", weight: 30, status: 'Pending' },
    { step: "Jointing / Solvent Welding / Threaded Fitting", weight: 20, status: 'Pending' },
    { step: "Hydrostatic Pressure Test (1.5x Working P)", weight: 15, status: 'Pending' },
    { step: "Insulation / Concealing / Clamping", weight: 10, status: 'Pending' }
  ],
  "WATER_SUPPLY": [
    { step: "Cold Water Pipe Laying (CPVC/GI)", weight: 20, status: 'Pending' },
    { step: "Hot Water Pipe Laying (CPVC)", weight: 20, status: 'Pending' },
    { step: "Valve & Fitting Connection", weight: 20, status: 'Pending' },
    { step: "Pressure Test & Leak Check", weight: 20, status: 'Pending' },
    { step: "Sanitary Fixture Connection & Testing", weight: 20, status: 'Pending' }
  ],
  "DRAINAGE": [
    { step: "Drain Pipe Layout Marking", weight: 10, status: 'Pending' },
    { step: "SWR / uPVC Pipe Laying with Slope", weight: 35, status: 'Pending' },
    { step: "Floor Trap / Nahni Trap / Rodding Eye Fixing", weight: 20, status: 'Pending' },
    { step: "Jointing & Water Tightness Test", weight: 20, status: 'Pending' },
    { step: "Vent Stack & Inspection Chamber", weight: 15, status: 'Pending' }
  ],
  "SANITARY_FIXTURE": [
    { step: "Marking & Bracket / Cleat Fixing", weight: 15, status: 'Pending' },
    { step: "WC / Wash Basin / Urinal Fixing", weight: 40, status: 'Pending' },
    { step: "CP Fittings & Accessories Fixing", weight: 20, status: 'Pending' },
    { step: "Water Connection & Leak Test", weight: 15, status: 'Pending' },
    { step: "Final Inspection & Handing Over", weight: 10, status: 'Pending' }
  ],
  "PUMP_ROOM": [
    { step: "Pump Delivery & Pre-Installation Inspection", weight: 15, status: 'Pending' },
    { step: "Pump Erection & Alignment", weight: 20, status: 'Pending' },
    { step: "Header Fabrication & Pipe Fixing", weight: 25, status: 'Pending' },
    { step: "Valve, Strainer & Accessory Fixing", weight: 15, status: 'Pending' },
    { step: "Electrical Panel & Control Cabling Work", weight: 15, status: 'Pending' },
    { step: "Pressure Testing & Final Commissioning", weight: 10, status: 'Pending' }
  ],

  // ── FIRE FIGHTING ────────────────────────────────────────────────────────────
  "FIRE_HYDRANT": [
    { step: "GI / MS Pipe Laying (IS 1239)", weight: 25, status: 'Pending' },
    { step: "Hydrant Valve / Hose Reel Fixing", weight: 25, status: 'Pending' },
    { step: "Pump Set & Jockey Pump Installation", weight: 20, status: 'Pending' },
    { step: "Pressure Gauge & Control Panel", weight: 15, status: 'Pending' },
    { step: "Hydrostatic Test & Fire Authority Approval", weight: 15, status: 'Pending' }
  ],
  "SPRINKLER": [
    { step: "Main / Branch Pipe Laying", weight: 25, status: 'Pending' },
    { step: "Sprinkler Head Fixing", weight: 25, status: 'Pending' },
    { step: "Alarm Check Valve & Wet Alarm Bell", weight: 20, status: 'Pending' },
    { step: "Pump & Control Panel Connection", weight: 15, status: 'Pending' },
    { step: "Flushing, Pressure Test & Commissioning", weight: 15, status: 'Pending' }
  ],
  "FIRE_ALARM": [
    { step: "Conduit / Cable Tray Laying", weight: 20, status: 'Pending' },
    { step: "Signal Cable Pulling & Dressing", weight: 20, status: 'Pending' },
    { step: "Smoke Detector / Heat Detector / MCP Fixing", weight: 25, status: 'Pending' },
    { step: "FACP / Repeater Panel Installation", weight: 15, status: 'Pending' },
    { step: "Loop Programming & Zone Testing", weight: 15, status: 'Pending' },
    { step: "Fire Authority Approval & Documentation", weight: 5, status: 'Pending' }
  ]
};

// ── AUTO-DETECT SEQUENCE BASED ON BOQ DESCRIPTION ─────────────────────────────
function guessSequence(desc) {
  const d = String(desc || '').toLowerCase();

  // ELECTRICAL
  if (d.includes('ht cable') || d.includes('11kv') || d.includes('33kv') || d.includes('high tension')) return WORK_SEQUENCES["HT_CABLE"];
  if (d.includes('lt cable') || d.includes('armoured cable') || d.includes('xlpe') || d.includes('3.5 core')) return WORK_SEQUENCES["LT_CABLE"];
  if (d.includes('cable tray') || d.includes('conduit') || d.includes('trunking') || d.includes('containment')) return WORK_SEQUENCES["CONTAINMENT"];
  if (d.includes('transformer') || d.includes('dtr') || d.includes('kva trans')) return WORK_SEQUENCES["TRANSFORMER"];
  if (d.includes('substation') || d.includes('rmu') || d.includes('vcb') || d.includes('css') || d.includes('hv panel')) return WORK_SEQUENCES["SUBSTATION"];
  if (d.includes('panel') || d.includes('mdb') || d.includes('pmdb') || d.includes('smdb')) return WORK_SEQUENCES["PANEL"];
  if (d.includes('distribution board') || d.includes(' db ') || d.match(/\bdb\b/) || d.includes('mcb') || d.includes('rccb') || d.includes('rcbo')) return WORK_SEQUENCES["DB_INSTALL"];
  if (d.includes('earth') || d.includes('electrode') || d.includes('earth mat') || d.includes('gi flat')) return WORK_SEQUENCES["EARTHING"];
  if (d.includes('light') || d.includes('fixture') || d.includes('luminaire') || d.includes('wiring') || d.includes('switch') || d.includes('socket')) return WORK_SEQUENCES["LIGHTING"];
  if (d.includes('dg set') || d.includes('diesel generator') || d.includes('genset') || d.includes('amf panel')) return WORK_SEQUENCES["DG_SET"];
  if (d.includes('ups') || d.includes('battery bank') || d.includes('inverter')) return WORK_SEQUENCES["UPS_SYSTEM"];
  if (d.includes('bms') || d.includes('building management') || d.includes('ibms')) return WORK_SEQUENCES["BMS_SYSTEM"];
  if (d.includes('pole') || d.includes('street light') || d.includes('outdoor light')) return WORK_SEQUENCES["STREET_POLE"];
  if (d.includes('cable') || d.includes('tray')) return WORK_SEQUENCES["LT_CABLE"];

  // PHE
  if (d.includes('pump') || d.includes('booster') || d.includes('pump room')) return WORK_SEQUENCES["PUMP_ROOM"];
  if (d.includes('water supply') || d.includes('cold water') || d.includes('hot water') || d.includes('hwg')) return WORK_SEQUENCES["WATER_SUPPLY"];
  if (d.includes('sanitary') || d.includes('wc') || d.includes('wash basin') || d.includes('urinal') || d.includes('cp fitting')) return WORK_SEQUENCES["SANITARY_FIXTURE"];
  if (d.includes('drainage') || d.includes('swr pipe') || d.includes('sewer') || d.includes('drain')) return WORK_SEQUENCES["DRAINAGE"];
  if (d.includes('pipe') && (d.includes('upvc') || d.includes('cpvc') || d.includes('gi') || d.includes('hdpe') || d.includes('ms pipe'))) return WORK_SEQUENCES["PHE_PIPE"];

  // FIRE
  if (d.includes('hydrant') || d.includes('hose reel') || d.includes('hose box')) return WORK_SEQUENCES["FIRE_HYDRANT"];
  if (d.includes('sprinkler') || d.includes('wet alarm') || d.includes('deluge')) return WORK_SEQUENCES["SPRINKLER"];
  if (d.includes('fire alarm') || d.includes('detector') || d.includes('mcp') || d.includes('facp')) return WORK_SEQUENCES["FIRE_ALARM"];

  return [];
}

// ── MIGRATE OLD DATA (DISABLED) ──────────────────────────────
/*
(function migrateOldData() {
  // ... migration logic disabled to prevent re-importing old data ...
})();
*/

function readOldDB(name) {
  const f = path.join(__dirname, 'data', name + '.json');
  if (!fs.existsSync(f)) return {};
  try { return JSON.parse(fs.readFileSync(f, 'utf8')); } catch(e) { return {}; }
}

// ── PER-DAY FILE HELPERS ──────────────────────────────────────────────────────
function dayFile(date) { return path.join(DATA_DIR, date + '.json'); }

function readDay(date) {
  const f = dayFile(date);
  if (!fs.existsSync(f)) return { entries: {}, manpower: [], permits: [], photos: [] };
  try { return JSON.parse(fs.readFileSync(f, 'utf8')); } catch(e) {
    return { entries: {}, manpower: [], permits: [], photos: [] };
  }
}

function writeDay(date, data) {
  fs.writeFileSync(dayFile(date), JSON.stringify(data, null, 2), 'utf8');
}

// ── BOQ (shared across days, not date-specific) ───────────────────────────────
function readBOQ()     { return readOldDB('boq'); }
function readBOQData() { return readOldDB('boqdata'); }
function writeBOQ(d)   { fs.writeFileSync(path.join(__dirname,'data','boq.json'), JSON.stringify(d,null,2)); }
function writeBOQData(d) { fs.writeFileSync(path.join(__dirname,'data','boqdata.json'), JSON.stringify(d,null,2)); }

// ── JMR & BILLING HELPERS ─────────────────────────────────────────────────────
function readJMR() { return readOldDB('jmr'); }
function writeJMR(d) { fs.writeFileSync(path.join(__dirname,'data','jmr.json'), JSON.stringify(d,null,2)); }
function readBilling() { return readOldDB('billing'); }
function writeBilling(d) { fs.writeFileSync(path.join(__dirname,'data','billing.json'), JSON.stringify(d,null,2)); }

// ── STATUS HELPERS ────────────────────────────────────────────────────────────
function readStatus() {
  if (!fs.existsSync(STATUS_FILE)) return {};
  try { return JSON.parse(fs.readFileSync(STATUS_FILE,'utf8')); } catch(e) { return {}; }
}

function getDateStatus(date) {
  const db = readStatus();
  return db[date] || { status: 'draft', pendingAt: null, approvedAt: null, finalAt: null, approvedBy: null };
}

function setDateStatus(date, update) {
  const db = readStatus();
  db[date] = { ...(db[date] || { status:'draft', pendingAt:null, approvedAt:null, finalAt:null }), ...update };
  fs.writeFileSync(STATUS_FILE, JSON.stringify(db, null, 2));
  return db[date];
}

// ── IST TIME HELPER ───────────────────────────────────────────────────────────
function getIST() {
  const ist = new Date(Date.now() + (5.5 * 3600 * 1000));
  return {
    date  : ist.toISOString().split('T')[0],
    hour  : ist.getUTCHours(),
    minute: ist.getUTCMinutes(),
    obj   : ist,
    timeStr: ist.toISOString().replace('T',' ').substring(0,16) + ' IST'
  };
}

// ── WHATSAPP QR STORAGE ───────────────────────────────────────────────────────
let latestQR = "";
let waStatus = "waiting";

// ── MIDDLEWARE ────────────────────────────────────────────────────────────────
app.use(cors());
app.use(express.json({ limit: '50mb' }));          // allow large base64 images
app.use('/photos', express.static(PHOTO_BASE));    // serve photos: /photos/DATE/filename
app.use(express.static(__dirname));

// ── WHATSAPP ENDPOINTS ────────────────────────────────────────────────────────
app.get('/api/whatsapp/qr', (req, res) => res.json({ qr: latestQR, status: waStatus }));
app.post('/api/whatsapp/qr', (req, res) => {
    latestQR = req.body.qr;
    waStatus = "qr_ready";
    res.json({ ok: true });
});
app.post('/api/whatsapp/status', (req, res) => {
    waStatus = req.body.status;
    if (waStatus === 'ready') latestQR = "";
    res.json({ ok: true });
});

// ═══════════════════════════════════════════════════════════════════════════════
// HEALTH & STATUS
// ═══════════════════════════════════════════════════════════════════════════════

app.get('/api/health', (req, res) => {
  const ist = getIST();
  res.json({ ok: true, time: ist.timeStr, date: ist.date });
});

// GET /api/status/:date
app.get('/api/status/:date', (req, res) => {
  res.json(getDateStatus(req.params.date));
});

// POST /api/approve/:date  →  Approve the DPR
app.post('/api/approve/:date', async (req, res) => {
  const { date } = req.params;
  const { approvedBy } = req.body;
  const cur = getDateStatus(date);
  if (cur.status === 'final') return res.json({ ok: true, message: 'Already finalized' });

  const st = setDateStatus(date, {
    status    : 'final',
    approvedAt: getIST().timeStr,
    approvedBy: approvedBy || 'Field Officer',
    finalAt   : getIST().timeStr
  });

  // Generate final DOCX on approval
  const fname = await generateAndSaveFinalDOCX(date, 'APPROVED', { 
    officerName: approvedBy || 'Field Officer' 
  });
  console.log(`[APPROVE] DPR ${date} approved by ${approvedBy || 'Field Officer'}`);
  // Upload DOCX to Google Drive async
  if (fname) uploadDocxToDrive(date, path.join(FINAL_DPR_DIR, fname), fname).catch(e => console.error('[DRIVE]', e.message));
  res.json({ ok: true, status: st });
});

// POST /api/finalize/:date  →  Manual finalize
app.post('/api/finalize/:date', async (req, res) => {
  const { date } = req.params;
  const st = setDateStatus(date, {
    status : 'final',
    finalAt: getIST().timeStr
  });
  await generateAndSaveFinalDOCX(date, 'FINAL');
  res.json({ ok: true, status: st });
});

// GET /api/final-dpr/:date  →  Download saved final DOCX
app.get('/api/final-dpr/:date', (req, res) => {
  const { date } = req.params;
  const [yy, mm, dd] = date.split('-');
  const fmt = (yy && mm && dd) ? `${dd}.${mm}.${yy}` : date;
  
  const files = fs.readdirSync(FINAL_DPR_DIR).filter(f => f.startsWith('DPR_' + fmt) || f.startsWith('DPR_' + date));
  if (!files.length) return res.status(404).json({ error: 'No final DPR found for this date' });
  files.sort().reverse(); // latest first
  res.download(path.join(FINAL_DPR_DIR, files[0]));
});

// GET /api/final-dpr-list  →  List all finalized DPRs
app.get('/api/final-dpr-list', (req, res) => {
  try {
    const files = fs.readdirSync(FINAL_DPR_DIR).filter(f => f.endsWith('.docx'));
    res.json(files.sort().reverse());
  } catch(e) { res.json([]); }
});

// ═══════════════════════════════════════════════════════════════════════════════
// DPR ENTRIES (per-day file)
// ═══════════════════════════════════════════════════════════════════════════════

// GET /api/dates
app.get('/api/dates', (req, res) => {
  try {
    const files  = fs.readdirSync(DATA_DIR).filter(f => f.endsWith('.json'));
    const status = readStatus();
    const dates  = files.map(f => {
      const date = f.replace('.json','');
      const day  = readDay(date);
      let count  = 0;
      for (const sec of Object.values(day.entries || {})) count += (sec||[]).length;
      return { date, count, status: (status[date]||{}).status || 'draft' };
    }).sort((a,b) => b.date.localeCompare(a.date));
    res.json(dates);
  } catch(e) { res.json([]); }
});

// GET /api/entries/:date
app.get('/api/entries/:date', (req, res) => {
  const day = readDay(req.params.date);
  res.json(day.entries || {});
});

// DELETE /api/entries/:date
app.delete('/api/entries/:date', (req, res) => {
  const { date } = req.params;
  const day = readDay(date);
  day.entries = {};
  writeDay(date, day);
  res.json({ ok: true });
});

// POST /api/section/:date/:section
app.post('/api/section/:date/:section', (req, res) => {
  const { date, section } = req.params;
  const day = readDay(date);
  if (!day.entries[section]) day.entries[section] = [];
  const sr = day.entries[section].length + 1;
  day.entries[section].push({ ...req.body, sr });
  writeDay(date, day);
  res.json({ ok: true, sr });
});

// PUT /api/section/:date/:section/:idx
app.put('/api/section/:date/:section/:idx', (req, res) => {
  const { date, section, idx } = req.params;
  const day = readDay(date);
  const arr = day.entries[section];
  if (!arr || !arr[idx]) return res.status(404).json({ error: 'Not found' });
  arr[idx] = { ...arr[idx], ...req.body };
  writeDay(date, day);
  res.json({ ok: true });
});

// DELETE /api/section/:date/:section/:idx
app.delete('/api/section/:date/:section/:idx', (req, res) => {
  const { date, section, idx } = req.params;
  const day = readDay(date);
  const arr = day.entries[section];
  if (!arr) return res.status(404).json({ error: 'Not found' });
  arr.splice(Number(idx), 1);
  arr.forEach((e, i) => { e.sr = i + 1; });
  writeDay(date, day);
  res.json({ ok: true });
});

// ═══════════════════════════════════════════════════════════════════════════════
// BOQ MASTER (project-wide, not date-specific)
// ═══════════════════════════════════════════════════════════════════════════════

app.get('/api/boq', (req, res) => res.json(readBOQ()));

app.post('/api/boq', (req, res) => {
  const { building, subHead, srNo, desc, unit, qty, materialStatus, rateSupply, rateInstall, amtSupply, amtInstall, fileName } = req.body;
  if (!srNo || !desc) return res.status(400).json({ error: 'Sr.No and desc required' });
  const db = readBOQ();
  const b = String(building || 'GENERAL').toUpperCase();
  const sh = String(subHead || 'MAIN').toUpperCase();
  const id = `${b}|${sh}|${srNo}`.toUpperCase();
  db[id] = { 
    building: b, subHead: sh, srNo: String(srNo).toUpperCase(), desc,
    unit: (unit || '').toUpperCase(), qty: Number(qty) || 0,
    materialStatus: materialStatus || 'Pending',
    rateSupply: rateSupply || '', rateInstall: rateInstall || '',
    amtSupply: amtSupply || '', amtInstall: amtInstall || '',
    fileName: fileName || 'Manual',
    sequence: (req.body.sequence && req.body.sequence.length) ? req.body.sequence : guessSequence(desc), 
    tools: req.body.tools || [], // [toolName]
    uploadDate: new Date().toLocaleDateString('en-IN'),
    uploadTime: new Date().toLocaleTimeString('en-IN', {hour:'2-digit', minute:'2-digit', hour12:true})
  };
  writeBOQ(db);
  res.json({ ok: true });
});

app.delete('/api/boq', (req, res) => {
  const id = req.query.id;
  if (!id) return res.status(400).json({ error: 'ID required' });
  const db = readBOQ();
  const key = id.toUpperCase();
  if (db[key]) {
    delete db[key];
    writeBOQ(db);
    console.log(`[DELETE] Item ${key} removed.`);
    res.json({ ok: true });
  } else {
    console.log(`[DELETE] Item ${key} NOT FOUND.`);
    res.json({ ok: false, error: 'Not found' });
  }
});

// Clear all BOQ items
app.post('/api/boq/clear-all', (req, res) => {
  writeBOQ({});
  res.json({ ok: true, message: 'All BOQ items cleared' });
});

// ── GET BATCHES ──────────────────────────
app.get('/api/boq/batches', (req, res) => {
  const db = readBOQ();
  const batches = {};
  Object.values(db).forEach(itm => {
    const key = `${itm.section || 'ELECTRICAL'}|${itm.building}|${itm.fileName}`;
    if (!batches[key]) {
      batches[key] = {
        section: itm.section || 'ELECTRICAL',
        building: itm.building,
        fileName: itm.fileName,
        uploadDate: itm.uploadDate,
        uploadTime: itm.uploadTime,
        count: 0
      };
    }
    batches[key].count++;
  });
  res.json(Object.values(batches));
});

// ── DELETE BATCH ──────────────────────────
app.delete('/api/boq/batch', (req, res) => {
  const { fileName, building, section } = req.query;
  if (!fileName || !building || !section) return res.status(400).json({ error: 'Missing params' });
  
  let db = readBOQ();
  const initialCount = Object.keys(db).length;
  
  const newDb = {};
  Object.keys(db).forEach(id => {
    const itm = db[id];
    const itmSec = itm.section || 'ELECTRICAL';
    if (itm.fileName === fileName && itm.building === building && itmSec === section) {
      // skip
    } else {
      newDb[id] = itm;
    }
  });
  
  writeBOQ(newDb);
  const deletedCount = initialCount - Object.keys(newDb).length;
  res.json({ ok: true, deletedCount });
});

// PUT /api/boq/batch (Rename building/section for a batch)
app.put('/api/boq/batch', (req, res) => {
  const { fileName, oldBuilding, oldSection, newBuilding, newSection } = req.body;
  const db = readBOQ();
  let updatedCount = 0;
  Object.values(db).forEach(itm => {
    const itmSec = itm.section || 'ELECTRICAL';
    if (itm.fileName === fileName && itm.building === oldBuilding && itmSec === oldSection) {
      if (newBuilding) itm.building = newBuilding;
      if (newSection) itm.section = newSection;
      updatedCount++;
    }
  });
  writeBOQ(db);
  res.json({ ok: true, updatedCount });
});

app.post('/api/boq/bulk', (req, res) => {
  const db = readBOQ();
  let count = 0;

  if (Array.isArray(req.body)) {
    const fmt = (v) => {
      if (!v || v === '—') return '';
      const num = parseFloat(String(v).replace(/,/g, ''));
      return isNaN(num) ? String(v).trim() : num.toFixed(2);
    };

    req.body.forEach(it => {
      if (!it.srNo || !it.desc) return;
      const b = String(it.building || 'GENERAL').toUpperCase();
      const sh = String(it.subHead || 'MAIN').toUpperCase();
      const id = `${b}|${sh}|${it.srNo}`.toUpperCase();
      db[id] = {
        building: b, subHead: sh, srNo: String(it.srNo).toUpperCase(), desc: String(it.desc),
        unit: String(it.unit || '').toUpperCase(), qty: fmt(it.qty) || 0,
        rcvd: fmt(it.rcvd), spcl: String(it.spcl || ''), keme: String(it.keme || ''),
        materialStatus: String(it.materialStatus || 'Pending'),
        rateSupply: fmt(it.rateSupply), rateInstall: fmt(it.rateInstall),
        amtSupply: fmt(it.amtSupply), amtInstall: fmt(it.amtInstall),
        deliveryDate: String(it.deliveryDate || ''),
        remarks: String(it.remarks || ''),
        fileName: String(it.fileName || 'Bulk'),
        uploadDate: new Date().toLocaleDateString('en-IN'),
        uploadTime: new Date().toLocaleTimeString('en-IN', {hour:'2-digit', minute:'2-digit', hour12:true})
      };
      count++;
    });
  } else if (req.body && req.body.text) {
    const bDefault = String(req.body.building || 'GENERAL').toUpperCase();
    const shDefault = String(req.body.subHead || 'MAIN').toUpperCase();
    const sDefault = String(req.body.section || 'ELECTRICAL').toUpperCase();
    
    for (const line of req.body.text.split('\n')) {
      const t = line.trim(); if (!t) continue;
      let p = t.split('|').map(s => s.trim());
      if (p.length < 4) continue;

      const fmt = (v) => {
        if (!v || v === '—') return '';
        const num = parseFloat(String(v).replace(/,/g, ''));
        return isNaN(num) ? String(v).trim() : num.toFixed(2);
      };

      let b = bDefault, sh = shDefault, nr, desc, unit, qty, rcvd = '', spcl = '', keme = '', status = 'Pending', date = '', remarks = '', rS = '', rI = '', aS = '', aI = '';

      if (p.length >= 9) {
        if (p.length === 10) {
            // 10 Column Status Format: Sr.No | Desc | Unit | Qty | Rcvd | SPCL | KEME | Status | Date | Remark
            nr = String(p[0]).toUpperCase(); desc = p[1]; unit = String(p[2] || '').toUpperCase();
            qty = fmt(p[3]); rcvd = fmt(p[4]); spcl = p[5] || ''; keme = p[6] || '';
            status = p[7] || 'Pending'; date = p[8] || ''; remarks = p[9] || '';
        } else {
            // 9 Column Financial Format: Sr.No | Desc | Unit | Qty | RateS | RateI | AmtS | AmtI | SubHead
            nr = String(p[0]).toUpperCase(); desc = p[1]; unit = String(p[2] || '').toUpperCase();
            qty = fmt(p[3]); rS = fmt(p[4]); rI = fmt(p[5]); aS = fmt(p[6]); aI = fmt(p[7]);
            sh = String(p[8] || shDefault).toUpperCase();
        }
      } else {
        // 8 Column Format: Sr.No | Desc | Unit | Qty | RateS | RateI | AmtS | AmtI
        nr = String(p[0]).toUpperCase(); desc = p[1]; unit = String(p[2] || '').toUpperCase();
        qty = fmt(p[3]); rS = fmt(p[4]); rI = fmt(p[5]); aS = fmt(p[6]); aI = fmt(p[7]);
      }
      const id = `${b}|${sh}|${nr}`.toUpperCase();
      db[id] = {
          section: sDefault || 'ELECTRICAL', building: b, subHead: sh, srNo: nr, desc, unit, qty: qty || 0,
          rcvd, spcl, keme, materialStatus: status,
          rateSupply: rS, rateInstall: rI, amtSupply: aS, amtInstall: aI,
          deliveryDate: date, remarks, fileName: req.body.fileName || 'Pasted',
          sequence: guessSequence(desc),
          tools: [],
          uploadDate: new Date().toLocaleDateString('en-IN'),
          uploadTime: new Date().toLocaleTimeString('en-IN', {hour:'2-digit', minute:'2-digit', hour12:true})
      };
      count++;
    }
  }
  writeBOQ(db);
  res.json({ ok: true, count });
});

// ═══════════════════════════════════════════════════════════════════════════════
// BOQ PROGRESS
// ═══════════════════════════════════════════════════════════════════════════════

app.get('/api/boqdata', (req, res) => res.json(readBOQData()));

app.post('/api/boqdata', (req, res) => {
  const { building, boqNo, qty, date } = req.body;
  if (!boqNo || !qty) return res.status(400).json({ error: 'boqNo and qty required' });
  const db = readBOQData();
  const b = String(building||'GENERAL').toUpperCase();
  const n = String(boqNo).toUpperCase();
  if (!db[b]) db[b] = {};
  if (!db[b][n]) db[b][n] = [];
  db[b][n].push({ qty: Number(qty), date: date || getIST().date });
  writeBOQData(db);
  res.json({ ok: true });
});

app.delete('/api/boqdata/:building/:boqNo/:idx', (req, res) => {
  const { building, boqNo, idx } = req.params;
  const db = readBOQData();
  const arr = db[String(building).toUpperCase()]?.[String(boqNo).toUpperCase()];
  if (!arr) return res.status(404).json({ error: 'Not found' });
  arr.splice(Number(idx), 1);
  writeBOQData(db);
  res.json({ ok: true });
});

// Clear all BOQ progress data
app.post('/api/boqdata/clear-all', (req, res) => {
  writeBOQData({});
  res.json({ ok: true, message: 'All BOQ progress data cleared' });
});

// ═══════════════════════════════════════════════════════════════════════════════
// JMR (Joint Measurement Record)
// ═══════════════════════════════════════════════════════════════════════════════

app.get('/api/jmr', (req, res) => res.json(readJMR()));

app.post('/api/jmr', (req, res) => {
  const db = readJMR();
  const id = req.body.id || `JMR_${Date.now()}`;
  db[id] = { ...req.body, id, createdAt: req.body.createdAt || getIST().timeStr };
  writeJMR(db);
  res.json({ ok: true, id });
});

app.delete('/api/jmr/:id', (req, res) => {
  const db = readJMR();
  if (db[req.params.id]) {
    delete db[req.params.id];
    writeJMR(db);
    res.json({ ok: true });
  } else res.status(404).json({ error: 'Not found' });
});

// ═══════════════════════════════════════════════════════════════════════════════
// BILLING
// ═══════════════════════════════════════════════════════════════════════════════

app.get('/api/billing', (req, res) => res.json(readBilling()));

app.post('/api/billing', (req, res) => {
  const db = readBilling();
  const id = `BILL_${Date.now()}`;
  db[id] = { ...req.body, id, createdAt: getIST().timeStr };
  writeBilling(db);
  res.json({ ok: true, id });
});

// ═══════════════════════════════════════════════════════════════════════════════
// WORK SEQUENCE
// ═══════════════════════════════════════════════════════════════════════════════

app.put('/api/boq/:id/sequence', (req, res) => {
  const db = readBOQ();
  const key = req.params.id.toUpperCase();
  if (db[key]) {
    db[key].sequence = req.body.sequence; // Array of { step, status, weight }
    writeBOQ(db);
    res.json({ ok: true });
  } else res.status(404).json({ error: 'BOQ item not found' });
});

app.get('/api/boq-templates', (req, res) => {
  res.json(WORK_SEQUENCES);
});

// ═══════════════════════════════════════════════════════════════════════════════
// MANPOWER (stored in day file)
// ═══════════════════════════════════════════════════════════════════════════════

app.get('/api/manpower/:date', (req, res) => {
  const day = readDay(req.params.date);
  res.json(day.manpower || []);
});

app.post('/api/manpower/:date', (req, res) => {
  const day = readDay(req.params.date);
  if (!day.manpower) day.manpower = [];
  day.manpower.push(req.body);
  writeDay(req.params.date, day);
  res.json({ ok: true });
});

app.delete('/api/manpower/:date/:idx', (req, res) => {
  const day = readDay(req.params.date);
  if (!day.manpower) return res.status(404).json({ error: 'Not found' });
  day.manpower.splice(Number(req.params.idx), 1);
  writeDay(req.params.date, day);
  res.json({ ok: true });
});

// ═══════════════════════════════════════════════════════════════════════════════
// PERMITS (stored in day file)
// ═══════════════════════════════════════════════════════════════════════════════

app.get('/api/permits/:date', (req, res) => {
  const day = readDay(req.params.date);
  res.json(day.permits || []);
});

app.post('/api/permits/:date', (req, res) => {
  const day = readDay(req.params.date);
  if (!day.permits) day.permits = [];
  day.permits.push(req.body);
  writeDay(req.params.date, day);
  res.json({ ok: true });
});

app.delete('/api/permits/:date/:idx', (req, res) => {
  const day = readDay(req.params.date);
  if (!day.permits) return res.status(404).json({ error: 'Not found' });
  day.permits.splice(Number(req.params.idx), 1);
  writeDay(req.params.date, day);
  res.json({ ok: true });
});

// ═══════════════════════════════════════════════════════════════════════════════
// PHOTOS — File-based storage per day
// ═══════════════════════════════════════════════════════════════════════════════

app.get('/api/photos/:date', (req, res) => {
  const day = readDay(req.params.date);
  res.json(day.photos || []);
});

// DELETE a photo
app.delete('/api/photos/:date/:idx', (req, res) => {
  const { date, idx } = req.params;
  const day = readDay(date);
  if (!day.photos) return res.status(404).json({ error: 'Not found' });
  const photo = day.photos[Number(idx)];
  if (photo && photo.filename) {
    const fpath = path.join(PHOTO_BASE, date, photo.filename);
    if (fs.existsSync(fpath)) fs.unlinkSync(fpath);
  }
  day.photos.splice(Number(idx), 1);
  writeDay(date, day);
  res.json({ ok: true });
});

// EDIT photo caption
app.put('/api/photos/:date/:idx', (req, res) => {
  const { date, idx } = req.params;
  const { caption } = req.body;
  const day = readDay(date);
  if (!day.photos || !day.photos[idx]) return res.status(404).json({ error: 'Not found' });
  day.photos[idx].caption = caption || 'Site photo';
  writeDay(date, day);
  res.json({ ok: true });
});

// POST /api/photo-base64/:date — Accept base64 photo (from web upload or Telegram bot)
app.post('/api/photo-base64/:date', async (req, res) => {
  const { date } = req.params;
  const { filename, base64, caption, source, sender } = req.body;
  if (!base64) return res.status(400).json({ error: 'base64 required' });

  // Save photo file
  const photoDir = path.join(PHOTO_BASE, date);
  if (!fs.existsSync(photoDir)) fs.mkdirSync(photoDir, { recursive: true });

  const safeFilename = filename || `photo_${Date.now()}.jpg`;
  const fpath = path.join(photoDir, safeFilename);
  const imgBuffer = Buffer.from(base64, 'base64');
  fs.writeFileSync(fpath, imgBuffer);

  // Save metadata to day file
  const day = readDay(date);
  if (!day.photos) day.photos = [];
  const photoMeta = {
    filename : safeFilename,
    caption  : caption || 'Site photo',
    source   : source  || 'web',
    sender   : sender  || 'Unknown',
    time     : getIST().timeStr,
    url      : `/photos/${date}/${safeFilename}`,
    driveId  : null
  };
  day.photos.push(photoMeta);
  writeDay(date, day);

  console.log(`[PHOTO] Saved: ${date}/${safeFilename} (${source || 'web'})`);

  // Upload to Google Drive async
  const idx = day.photos.length - 1;
  uploadPhotoToDrive(date, fpath, safeFilename, caption).then(driveId => {
    if (driveId) {
      const d2 = readDay(date);
      if (d2.photos[idx]) { 
        d2.photos[idx].driveId = driveId; 
        writeDay(date, d2); 
      }
      console.log(`[DRIVE] Photo synced: ${safeFilename} → ${driveId}`);
      
      // REMOVE FROM SERVER AFTER DRIVE SYNC (User request)
      try {
        if (fs.existsSync(fpath)) {
          fs.unlinkSync(fpath);
          console.log(`[CLEANUP] Deleted local photo: ${safeFilename}`);
        }
      } catch(err) { console.error('[CLEANUP] Error deleting file:', err.message); }
    }
  }).catch(e => console.error('[DRIVE] Photo upload error:', e.message));

  res.json({ ok: true, filename: safeFilename, url: `/photos/${date}/${safeFilename}` });
});

// POST /api/file-base64/:date — Accept base64 PDF/DOCX
app.post('/api/file-base64/:date', async (req, res) => {
  const { date } = req.params;
  const { filename, base64, mimeType, source, sender } = req.body;
  if (!base64) return res.status(400).json({ error: 'base64 required' });

  const docDir = path.join(DOC_BASE, date);
  if (!fs.existsSync(docDir)) fs.mkdirSync(docDir, { recursive: true });

  const fpath = path.join(docDir, filename);
  fs.writeFileSync(fpath, Buffer.from(base64, 'base64'));

  console.log(`[FILE] Saved: ${date}/${filename} (${source || 'bot'})`);

  // Upload to Google Drive async
  uploadFileToDrive(date, fpath, filename, mimeType).then(driveId => {
    if (driveId) {
      console.log(`[DRIVE] File synced: ${filename} → ${driveId}`);
      // Keep local copy or delete? User might want to keep docs.
    }
  }).catch(e => console.error('[DRIVE] File upload error:', e.message));

  res.json({ ok: true, filename });
});

// ═══════════════════════════════════════════════════════════════════════════════
// GOOGLE DRIVE UPLOAD
// ═══════════════════════════════════════════════════════════════════════════════

const DRIVE_PARENT = process.env.GOOGLE_DRIVE_FOLDER_ID || '1JCccTIFbDbGsOPzDT-ImUJW7DK-tfQtj';

async function getDriveFolder(name, parentId) {
  if (!googleDrive) return null;
  try {
    const q = `name='${name}' and mimeType='application/vnd.google-apps.folder' and '${parentId}' in parents and trashed=false`;
    const r = await googleDrive.files.list({ q, fields: 'files(id,name)', spaces: 'drive' });
    if (r.data.files.length > 0) return r.data.files[0].id;
    // Create
    const f = await googleDrive.files.create({
      requestBody: { name, mimeType: 'application/vnd.google-apps.folder', parents: [parentId] },
      fields: 'id'
    });
    return f.data.id;
  } catch(e) { console.error('[DRIVE] Folder error:', e.message); return null; }
}

async function uploadPhotoToDrive(date, localPath, filename, caption) {
  if (!googleDrive) return null;
  try {
    const dateFolderId = await getDriveFolder(date, DRIVE_PARENT);
    if (!dateFolderId) return null;
    const photoFolderId = await getDriveFolder('Photos', dateFolderId);
    if (!photoFolderId) return null;

    const r = await googleDrive.files.create({
      requestBody: {
        name       : filename,
        parents    : [photoFolderId],
        description: caption || 'DPR Site Photo'
      },
      media: {
        mimeType: 'image/jpeg',
        body    : fs.createReadStream(localPath)
      },
      fields: 'id'
    });
    return r.data.id;
  } catch(e) { console.error('[DRIVE] Photo upload error:', e.message); return null; }
}

async function uploadFileToDrive(date, localPath, filename, mimeType) {
  if (!googleDrive) return null;
  try {
    const dateFolderId = await getDriveFolder(date, DRIVE_PARENT);
    if (!dateFolderId) return null;

    const r = await googleDrive.files.create({
      requestBody: {
        name   : filename,
        parents: [dateFolderId],
        description: `Project Document — ${date} — APU SPCL Bhopal`
      },
      media: {
        mimeType: mimeType || 'application/octet-stream',
        body    : fs.createReadStream(localPath)
      },
      fields: 'id'
    });
    return r.data.id;
  } catch(e) { console.error('[DRIVE] File upload error:', e.message); return null; }
}

async function uploadDocxToDrive(date, localPath, filename) {
  return uploadFileToDrive(date, localPath, filename, 'application/vnd.openxmlformats-officedocument.wordprocessingml.document');
}

// ═══════════════════════════════════════════════════════════════════════════════
// DOCX GENERATION
// ═══════════════════════════════════════════════════════════════════════════════

async function generateAndSaveFinalDOCX(date, label, options = {}) {
  if (!docxLib) { console.warn('[DOCX] Library not available'); return null; }
  try {
    const {
      Document, Paragraph, Table, TableRow, TableCell,
      TextRun, HeadingLevel, AlignmentType, WidthType, Packer
    } = docxLib;

    const day      = readDay(date);
    const allE     = day.entries  || {};
    const manpower = day.manpower || [];
    const permits  = day.permits  || [];
    const status   = getDateStatus(date);
    const ist      = getIST();

    const officerName = options.officerName || status.approvedBy || 'Madan Mohan Tiwari';
    const area        = options.area || 'CSS / OWC / UGT / 2C';

    const safeStr = (v) => {
        if (v === null || v === undefined) return ' ';
        const s = String(v).trim();
        return s === '' ? ' ' : s;
    };

    function makeTable(items, key) {
      const isRemark = key === 'remarks';
      const isTask = key === 'work';
      const isMatReq = key === 'matreq';
      const isPlan = key === 'planning';
      
      if (!items || !items.length) {
        return [new Paragraph({ children: [new TextRun({ text: 'NIL', italics: true, color: '888888', size: 18 })] })];
      }
      
      let header = [];
      if (isRemark) {
        header = ['Sr.', 'Remark / Dependency', 'Category'];
      } else if (isTask) {
        header = ['Sr.', 'BOQ No.', 'Description', 'Assigned', 'Priority', 'Unit', 'Qty', 'Loc'];
      } else if (isMatReq) {
        header = ['Sr.', 'BOQ No.', 'Description', 'Priority', 'Unit', 'Qty', 'Loc'];
      } else if (isPlan) {
        header = ['Sr.', 'BOQ No.', 'Description', 'Priority', 'Exp. Finish', 'Unit', 'Qty', 'Loc'];
      } else {
        header = ['Sr.', 'BOQ No.', 'Description', 'Unit', 'Qty', 'Loc'];
      }

      const hRow = new TableRow({ children: header.map(h => new TableCell({
        children: [new Paragraph({ children: [new TextRun({ text: safeStr(h), bold: true, size: 16, font: 'Arial' })] })],
        shading: { fill: 'FFFFFF', color: 'auto' }
      }))});

      const rows = items.map((e, i) => {
        const fmt = (v) => {
          if (v === null || v === undefined || v === '—' || v === '') return '—';
          const num = parseFloat(v);
          return isNaN(num) ? String(v) : num.toFixed(2);
        };

        let cells = [];
        if (isRemark) {
          cells = [String(i+1), e.desc||e.text||e.remark||'', e.category||'General'];
        } else if (isTask) {
          cells = [String(e.sr||i+1), e.boqNo||'—', e.desc||e.text||'', e.assigned||'—', e.priority||'Normal', e.unit||'—', fmt(e.qty), e.location||e.loc||'—'];
        } else if (isMatReq) {
          cells = [String(e.sr||i+1), e.boqNo||'—', e.desc||e.text||'', e.priority||'Normal', e.unit||'—', fmt(e.qty), e.location||e.loc||'—'];
        } else if (isPlan) {
          cells = [String(e.sr||i+1), e.boqNo||'—', e.desc||e.text||'', e.priority||'Normal', e.expectedDate||'—', e.unit||'—', fmt(e.qty), e.location||e.loc||'—'];
        } else {
          cells = [String(e.sr||i+1), e.boqNo||'—', e.desc||e.text||'', e.unit||'—', fmt(e.qty), e.location||e.loc||'—'];
        }
        return new TableRow({ children: cells.map(txt => new TableCell({
          children: [new Paragraph({ children: [new TextRun({ text: safeStr(txt), size: 16 })] })]
        }))});
      });
      return [new Table({ rows: [hRow, ...rows], width: { size: 100, type: WidthType.PERCENTAGE } })];
    }

    function heading(txt) {
      return new Paragraph({
        heading: HeadingLevel.HEADING_2,
        children: [new TextRun({ text: safeStr(txt), color: '000000', bold: true, size: 22, font: 'Arial' })],
        spacing: { before: 280, after: 100 }
      });
    }

    const SL = {
      work:     "TODAY'S WORK DONE",
      planning: "PLANNING OF TOMORROW'S",
      matrecv:  "MATERIAL RECEIVED",
      matreq:   "MATERIAL REQUIRED",
      remarks:  "ADDITIONAL REMARK / DEPENDENCY IF ANY"
    };

    const labelText = label === 'APPROVED' ? '✅ APPROVED FINAL DPR' :
                      label === 'FINAL'    ? '⚡ AUTO-FINALIZED DPR' :
                                             '📋 DRAFT FINAL DPR';

    const children = [
      new Paragraph({
        heading: HeadingLevel.HEADING_1,
        alignment: AlignmentType.CENTER,
        children: [new TextRun({ text: 'DAILY PROGRESS REPORT (DPR)', bold: true, size: 36, color: '000000' })]
      }),
      new Paragraph({
        alignment: AlignmentType.CENTER,
        children: [new TextRun({ text: 'SPCL — APU Bhopal Project', size: 24, color: '333333' })]
      }),
      new Paragraph({
        alignment: AlignmentType.CENTER,
        spacing: { after: 300 },
        children: [new TextRun({ text: `Date: ${date}   |   Area: ${area}`, size: 22, bold: true })]
      }),
    ];

    for (const [key, label_] of Object.entries(SL)) {
      children.push(heading(label_));
      children.push(...makeTable(allE[key] || [], key));
    }

    // Manpower
    children.push(heading('MANPOWER ON SITE'));
    if (manpower.length) {
      const hRow = new TableRow({ children: ['Vendor / Agency','Supervisor','Skilled','Unskilled','Total'].map(h =>
        new TableCell({ children: [new Paragraph({ children: [new TextRun({ text: safeStr(h), bold: true, size: 18, font: 'Arial' })] })], shading: { fill: 'EFEFEF' } })
      )});
      const mpRows = manpower.map(r => {
        const tot = (Number(r.supervisor)||0)+(Number(r.skilled)||0)+(Number(r.unskilled)||0);
        return new TableRow({ children: [r.vendor||'', r.supervisor||0, r.skilled||0, r.unskilled||0, tot].map(v =>
          new TableCell({ children: [new Paragraph({ children: [new TextRun({ text: safeStr(v), size: 18 })] })] })
        )});
      });
      children.push(new Table({ rows: [hRow, ...mpRows], width: { size: 100, type: WidthType.PERCENTAGE } }));
    } else {
      children.push(new Paragraph({ children: [new TextRun({ text: 'NIL', italics: true, color: '888888' })] }));
    }

    // Permits
    children.push(heading('WORK PERMITS'));
    if (permits.length) {
      const hRow = new TableRow({ children: ['Type','Location','Permit No','Issued By','Status'].map(h =>
        new TableCell({ children: [new Paragraph({ children: [new TextRun({ text: safeStr(h), bold: true, size: 18, font: 'Arial' })] })], shading: { fill: 'EFEFEF' } })
      )});
      const pmRows = permits.map(r => new TableRow({ children: [r.type,r.location,r.number||'—',r.issuer||'—',r.status].map(v =>
        new TableCell({ children: [new Paragraph({ children: [new TextRun({ text: safeStr(v), size: 18 })] })] })
      )}));
      children.push(new Table({ rows: [hRow, ...pmRows], width: { size: 100, type: WidthType.PERCENTAGE } }));
    } else {
      children.push(new Paragraph({ children: [new TextRun({ text: 'NIL', italics: true, color: '888888' })] }));
    }

    // Signature
    children.push(
      new Paragraph({ spacing: { before: 600 }, children: [new TextRun({ text: ' ' })] }),
      new Paragraph({ children: [new TextRun({ text: safeStr(officerName), size: 24, bold: true })] })
    );

    const doc    = new Document({ sections: [{ children }] });
    const buffer = await Packer.toBuffer(doc);
    
    // Format date as DD.MM.YYYY 
    const [yy, mm, dd] = date.split('-');
    const formattedDate = (yy && mm && dd) ? `${dd}.${mm}.${yy}` : date;
    
    let fLabel = label;
    if (label === 'DRAFT_FINAL') fLabel = 'DRAFT';
    
    const fname  = `DPR_${formattedDate}_${fLabel}.docx`;
    const fpath  = path.join(FINAL_DPR_DIR, fname);
    fs.writeFileSync(fpath, buffer);
    console.log(`[DOCX] Saved: ${fname}`);
    return fname;
  } catch(e) {
    console.error('[DOCX ERROR]', e.message);
    return null;
  }
}

// GET /api/docx/:date  →  On-demand download
app.get('/api/docx/:date', async (req, res) => {
  if (!docxLib) return res.status(500).json({ error: 'docx library not installed' });
  const { date } = req.params;
  const { name, area } = req.query;

  const fname = await generateAndSaveFinalDOCX(date, 'ON_DEMAND', { 
    officerName: name, 
    area: area 
  });
  
  if (!fname) return res.status(500).json({ error: 'Failed to generate DOCX' });
  const fpath = path.join(FINAL_DPR_DIR, fname);
  res.download(fpath, `DPR_${date}.docx`);
});

// ═══════════════════════════════════════════════════════════════════════════════
// ⏰ AUTO-FINALIZATION SCHEDULER (IST)
// Cron expressions run in server local time — we check IST explicitly
// ═══════════════════════════════════════════════════════════════════════════════

let schedulerLog = [];

function logScheduler(msg) {
  const t = getIST().timeStr;
  const entry = `[${t}] ${msg}`;
  console.log(entry);
  schedulerLog.unshift(entry);
  if (schedulerLog.length > 50) schedulerLog.pop();
}

// Run every minute
cron.schedule('* * * * *', async () => {
  const ist = getIST();
  const { date, hour, minute } = ist;
  const dayStatus = getDateStatus(date);

  // ── 7:00 PM IST → Set Pending Approval ──────────────────────────────────
  if (hour === 19 && minute === 0) {
    if (dayStatus.status === 'draft') {
      setDateStatus(date, { status: 'pending_approval', pendingAt: ist.timeStr });
      await generateAndSaveFinalDOCX(date, 'DRAFT_FINAL');
      logScheduler(`🔔 DPR ${date} → PENDING APPROVAL (7:00 PM IST)`);
    }
  }

  // ── 7:10 PM IST → Auto-Finalize if No Approval ──────────────────────────
  if (hour === 19 && minute === 10) {
    if (dayStatus.status === 'pending_approval') {
      setDateStatus(date, { status: 'final', finalAt: ist.timeStr, approvedBy: 'AUTO-FINALIZED' });
      const fname = await generateAndSaveFinalDOCX(date, 'FINAL');
      logScheduler(`⚡ DPR ${date} → AUTO-FINALIZED (7:10 PM IST — No approval received)`);
      // Upload to Google Drive
      if (fname) uploadDocxToDrive(date, path.join(FINAL_DPR_DIR, fname), fname).catch(()=>{});
    }
  }
});

// GET /api/scheduler-log  →  View scheduler activity
app.get('/api/scheduler-log', (req, res) => res.json(schedulerLog));

// ═══════════════════════════════════════════════════════════════════════════════
// START
// ═══════════════════════════════════════════════════════════════════════════════
// ── BULK SYNC ENDPOINTS ───────────────────────────────────────────────────────────
// Get all daily data (for syncing)
app.get('/api/all-data', (req, res) => {
  const all = {};
  if (fs.existsSync(DATA_DIR)) {
    fs.readdirSync(DATA_DIR).filter(f => f.endsWith('.json')).forEach(f => {
      const d = f.split('.')[0];
      all[d] = JSON.parse(fs.readFileSync(path.join(DATA_DIR, f), 'utf8'));
    });
  }
  const boqPath = path.join(__dirname, 'data', 'boq.json');
  const boq = fs.existsSync(boqPath) ? JSON.parse(fs.readFileSync(boqPath, 'utf8')) : {};
  res.json({ days: all, boq: boq });
});

// Overwrite all data (used by local sync)
app.post('/api/sync-all', (req, res) => {
  const { days, boq } = req.body;
  if (days) {
    Object.entries(days).forEach(([d, data]) => {
      fs.writeFileSync(path.join(DATA_DIR, `${d}.json`), JSON.stringify(data, null, 2));
    });
  }
  if (boq) {
    fs.writeFileSync(path.join(__dirname, 'data', 'boq.json'), JSON.stringify(boq, null, 2));
  }
  res.json({ success: true, count: Object.keys(days || {}).length });
});

// GET /api/daily-summary/:date — Comparison for 5:50 PM shift report
app.get('/api/daily-summary/:date', (req, res) => {
  const date = req.params.date;
  const day = readDay(date);
  const yestDate = new Date(new Date(date).getTime() - 86400000).toISOString().split('T')[0];
  const yest = readDay(yestDate);
  
  // Shift Window: 9:00 AM to 5:45 PM
  const startTime = '09:00';
  const endTime = '17:45';

  const filterShift = (items) => (items || []).filter(e => {
    if (!e.time) return true; // Include if no time (manual entry)
    return e.time >= startTime && e.time <= endTime;
  });

  const shiftPlanning = filterShift(yest.entries?.planning);
  const shiftWork = filterShift(day.entries?.work);
  
  const targets = shiftPlanning.map(e => `• ${e.desc} (${e.qty} ${e.unit || ''})`).join('\n') || 'None';
  const achieved = shiftWork.map(e => `• ${e.desc} (${e.qty} ${e.unit || ''})`).join('\n') || 'None';
  
  const totalPlanned = shiftPlanning.reduce((s, e) => s + (parseFloat(e.qty) || 0), 0);
  const totalAchieved = shiftWork.reduce((s, e) => s + (parseFloat(e.qty) || 0), 0);
  
  let variance = 0;
  if (totalPlanned > 0) variance = Math.round((totalAchieved / totalPlanned) * 100);
  else if (totalAchieved > 0) variance = 100;

  const totalMP = (day.manpower || []).reduce((s, r) => s + (Number(r.supervisor) || 0) + (Number(r.skilled) || 0) + (Number(r.unskilled) || 0), 0);

  res.json({
    targets,
    achieved,
    variance,
    photoCount: (day.photos || []).length,
    manpowerTotal: totalMP,
    window: "09:00 AM - 05:45 PM"
  });
});

// ════════════════════════════════════════════════════════════════════════════
// CAD DXF PARSER v2 — ENHANCED QUANTITY TAKE-OFF ENGINE
// Handles: INSERT, LINE, LWPOLYLINE, POLYLINE+VERTEX, ARC, SPLINE, TEXT, MTEXT
// Scans ALL sections to handle paper space, xrefs, and nested blocks
// ════════════════════════════════════════════════════════════════════════════

function parseDXFContent(dxfText) {
  // Detect binary DXF (not supported)
  if (dxfText.startsWith('AutoCAD Binary DXF')) {
    throw new Error('Binary DXF not supported. In AutoCAD: SAVEAS → DXF → select "ASCII" format.');
  }

  const rawLines = dxfText.replace(/\r\n/g,'\n').replace(/\r/g,'\n').split('\n');
  const results = {
    insertCounts: {},   // blockName -> { count, layer, positions[] }
    lineLengths:  {},   // layer -> total length (raw units)
    textEntities: [],   // { text, layer }
    rawBlocks:    [],   // ALL block names found (for debug)
    rawLayers:    [],   // ALL layers found (for debug)
    entityTypes:  {},   // entity type -> count (for debug)
  };

  const getV  = (i) => (rawLines[i] || '').trim();
  const num   = (v) => parseFloat(v) || 0;
  const dist2 = (x1,y1,x2,y2) => Math.sqrt((x2-x1)**2+(y2-y1)**2);

  let i = 0;
  let currentEntity = null;
  let polyVerts = [];   // for POLYLINE/VERTEX sequences
  let inPolyline = false;

  const flushEntity = () => {
    if (!currentEntity) return;
    const ent = currentEntity;
    const layer = (ent.layer || '0').toUpperCase().trim();

    // Track entity types for debug
    results.entityTypes[ent.type] = (results.entityTypes[ent.type] || 0) + 1;

    // Track all layers
    if (layer && !results.rawLayers.includes(layer)) results.rawLayers.push(layer);

    if (ent.type === 'INSERT') {
      const bn = (ent.data.blockName || 'UNKNOWN').toUpperCase().trim();
      // Skip AutoCAD internal blocks (start with * or $)
      if (!bn.startsWith('*') && !bn.startsWith('$') && !bn.startsWith('_')) {
        if (!results.insertCounts[bn]) results.insertCounts[bn] = { count:0, layer, positions:[] };
        results.insertCounts[bn].count++;
        results.insertCounts[bn].positions.push({ x:ent.data.x0||0, y:ent.data.y0||0 });
        if (!results.rawBlocks.includes(bn)) results.rawBlocks.push(bn);
      }
    }
    else if (ent.type === 'LINE') {
      const len = dist2(ent.data.x0||0, ent.data.y0||0, ent.data.x1||0, ent.data.y1||0);
      if (len > 0) {
        if (!results.lineLengths[layer]) results.lineLengths[layer] = 0;
        results.lineLengths[layer] += len;
      }
    }
    else if (ent.type === 'LWPOLYLINE') {
      const verts = ent.vertices || [];
      let len = 0;
      for (let j=1;j<verts.length;j++) len += dist2(verts[j-1].x,verts[j-1].y,verts[j].x,verts[j].y);
      if (len > 0) {
        if (!results.lineLengths[layer]) results.lineLengths[layer] = 0;
        results.lineLengths[layer] += len;
      }
    }
    else if (ent.type === 'POLYLINE' && polyVerts.length > 1) {
      // Old-style POLYLINE — vertices collected separately
      let len = 0;
      for (let j=1;j<polyVerts.length;j++) len += dist2(polyVerts[j-1].x,polyVerts[j-1].y,polyVerts[j].x,polyVerts[j].y);
      if (len > 0) {
        if (!results.lineLengths[layer]) results.lineLengths[layer] = 0;
        results.lineLengths[layer] += len;
      }
      polyVerts = [];
    }
    else if (ent.type === 'ARC') {
      // ARC: radius * angle_radians = arc length
      const r     = ent.data.radius || 0;
      const start = ((ent.data.startAngle || 0) * Math.PI) / 180;
      const end   = ((ent.data.endAngle   || 0) * Math.PI) / 180;
      let   angle = end - start;
      if (angle < 0) angle += 2 * Math.PI;
      const len = r * Math.abs(angle);
      if (len > 0) {
        if (!results.lineLengths[layer]) results.lineLengths[layer] = 0;
        results.lineLengths[layer] += len;
      }
    }
    else if (ent.type === 'SPLINE') {
      // Approximate spline length from control points
      const pts = ent.vertices || [];
      let len = 0;
      for (let j=1;j<pts.length;j++) len += dist2(pts[j-1].x,pts[j-1].y,pts[j].x,pts[j].y);
      if (len > 0) {
        if (!results.lineLengths[layer]) results.lineLengths[layer] = 0;
        results.lineLengths[layer] += len;
      }
    }
    else if (ent.type === 'TEXT' || ent.type === 'MTEXT' || ent.type === 'ATTRIB') {
      if (ent.data.text) results.textEntities.push({ text: ent.data.text, layer });
    }
  };

  // Main parse loop — scan ENTIRE file (all sections) to catch all entities
  while (i < rawLines.length - 1) {
    const code  = parseInt(getV(i));
    const value = getV(i + 1);

    if (isNaN(code)) { i++; continue; }

    if (code === 0) {
      // Flush previous entity
      if (currentEntity && currentEntity.type === 'VERTEX' && inPolyline) {
        // Collect VERTEX for POLYLINE
        polyVerts.push({ x: currentEntity.data.x0||0, y: currentEntity.data.y0||0 });
      } else {
        flushEntity();
      }

      if (value === 'SEQEND') { inPolyline = false; currentEntity = null; }
      else {
        if (value === 'POLYLINE') { inPolyline = true; polyVerts = []; }
        currentEntity = { type: value, layer: '0', data: {}, vertices: [] };
      }
    } else if (currentEntity) {
      if (code === 8)   currentEntity.layer = value;
      // Block name (INSERT group 2)
      if (code === 2 && currentEntity.type === 'INSERT')  currentEntity.data.blockName = value;
      // Coordinates
      if (code === 10)  currentEntity.data.x0 = num(value);
      if (code === 20)  currentEntity.data.y0 = num(value);
      if (code === 11)  currentEntity.data.x1 = num(value);
      if (code === 21)  currentEntity.data.y1 = num(value);
      // ARC geometry
      if (code === 40 && currentEntity.type === 'ARC') currentEntity.data.radius = num(value);
      if (code === 50)  currentEntity.data.startAngle = num(value);
      if (code === 51)  currentEntity.data.endAngle   = num(value);
      // Text content
      if (code === 1)   currentEntity.data.text = value;
      if (code === 3)   currentEntity.data.text = (currentEntity.data.text||'') + value;
      // LWPOLYLINE vertices
      if (currentEntity.type === 'LWPOLYLINE') {
        if (code === 10) currentEntity.vertices.push({ x: num(value), y: 0 });
        if (code === 20 && currentEntity.vertices.length > 0)
          currentEntity.vertices[currentEntity.vertices.length-1].y = num(value);
      }
      // SPLINE control points
      if (currentEntity.type === 'SPLINE') {
        if (code === 10) currentEntity.vertices.push({ x: num(value), y: 0 });
        if (code === 20 && currentEntity.vertices.length > 0)
          currentEntity.vertices[currentEntity.vertices.length-1].y = num(value);
      }
    }
    i += 2;
  }
  flushEntity();

  return results;
}

// ── MEP CATEGORY MAPPER — covers Indian electrical/PHE naming conventions ────
function categorizeMEP(name, layer) {
  const n = (name + ' ' + layer).toLowerCase();
  // Electrical
  if (/\bdb\b|dist[\. ]?board|distribution|panel|mdb|pmdb|smdb|amf|apfc|vcb|acb|rmu|acdb|lt[\.\-_ ]panel/.test(n)) return 'ELECTRICAL';
  if (/mcb|rccb|rcbo|elcb|mccb|isolator|breaker|fuse|hrc|switch[\-_ ]fuse/.test(n)) return 'ELECTRICAL';
  if (/cable|wire|cond|tray|ht[\-_ ]|lt[\-_ ]|xlpe|armour|swa|pvc[\-_ ]wire|bus[\-_ ]|busd/.test(n)) return 'ELECTRICAL';
  if (/light|fixture|lum|led|tube|fl[\-_ ]|cfl|down[\-_ ]?light|batten|flood|street[\-_ ]light/.test(n)) return 'ELECTRICAL';
  if (/earth|earthing|electrode|lightning|la[\-_ ]|strip|gis|gif|earth[\-_ ]wire/.test(n)) return 'ELECTRICAL';
  if (/transformer|dtr|trafo|33kv|11kv|415v|lv|hv|ht[\-_ ]panel/.test(n)) return 'ELECTRICAL';
  if (/\bdg\b|generator|genset|alternator|ats|amf|ups|inverter|battery|smps/.test(n)) return 'ELECTRICAL';
  if (/socket|outlet|plug|fan[\-_ ]|exhaust|ceiling[\-_ ]fan|ac[\-_ ]|fcu|ahu|dvm|vrf/.test(n)) return 'ELECTRICAL';
  if (/cctv|camera|access|card|biometric|intercom|pa[\-_ ]|public[\-_ ]address/.test(n)) return 'ELECTRICAL';
  if (/data|lan|cat6|network|wifi|telecom|telephone/.test(n)) return 'ELECTRICAL';
  // PHE / Plumbing
  if (/pump|booster|submersible|sewage[\-_ ]pump/.test(n)) return 'PHE';
  if (/valve|vlv|ball[\-_ ]|gate[\-_ ]|check[\-_ ]|nrv|prv|bfp|arr/.test(n)) return 'PHE';
  if (/pipe|upvc|cpvc|hdpe|gi[\-_ ]pipe|ms[\-_ ]pipe|elbow|tee|reducer|flange|coupling/.test(n)) return 'PHE';
  if (/water[\-_ ]supply|wss|cwt|owt|ohwt|ugwt|tank|cistern|cold[\-_ ]water/.test(n)) return 'PHE';
  if (/drain|sewer|swg|swr|storm|rain|sanitary|gully|manhole/.test(n)) return 'PHE';
  if (/wc|basin|urinal|sink|tap|faucet|shower|flush|bidet|health[\-_ ]faucet/.test(n)) return 'PHE';
  // Fire Fighting
  if (/sprink|spr[\-_ ]|upright|pendent|sidewall|concealed/.test(n)) return 'FIRE';
  if (/hydrant|hyd[\-_ ]|hose[\-_ ]|hsr|hr[\-_ ]|bsv|landing[\-_ ]|wet[\-_ ]riser/.test(n)) return 'FIRE';
  if (/detector|smoke|heat|mcp|call[\-_ ]point|alarm|hooter|siren|facp|fap|vsd[\-_ ]panel/.test(n)) return 'FIRE';
  if (/deluge|foam|co2|suppression|clean[\-_ ]agent|fire[\-_ ]pump/.test(n)) return 'FIRE';
  if (/fire[\-_ ]line|fire[\-_ ]main|ms[\-_ ]gi|fi[\-_ ]pipe/.test(n)) return 'FIRE';
  return 'GENERAL';
}

// ── DXF QTO ENDPOINT v2 ───────────────────────────────────────────────────────
app.post('/api/cad-parse', (req, res) => {
  try {
    const { dxfContent, fileName, drawingScale } = req.body;
    if (!dxfContent) return res.status(400).json({ error: 'No DXF content provided' });

    // Detect if it's actually a DWG file uploaded as DXF
    if (dxfContent.startsWith('AC10') || dxfContent.startsWith('AC10') || /^AC\d{4}/.test(dxfContent.substring(0,6))) {
      return res.status(400).json({ error: 'This appears to be a DWG (binary) file. Please open in AutoCAD and use SAVEAS → DXF (ASCII) format.' });
    }

    const scale  = parseFloat(drawingScale) || 1.0;
    const parsed = parseDXFContent(dxfContent);

    const qtoItems = [];
    let srNo = 1;

    // Equipment from INSERT blocks
    Object.entries(parsed.insertCounts)
      .sort((a,b) => b[1].count - a[1].count)
      .forEach(([blockName, info]) => {
        if (!info.count) return;
        const category = categorizeMEP(blockName, info.layer);
        qtoItems.push({
          srNo: srNo++, type:'EQUIPMENT', category, blockName,
          layer: info.layer, description: blockNameToDesc(blockName),
          unit:'Nos.', qty: info.count,
          remarks: `Block: ${blockName} | Layer: ${info.layer}`
        });
      });

    // Cable/Pipe lengths - convert raw units to meters
    Object.entries(parsed.lineLengths)
      .sort((a,b) => b[1]-a[1])
      .forEach(([layer, lenUnits]) => {
        if (lenUnits < 1) return;
        // Auto-scale: if units look like mm (>10000), divide by 1000; else use scale
        const lenMm = lenUnits * scale;
        const lenM  = parseFloat((lenMm / 1000).toFixed(2));
        const category = categorizeMEP('', layer);
        qtoItems.push({
          srNo: srNo++, type:'LENGTH', category, blockName:'', layer,
          description: layerToDesc(layer), unit:'Rm.', qty: lenM > 0 ? lenM : parseFloat(lenUnits.toFixed(2)),
          remarks: `Layer: ${layer} | Raw: ${lenUnits.toFixed(0)} units`
        });
      });

    const summary = {
      totalBlocks:    Object.keys(parsed.insertCounts).length,
      totalEquipment: Object.values(parsed.insertCounts).reduce((a,v)=>a+v.count,0),
      totalLayers:    Object.keys(parsed.lineLengths).length,
      totalLength:    Object.values(parsed.lineLengths).reduce((a,v)=>a+v,0),
      textCount:      parsed.textEntities.length,
      entityTypes:    parsed.entityTypes,
      rawBlocks:      parsed.rawBlocks.slice(0,50),   // first 50 for debug
      rawLayers:      parsed.rawLayers.slice(0,50),   // first 50 for debug
      fileName, parsedAt: getIST().timeStr
    };

    console.log(`[CAD-QTO] "${fileName}": ${summary.totalEquipment} equipment, ${Object.keys(parsed.entityTypes).join(',')} entity types found`);
    res.json({ ok:true, qtoItems, summary });

  } catch(e) {
    console.error('[CAD-QTO] Error:', e.message);
    res.status(500).json({ error: e.message });
  }
});

function blockNameToDesc(blockName) {
  const n = blockName.toUpperCase();
  // Electrical
  if (/\bDB\b|DIST[\.\-_]B|DISTB/.test(n))           return 'Distribution Board (DB)';
  if (/MCB|RCCB|RCBO|ELCB|MCCB/.test(n))              return 'MCB / RCCB (Circuit Breaker)';
  if (/PANEL|MDB|PMDB|SMDB|LT[\-_ ]P/.test(n))        return 'Main Distribution Panel / MDB';
  if (/TRANSFORMER|DTR|TRAFO/.test(n))                 return 'Distribution Transformer (DTR)';
  if (/LIGHT|LED|LUM|FIXTURE|BATTEN|FL|TUBE/.test(n)) return 'Light Fixture / Luminaire';
  if (/SOCKET|OUTLET|PLUG/.test(n))                    return 'Socket Outlet (13A/16A)';
  if (/\bFAN\b|CEILING[\-_ ]FAN|EXHAUST/.test(n))     return 'Ceiling / Exhaust Fan';
  if (/\bAC\b|FCU|AHU|VRF|DVM/.test(n))               return 'AC / FCU / AHU Unit';
  if (/EARTH|ELECTRODE|LA[\-_ ]/.test(n))              return 'Earthing Electrode / LA Rod';
  if (/SWITCH|SW[\-_ ]/.test(n))                       return 'Switch / Control Gear';
  if (/\bUPS\b|INVERTER|BATTERY/.test(n))              return 'UPS / Inverter / Battery Bank';
  if (/\bDG\b|GENERATOR|GENSET/.test(n))               return 'DG Set / Generator';
  if (/CCTV|CAMERA/.test(n))                           return 'CCTV Camera';
  // PHE
  if (/PUMP/.test(n))                                  return 'Pump Unit';
  if (/VALVE|VLV|BALL|GATE/.test(n))                   return 'Valve (Ball / Gate / NRV)';
  if (/ELBOW|ELB/.test(n))                             return 'Pipe Elbow / Bend';
  if (/\bTEE\b/.test(n))                               return 'Pipe Tee Junction';
  if (/FLANGE|FLG/.test(n))                            return 'Pipe Flange';
  if (/TANK|CISTERN/.test(n))                          return 'Water Storage Tank';
  if (/\bWC\b|CLOSET/.test(n))                         return 'WC / Water Closet';
  if (/BASIN|WASH/.test(n))                            return 'Wash Basin / Sink';
  if (/URINAL/.test(n))                                return 'Urinal Fixture';
  // Fire
  if (/DETECTOR|SMOKE|HEAT/.test(n))                   return 'Smoke / Heat Detector';
  if (/MCP|CALL[\-_ ]POINT/.test(n))                   return 'Manual Call Point (MCP)';
  if (/HYDRANT|HYD/.test(n))                           return 'Fire Hydrant Valve';
  if (/SPRINK|SPR/.test(n))                            return 'Sprinkler Head';
  if (/HOSE|HR[\-_ ]/.test(n))                         return 'Hose Reel / Hose Box';
  if (/HOOTER|SIREN|ALARM[\-_ ]B/.test(n))             return 'Fire Alarm Hooter / Siren';
  return blockName;   // return raw name if no match — user will see exact block name
}

function layerToDesc(layer) {
  const l = layer.toUpperCase();
  if (/HT|11KV|33KV|EHV/.test(l))                     return 'HT Cable (11/33kV) Supply & Laying';
  if (/CABLE|CBL|WIRING|LT[\-_ ]/.test(l))             return 'LT Cable / Wiring Supply & Laying';
  if (/CONDUIT|COND/.test(l))                           return 'Conduit Supply & Laying';
  if (/TRAY|CT[\-_ ]/.test(l))                          return 'Cable Tray Supply & Fixing';
  if (/EARTH|GIF|STRIP/.test(l))                        return 'GI Flat / Earthing Strip Laying';
  if (/BUS[\-_ ]|BUSBAR|BUSDUCT/.test(l))               return 'Busbar / LT Bus Duct';
  if (/WATER|WSS|CW[\-_ ]|CWLINE/.test(l))              return 'Water Supply Pipe Laying';
  if (/DRAIN|SWR|STORM|SEWER/.test(l))                  return 'Drainage / SWR Pipe Laying';
  if (/FIRE[\-_ ]|FMAIN|SPRINK[\-_ ]/.test(l))          return 'Fire Fighting Pipe (GI/MS) Laying';
  if (/GI[\-_ ]PIPE|MSPIPE|HOTWATER/.test(l))           return 'GI / MS Pipe Laying';
  if (/UPVC|CPVC|PPR|HDPE/.test(l))                     return 'Plastic Pipe (uPVC/CPVC/PPR) Laying';
  return `Line / Pipe on Layer: ${layer}`;
}

// ── END CAD QTO ──────────────────────────────────────────────────────────────

// ── DWG DIRECT UPLOAD — Auto-convert via AutoCAD accoreconsole.exe ──────────
const { exec } = require('child_process');
const TEMP_DIR = path.join(__dirname, 'data', 'temp');
if (!fs.existsSync(TEMP_DIR)) fs.mkdirSync(TEMP_DIR, { recursive: true });

// Search for accoreconsole.exe across common AutoCAD install paths
function findAccoreConsole() {
  const years = ['2018','2019','2020','2021','2022','2023','2024','2016','2017'];
  const bases  = ['C:\\Program Files\\Autodesk', 'C:\\Program Files (x86)\\Autodesk'];
  for (const base of bases) {
    for (const yr of years) {
      const p = path.join(base, `AutoCAD ${yr}`, 'accoreconsole.exe');
      if (fs.existsSync(p)) return p;
    }
  }
  return null;
}

app.post('/api/dwg-convert', async (req, res) => {
  try {
    const { dwgBase64, fileName, drawingScale } = req.body;
    if (!dwgBase64) return res.status(400).json({ error: 'No DWG content provided' });

    const accore = findAccoreConsole();
    if (!accore) {
      return res.status(400).json({
        error: 'AutoCAD not found on this machine.',
        instruction: 'Open your .DWG in AutoCAD → type SAVEAS → select DXF format → upload the .DXF file instead.'
      });
    }

    const ts      = Date.now();
    const dwgPath = path.join(TEMP_DIR, `input_${ts}.dwg`);
    const dxfPath = path.join(TEMP_DIR, `output_${ts}.dxf`);
    const scrPath = path.join(TEMP_DIR, `conv_${ts}.scr`);

    // Write DWG binary from base64
    fs.writeFileSync(dwgPath, Buffer.from(dwgBase64, 'base64'));

    // Write AutoCAD Script
    const scrContent = `SAVEAS\nDXF\nV\n2013\n16\n${dxfPath}\nQUIT\nY\n`;
    fs.writeFileSync(scrPath, scrContent);

    console.log(`[DWG-CONV] Converting "${fileName}" using: ${accore}`);

    // Run accoreconsole with timeout 45s
    await new Promise((resolve, reject) => {
      const cmd = `"${accore}" /i "${dwgPath}" /s "${scrPath}"`;
      exec(cmd, { timeout: 45000 }, (err, stdout, stderr) => {
        if (fs.existsSync(dxfPath)) return resolve(); // DXF created = success
        reject(new Error('Conversion failed: ' + (err?.message || stderr || 'No output DXF created')));
      });
    });

    if (!fs.existsSync(dxfPath)) {
      return res.status(500).json({ error: 'DXF not created after conversion. Check AutoCAD installation.' });
    }

    // Parse the converted DXF
    const dxfContent = fs.readFileSync(dxfPath, 'utf8');
    const scale      = parseFloat(drawingScale) || 1.0;
    const parsed     = parseDXFContent(dxfContent);

    const qtoItems = [];
    let srNo = 1;
    Object.entries(parsed.insertCounts).sort((a,b)=>b[1].count-a[1].count).forEach(([bn, info]) => {
      if (!info.count) return;
      qtoItems.push({ srNo:srNo++, type:'EQUIPMENT', category:categorizeMEP(bn,info.layer),
        blockName:bn, layer:info.layer, description:blockNameToDesc(bn),
        unit:'Nos.', qty:info.count, remarks:`Block: ${bn} | Layer: ${info.layer}` });
    });
    Object.entries(parsed.lineLengths).sort((a,b)=>b[1]-a[1]).forEach(([layer,lenU]) => {
      if (lenU < 1) return;
      const lenM = parseFloat(((lenU*scale)/1000).toFixed(2));
      qtoItems.push({ srNo:srNo++, type:'LENGTH', category:categorizeMEP('',layer),
        blockName:'', layer, description:layerToDesc(layer),
        unit:'Rm.', qty:lenM, remarks:`Layer: ${layer} | Raw: ${lenU.toFixed(0)}` });
    });

    // Cleanup temp files
    [dwgPath, scrPath, dxfPath].forEach(f => { try { fs.unlinkSync(f); } catch(e){} });

    const summary = {
      totalBlocks:    Object.keys(parsed.insertCounts).length,
      totalEquipment: Object.values(parsed.insertCounts).reduce((a,v)=>a+v.count,0),
      totalLayers:    Object.keys(parsed.lineLengths).length,
      textCount:      parsed.textEntities.length,
      fileName, parsedAt: getIST().timeStr, convertedFrom: 'DWG via AutoCAD'
    };
    console.log(`[DWG-CONV] Done: ${summary.totalEquipment} items, ${qtoItems.length} QTO rows`);
    res.json({ ok:true, qtoItems, summary });

  } catch(e) {
    console.error('[DWG-CONV] Error:', e.message);
    res.status(500).json({ error: e.message });
  }
});
// ── END DWG CONVERT ──────────────────────────────────────────────────────────

// ── TEST EXCEL EXPORT ────────────────────────────────────────────────────────
app.get('/api/test-excel', async (req, res) => {
  try {
    const ExcelJS = require('exceljs');
    const wb = new ExcelJS.Workbook();
    const ws = wb.addWorksheet('Test Sheet');
    ws.addRow(['This is a test from the server!']);
    ws.getCell('A1').font = { bold: true, color: { argb: 'FFFF0000' } };
    const buf = await wb.xlsx.writeBuffer();
    res.setHeader('Content-Type', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
    res.setHeader('Content-Disposition', 'attachment; filename="test_server.xlsx"');
    res.send(Buffer.from(buf));
  } catch (err) {
    res.status(500).json({ error: err.message });
  }
});
// ─────────────────────────────────────────────────────────────────────────────

app.get('/api/export/sequence', async (req, res) => {
  try {
    const ExcelJS = require('exceljs');
    const db = readBOQ();
    const items = Object.values(db || {});
    if (!items.length) return res.status(404).send('No BOQ data to export');

    const wb = new ExcelJS.Workbook();
    wb.creator = 'APU DPR System';
    wb.created = new Date();
    const ws = wb.addWorksheet('Work Sequence');
    
    ws.columns = [
        {width:5},{width:13},{width:46},{width:15},{width:13},
        {width:32},{width:32},{width:32},{width:32},{width:32},{width:32},{width:32},{width:10}
    ];

    const r1 = ws.addRow(['WORK SEQUENCE STATUS REPORT - APU BHOPAL CAMPUS (SPCL)']);
    ws.mergeCells(1,1,1,13);
    r1.height = 28;
    ws.getCell('A1').font      = {name:'Arial',size:13,bold:true,color:{argb:'FFFFFFFF'}};
    ws.getCell('A1').fill      = {type:'pattern',pattern:'solid',fgColor:{argb:'FF1B3A6B'}};
    ws.getCell('A1').alignment = {horizontal:'center',vertical:'middle'};
    
    const r2 = ws.addRow(['Generated: ' + new Date().toLocaleString('en-IN') + '  |  Standards: CPWD SOR / IS 8623 / IS 3043']);
    ws.mergeCells(2,1,2,13);
    r2.height = 14;
    ws.getCell('A2').font      = {name:'Arial',size:9,italic:true,color:{argb:'FF555555'}};
    ws.getCell('A2').fill      = {type:'pattern',pattern:'solid',fgColor:{argb:'FFE8EDF5'}};
    ws.getCell('A2').alignment = {horizontal:'center',vertical:'middle'};
    
    const hdrs = ['Sr.','BOQ No.','Description','Block','Section','Stage 1','Stage 2','Stage 3','Stage 4','Stage 5','Stage 6','Stage 7','% Done'];
    const r3 = ws.addRow(hdrs);
    r3.height = 20;
    r3.eachCell(cell => {
        cell.font      = {bold:true,color:{argb:'FFFFFFFF'},size:10};
        cell.fill      = {type:'pattern',pattern:'solid',fgColor:{argb:'FF2E5FA3'}};
        cell.alignment = {horizontal:'center',vertical:'middle',wrapText:true};
        cell.border    = {top:{style:'thin', color:{argb:'FF000000'}},left:{style:'thin', color:{argb:'FF000000'}},bottom:{style:'thin', color:{argb:'FF000000'}},right:{style:'thin', color:{argb:'FF000000'}}};
    });

    items.sort((a,b) => {
        if ((a.building||'') !== (b.building||'')) return (a.building||'').localeCompare(b.building||'');
        return (parseFloat(a.srNo)||0) - (parseFloat(b.srNo)||0);
    });

    let sr = 1, lastBlock = '';
    for (const itm of items) {
        if ((itm.building||'') !== lastBlock) {
            lastBlock = itm.building||'';
            const bRow = ws.addRow(['BLOCK: ' + (lastBlock||'UNKNOWN')]);
            const bNum = bRow.number;
            ws.mergeCells(bNum,1,bNum,13);
            bRow.height = 18;
            ws.getCell('A'+bNum).value     = 'BLOCK: ' + (lastBlock||'UNKNOWN');
            ws.getCell('A'+bNum).font      = {bold:true,size:11,color:{argb:'FFFFFFFF'}};
            ws.getCell('A'+bNum).fill      = {type:'pattern',pattern:'solid',fgColor:{argb:'FF3B7DD8'}};
            ws.getCell('A'+bNum).alignment = {vertical:'middle',indent:1};
        }
        let doneW=0, totalW=0;
        const seq = itm.sequence||[];
        seq.forEach(s => { const w=parseFloat(s.weight)||0; totalW+=w; if(s.status==='Done') doneW+=w; });
        const pct = totalW>0 ? Math.round((doneW/totalW)*100) : 0;
        const stageCols = [];
        for (let i=0;i<7;i++) {
            let cleanStep = seq[i] ? seq[i].step.replace(/\s*\(IS[^)]+\)/ig, '').trim() : '';
            stageCols.push(seq[i] ? `${cleanStep} (${seq[i].weight}%)` : '');
        }
        const dRow = ws.addRow([sr++, itm.srNo, itm.desc, itm.building||'', itm.section||itm.subHead||'', ...stageCols, pct+'%']);
        dRow.height = 36;
        dRow.eachCell(cell => {
            cell.font      = {size:9, bold: true};
            cell.alignment = {vertical:'middle', horizontal: 'center', wrapText:true};
            cell.border    = {top:{style:'hair', color:{argb:'FFDDDDDD'}},left:{style:'thin', color:{argb:'FF000000'}},bottom:{style:'hair', color:{argb:'FFDDDDDD'}},right:{style:'thin', color:{argb:'FF000000'}}};
        });
        dRow.getCell(2).alignment = {vertical:'middle', horizontal: 'left', wrapText:true};
        dRow.getCell(3).alignment = {vertical:'middle', horizontal: 'left', wrapText:true};
        const pfg = pct>=100?'FFC6EFCE':pct>=50?'FFFFEB9C':pct>0?'FFFFC7CE':'FFFFFFFF';
        const pfc = pct>=100?'FF006100':pct>=50?'FF9C5700':pct>0?'FF9C0006':'FF666666';
        dRow.getCell(13).fill      = {type:'pattern',pattern:'solid',fgColor:{argb:pfg}};
        dRow.getCell(13).font      = {bold:true,size:9,color:{argb:pfc}};
        dRow.getCell(13).alignment = {horizontal:'center',vertical:'middle'};
        for (let i=0;i<7;i++) {
            if(seq[i]) {
                const sc = dRow.getCell(6+i);
                const isDone = seq[i].status === 'Done';
                sc.fill = {type:'pattern',pattern:'solid',fgColor:{argb: isDone ? 'FFE2EFDA' : 'FFFFFFFF'}};
                sc.font = {size:9, bold: isDone, color: {argb: isDone ? 'FF006100' : 'FF555555'}};
            }
        }
    }
    ws.addRow([]);
    const total  = items.length;
    const done   = items.filter(it=>{ const s=it.sequence||[]; return s.length>0&&s.every(x=>x.status==='Done'); }).length;
    const inprog = items.filter(it=>{ const s=it.sequence||[]; return s.some(x=>x.status==='Done')&&!s.every(x=>x.status==='Done'); }).length;
    const fRow   = ws.addRow(['Total: '+total+'   Fully Complete: '+done+'   In Progress: '+inprog+'   Not Started: '+(total-done-inprog)]);
    ws.mergeCells(fRow.number,1,fRow.number,13);
    fRow.height = 20;
    fRow.getCell(1).font      = {bold:true,size:10,color:{argb:'FF1B3A6B'}};
    fRow.getCell(1).fill      = {type:'pattern',pattern:'solid',fgColor:{argb:'FFD9E1F2'}};
    fRow.getCell(1).alignment = {horizontal:'center'};

    const buf = await wb.xlsx.writeBuffer();
    res.setHeader('Content-Type', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
    const dStr = new Date().toISOString().split('T')[0];
    res.setHeader('Content-Disposition', `attachment; filename="Work_Sequence_APU_${dStr}.xlsx"`);
    res.send(Buffer.from(buf));

  } catch (err) {
    res.status(500).send(err.message);
  }
});
// ─────────────────────────────────────────────────────────────────────────────

app.listen(PORT, () => {
  const ist = getIST();
  console.log('');
  console.log('╔══════════════════════════════════════════════════════════════╗');
  console.log('║      APU DPR SERVER v3.0 — SPCL Bhopal                     ║');
  console.log(`║   🌐 App    : http://localhost:${PORT}                        ║`);
  console.log(`║   📅 IST    : ${ist.timeStr}                      ║`);
  console.log('║   📁 Data   : ./data/days/YYYY-MM-DD.json (one per day)    ║');
  console.log('║   📷 Photos : ./data/photos/YYYY-MM-DD/                    ║');
  console.log('║   📄 DOCX   : ./final-dpr/                                 ║');
  console.log('║   🤖 Bot    : node telegram-bot.js (separate window)       ║');
  console.log('║   ⏰ 7:00 PM → Pending Approval                            ║');
  console.log('║   ⚡ 7:10 PM → Auto-Finalize (if no approval)              ║');
  console.log('╚══════════════════════════════════════════════════════════════╝');
  console.log('');
});

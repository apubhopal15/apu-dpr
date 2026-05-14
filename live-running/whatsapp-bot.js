/**
 * APU DPR WhatsApp Bot — SPCL Bhopal
 * [OK] Send work entries via WhatsApp
 * [AI] Powered by Groq (Lightning Fast Text)
 * [AI] Site Photo Analysis & Voice Transcription
 */

const { Client, LocalAuth, MessageMedia } = require('whatsapp-web.js');
require('dotenv').config({ path: require('path').join(__dirname, '.env') });
const qrcode = require('qrcode-terminal');
const axios  = require('axios');
const cron   = require('node-cron');
const https  = require('https');
const path   = require('path');
const { exec } = require('child_process');
const { teamAsk } = require('./ai-team');

const SERVER_URL = process.env.SERVER_URL || 'http://localhost:3000';
const GEMINI_KEY = process.env.GEMINI_KEY;

const client = new Client({
  authStrategy: new LocalAuth({ dataPath: path.join(__dirname, 'data', 'whatsapp-auth') }),
  userAgent: 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36',
  puppeteer: {
    headless: true,
    args: [
      '--no-sandbox',
      '--disable-setuid-sandbox',
      '--disable-dev-shm-usage',
      '--disable-gpu',
      '--disable-webgl',
      '--disable-3d-apis',
      '--disable-accelerated-2d-canvas',
      '--disable-accelerated-video-decode',
      '--disable-background-networking',
      '--disable-background-timer-throttling',
      '--disable-backgrounding-occluded-windows',
      '--disable-breakpad',
      '--disable-extensions',
      '--disable-features=Translate,AcceptCHFrame,MediaRouter,OptimizationHints,PaintHolding,RenderDocument',
      '--mute-audio'
    ]
  }
});

// -- HELPERS ------------------------------------------------------------------
async function callAPI(method, path, data = {}) {
  try {
    const r = await axios({ method, url: `${SERVER_URL}/api${path}`, data });
    return r.data;
  } catch(e) {
    console.error(`API Error (${path}):`, e.response?.data || e.message);
    throw e;
  }
}

async function logBotMessage(data = {}) {
  try {
    await callAPI('POST', '/bot-message', Object.assign({
      channel: 'whatsapp',
      date: todayIST(),
      time: nowTimeIST(),
      savedPath: `/home/ubuntu/apu-dpr/data/bot_messages.json`
    }, data));
  } catch (e) {
    console.error('[WA LOG ERROR]:', e.response?.data || e.message);
  }
}

function replyTextForLog(content) {
  if (typeof content === 'string') return content;
  if (content && content.filename) return `[media reply] ${content.filename}`;
  return '[bot reply]';
}

async function logBotReply(msg, content) {
  await logBotMessage({
    sender: 'APU WhatsApp Bot',
    chatId: msg.from,
    messageType: 'reply',
    text: replyTextForLog(content),
    status: 'sent',
    savedTo: 'WhatsApp bot reply'
  });
}

async function safeReply(msg, content, options = {}) {
  let sent = null;
  let lastError = null;
  const target = msg.from || msg.to;
  try {
    sent = await msg.reply(content, undefined, options);
  } catch (e) {
    lastError = e;
    console.error(`[WA REPLY FALLBACK]:`, e.message);
    try {
      sent = await client.sendMessage(target, content, options);
    } catch (e2) {
      lastError = e2;
      console.error(`[WA REPLY FAILED]:`, e2.message);
      await setWaStatus('loading', `reply failed: ${String(e2.message || lastError.message).slice(0, 120)}`).catch(() => {});
    }
  }
  if (sent) {
    try {
      await logBotReply(msg, content);
    } catch (e) {
      console.error(`[WA REPLY LOG ERROR]:`, e.message);
    }
  }
  return sent;
}

function todayIST() {
  const d = new Date(Date.now() + (5.5 * 3600 * 1000));
  return d.toISOString().split('T')[0];
}

function nowTimeIST() {
  const d = new Date(Date.now() + (5.5 * 3600 * 1000));
  return d.toISOString().replace('T',' ').substring(11,16);
}

function quickHelpText() {
  return [
    'APU DPR Quick Bot',
    '',
    'D = DPR report',
    'S = today status',
    'A desc|unit|qty|location = add NT item work',
    'B boq|desc|unit|qty|location = add BOQ/billing work',
    'P desc|unit|qty = tomorrow plan',
    'R note = remark/advisory',
    'M vendor|sup|skilled|unskilled = manpower',
    'V = format VLDR labour deployment',
    'PM question = Project Manager bot',
    'EE question = Electrical Engineer bot',
    'H = help'
  ].join('\n');
}

function looksLikeBotReply(text) {
  const raw = String(text || '').trim();
  if (!raw) return false;
  return raw.startsWith('APU DPR Quick Bot') ||
    raw.startsWith('Use: V then paste vendor labour deployment message') ||
    raw.startsWith('PROJECT NAME - APU BHOPAL') ||
    raw.startsWith('Status\nWork:') ||
    raw === 'Generating' ||
    raw === 'Ready' ||
    raw === 'Approved' ||
    raw === 'Saved' ||
    /^Saved\b/i.test(raw);
}

function cmdIs(cmd, list) {
  return list.includes(String(cmd || '').toLowerCase());
}

function firstCommandToken(text) {
  const raw = String(text || '').trim();
  if (!raw) return '';
  return raw.split(/\s+/)[0].replace(/[.,!?;:]+$/, '').toLowerCase();
}

function looksLikeUserCommand(text) {
  const cmd = firstCommandToken(text);
  return cmdIs(cmd, [
    'd', 'dpr', '!d', '/d', '!dpr', '/dpr',
    's', 'status', '!status', '/status',
    'a', 'add', 'w', 'work', '!work', '/work', '!w', '/w',
    'b', 'boq', 'bw', 'boqwork', '!boqwork', '/boqwork', '!bw', '/bw',
    'p', 'plan', '!plan', '/plan', '!p', '/p',
    'r', 'remark', 'note', '!remark', '/remark', '!r', '/r',
    'm', 'mp', 'manpower', '!manpower', '/manpower', '!mp', '/mp',
    'v', 'vldr', '!v', '/v', '!vldr', '/vldr',
    'pm', '!pm', '/pm', 'projectmanager', '!projectmanager', '/projectmanager',
    'ee', '!ee', '/ee', 'electrical', '!electrical', '/electrical',
    'h', 'help', '?', '!help', '/help', '!start', '/start',
    '!jmr', '/jmr', '!approve', '/approve', '!ok', '/ok'
  ]);
}

// -- VLDR: Vendor Labour Deployment Details -----------------------------------
const VLDR_BUILDING_ORDER = ['CSS', 'OWC', '2C-A', '2C-B', 'UGT'];
const VLDR_VENDOR_MASTER = ['KEME INDIA PVT LTD', 'QUALITY SANITARY', 'JSS POWER / SUDHIR POWER'];

function titleCase(s) {
  return String(s || '').toLowerCase().replace(/\b[a-z]/g, c => c.toUpperCase())
    .replace(/\bPvt\b/g, 'Pvt')
    .replace(/\bLtd\b/g, 'Ltd')
    .replace(/\bCss\b/g, 'CSS')
    .replace(/\bJb\b/g, 'JB')
    .replace(/\bJss\b/g, 'JSS')
    .replace(/\bDlr\b/g, 'DLR');
}

function cleanLine(line) {
  return String(line || '')
    .replace(/\r/g, '')
    .replace(/[\u2013\u2014]/g, '-')
    .replace(/[.*#]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

function isoFromDmyParts(dd, mm, yy) {
  let y = String(yy || '');
  if (y.length === 2) y = '20' + y;
  return y.padStart(4, '0') + '-' + String(mm).padStart(2, '0') + '-' + String(dd).padStart(2, '0');
}

function dmyFromIso(iso) {
  const p = String(iso || '').split('-');
  return p.length === 3 ? `${p[2]}/${p[1]}/${p[0]}` : '';
}

function todayIso() {
  return todayIST();
}

function parseVldrDateLine(line) {
  const m = String(line || '').match(/\b(?:dated?|date)\s*[-:]?\s*(\d{1,2})[\/.-](\d{1,2})[\/.-](\d{2,4})\b/i);
  return m ? isoFromDmyParts(m[1], m[2], m[3]) : null;
}

function vldrVendorKey(v) {
  return String(v || '').toUpperCase();
}

function isProjectBuilding(b) {
  return VLDR_BUILDING_ORDER.includes(b || '');
}

function normalizeBuildingForVendor(vendor, building) {
  if (isProjectBuilding(building)) return building;
  if (vldrVendorKey(vendor) === 'JSS POWER / SUDHIR POWER') return 'CSS';
  return '';
}

function detectBuilding(line) {
  const s = cleanLine(line).toUpperCase().replace(/\s+/g, ' ');
  if (/\bCSS\b/.test(s)) return 'CSS';
  if (/\bOWC\b/.test(s)) return 'OWC';
  if (/\bUGT\b|UNDER\s*GROUND\s*TANK/.test(s)) return 'UGT';
  if (/\b2C\s*[-/]?\s*A\b|\b2C\s+BLOCK\s*A\b/.test(s)) return '2C-A';
  if (/\b2C\s*[-/]?\s*B\b|\b2C\s+BLOCK\s*B\b/.test(s)) return '2C-B';
  return '';
}

function stripBuildingText(text) {
  return cleanLine(text)
    .replace(/\bCSS\b/ig, ' ')
    .replace(/\bOWC\b/ig, ' ')
    .replace(/\bUGT\b/ig, ' ')
    .replace(/\bUNDER\s*GROUND\s*TANK\b/ig, ' ')
    .replace(/\b2C\s*[-/]?\s*A\b/ig, ' ')
    .replace(/\b2C\s*[-/]?\s*B\b/ig, ' ')
    .replace(/\b2C\s+BLOCK\s*A\b/ig, ' ')
    .replace(/\b2C\s+BLOCK\s*B\b/ig, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

function isBuildingOnlyLine(line) {
  if (!detectBuilding(line)) return false;
  return !stripBuildingText(line).replace(/[-:,/]/g, '').trim();
}

function shortVendor(line) {
  const s = cleanLine(line)
    .replace(/\s*\([^)]*\)\s*$/, '')
    .replace(/\b(private limited|pvt\.?\s*ltd\.?|limited)\b/ig, 'Pvt Ltd')
    .replace(/\s+/g, ' ')
    .trim();
  if (/keme/i.test(s)) return 'KEME INDIA PVT LTD';
  if (/quality\s+sanitary/i.test(s)) return 'QUALITY SANITARY';
  if (/sudhir|shudir|jss\s*power|jsspower|jss/i.test(s)) return 'JSS POWER / SUDHIR POWER';
  return titleCase(s);
}

function roleName(role) {
  const r = String(role || '').toLowerCase().replace(/\s+/g, '');
  if (/electric/.test(r) || r === 'elec') return 'Elec';
  if (/helper|helpar/.test(r)) return 'Helper';
  if (/labou?r/.test(r)) return 'Labour';
  if (/supervisor|supvr/.test(r)) return 'Supvr';
  if (/engineer|engr/.test(r)) return 'Engr';
  if (/plumber/.test(r)) return 'Plumber';
  if (/painter/.test(r)) return 'Painter';
  if (/fabricator/.test(r) || r === 'fab') return 'Fabricator';
  if (/mason/.test(r)) return 'Mason';
  if (/welder/.test(r)) return 'Welder';
  if (/fitter/.test(r)) return 'Fitter';
  if (/technician/.test(r)) return 'Tech';
  if (/operator/.test(r)) return 'Operator';
  if (/driver/.test(r)) return 'Driver';
  return titleCase(role);
}

function roleWordPattern() {
  return '(electrician|electrican|elec|helper|helpar|labou?r|plumber|supervisor|supvr|engineer|engr|mason|welder|fitter|technician|operator|painter|fabricator|fab|carpenter|driver)';
}

function parseRoleCounts(line) {
  const s = cleanLine(line).replace(/\b(fab|eng|sup|elec|plum|plb|hlp)\./ig, '$1');
  const role = roleWordPattern();
  const out = [];
  const seen = {};
  let m;
  const re1 = new RegExp('\\b' + role + '\\b\\s*[-:=]?\\s*(\\d{1,4})\\b', 'ig');
  while ((m = re1.exec(s))) {
    const key = m.index + '|' + m[1] + '|' + m[2];
    if (!seen[key]) {
      out.push({ role: roleName(m[1]), count: parseInt(m[2], 10) });
      seen[key] = true;
    }
  }
  const re2 = new RegExp('(?:^|[,;|])\\s*(\\d{1,4})\\s*' + role + '\\b', 'ig');
  while ((m = re2.exec(s))) {
    const key = m.index + '|' + m[2] + '|' + m[1];
    if (!seen[key]) {
      out.push({ role: roleName(m[2]), count: parseInt(m[1], 10) });
      seen[key] = true;
    }
  }
  return out;
}

function parseRoleCount(line) {
  const rows = parseRoleCounts(line);
  return rows.length ? rows[0] : null;
}

function parseTotal(line) {
  const m = cleanLine(line).match(/^total(?:\s+(?:workers?|manpower|staff|labou?r))?\s*[-:]?\s*(\d{1,4})\b/i);
  return m ? parseInt(m[1], 10) : 0;
}

function isVendorLine(line) {
  const s = cleanLine(line);
  const l = s.toLowerCase();
  if (!s || parseVldrDateLine(s) || parseTotal(s)) return false;
  if (/^(site|manpower report|staff attend|attendance|total|tbt)\b/.test(l)) return false;
  if (/jss\s*power|jsspower|sudhir|shudir/i.test(s)) return true;
  return /\b(pvt|private|ltd|limited|engineering|contractor|company|power|keme|sudhir|shudir|jss)\b/i.test(s) || /QUALITY\s+SANITARY/i.test(s);
}

function normalizeWork(line) {
  const s = stripBuildingText(line).replace(/[:-]+$/, '').trim() || cleanLine(line).replace(/[:-]+$/, '').trim();
  const l = s.toLowerCase();
  if (/cable\s*tray/.test(l)) return 'Cable Tray';
  if (/support.*paint/.test(l)) return 'Support Painting';
  if (/jb.*open|^jb\b/.test(l)) return 'JB Opening';
  if (/electrical\s*staff/.test(l)) return 'Electrical Staff';
  if (/other\s+labou?r/.test(l)) return 'Other Labour';
  if (/^staff\b/.test(l)) return 'Staff';
  return titleCase(s.replace(/\bwork\b/ig, '').replace(/\bopening\b/ig, '').trim() || 'Labour');
}

function isWorkHeader(line) {
  const s = cleanLine(line);
  const l = s.toLowerCase();
  if (!s || isVendorLine(s) || parseVldrDateLine(s) || parseRoleCount(s) || parseTotal(s)) return false;
  if (/^(site|manpower report|attendance|total|tbt topic)\b/.test(l) || /^staff\s+attend/.test(l)) return false;
  return /work|painting|opening|staff|cable|tray|css|jb|support|plumb|sanitary|electrical|other\s+labou?r/.test(l) || /[:-]$/.test(s);
}

function isSkipLine(line) {
  const l = cleanLine(line).toLowerCase();
  return !l || /^(site|manpower report|attendance|dlr)\b/.test(l) || /^staff\s+attend/.test(l);
}

function isNoteLine(line) {
  return /\b(material|not available|morning|issue|delay|hold|shortage|pending|blocked)\b/i.test(line);
}

function defaultWorkForVendor(vendor) {
  return vldrVendorKey(vendor) === 'JSS POWER / SUDHIR POWER' ? 'DG Stack' : 'Labour';
}

function findJob(vendor, building, work) {
  const b = normalizeBuildingForVendor(vendor.vendor, building);
  if (!b) return null;
  const key = work || defaultWorkForVendor(vendor.vendor);
  let job = vendor.jobs.find(j => j.building === b && j.work === key);
  if (!job) {
    job = { building: b, work: key, roles: {}, count: 0 };
    vendor.jobs.push(job);
  }
  return job;
}

function addRole(vendor, building, work, role, count) {
  const job = findJob(vendor, building, work || defaultWorkForVendor(vendor.vendor));
  if (!job) return;
  job.roles[role] = (parseInt(job.roles[role], 10) || 0) + (parseInt(count, 10) || 0);
  job.count = Object.keys(job.roles).reduce((sum, k) => sum + (parseInt(job.roles[k], 10) || 0), 0);
}

function finishVendor(vendors, vendor) {
  if (!vendor) return;
  let subtotal = vendor.jobs.reduce((sum, j) => sum + (parseInt(j.count, 10) || 0), 0);
  if (vendor.declaredTotal && vendor.declaredTotal > subtotal) {
    const targetBuilding = (vendor.jobs[0] && vendor.jobs[0].building) || normalizeBuildingForVendor(vendor.vendor, '');
    if (targetBuilding) {
      addRole(vendor, targetBuilding, defaultWorkForVendor(vendor.vendor) === 'DG Stack' ? 'DG Stack' : 'Other Labour', 'Labour', vendor.declaredTotal - subtotal);
      subtotal = vendor.jobs.reduce((sum, j) => sum + (parseInt(j.count, 10) || 0), 0);
    }
  }
  vendor.subtotal = subtotal;
  if (vendor.jobs.length || vendor.notes.length || vendor.declaredTotal) vendors.push(vendor);
}

function parseVldrText(raw, forcedDate, noteText = '') {
  const lines = String(raw || '').split('\n').map(cleanLine).filter(Boolean);
  let firstDate = '';
  let scanVendor = '';
  lines.forEach(line => {
    if (isVendorLine(line)) scanVendor = shortVendor(line);
    if (!firstDate) {
      const d = parseVldrDateLine(line);
      if (d && vldrVendorKey(scanVendor) !== 'JSS POWER / SUDHIR POWER') firstDate = d;
    }
  });

  const reportDate = firstDate || forcedDate || todayIso();
  const vendors = [];
  const reportNotes = [];
  let current = null;
  let currentWork = 'Labour';
  let currentBuilding = '';
  let pendingBuilding = '';
  let skipOld = false;

  function startVendor(name) {
    finishVendor(vendors, current);
    current = { vendor: name, jobs: [], notes: [], declaredTotal: 0 };
    currentWork = defaultWorkForVendor(name);
    currentBuilding = normalizeBuildingForVendor(name, pendingBuilding);
    pendingBuilding = '';
  }

  lines.forEach(line => {
    const lineDate = parseVldrDateLine(line);
    if (lineDate) {
      if (lineDate !== reportDate) {
        if (current && vldrVendorKey(current.vendor) === 'JSS POWER / SUDHIR POWER') {
          skipOld = false;
          return;
        }
        finishVendor(vendors, current);
        current = null;
        skipOld = true;
      } else {
        skipOld = false;
      }
      return;
    }

    const lineBuilding = detectBuilding(line);
    if (isVendorLine(line)) {
      skipOld = false;
      startVendor(shortVendor(line));
      if (lineBuilding) {
        pendingBuilding = lineBuilding;
        currentBuilding = lineBuilding;
      }
      parseRoleCounts(line).forEach(rc => addRole(current, currentBuilding, currentWork, rc.role, rc.count));
      return;
    }
    if (skipOld || /tbt\s+topic/i.test(line)) return;
    if (lineBuilding) {
      if (current) currentBuilding = lineBuilding;
      else pendingBuilding = lineBuilding;
      if (isBuildingOnlyLine(line)) return;
    }
    if (isSkipLine(line)) return;

    const total = parseTotal(line);
    if (total) {
      if (!current) {
        current = { vendor: 'Labour', jobs: [], notes: [], declaredTotal: 0 };
        currentWork = defaultWorkForVendor(current.vendor);
        currentBuilding = normalizeBuildingForVendor(current.vendor, pendingBuilding || currentBuilding);
      }
      current.declaredTotal = total;
      return;
    }

    const rcs = parseRoleCounts(line);
    if (rcs.length) {
      if (!current) {
        current = { vendor: 'Labour', jobs: [], notes: [], declaredTotal: 0 };
        currentWork = defaultWorkForVendor(current.vendor);
        currentBuilding = normalizeBuildingForVendor(current.vendor, pendingBuilding || currentBuilding);
      }
      rcs.forEach(rc => addRole(current, currentBuilding, currentWork, rc.role, rc.count));
      return;
    }

    if (isNoteLine(line)) {
      if (current) current.notes.push(current.vendor + ' - ' + line);
      else reportNotes.push(line);
      return;
    }

    if (isWorkHeader(line)) {
      if (!current) {
        current = { vendor: 'Labour', jobs: [], notes: [], declaredTotal: 0 };
        currentWork = defaultWorkForVendor(current.vendor);
        currentBuilding = normalizeBuildingForVendor(current.vendor, pendingBuilding || currentBuilding);
      }
      currentWork = normalizeWork(line);
    }
  });

  finishVendor(vendors, current);
  String(noteText || '').split('\n').map(cleanLine).filter(Boolean).forEach(n => reportNotes.push(n));
  vendors.forEach(v => (v.notes || []).forEach(n => reportNotes.push(n)));
  const grandTotal = vendors.reduce((sum, v) => sum + (parseInt(v.subtotal, 10) || 0), 0);
  return { date: reportDate, displayDate: dmyFromIso(reportDate), vendors, notes: reportNotes, grandTotal };
}

function roleList(job) {
  const order = ['Elec', 'Plumber', 'Helper', 'Labour', 'Engr', 'Supvr', 'Painter', 'Fabricator', 'Mason', 'Welder', 'Fitter', 'Tech', 'Operator', 'Driver'];
  return Object.keys(job.roles || {}).sort((a, b) => {
    const ai = order.indexOf(a), bi = order.indexOf(b);
    return (ai < 0 ? 99 : ai) - (bi < 0 ? 99 : bi) || a.localeCompare(b);
  }).map(k => `${k}-${job.roles[k]}`);
}

function deploymentLabel(job) {
  return job.work || 'Labour';
}

function roleQty(job, role) {
  return parseInt((job.roles || {})[role], 10) || 0;
}

function otherRoleDetails(job) {
  const roles = roleList(job).filter(r => !/^(Engr|Supvr|Elec|Plumber|Painter|Fabricator|Helper|Labour)-/.test(r));
  return roles.length ? roles.join(', ') : '-';
}

function buildingRank(b) {
  const i = VLDR_BUILDING_ORDER.indexOf(b || '');
  return i < 0 ? 999 : i;
}

function vendorRank(v) {
  const i = VLDR_VENDOR_MASTER.indexOf(String(v || '').toUpperCase());
  return i < 0 ? VLDR_VENDOR_MASTER.length : i;
}

function flattenVldrRows(report) {
  const rows = [];
  (report.vendors || []).forEach((v, vi) => {
    (v.jobs || []).forEach((j, ji) => {
      const building = normalizeBuildingForVendor(v.vendor, j.building);
      if (!building) return;
      rows.push({ vendor: v.vendor || 'Labour', vendorIndex: vi, jobIndex: ji, building, job: j });
    });
  });
  rows.sort((a, b) => buildingRank(a.building) - buildingRank(b.building) || vendorRank(a.vendor) - vendorRank(b.vendor) || a.vendorIndex - b.vendorIndex || a.jobIndex - b.jobIndex);
  return rows;
}

function displayVldrRows(report) {
  const rows = flattenVldrRows(report);
  const seen = {};
  rows.forEach(r => { seen[vldrVendorKey(r.vendor)] = true; });
  VLDR_VENDOR_MASTER.forEach((v, i) => {
    if (!seen[v]) {
      rows.push({ vendor: v, vendorIndex: i, jobIndex: 0, building: '-', zero: true, job: { building: '-', work: 'No Deployment', roles: {}, count: 0 } });
    }
  });
  rows.sort((a, b) => vendorRank(a.vendor) - vendorRank(b.vendor) || buildingRank(a.building) - buildingRank(b.building) || a.vendorIndex - b.vendorIndex || a.jobIndex - b.jobIndex);
  return rows;
}

function vldrVendorSummary(report) {
  const totals = {};
  VLDR_VENDOR_MASTER.forEach(v => { totals[v] = 0; });
  flattenVldrRows(report).forEach(r => {
    const key = vldrVendorKey(r.vendor);
    if (totals[key] === undefined) totals[key] = 0;
    totals[key] += parseInt(r.job.count, 10) || 0;
  });
  const rows = VLDR_VENDOR_MASTER.map(v => ({ vendor: v, total: totals[v] || 0 }));
  Object.keys(totals).filter(v => !VLDR_VENDOR_MASTER.includes(v)).sort().forEach(v => rows.push({ vendor: v, total: totals[v] || 0 }));
  return rows;
}

function cleanOfficeText(s) {
  return String(s || '').replace(/\*/g, '').replace(/`/g, "'").replace(/\s+/g, ' ').trim();
}

function bossVendorName(v) {
  const key = vldrVendorKey(v);
  if (key === 'KEME INDIA PVT LTD') return 'KEME INDIA';
  if (key === 'QUALITY SANITARY') return 'QUALITY SAN.';
  if (key === 'JSS POWER / SUDHIR POWER') return 'JSS/SUDHIR';
  return cleanOfficeText(v);
}

function bossWorkName(work) {
  const s = cleanOfficeText(work);
  if (/^No Deployment$/i.test(s)) return 'No Deployment';
  if (/^Other Labour$/i.test(s)) return 'Other Labour';
  if (/^Electrical Staff$/i.test(s)) return 'Electrical Staff';
  if (/^Support Painting$/i.test(s)) return 'Support Painting';
  if (/^Cable Tray$/i.test(s)) return 'Cable Tray';
  if (/^JB Opening$/i.test(s) || /^JB$/i.test(s)) return 'JB Opening';
  if (/^DG Stack$/i.test(s)) return 'DG Stack';
  return s;
}

function bossSummary(report) {
  const totals = {};
  vldrVendorSummary(report).forEach(v => { totals[v.vendor] = v.total || 0; });
  return 'TOTAL: ' + (report.grandTotal || 0) + ' | KEME INDIA: ' + (totals['KEME INDIA PVT LTD'] || 0) + ' | QUALITY SANITARY: ' + (totals['QUALITY SANITARY'] || 0) + ' | JSS/SUDHIR: ' + (totals['JSS POWER / SUDHIR POWER'] || 0);
}

function bossRoleText(job) {
  const map = [
    ['Engr', 'ENG'],
    ['Supvr', 'SUP'],
    ['Elec', 'ELEC'],
    ['Plumber', 'PLB'],
    ['Helper', 'HLP'],
    ['Labour', 'LAB']
  ];
  const parts = [];
  map.forEach(m => {
    const q = roleQty(job, m[0]);
    if (q) parts.push(m[1] + '-' + q);
  });
  const other = otherRoleDetails(job);
  if (other && other !== '-') parts.push('OTH-' + cleanOfficeText(other));
  return parts.length ? parts.join(', ') : 'No labour';
}

function bossOtherShort(job) {
  const other = cleanOfficeText(otherRoleDetails(job));
  if (!other || other === '-') return '-';
  return other.length > 18 ? other.slice(0, 17) + '.' : other;
}

function bossMobileRoleRows(job) {
  return [
    '  ENG ' + roleQty(job, 'Engr') + ' | SUP ' + roleQty(job, 'Supvr') + ' | ELE ' + roleQty(job, 'Elec') + ' | PLB ' + roleQty(job, 'Plumber'),
    '  PAI ' + roleQty(job, 'Painter') + ' | FAB ' + roleQty(job, 'Fabricator') + ' | HLP ' + roleQty(job, 'Helper') + ' | LAB ' + roleQty(job, 'Labour') + ' | OTH ' + bossOtherShort(job)
  ];
}

function mobileBossReply(report) {
  const lines = [
    'PROJECT NAME - APU BHOPAL',
    'VLDR - Vendor Labour Deployment Details',
    'Date - ' + report.displayDate,
    '',
    'SR | VENDOR | BLDG | WORK | TOTAL'
  ];
  const rows = displayVldrRows(report);
  const shownVendors = {};
  const shownBuildings = {};
  let sr = 0;
  rows.forEach(r => {
    const key = vldrVendorKey(r.vendor);
    const buildingKey = key + '|' + r.building;
    const vendor = shownVendors[key] ? '' : bossVendorName(r.vendor);
    const building = shownBuildings[buildingKey] ? '' : r.building;
    shownVendors[key] = true;
    shownBuildings[buildingKey] = true;
    sr += 1;
    lines.push(sr + ' | ' + vendor + ' | ' + building + ' | ' + bossWorkName(deploymentLabel(r.job)) + ' | ' + (r.job.count || 0));
    bossMobileRoleRows(r.job).forEach(line => lines.push(line));
  });
  lines.push('');
  lines.push('SUMMARY');
  vldrVendorSummary(report).forEach(v => lines.push(bossVendorName(v.vendor) + ': ' + (v.total || 0)));
  lines.push('GRAND TOTAL: ' + (report.grandTotal || 0));
  if (report.notes.length) {
    lines.push('');
    lines.push('Remarks:');
    report.notes.forEach(n => lines.push('- ' + cleanOfficeText(n)));
  }
  return lines.join('\n');
}

function officeWhatsappReply(report) {
  return mobileBossReply(report);
}

function extractVldrPayload(text) {
  return String(text || '').trim().replace(/^([!/])?(vldr|v)(?:@\w+)?(?:\s+|\n|$)/i, '').trim();
}

function looksLikeVldrText(text) {
  const raw = String(text || '').trim();
  if (!raw) return false;
  if (/PROJECT NAME\s*-\s*APU BHOPAL/i.test(raw) || /VLDR\s*-\s*Vendor Labour Deployment Details/i.test(raw) || /\|\s*SR\s+VENDOR\s+BLDG/i.test(raw)) return false;
  const cmd = firstCommandToken(raw);
  if (cmdIs(cmd, ['v', 'vldr', '!v', '/v', '!vldr', '/vldr']) && extractVldrPayload(raw)) return true;
  const hasVendor = /keme|quality\s+sanitary|jss\s*power|jsspower|sudhir|shudir/i.test(raw);
  const hasRole = /\b(electrician|electrican|elec|helper|helpar|labou?r|plumber|supervisor|supvr|engineer|engr|painter|fabricator|fab|total\s+(?:workers?|manpower|staff|labou?r))\b/i.test(raw);
  return hasVendor && hasRole;
}

async function replyVldr(msg, raw, sender, date) {
  const report = parseVldrText(raw, date || todayIST());
  const reply = officeWhatsappReply(report);
  await callAPI('POST', `/vldr/${report.date}`, {
    rawText: raw,
    notes: '',
    vendors: report.vendors,
    grandTotal: report.grandTotal,
    compactText: reply
  });
  await logBotMessage({
    sender,
    chatId: msg.from,
    command: 'VLDR',
    messageType: 'vldr',
    text: raw,
    status: 'formatted',
    savedTo: 'VLDR',
    savedPath: '/home/ubuntu/apu-dpr/data/vldr.json'
  });
  await safeReply(msg, reply);
}

const pendingWADrafts = {};
const handledWAMessageIds = new Map();
let waReady = false;
let waHasQr = false;
let waCronStarted = false;
let waAuthenticated = false;
let waLoadingSeen = false;
let waPriorityTimer = null;

function shouldSkipHandledMessage(msg) {
  const id = msg?.id?._serialized || msg?.id?.id || '';
  if (!id) return false;
  if (handledWAMessageIds.has(id)) return true;
  handledWAMessageIds.set(id, Date.now());
  if (handledWAMessageIds.size > 500) {
    const cutoff = Date.now() - (10 * 60 * 1000);
    for (const [key, time] of handledWAMessageIds.entries()) {
      if (time < cutoff || handledWAMessageIds.size > 500) handledWAMessageIds.delete(key);
    }
  }
  return false;
}

async function setWaStatus(status, detail = '') {
  try {
    await axios.post(`${SERVER_URL}/api/whatsapp/status`, { status, detail });
  } catch (e) {
    console.error('[WA STATUS ERROR]:', e.response?.data || e.message);
  }
}

function lowerWhatsAppChromePriority() {
  exec("pgrep -f 'whatsapp-auth/session' | xargs -r renice +15 -p", { timeout: 5000 }, (err, stdout, stderr) => {
    if (err && !/No such process/i.test(String(stderr || err.message))) {
      console.error('[WA NICE ERROR]:', stderr || err.message);
    } else if (stdout && stdout.trim()) {
      console.log('[WA NICE]', stdout.trim().split('\n').slice(-2).join(' | '));
    }
  });
}

/**
 * Team AI Logic (Routes to Kimi, DeepSeek, or Llama)
 */
async function getTeamDraft(message) {
  return await teamAsk(message);
}

/**
 * Gemini AI Call (For Photos/Audio)
 */
async function callGemini(payload, model = 'gemini-1.5-flash') {
  return new Promise((resolve, reject) => {
    const data = JSON.stringify(payload);
    const options = {
      hostname: 'generativelanguage.googleapis.com',
      port: 443,
      path: `/v1beta/models/${model}:generateContent?key=${GEMINI_KEY}`,
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Content-Length': Buffer.byteLength(data)
      }
    };

    const req = https.request(options, (res) => {
      let body = '';
      res.on('data', (d) => body += d);
      res.on('end', () => {
        try {
          const json = JSON.parse(body);
          if (json.error) return reject(new Error(json.error.message));
          if (!json.candidates || json.candidates.length === 0) return reject(new Error("No results"));
          resolve(json.candidates[0].content.parts[0].text.trim());
        } catch(e) { reject(e); }
      });
    });
    req.on('error', (e) => reject(e));
    req.write(data);
    req.end();
  });
}

async function analyzeImageWithGemini(base64Data, mimeType) {
  try {
    return await callGemini({
      contents: [{
        parts: [
          { text: "Analyze this site photo and provide a technical description." },
          { inline_data: { mime_type: mimeType, data: base64Data } }
        ]
      }]
    }, 'gemini-1.5-flash');
  } catch(e) { return null; }
}

async function transcribeAudioWithGemini(base64Data, mimeType) {
  try {
    return await callGemini({
      contents: [{
        parts: [
          { text: "Transcribe this voice message." },
          { inline_data: { mime_type: mimeType, data: base64Data } }
        ]
      }]
    }, 'gemini-1.5-flash');
  } catch(e) { return null; }
}

// -- WHATSAPP SYSTEM -----------------------------------------------------------
client.on('loading_screen', (percent, message) => {
  console.log(`[WA LOADING] ${percent}% ${message || ''}`);
  waLoadingSeen = true;
  if (waReady && Number(percent) < 100) waReady = false;
  setWaStatus('loading', `${percent}% ${message || ''}`);
});

client.on('authenticated', () => {
  console.log('[WA AUTH] authenticated');
  waHasQr = false;
  waAuthenticated = true;
  if (!waReady) setWaStatus('authenticated');
});

client.on('auth_failure', (message) => {
  console.error('[WA AUTH FAILURE]:', message);
  waReady = false;
  setWaStatus('error', message || 'auth_failure').finally(() => {
    setTimeout(() => process.exit(1), 2000).unref();
  });
});

client.on('change_state', (state) => {
  console.log('[WA STATE]', state);
});

client.on('disconnected', (reason) => {
  console.error('[WA DISCONNECTED]:', reason);
  waReady = false;
  setWaStatus('disconnected', reason || 'disconnected').finally(() => {
    setTimeout(() => process.exit(1), 2000).unref();
  });
});

client.on('qr', (qr) => {
  waHasQr = true;
  waReady = false;
  waAuthenticated = false;
  console.log('SCAN THIS QR CODE:');
  qrcode.generate(qr, { small: true });
  // Push to server for web display
  axios.post(`${SERVER_URL}/api/whatsapp/qr`, { qr }).catch(e => {});
});

client.on('ready', () => {
  waReady = true;
  waHasQr = false;
  waAuthenticated = true;
  clearTimeout(waStartupTimer);
  console.log('[READY] APU DPR WHATSAPP BOT (Groq Enabled)');
  setWaStatus('ready');
  lowerWhatsAppChromePriority();
  if (!waPriorityTimer) {
    waPriorityTimer = setInterval(lowerWhatsAppChromePriority, 60000);
    waPriorityTimer.unref();
  }

  if (waCronStarted) return;
  waCronStarted = true;

  // ── 5:50 PM DAILY ACHIEVEMENT REPORT ──────────────────────────────────────
  cron.schedule('50 17 * * *', async () => {
    console.log('[CRON] Generating 5:50 PM Daily Report...');
    try {
      const date = todayIST();
      const summary = await callAPI('GET', `/daily-summary/${date}`);
      
      // Get all groups to send the report
      const chats = await client.getChats();
      const groups = chats.filter(chat => chat.isGroup);
      
      let msgText = `📊 *DAILY PERFORMANCE — ${date}*\n\n`;
      msgText += `🎯 *THE PLAN (Targets):*\n${summary.targets || 'No targets set'}\n\n`;
      msgText += `✅ *ACHIEVED (Actual):*\n${summary.achieved || 'No work logged'}\n\n`;
      msgText += `📈 *VARIANCE:* ${summary.variance}%\n`;
      msgText += `📷 *PHOTOS:* ${summary.photoCount} site proofs saved\n`;
      msgText += `👷 *MANPOWER:* ${summary.manpowerTotal} workers on site\n\n`;
      msgText += `🚀 *Status:* ${summary.variance >= 90 ? 'EXCELLENT' : 'NEEDS ATTENTION'}`;

      for (const group of groups) {
        await client.sendMessage(group.id._serialized, msgText);
      }
      console.log('[CRON] 5:50 PM Report sent to groups.');
    } catch (e) {
      console.error('[CRON ERROR]:', e.message);
    }
  }, { scheduled: true, timezone: "Asia/Kolkata" });

  // ── 9:15 AM MORNING BRIEFING ──────────────────────────────────────────────
  cron.schedule('15 9 * * *', async () => {
    console.log('[CRON] Sending 9:15 AM Morning Briefing...');
    try {
      const date = todayIST();
      const summary = await callAPI('GET', `/daily-summary/${date}`);
      
      const chats = await client.getChats();
      const groups = chats.filter(chat => chat.isGroup);
      
      let msgText = `🏗️ *MORNING BRIEFING — ${date}*\n\n`;
      msgText += `Good morning! Here is today's current plan:\n\n`;
      msgText += `${summary.targets || '_No targets set yet._'}\n\n`;
      msgText += `❓ *What else is planned for today?*\nReply with !plan [Desc] | [Qty] to update me.`;

      for (const group of groups) {
        await client.sendMessage(group.id._serialized, msgText);
      }
    } catch (e) {
      console.error('[CRON ERROR]:', e.message);
    }
  }, { scheduled: true, timezone: "Asia/Kolkata" });

  // ── 9:45 AM FINAL WORK PLAN ──────────────────────────────────────────────
  cron.schedule('45 9 * * *', async () => {
    console.log('[CRON] Sending 9:45 AM Final Work Plan...');
    try {
      const date = todayIST();
      const summary = await callAPI('GET', `/daily-summary/${date}`);
      
      const chats = await client.getChats();
      const groups = chats.filter(chat => chat.isGroup);
      
      let msgText = `📋 *FINALIZED WORK PLAN — ${date}*\n\n`;
      msgText += `The following targets are set for today's shift:\n\n`;
      msgText += `${summary.targets || '_No targets confirmed._'}\n\n`;
      msgText += `⚠️ *All work done between 9:00 AM and 5:45 PM will be tracked against these targets.*`;

      for (const group of groups) {
        await client.sendMessage(group.id._serialized, msgText);
      }
    } catch (e) {
      console.error('[CRON ERROR]:', e.message);
    }
  }, { scheduled: true, timezone: "Asia/Kolkata" });
});

// -- MESSAGE LISTENER ----------------------------------------------------------
async function handleWhatsAppMessage(msg) {
  if (shouldSkipHandledMessage(msg)) return;
  const body = msg.body || '';
  const text = body.trim();

  if (msg.from === 'status@broadcast' || msg.from.endsWith('@broadcast') || msg.from.endsWith('@newsletter')) return;
  if (text.startsWith('[')) return;
  if (looksLikeBotReply(text)) return;

  let sender = msg.from.split('@')[0];
  try {
    const contact = await msg.getContact();
    sender = contact.pushname || contact.name || sender;
  } catch (e) {}
  console.log(`[WA] From: ${msg.from} | Msg: ${text.substring(0,30)}`);

  const date = todayIST();
  const isSelfMessage = msg.fromMe && msg.from !== msg.to;
  if (isSelfMessage && !looksLikeUserCommand(text) && !looksLikeVldrText(text)) {
    await logBotMessage({
      sender: `${sender} (self)`,
      chatId: msg.to || msg.from,
      messageType: 'outgoing',
      text: text || '[outgoing media message]',
      status: 'sent',
      savedTo: 'WhatsApp sent message',
      detail: 'Logged only. Self direct messages are not processed as commands.'
    });
    return;
  }

  await logBotMessage({
    sender: isSelfMessage ? `${sender} (self command)` : sender,
    chatId: msg.from,
    messageType: msg.hasMedia ? 'media' : 'text',
    text: text || '[media message]',
    status: 'received',
    savedTo: 'Bot message log'
  });

  if (msg.hasMedia && !msg.fromMe) {
    const media = await msg.downloadMedia();
    if (!media) return;

    // -- RESTRICT FILE TYPES --------------------------------------------------
    // Allowed: Images, Audio (Voice Notes), DOCX, PDF
    const allowedMimes = [
        'image/', 
        'audio/', 
        'application/ogg', 
        'application/pdf',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    ];
    const isAllowed = allowedMimes.some(m => media.mimetype.startsWith(m));
    
    if (!isAllowed) {
        console.log(`[WA] Blocked file type: ${media.mimetype}`);
        await safeReply(msg, '[ERROR] Format not accepted. Only Photos, Voice Notes, PDF, and Word files are allowed.');
        return;
    }

    // -- SENDER RESTRICTION --------------------------------------------------
    // Only allow specific groups or known contacts
    const isGroup = msg.from.endsWith('@g.us');
    if (!isGroup && !msg.fromMe) {
        // Optional: Check if contact is known or if it's the owner
        // For now, we allow group members and the owner
        console.log(`[WA] Restricted: Media from non-group chat ${msg.from}`);
    }

    if (media.mimetype.startsWith('image/')) {
        await safeReply(msg, '[AI] Analyzing site photo...');
        const caption = await analyzeImageWithGemini(media.data, media.mimetype) || 'Site Photo';
        const filename = `wa_${Date.now()}.jpg`;
        await callAPI('POST', `/photo-base64/${date}`, {
            filename: filename,
            base64: media.data,
            caption: `[AI]: ${caption}`,
            source: 'whatsapp',
            sender: sender
        });
        await logBotMessage({
          sender,
          chatId: msg.from,
          messageType: 'photo',
          text: caption,
          status: 'saved',
          savedTo: 'DPR photos',
          savedPath: `/home/ubuntu/apu-dpr/data/photos/${date}/`,
          link: `/photos/${date}/${filename}`
        });
        await safeReply(msg, `[OK] Photo processed!\nDescription: ${caption}`);
        return;
    }
    else if (media.mimetype.startsWith('audio/') || media.mimetype === 'application/ogg') {
        await safeReply(msg, '[VOICE] Listening to voice note...');
        const transcription = await transcribeAudioWithGemini(media.data, media.mimetype);
        if (transcription) {
            await safeReply(msg, `[TRANSCRIPT]:\n${transcription}`);
            processLogic(msg, transcription, sender, date);
        }
        return;
    }
    else if (media.mimetype === 'application/vnd.openxmlformats-officedocument.wordprocessingml.document') {
        await safeReply(msg, '[DOC] Word file received. Saving to project records...');
        const filename = `wa_${Date.now()}_${media.filename || 'doc.docx'}`;
        await callAPI('POST', `/file-base64/${date}`, {
            filename: filename,
            base64: media.data,
            mimeType: media.mimetype,
            source: 'whatsapp',
            sender: sender
        });
        await logBotMessage({
          sender,
          chatId: msg.from,
          messageType: 'document',
          text: filename,
          status: 'saved',
          savedTo: 'DPR documents',
          savedPath: `/home/ubuntu/apu-dpr/data/documents/`
        });
        await safeReply(msg, 'Word document saved and synced to Drive.');
        return;
    }
    else if (media.mimetype === 'application/pdf') {
        await safeReply(msg, '[PDF] PDF document received. Saving to project records...');
        const filename = `wa_${Date.now()}_${media.filename || 'doc.pdf'}`;
        await callAPI('POST', `/file-base64/${date}`, {
            filename: filename,
            base64: media.data,
            mimeType: media.mimetype,
            source: 'whatsapp',
            sender: sender
        });
        await logBotMessage({
          sender,
          chatId: msg.from,
          messageType: 'document',
          text: filename,
          status: 'saved',
          savedTo: 'DPR documents',
          savedPath: `/home/ubuntu/apu-dpr/data/documents/`
        });
        await safeReply(msg, 'PDF document saved and synced to Drive.');
        return;
    }
  }
  await processLogic(msg, text, sender, date);
}

client.on('message_create', handleWhatsAppMessage);
client.on('message', handleWhatsAppMessage);

async function processLogic(msg, text, sender, date) {
  if (!text) return;
  const cleanText = text.replace(/[.,!?;:]+$/, '').trim();
  const cmdToken = cleanText.split(/\s+/)[0] || '';
  const cmd  = cmdToken.toLowerCase();
  const args = text.replace(/^\s*\S+\s*/, '').trim();

  try {
    if (cmdIs(cmd, ['!start', '/start', '!help', '/help', 'help', 'h', '?'])) {
      await safeReply(msg, quickHelpText());
    }
    else if (cmdIs(cmd, ['!vldr', '/vldr', '!v', '/v', 'v', 'vldr'])) {
      const payload = extractVldrPayload(text);
      if (!payload) return await safeReply(msg, 'Use: V then paste vendor labour deployment message');
      await replyVldr(msg, payload, sender, date);
    }
    else if (cmdIs(cmd, ['pm', '!pm', '/pm', 'projectmanager', '!projectmanager', '/projectmanager'])) {
      if (!args) return await safeReply(msg, 'Use: PM your question');
      const aiDraft = await getTeamDraft(`Project Manager: ${args}`);
      await logBotMessage({ sender, chatId: msg.from, command: cmd, messageType: 'ai-team', text: args, status: 'answered', savedTo: 'Project Manager bot' });
      await safeReply(msg, `[PROJECT MANAGER BOT]:\n${aiDraft}`);
    }
    else if (cmdIs(cmd, ['ee', '!ee', '/ee', 'electrical', '!electrical', '/electrical'])) {
      if (!args) return await safeReply(msg, 'Use: EE your question');
      const aiDraft = await getTeamDraft(`Electrical Engineer technical question: ${args}`);
      await logBotMessage({ sender, chatId: msg.from, command: cmd, messageType: 'ai-team', text: args, status: 'answered', savedTo: 'Electrical Engineer bot' });
      await safeReply(msg, `[ELECTRICAL ENGINEER BOT]:\n${aiDraft}`);
    }
    else if (cmdIs(cmd, ['!work', '/work', '!w', '/w', 'w', 'work', 'a', 'add'])) {
      if (!args) return await safeReply(msg, 'Use: A desc|unit|qty|location');
      const p = args.split('|').map(s=>s.trim());
      await callAPI('POST', `/section/${date}/ntwork`, { desc: p[0] || 'Work', unit: p[1]||'', qty: p[2]||'', location: p[3]||'', time: nowTimeIST(), ntItem: true });
      await logBotMessage({ sender, chatId: msg.from, command: cmd, messageType: 'command', text, status: 'saved', savedTo: 'DPR NT Item Work', savedPath: `/home/ubuntu/apu-dpr/data/days/${date}.json` });
      await safeReply(msg, `Saved in NT Item Work`);
    }
    else if (cmdIs(cmd, ['!boqwork', '/boqwork', '!bw', '/bw', 'bw', 'boqwork', 'b', 'boq'])) {
      if (!args) return await safeReply(msg, 'Use: B boq|desc|unit|qty|location');
      const p = args.split('|').map(s=>s.trim());
      await callAPI('POST', `/section/${date}/work`, { boqNo: p[0] || '', desc: p[1] || 'BOQ Work', unit: p[2]||'', qty: p[3]||'', location: p[4]||'', time: nowTimeIST() });
      await logBotMessage({ sender, chatId: msg.from, command: cmd, messageType: 'command', text, status: 'saved', savedTo: 'DPR Today Work / BOQ Billing', savedPath: `/home/ubuntu/apu-dpr/data/days/${date}.json` });
      await safeReply(msg, `Saved in Today's Work / BOQ`);
    }
    else if (cmdIs(cmd, ['!remark', '/remark', '!r', '/r', 'r', 'remark', 'note'])) {
      if (!args) return await safeReply(msg, 'Use: R note');
      await callAPI('POST', `/section/${date}/remarks`, { desc: args || 'Remark', category: '', unit: '', qty: '', time: nowTimeIST() });
      await logBotMessage({ sender, chatId: msg.from, command: cmd, messageType: 'command', text, status: 'saved', savedTo: 'DPR remarks', savedPath: `/home/ubuntu/apu-dpr/data/days/${date}.json` });
      await safeReply(msg, `Saved`);
    }
    else if (cmdIs(cmd, ['!plan', '/plan', '!p', '/p', 'p', 'plan'])) {
      if (!args) return await safeReply(msg, 'Use: P desc|unit|qty');
      const p = args.split('|').map(s=>s.trim());
      await callAPI('POST', `/section/${date}/planning`, { desc: p[0] || 'Plan', unit: p[1]||'', qty: p[2]||'', time: nowTimeIST() });
      await logBotMessage({ sender, chatId: msg.from, command: cmd, messageType: 'command', text, status: 'saved', savedTo: 'DPR planning', savedPath: `/home/ubuntu/apu-dpr/data/days/${date}.json` });
      await safeReply(msg, `Saved`);
    }
    else if (cmd === '!matrecv' || cmd === '/matrecv' || cmd === '!mr' || cmd === '/mr') {
      const p = args.split('|').map(s=>s.trim());
      await callAPI('POST', `/section/${date}/matrecv`, { desc: p[0] || 'Material received', unit: p[1]||'', qty: p[2]||'', time: nowTimeIST() });
      await logBotMessage({ sender, chatId: msg.from, command: cmd, messageType: 'command', text, status: 'saved', savedTo: 'DPR material received', savedPath: `/home/ubuntu/apu-dpr/data/days/${date}.json` });
      await safeReply(msg, `Saved`);
    }
    else if (cmd === '!matreq' || cmd === '/matreq' || cmd === '!mq' || cmd === '/mq') {
      const p = args.split('|').map(s=>s.trim());
      await callAPI('POST', `/section/${date}/matreq`, { desc: p[0] || 'Material required', unit: p[1]||'', qty: p[2]||'', time: nowTimeIST() });
      await logBotMessage({ sender, chatId: msg.from, command: cmd, messageType: 'command', text, status: 'saved', savedTo: 'DPR material required', savedPath: `/home/ubuntu/apu-dpr/data/days/${date}.json` });
      await safeReply(msg, `Saved`);
    }
    else if (cmdIs(cmd, ['!status', '/status', 's', 'status'])) {
      const summary = await callAPI('GET', `/daily-summary/${date}`);
      await safeReply(msg, `Status\nWork: ${summary.work ? 'Yes' : 'Nil'}\nManpower: ${summary.manpowerTotal || 0}\nPhotos: ${summary.photoCount || 0}`);
    }
    else if (cmdIs(cmd, ['!manpower', '/manpower', '!mp', '/mp', 'm', 'mp', 'manpower'])) {
      if (!args) return await safeReply(msg, 'Use: M vendor|sup|skilled|unskilled');
      const p = args.split('|').map(s => s.trim());
      const body = {
        vendor: p[0] || 'Manpower',
        supervisor: parseInt(p[1] || '0', 10) || 0,
        skilled: parseInt(p[2] || '0', 10) || 0,
        unskilled: parseInt(p[3] || '0', 10) || 0,
        time: nowTimeIST()
      };
      const total = body.supervisor + body.skilled + body.unskilled;
      await callAPI('POST', `/manpower/${date}`, body);
      await logBotMessage({ sender, chatId: msg.from, command: cmd, messageType: 'command', text, status: 'saved', savedTo: 'DPR manpower', savedPath: `/home/ubuntu/apu-dpr/data/days/${date}.json` });
      await safeReply(msg, `Saved manpower: ${body.vendor} total ${total}`);
    }
    else if (cmdIs(cmd, ['!dpr', '/dpr', '!d', '/d', 'd', 'dpr'])) {
      await safeReply(msg, `Generating`);
      await axios.get(`${SERVER_URL}/api/docx/${date}`, { responseType: 'arraybuffer', timeout: 30000 });
      await safeReply(msg, `Ready`);
    }
    else if (cmd === '!jmr' || cmd === '/jmr') {
      const res = await axios.get(`${SERVER_URL}/api/jmr-template`, { responseType: 'arraybuffer', timeout: 30000 });
      const media = new MessageMedia(
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        Buffer.from(res.data).toString('base64'),
        'JMR Format, APU.xlsx'
      );
      await safeReply(msg, media);
    }
    else if (cmd === '!approve' || cmd === '/approve' || cmd === '!ok' || cmd === '/ok') {
      if (msg.hasQuotedMsg) {
        const quotedMsg = await msg.getQuotedMessage();
        const draft = pendingWADrafts[quotedMsg.id._serialized];
        if (draft) {
          await safeReply(msg, draft);
          delete pendingWADrafts[quotedMsg.id._serialized];
        }
      } else {
        await callAPI('POST', `/approve/${date}`, { status: 'final', approvedBy: sender });
        await safeReply(msg, `Approved`);
      }
    }
    else if (looksLikeVldrText(text)) {
      await replyVldr(msg, text, sender, date);
    }
    else if (!cmd.startsWith('!') && /\bmadan\b/i.test(text)) {
      console.log(`[TEAM] Routing explicit Madan mention to specialist...`);
      const aiDraft = await getTeamDraft(text);
      const dMsg = await safeReply(msg, `[TEAM ASSISTANT]:\n${aiDraft}\n\n(Reply with !approve to send)`);
      if (dMsg && dMsg.id && dMsg.id._serialized) pendingWADrafts[dMsg.id._serialized] = aiDraft;
    }
  } catch(e) {
    console.error(`[ERROR]:`, e.message);
    await logBotMessage({ sender, chatId: msg.from, command: cmd, messageType: 'error', text, status: 'error', savedTo: 'Bot error', detail: e.response?.data?.detail || e.message });
    await safeReply(msg, `Error: ${e.response?.data?.detail || e.message}`);
  }
}

setWaStatus('starting', 'process boot');
const waStartupTimer = setTimeout(() => {
  if (!waReady && !waHasQr) {
    if (waAuthenticated || waLoadingSeen) {
      console.error('[WA STARTUP WAIT] WhatsApp authenticated/loading but not ready yet. Keeping process alive.');
      setWaStatus(waAuthenticated ? 'authenticated' : 'loading', 'waiting for WhatsApp ready');
      return;
    }
    console.error('[WA STARTUP TIMEOUT] WhatsApp Web did not start authentication/loading. Restarting process.');
    setWaStatus('error', 'startup timeout before auth').finally(() => process.exit(1));
  }
}, 240000);
waStartupTimer.unref();

client.initialize().catch((e) => {
  console.error('[WA INIT ERROR]:', e.message);
  setWaStatus('error', e.message).finally(() => process.exit(1));
});

/**
 * APU DPR Telegram Bot v2.0 — SPCL Bhopal
 * Full featured: DPR entries, BOQ master, progress, DOCX, copylast, dashboard, AI
 */
require('dotenv').config();
const { teamAsk, callKimi } = require('./ai-team');
const TelegramBot = require('node-telegram-bot-api');
const axios = require('axios');
const fs = require('fs');
const path = require('path');

const TOKEN = process.env.TELEGRAM_BOT_TOKEN;
const SERVER_URL = process.env.SERVER_URL || 'http://localhost:3000';
if (!TOKEN || TOKEN === 'YOUR_TELEGRAM_BOT_TOKEN_HERE') { console.error('❌ Set TELEGRAM_BOT_TOKEN in .env'); process.exit(1); }

const bot = new TelegramBot(TOKEN, { polling: true, request: { agentOptions: { keepAlive: true, family: 4 }, timeout: 30000 } });
const Groq = require('groq-sdk');
const groq = process.env.GROQ_API_KEY ? new Groq({ apiKey: process.env.GROQ_API_KEY }) : null;

function todayIST() { return new Date(Date.now() + 5.5*3600000).toISOString().split('T')[0]; }
function yesterdayIST() { return new Date(Date.now() + 5.5*3600000 - 86400000).toISOString().split('T')[0]; }
function nowTimeIST() { return new Date(Date.now() + 5.5*3600000).toLocaleTimeString('en-IN',{hour:'2-digit',minute:'2-digit',hour12:true}); }

async function callAPI(method, endpoint, data) {
  const r = await axios({ method, url: SERVER_URL+'/api'+endpoint, data, headers:{'Content-Type':'application/json'}, timeout:30000 });
  return r.data;
}
function send(chatId, text, opts) { return bot.sendMessage(chatId, text, { parse_mode:'Markdown', ...opts }); }

async function getAIDraft(message, isTechnical = false) {
  try {
    if (isTechnical) {
      return await teamAsk(message);
    } else {
      // Use Kimi for professional drafting and spelling checks
      return await callKimi(`Draft a professional reply for: "${message}". Check spelling and grammar.`);
    }
  } catch(e) {
    console.error("AI Draft Error:", e.message);
    return "⚠️ AI Team is busy. Please try again later.";
  }
}
global.pendingReplies = {};

// ── /start ────────────────────────────────────────────────────────────────────
bot.onText(/\/(start|help)(@\w+)?$/, (msg) => {
  send(msg.chat.id, `🏗️ *APU DPR Bot v2.0 — SPCL Bhopal*

📋 *DPR ENTRY:*
\`/work Desc | Unit | Qty | Loc\`
\`/plan Desc | Unit | Qty\`
\`/matrecv Desc | Unit | Qty\`
\`/matreq Desc | Unit | Qty\`
\`/remark Your text\`
\`/manpower Vendor | Sup | Skilled | Unskilled\`

📦 *BOQ MASTER:*
\`/boqadd SrNo|Desc|Unit|Qty\` _(multi-line OK)_
\`/delboq SrNo\`
\`/editboq SrNo NewDesc | Unit | Qty\`
\`/boqlist\`

📊 *PROGRESS:*
\`/progress SrNo Block Qty\`

📌 *REPORTS:*
\`/dpr\` — send DOCX file
\`/status\` — today summary
\`/dashboard\` — BOQ progress %
\`/copylast\` — copy yesterday data
\`/clearnotes\` — clear today
\`/ailist\` — AI providers
\`/approve\` — finalize DPR
📷 *Silent Save:* Send any photo to save instantly
💡 *Super AI:* Mention 'madan' for drafts or use \`/advise Your Question\` for technical help!`);
});

// ── PHOTO ─────────────────────────────────────────────────────────────────────
bot.on('photo', async (msg) => {
  const chatId=msg.chat.id, date=todayIST(), caption=(msg.caption||'Site photo').trim();
  
  // Restriction: Only groups or authorized users
  const isGroup = msg.chat.type === 'group' || msg.chat.type === 'supergroup';
  if (!isGroup && msg.from.username !== 'madan_mohan') { // Example authorization
    console.log(`[TG] Restricted photo from ${msg.from.username}`);
  }

  const prog = await send(chatId, `📷 Saving photo...\n📅 ${date}`);
  try {
    const photo=msg.photo[msg.photo.length-1];
    const fi=await bot.getFile(photo.file_id);
    const imgRes=await axios.get(`https://api.telegram.org/file/bot${TOKEN}/${fi.file_path}`,{responseType:'arraybuffer',timeout:30000});
    const ext=(fi.file_path.split('.').pop()||'jpg').toLowerCase();
    const fname=`tg_${Date.now()}_${photo.file_unique_id}.${ext}`;
    await callAPI('POST',`/photo-base64/${date}`,{filename:fname,base64:Buffer.from(imgRes.data).toString('base64'),caption,source:'telegram',sender:msg.from.first_name});
    await bot.editMessageText(`✅ *Saved*`,{chat_id:chatId,message_id:prog.message_id,parse_mode:'Markdown'});
  } catch(e) { await bot.editMessageText(`❌ ${e.message}`,{chat_id:chatId,message_id:prog.message_id}); }
});

// ── DOCUMENT (RESTRICTED) ─────────────────────────────────────────────────────
bot.on('document', async (msg) => {
  const chatId = msg.chat.id;
  const fileName = msg.document.file_name || '';
  const mime = msg.document.mime_type || '';
  const ext = fileName.split('.').pop().toLowerCase();

  const allowedExts = ['docx', 'pdf', 'jpg', 'png', 'jpeg'];
  const restrictedExts = ['dwg', 'dxf'];

  if (restrictedExts.includes(ext)) {
    send(chatId, `❌ *Format Rejected:* .${ext.toUpperCase()} files are not allowed. Please send photos, PDFs, or Word files.`);
    return;
  }

  if (ext === 'docx' || ext === 'pdf') {
    const label = ext.toUpperCase();
    const prog = await send(chatId, `📄 *${label} document received:* ${fileName}. Processing...`);
    try {
      const fi = await bot.getFile(msg.document.file_id);
      const res = await axios.get(`https://api.telegram.org/file/bot${TOKEN}/${fi.file_path}`, { responseType: 'arraybuffer', timeout: 30000 });
      const fname = `tg_${Date.now()}_${fileName}`;
      await callAPI('POST', `/file-base64/${todayIST()}`, {
        filename: fname,
        base64: Buffer.from(res.data).toString('base64'),
        mimeType: mime,
        source: 'telegram',
        sender: msg.from.first_name
      });
      await bot.editMessageText(`✅ *${label} saved!* ${fileName}\n☁️ Syncing to Drive...`, { chat_id: chatId, message_id: prog.message_id, parse_mode: 'Markdown' });
    } catch (e) {
      await bot.editMessageText(`❌ ${e.message}`, { chat_id: chatId, message_id: prog.message_id });
    }
    return;
  }
});

// ── DPR SECTION ENTRIES ───────────────────────────────────────────────────────
const SEC_CMDS = {
  work:     { endpoint:'work',     label:'Work',     usage:'/work Desc | Unit | Qty | Loc', emoji:'✅', fields:['desc','unit','qty','location'] },
  plan:     { endpoint:'planning', label:'Plan',     usage:'/plan Desc | Unit | Qty',       emoji:'📅', fields:['desc','unit','qty'] },
  matrecv:  { endpoint:'matrecv',  label:'Mat Rcvd', usage:'/matrecv Desc | Unit | Qty',    emoji:'📦', fields:['desc','unit','qty'] },
  matreq:   { endpoint:'matreq',   label:'Mat Reqd', usage:'/matreq Desc | Unit | Qty',     emoji:'🔧', fields:['desc','unit','qty'] },
  remark:   { endpoint:'remarks',  label:'Remark',   usage:'/remark Text',                  emoji:'💬', fields:['desc'] },
};

for (const [cmd, cfg] of Object.entries(SEC_CMDS)) {
  const regex = new RegExp(`\\/${cmd}(@\\w+)?\\s+(.+)`, 's');
  bot.onText(regex, async (msg, match) => {
    const chatId=msg.chat.id, date=todayIST();
    const parts = match[2].split('|').map(s=>s.trim());
    if (!parts[0]) { send(chatId, `❌ Usage: \`${cfg.usage}\``); return; }
    try {
      const body = { time: nowTimeIST() };
      cfg.fields.forEach((f,i) => { body[f] = parts[i] || ''; });
      if (cmd==='remark') { body.category=''; body.unit=''; body.qty=''; }
      await callAPI('POST', `/section/${date}/${cfg.endpoint}`, body);
      send(chatId, `✅ *Saved*`);
    } catch(e) { send(chatId, `❌ ${e.message}`); }
  });
}

// ── /manpower ─────────────────────────────────────────────────────────────────
bot.onText(/\/manpower(@\w+)?\s+(.+)/s, async (msg, match) => {
  const chatId=msg.chat.id, date=todayIST();
  const p = match[2].split('|').map(s=>s.trim());
  if (!p[0]) { send(chatId, '❌ `/manpower Vendor | Sup | Skilled | Unskilled`'); return; }
  try {
    const tot=(parseInt(p[1])||0)+(parseInt(p[2])||0)+(parseInt(p[3])||0);
    await callAPI('POST',`/manpower/${date}`,{vendor:p[0],supervisor:parseInt(p[1])||0,skilled:parseInt(p[2])||0,unskilled:parseInt(p[3])||0,time:nowTimeIST()});
    send(chatId, `✅ *Manpower Added!* 👷 ${p[0]} — Total: *${tot}*`);
  } catch(e) { send(chatId, `❌ ${e.message}`); }
});

// ═══════════════════════════════════════════════════════════════════════════════
// BOQ MASTER COMMANDS
// ═══════════════════════════════════════════════════════════════════════════════

// /boqadd — bulk add (one per line: SrNo|Desc|Unit|Qty)
bot.onText(/\/boqadd(@\w+)?\s+(.+)/s, async (msg, match) => {
  const chatId=msg.chat.id;
  const lines = match[2].split('\n').map(l=>l.trim()).filter(l=>l);
  const items = [];
  for (const line of lines) {
    const p = line.split('|').map(s=>s.trim());
    if (p.length>=2) items.push({ srNo:p[0], desc:p[1], unit:p[2]||'NOS', qty:p[3]||'0', building:'GENERAL', subHead:'MAIN' });
  }
  if (!items.length) { send(chatId, '❌ Usage:\n`/boqadd B001|32mm Conduit|MTR|500`\nMulti-line OK'); return; }
  try {
    const r = await callAPI('POST','/boq/bulk', items);
    send(chatId, `✅ *${r.count||items.length} BOQ items added!*`);
  } catch(e) { send(chatId, `❌ ${e.message}`); }
});

// /delboq SrNo
bot.onText(/\/delboq(@\w+)?\s+(.+)/, async (msg, match) => {
  const chatId=msg.chat.id, srNo=match[2].trim().toUpperCase();
  try {
    // Find the full key by searching BOQ
    const boq = await callAPI('GET','/boq');
    const key = Object.keys(boq).find(k => k.endsWith('|'+srNo));
    if (!key) { send(chatId, `❌ BOQ item *${srNo}* not found`); return; }
    await callAPI('DELETE','/boq/'+encodeURIComponent(key));
    send(chatId, `🗑️ *Deleted BOQ:* ${srNo} — ${boq[key].desc}`);
  } catch(e) { send(chatId, `❌ ${e.message}`); }
});

// /editboq SrNo NewDesc | Unit | Qty
bot.onText(/\/editboq(@\w+)?\s+(\S+)\s+(.+)/s, async (msg, match) => {
  const chatId=msg.chat.id, srNo=match[2].trim().toUpperCase();
  const parts = match[3].split('|').map(s=>s.trim());
  try {
    const boq = await callAPI('GET','/boq');
    const key = Object.keys(boq).find(k => k.endsWith('|'+srNo));
    if (!key) { send(chatId, `❌ BOQ *${srNo}* not found`); return; }
    const old = boq[key];
    await callAPI('POST','/boq',{
      srNo, desc: parts[0]||old.desc, unit: parts[1]||old.unit, qty: parts[2]||old.qty,
      building: old.building||'GENERAL', subHead: old.subHead||'MAIN',
      materialStatus: old.materialStatus||'Pending', fileName: old.fileName||'Edited'
    });
    send(chatId, `✅ *BOQ ${srNo} updated!*\n📝 ${parts[0]||old.desc}\n📏 ${parts[2]||old.qty} ${parts[1]||old.unit}`);
  } catch(e) { send(chatId, `❌ ${e.message}`); }
});

// /boqlist
bot.onText(/\/boqlist(@\w+)?$/, async (msg) => {
  const chatId=msg.chat.id;
  try {
    const boq = await callAPI('GET','/boq');
    const keys = Object.keys(boq);
    if (!keys.length) { send(chatId, '📦 No BOQ items yet. Use `/boqadd` to add.'); return; }
    let text = `📦 *BOQ Master — ${keys.length} items*\n\n`;
    const sorted = keys.sort((a,b) => { const na=parseFloat(boq[a].srNo)||0, nb=parseFloat(boq[b].srNo)||0; return na-nb; });
    for (const k of sorted.slice(0,40)) {
      const it = boq[k];
      text += `*#${it.srNo}* ${it.desc}\n  📏 ${it.qty} ${it.unit} | ${it.materialStatus||'Pending'}\n`;
    }
    if (keys.length>40) text += `\n_...and ${keys.length-40} more_`;
    if (text.length>4000) { const chunks=text.match(/.{1,4000}/gs); for(const c of chunks) send(chatId,c); }
    else send(chatId, text);
  } catch(e) { send(chatId, `❌ ${e.message}`); }
});

// ═══════════════════════════════════════════════════════════════════════════════
// BOQ PROGRESS
// ═══════════════════════════════════════════════════════════════════════════════
// /progress SrNo Block Qty
bot.onText(/\/progress(@\w+)?\s+(\S+)\s+(\S+)\s+(\S+)/, async (msg, match) => {
  const chatId=msg.chat.id, srNo=match[2].toUpperCase(), block=match[3].toUpperCase(), qty=parseFloat(match[4]);
  if (!qty || isNaN(qty)) { send(chatId, '❌ Usage: `/progress B001 CSS 50`'); return; }
  try {
    await callAPI('POST','/boqdata',{ building:block, boqNo:srNo, qty, date:todayIST() });
    send(chatId, `✅ *Progress logged!*\n📦 #${srNo} → ${qty} units @ ${block}`);
  } catch(e) { send(chatId, `❌ ${e.message}`); }
});

// ═══════════════════════════════════════════════════════════════════════════════
// REPORTS
// ═══════════════════════════════════════════════════════════════════════════════

// /status
bot.onText(/\/status(@\w+)?$/, async (msg) => {
  const chatId=msg.chat.id, date=todayIST();
  try {
    const [entries, status, manpower, photos] = await Promise.all([
      callAPI('GET',`/entries/${date}`), callAPI('GET',`/status/${date}`),
      callAPI('GET',`/manpower/${date}`), callAPI('GET',`/photos/${date}`)
    ]);
    const cnt = k => (entries[k]||[]).length;
    const totalMP = (manpower||[]).reduce((s,r)=>s+(Number(r.supervisor)||0)+(Number(r.skilled)||0)+(Number(r.unskilled)||0),0);
    const sEmoji = status.status==='final'?'✅ FINAL':status.status==='pending_approval'?'⏳ PENDING':'📝 DRAFT';
    send(chatId, `📊 *DPR Status — ${date}*\nStatus: *${sEmoji}*\n\n✅ Work: ${cnt('work')} | 📅 Plan: ${cnt('planning')}\n📦 Rcvd: ${cnt('matrecv')} | 🔧 Reqd: ${cnt('matreq')}\n💬 Remarks: ${cnt('remarks')}\n👷 Manpower: ${totalMP}\n📷 Photos: ${(photos||[]).length}\n${status.status==='pending_approval'?'\n⚠️ */approve* before 7:10 PM!':''}`);
  } catch(e) { send(chatId, `❌ ${e.message}`); }
});

// /dpr — Generate and send DOCX file
bot.onText(/\/dpr(@\w+)?$/, async (msg) => {
  const chatId=msg.chat.id, date=todayIST();
  await send(chatId, `⏳ Generating DOCX for ${date}...`);
  try {
    // First send text summary
    const [entries, manpower] = await Promise.all([callAPI('GET',`/entries/${date}`), callAPI('GET',`/manpower/${date}`)]);
    let text = `📋 *DPR — ${date}*\n_APU SPCL Bhopal_\n\n`;
    const secs = {work:"✅ WORK DONE",planning:"📅 TOMORROW'S PLAN",matrecv:"📦 MAT RECEIVED",matreq:"🔧 MAT REQUIRED",remarks:"💬 REMARKS"};
    for (const [k,label] of Object.entries(secs)) {
      const items=entries[k]||[];
      text += `*${label}*\n`;
      if (!items.length) text += '_NIL_\n';
      else items.forEach((e,i) => { text += `${i+1}. ${e.desc||e.text||''} ${e.qty?'— '+e.qty+' '+(e.unit||''):''}${e.location?' @ '+e.location:''}\n`; });
      text += '\n';
    }
    text += `*👷 MANPOWER*\n`;
    if (!manpower||!manpower.length) text += '_NIL_\n';
    else { manpower.forEach(r=>{text+=`• ${r.vendor}: S=${r.supervisor||0} Sk=${r.skilled||0} U=${r.unskilled||0}\n`;}); }

    if (text.length>4000) { const ch=text.match(/.{1,4000}/gs); for(const c of ch) send(chatId,c); }
    else send(chatId, text);

    // Now download and send DOCX file
    const docxUrl = `${SERVER_URL}/api/docx/${date}`;
    const docxRes = await axios.get(docxUrl, { responseType: 'arraybuffer', timeout: 30000 });
    const tmpPath = path.join(__dirname, `DPR_${date}.docx`);
    fs.writeFileSync(tmpPath, Buffer.from(docxRes.data));
    await bot.sendDocument(chatId, tmpPath, { caption: `📄 DPR ${date} — APU SPCL Bhopal` });
    fs.unlinkSync(tmpPath);
  } catch(e) { send(chatId, `❌ DOCX Error: ${e.message}`); }
});

// /dashboard — BOQ progress summary
bot.onText(/\/dashboard(@\w+)?$/, async (msg) => {
  const chatId=msg.chat.id;
  try {
    const [boq, prog] = await Promise.all([callAPI('GET','/boq'), callAPI('GET','/boqdata')]);
    const keys = Object.keys(boq);
    if (!keys.length) { send(chatId, '📊 No BOQ items. Use `/boqadd` first.'); return; }
    let text = `📊 *BOQ Dashboard*\n\n`;
    let totalItems=0, doneItems=0;
    for (const k of keys) {
      const it=boq[k]; const total=parseFloat(it.qty)||0; if(total<=0) continue;
      totalItems++;
      let done=0;
      if (prog[it.building] && prog[it.building][it.srNo]) {
        prog[it.building][it.srNo].forEach(p=>{done+=parseFloat(p.qty)||0;});
      }
      const pct = Math.min(100,(done/total*100)).toFixed(1);
      const bar = '█'.repeat(Math.round(pct/10))+'░'.repeat(10-Math.round(pct/10));
      if (done>=total) doneItems++;
      text += `*#${it.srNo}* ${it.desc.substring(0,30)}\n${bar} ${pct}% (${done}/${total})\n`;
    }
    text += `\n📈 *Overall: ${doneItems}/${totalItems} items complete*`;
    if (text.length>4000) { const ch=text.match(/.{1,4000}/gs); for(const c of ch) send(chatId,c); }
    else send(chatId, text);
  } catch(e) { send(chatId, `❌ ${e.message}`); }
});

// /copylast — Copy yesterday's entries to today
bot.onText(/\/copylast(@\w+)?$/, async (msg) => {
  const chatId=msg.chat.id, today=todayIST(), yesterday=yesterdayIST();
  try {
    const ydayData = await callAPI('GET',`/entries/${yesterday}`);
    if (!ydayData || !Object.keys(ydayData).length) { send(chatId, `❌ No data found for ${yesterday}`); return; }
    let count=0;
    for (const [sec, items] of Object.entries(ydayData)) {
      if (!Array.isArray(items)) continue;
      for (const item of items) {
        const body = { ...item, time: nowTimeIST() }; delete body.sr;
        await callAPI('POST', `/section/${today}/${sec}`, body);
        count++;
      }
    }
    // Also copy manpower
    const mpData = await callAPI('GET',`/manpower/${yesterday}`);
    if (mpData && mpData.length) {
      for (const mp of mpData) {
        await callAPI('POST',`/manpower/${today}`,{...mp, time:nowTimeIST()});
        count++;
      }
    }
    send(chatId, `✅ *Copied ${count} entries from ${yesterday} → ${today}*\nYou can now edit individual items on the web UI.`);
  } catch(e) { send(chatId, `❌ ${e.message}`); }
});

// /clearnotes — Clear today's entries
bot.onText(/\/clearnotes(@\w+)?$/, async (msg) => {
  const chatId=msg.chat.id, date=todayIST();
  try {
    await callAPI('DELETE',`/entries/${date}`);
    send(chatId, `🗑️ *All entries cleared for ${date}*`);
  } catch(e) { send(chatId, `❌ ${e.message}`); }
});

// /approve
bot.onText(/\/approve(@\w+)?$/, async (msg) => {
  const chatId=msg.chat.id, date=todayIST();
  try {
    const st = await callAPI('GET',`/status/${date}`);
    if (st.status==='final') { send(chatId,`✅ Already finalized by ${st.approvedBy||'—'}`); return; }
    const name = `${msg.from.first_name}${msg.from.last_name?' '+msg.from.last_name:''} (Telegram)`;
    const r = await callAPI('POST',`/approve/${date}`,{approvedBy:name});
    if (r.ok) send(chatId, `✅ *DPR APPROVED & FINALIZED!*\n📅 ${date}\n👤 ${msg.from.first_name}\n📄 DOCX saved & uploaded`);
  } catch(e) { send(chatId, `❌ ${e.message}`); }
});

// /meeting — Handle meeting notes
bot.onText(/\/meeting(@\w+)?\s+(.+)/s, async (msg, match) => {
  const chatId=msg.chat.id;
  const prog = await send(chatId, `📝 *Gemini is organizing meeting tasks...*`);
  try {
    const tasks = await teamAsk(`Meeting Notes: ${match[2]}. Summarize key decisions and create a task list.`);
    await bot.editMessageText(`✅ *Meeting Summary & Tasks:*\n\n${tasks}`, { chat_id: chatId, message_id: prog.message_id, parse_mode: 'Markdown' });
  } catch(e) { await bot.editMessageText(`❌ ${e.message}`, { chat_id: chatId, message_id: prog.message_id }); }
});

// /ailist — Show AI providers
bot.onText(/\/ailist(@\w+)?$/, async (msg) => {
  const chatId=msg.chat.id;
  const hasGemini = !!process.env.GEMINI_API_KEY;
  send(chatId, `🧠 *AI Providers Status*

🤖 *Gemini Flash* — ${hasGemini?'✅ Active':'❌ Not configured'}
   _Used for: AI draft replies when "madan" mentioned_
   ${hasGemini?'':'Set GEMINI\\_API\\_KEY in .env to enable'}

🆓 *Free AI Bots (Telegram):*
• [DeepSeek](https://t.me/deepseek_gidbot) — Explanations & answers
• [ChatGPT](https://t.me/chatgpt_gidbot) — General AI chat
• [NanoBanana](https://t.me/nanobanana_gidbot) — Image generation

💡 _Mention "madan" in any message for AI draft reply_`);
});

// /photos — photo count
bot.onText(/\/photos(@\w+)?$/, async (msg) => {
  const chatId=msg.chat.id, date=todayIST();
  try {
    const photos = await callAPI('GET',`/photos/${date}`);
    if (!photos||!photos.length) { send(chatId, `📷 No photos for ${date}. Send a photo to add!`); return; }
    send(chatId, `📷 *${photos.length} photos for ${date}:*\n\n`+photos.map((p,i)=>`${i+1}. ${p.caption||'Site photo'} — _${p.time||''}_`).join('\n'));
  } catch(e) { send(chatId, `❌ ${e.message}`); }
});

// ── AI MENTION & CALLBACK ─────────────────────────────────────────────────────
bot.on('message', async (msg) => {
  if (!msg.text || msg.text.startsWith('/')) return;
  const text = msg.text.toLowerCase();
  if (text.includes('madan')) {
    const draft = await getAIDraft(msg.text);
    const opts = { reply_to_message_id: msg.message_id, reply_markup: { inline_keyboard: [
      [{ text:'✅ Approve & Send', callback_data:`ap_${msg.message_id}` }],
      [{ text:'❌ Reject', callback_data:`rj_${msg.message_id}` }]
    ]}};
    global.pendingReplies[msg.message_id] = { draft, chatId: msg.chat.id };
    send(msg.chat.id, `🤖 *AI Draft (Waiting for Madan):*\n\n${draft}`, opts);
  }
});

// /advise Your Question — Super AI technical advice (Groq)
bot.onText(/\/advise(@\w+)?\s+(.+)/s, async (msg, match) => {
  const chatId=msg.chat.id;
  const prog = await send(chatId, `🧠 *Super AI is analyzing...*`);
  try {
    const advice = await getAIDraft(match[2], true);
    await bot.editMessageText(`🧠 *Super AI Advice:*\n\n${advice}`, { chat_id: chatId, message_id: prog.message_id, parse_mode: 'Markdown' });
  } catch(e) { await bot.editMessageText(`❌ ${e.message}`, { chat_id: chatId, message_id: prog.message_id }); }
});

bot.on('callback_query', async (query) => {
  const data=query.data, msgId=query.message.message_id, chatId=query.message.chat.id;
  if (data.startsWith('ap_')) {
    const origId=data.split('_')[1], d=global.pendingReplies[origId];
    if (d) { await send(chatId,d.draft,{reply_to_message_id:origId}); await bot.editMessageText('✅ *Sent*',{chat_id:chatId,message_id:msgId,parse_mode:'Markdown'}); delete global.pendingReplies[origId]; }
    else await bot.answerCallbackQuery(query.id,{text:'Expired',show_alert:true});
  } else if (data.startsWith('rj_')) {
    const origId=data.split('_')[1];
    await bot.editMessageText('❌ *Rejected*',{chat_id:chatId,message_id:msgId,parse_mode:'Markdown'});
    delete global.pendingReplies[origId];
  }
});

// ── ERROR HANDLING ────────────────────────────────────────────────────────────
bot.on('polling_error', (err) => {
  if (err.code==='ETELEGRAM'&&err.message.includes('404')) console.error('❌ Invalid bot token!');
  else console.error('[BOT] Poll error:',err.message);
});
bot.on('error', (err) => console.error('[BOT] Error:',err.message));

// ── STARTUP ───────────────────────────────────────────────────────────────────
console.log('');
console.log('╔════════════════════════════════════════════════════╗');
console.log('║   🤖 APU DPR TELEGRAM BOT v2.0 — SPCL Bhopal     ║');
console.log('║   Status: POLLING for messages...                 ║');
console.log('║   Group chat: ✅ Supported (@botname commands)    ║');
console.log('╚════════════════════════════════════════════════════╝');
console.log('');

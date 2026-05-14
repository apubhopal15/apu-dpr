// ============================================================
//  APU BHOPAL — DPR WEB DASHBOARD (FIXED)
//  Matches index.js bot data structure exactly
//  Run: node dashboard.js
//  Access: http://YOUR_ORACLE_IP:3000
// ============================================================
'use strict';
const express = require('express');
const fs      = require('fs');
const path    = require('path');
const multer  = require('multer');
const app     = express();

app.use(express.json());
app.use(express.static(path.join(__dirname, 'public')));

const BASE         = '/home/ubuntu/dpr-bot';
const BOQ_FILE     = path.join(BASE, 'boq.json');
const DATA_FILE    = path.join(BASE, 'data.json');
const ENTRY_FILE   = path.join(BASE, 'entries.json');
const PHOTO_FILE   = path.join(BASE, 'photo_log.json');
const MANPOWER_FILE= path.join(BASE, 'manpower.json');
const PERMIT_FILE  = path.join(BASE, 'permits.json');

const upload = multer({ dest: '/tmp/' });

function rj(f)     { try { return JSON.parse(fs.readFileSync(f,'utf8')); } catch { return {}; } }
function wj(f,d)   { fs.writeFileSync(f, JSON.stringify(d,null,2)); }

const VALID_SEC = ['work','planning','matrecv','matreq','remarks'];

// ── BOQ ──────────────────────────────────
app.get('/api/boq', (req,res) => res.json(rj(BOQ_FILE)));
app.post('/api/boq', (req,res) => {
  const { boqNo, desc, unit, qty } = req.body;
  if(!boqNo||!desc||!unit||!qty) return res.status(400).json({error:'All fields required'});
  const boq = rj(BOQ_FILE);
  boq[boqNo.toUpperCase().trim()] = { desc:desc.trim(), unit:unit.trim().toUpperCase(), qty:parseFloat(qty) };
  wj(BOQ_FILE, boq); res.json({ok:true});
});
app.delete('/api/boq/:no', (req,res) => {
  const boq = rj(BOQ_FILE);
  delete boq[req.params.no.toUpperCase()];
  wj(BOQ_FILE, boq); res.json({ok:true});
});

// BOQ Bulk upload (CSV/text)
app.post('/api/boq/bulk', (req,res) => {
  const { text } = req.body;
  if(!text) return res.status(400).json({error:'text required'});
  const boq = rj(BOQ_FILE);
  let count = 0;
  text.split('\n').forEach(line => {
    const p = line.split(/[|,\t]/).map(s=>s.trim());
    if(p.length >= 4 && p[0] && !isNaN(parseFloat(p[3]))) {
      boq[p[0].toUpperCase()] = { desc:p[1], unit:p[2].toUpperCase(), qty:parseFloat(p[3]) };
      count++;
    }
  });
  wj(BOQ_FILE, boq); res.json({ok:true, count});
});

// ── ENTRIES ───────────────────────────────
function emptyDay() { return {work:[],planning:[],matrecv:[],matreq:[],remarks:[]}; }

app.get('/api/entries', (req,res) => {
  const all = rj(ENTRY_FILE);
  res.json(Object.keys(all).sort().reverse());
});
app.get('/api/entries/:date', (req,res) => {
  const all = rj(ENTRY_FILE);
  const d   = all[req.params.date];
  const def = emptyDay();
  if(!d) return res.json(def);
  if(Array.isArray(d)) return res.json({...def, work:d});
  res.json({...def,...d});
});
app.post('/api/section/:date/:section', (req,res) => {
  const {date,section} = req.params;
  if(!VALID_SEC.includes(section)) return res.status(400).json({error:'Invalid section'});
  const {desc,unit,qty,time} = req.body;
  if(!desc) return res.status(400).json({error:'desc required'});
  const all = rj(ENTRY_FILE);
  if(!all[date]||Array.isArray(all[date])) all[date]=emptyDay();
  if(!all[date][section]) all[date][section]=[];
  const arr = all[date][section];
  arr.push({sr:arr.length+1, desc:desc.trim(), unit:(unit||'').trim(),
    qty:(qty||'').toString().trim(),
    time:time||new Date().toLocaleTimeString('en-IN',{hour:'2-digit',minute:'2-digit',hour12:true}),
    by:'Dashboard'});
  wj(ENTRY_FILE,all); res.json({ok:true});
});
app.put('/api/section/:date/:section/:idx', (req,res) => {
  const {date,section,idx} = req.params;
  if(!VALID_SEC.includes(section)) return res.status(400).json({error:'Invalid section'});
  const all = rj(ENTRY_FILE); const i=parseInt(idx);
  if(!all[date]?.[section]?.[i]) return res.status(404).json({error:'Not found'});
  const {desc,unit,qty} = req.body;
  if(desc!==undefined) all[date][section][i].desc=desc.trim();
  if(unit!==undefined) all[date][section][i].unit=unit.trim();
  if(qty!==undefined)  all[date][section][i].qty=qty.toString().trim();
  all[date][section][i].by='Dashboard (edited)';
  wj(ENTRY_FILE,all); res.json({ok:true});
});
app.delete('/api/section/:date/:section/:idx', (req,res) => {
  const {date,section,idx} = req.params;
  if(!VALID_SEC.includes(section)) return res.status(400).json({error:'Invalid section'});
  const all = rj(ENTRY_FILE); const i=parseInt(idx);
  if(!all[date]?.[section]) return res.status(404).json({error:'Not found'});
  all[date][section].splice(i,1);
  all[date][section].forEach((e,j)=>e.sr=j+1);
  wj(ENTRY_FILE,all); res.json({ok:true});
});
app.delete('/api/entries/:date', (req,res) => {
  const all=rj(ENTRY_FILE); all[req.params.date]=emptyDay();
  wj(ENTRY_FILE,all); res.json({ok:true});
});

// ── BOQ PROGRESS ──────────────────────────
app.get('/api/boqdata', (req,res) => res.json(rj(DATA_FILE)));
app.post('/api/boqdata', (req,res) => {
  const {building,boqNo,qty,date}=req.body;
  if(!building||!boqNo||!qty) return res.status(400).json({error:'building,boqNo,qty required'});
  const boq=rj(BOQ_FILE);
  if(!boq[boqNo.toUpperCase()]) return res.status(400).json({error:'BOQ not found'});
  const data=rj(DATA_FILE); const b=building.toUpperCase(); const n=boqNo.toUpperCase();
  if(!data[b]) data[b]={};
  if(!data[b][n]) data[b][n]=[];
  const d=date||new Date().toLocaleDateString('en-IN',{day:'2-digit',month:'2-digit',year:'numeric'}).split('/').reverse().join('-');
  data[b][n].push({date:d,qty:parseFloat(qty)});
  wj(DATA_FILE,data); res.json({ok:true});
});
app.delete('/api/boqdata/:b/:n/:idx', (req,res) => {
  const data=rj(DATA_FILE); const {b,n,idx}=req.params;
  const B=b.toUpperCase(); const N=n.toUpperCase();
  if(!data[B]?.[N]) return res.status(404).json({error:'Not found'});
  data[B][N].splice(parseInt(idx),1);
  wj(DATA_FILE,data); res.json({ok:true});
});

// ── PHOTOS ────────────────────────────────
app.get('/api/photos', (req,res) => res.json(rj(PHOTO_FILE)));
app.get('/api/photos/:date', (req,res) => {
  const pl=rj(PHOTO_FILE); res.json(pl[req.params.date]||[]);
});

// ── MANPOWER ──────────────────────────────
app.get('/api/manpower/:date', (req,res) => {
  const mp=rj(MANPOWER_FILE); res.json(mp[req.params.date]||[]);
});
app.post('/api/manpower/:date', (req,res) => {
  const {vendor,skilled,unskilled,supervisor}=req.body;
  if(!vendor) return res.status(400).json({error:'vendor required'});
  const mp=rj(MANPOWER_FILE); const date=req.params.date;
  if(!mp[date]) mp[date]=[];
  mp[date].push({vendor:vendor.trim(), skilled:parseInt(skilled)||0, unskilled:parseInt(unskilled)||0, supervisor:parseInt(supervisor)||0,
    time:new Date().toLocaleTimeString('en-IN',{hour:'2-digit',minute:'2-digit',hour12:true})});
  wj(MANPOWER_FILE,mp); res.json({ok:true});
});
app.delete('/api/manpower/:date/:idx', (req,res) => {
  const mp=rj(MANPOWER_FILE); const {date,idx}=req.params;
  if(!mp[date]) return res.status(404).json({error:'Not found'});
  mp[date].splice(parseInt(idx),1);
  wj(MANPOWER_FILE,mp); res.json({ok:true});
});

// ── WORK PERMITS ──────────────────────────
app.get('/api/permits/:date', (req,res) => {
  const pm=rj(PERMIT_FILE); res.json(pm[req.params.date]||[]);
});
app.post('/api/permits/:date', (req,res) => {
  const {type,location,issuer,number,status}=req.body;
  if(!type||!location) return res.status(400).json({error:'type,location required'});
  const pm=rj(PERMIT_FILE); const date=req.params.date;
  if(!pm[date]) pm[date]=[];
  pm[date].push({type,location:location.trim(),issuer:(issuer||'').trim(),
    number:(number||'').trim(),status:status||'Open',
    time:new Date().toLocaleTimeString('en-IN',{hour:'2-digit',minute:'2-digit',hour12:true})});
  wj(PERMIT_FILE,pm); res.json({ok:true});
});
app.delete('/api/permits/:date/:idx', (req,res) => {
  const pm=rj(PERMIT_FILE); const {date,idx}=req.params;
  if(!pm[date]) return res.status(404).json({error:'Not found'});
  pm[date].splice(parseInt(idx),1);
  wj(PERMIT_FILE,pm); res.json({ok:true});
});

app.get('/', (req,res) => {
  res.send(fs.readFileSync(path.join(BASE,'dashboard.html'),'utf8'));
});

const PORT = process.env.PORT || 3000;
app.listen(PORT,'0.0.0.0',()=>console.log(`Dashboard running at http://0.0.0.0:${PORT}`));

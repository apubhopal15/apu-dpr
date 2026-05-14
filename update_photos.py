import os

path = r'c:\Users\madan\.gemini\antigravity\scratch\apu-dpr-server\index.html'

with open(path, 'r', encoding='utf-8', errors='ignore') as f:
    content = f.read()

start_marker = 'async function loadPhotos(){'
end_marker = 'async function deletePhoto(idx){'
idx1 = content.find(end_marker)
idx2 = content.find('</script>', idx1)

if start_marker in content and idx1 != -1:
    new_code = """async function loadPhotos(){
  var d=document.getElementById('photoDate').value; if(!d)return;
  var data=await api('GET','/api/photos/'+d);
  var el=document.getElementById('photoGrid');
  var title=document.getElementById('photoGridTitle');
  if(title) {
    title.innerHTML = '📷 Photos for '+d+(data&&data.length?' ('+data.length+')':'') + 
      (data && data.length ? ' <button class="btn bd bs" style="margin-left:15px; font-size:11px;" onclick="deleteSelectedPhotos()">🗑️ Delete Selected</button>' : '');
  }

  if(!data||!data.length){
    el.innerHTML='<div class="empty">No photos for '+d+'.<br>📷 Upload above or send to Telegram bot.</div>';
    return;
  }

  el.innerHTML='<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:12px;">'+
  data.map(function(p,i){
    var srcBadge = p.source==='telegram'
      ? '<span style="background:#229ed920;color:#229ed9;border:1px solid #229ed940;border-radius:10px;padding:1px 6px;font-size:9px;font-weight:700;">✈ TELEGRAM</span>'
      : '<span style="background:#f0a50020;color:var(--accent);border:1px solid #f0a50040;border-radius:10px;padding:1px 6px;font-size:9px;font-weight:700;">🌐 WEB</span>';
    var driveBadge = p.driveId
      ? '<span style="background:#3fb95020;color:var(--green);border:1px solid #3fb95040;border-radius:10px;padding:1px 6px;font-size:9px;font-weight:700;margin-left:3px;">☁ ✅</span>'
      : '<span style="background:#8b949e15;color:var(--muted);border:1px solid #8b949e30;border-radius:10px;padding:1px 6px;font-size:9px;margin-left:3px;">☁ ...</span>';
    var imgUrl = p.url || p.path || '';
    return '<div style="background:var(--bg);border:1px solid var(--border);border-radius:10px;overflow:hidden;">'+
      '<div style="position:relative;aspect-ratio:4/3;background:#000;overflow:hidden;">'+
        '<img src="'+imgUrl+'" '+
          'style="width:100%;height:100%;object-fit:cover;display:block;cursor:pointer;" '+
          'onclick="openPhotoFull(\\''+imgUrl+'\\')" '+
          'onerror="this.style.display=\\'none\\';this.nextSibling.style.display=\\'flex\\'">'+
        '<div style="display:none;align-items:center;justify-content:center;height:100%;color:var(--muted);font-size:11px;">⚠️ No preview</div>'+
        '<input type="checkbox" class="photo-select" value="'+i+'" style="position:absolute;top:6px;left:6px;width:18px;height:18px;cursor:pointer;accent-color:var(--accent);">'+
        '<div style="position:absolute;top:6px;right:6px;display:flex;gap:4px;">'+
          '<button onclick="editPhoto('+i+',\\''+p.caption+'\\')" title="Edit Caption" '+
            'style="background:#f0a50090;color:#fff;border:none;border-radius:4px;padding:2px 7px;cursor:pointer;font-size:11px;">✏️</button>'+
          '<button onclick="deletePhoto('+i+')" title="Delete" '+
            'style="background:#f8514990;color:#fff;border:none;border-radius:4px;padding:2px 7px;cursor:pointer;font-size:11px;">🗑️</button>'+
        '</div>'+
      '</div>'+
      '<div style="padding:8px 10px;">'+
        '<div style="font-size:12px;font-weight:600;color:var(--text);margin-bottom:3px;line-height:1.3;">'+(p.caption||'Site photo')+'</div>'+
        '<div style="font-size:10px;color:var(--muted);font-family:monospace;margin-bottom:5px;">'+(p.time||'')+(p.sender&&p.sender!=='Unknown'?' · '+p.sender:'')+'</div>'+
        '<div style="display:flex;flex-wrap:wrap;gap:3px;">'+srcBadge+driveBadge+'</div>'+
      '</div>'+
    '</div>';
  }).join('')+'</div>';
}

function openPhotoFull(url){
  if(!url) return;
  var o=document.createElement('div');
  o.style.cssText='position:fixed;inset:0;background:#000000ee;z-index:9999;display:flex;align-items:center;justify-content:center;cursor:zoom-out;';
  o.innerHTML='<img src="'+url+'" style="max-width:95vw;max-height:95vh;border-radius:8px;box-shadow:0 8px 40px #00000080;">';
  o.onclick=function(){ document.body.removeChild(o); };
  document.body.appendChild(o);
}

async function deletePhoto(idx){
  var d=document.getElementById('photoDate').value;
  if(!confirm('Delete this photo?')) return;
  await api('DELETE','/api/photos/'+d+'/'+idx);
  toast('🗑️ Photo deleted');
  await loadPhotos();
}

async function editPhoto(idx, oldCap){
  var d=document.getElementById('photoDate').value;
  var n = prompt('Edit Caption:', oldCap);
  if(n === null) return;
  await api('PUT', '/api/photos/'+d+'/'+idx, {caption: n});
  toast('✅ Caption updated');
  await loadPhotos();
}

async function deleteSelectedPhotos(){
  var d=document.getElementById('photoDate').value;
  var checks = document.querySelectorAll('.photo-select:checked');
  if(!checks.length) { toast('No photos selected', 'err'); return; }
  if(!confirm('Delete ' + checks.length + ' selected photos?')) return;
  
  var indices = Array.from(checks).map(c => parseInt(c.value)).sort((a,b) => b-a);
  for(var idx of indices) {
    await api('DELETE', '/api/photos/'+d+'/'+idx);
  }
  toast('🗑️ ' + checks.length + ' photos deleted');
  await loadPhotos();
}
"""
    new_content = content[:content.find(start_marker)] + new_code + content[idx2:]
    with open(path, 'w', encoding='utf-8') as f:
        f.write(new_content)
    print("Success")
else:
    print("Markers not found")

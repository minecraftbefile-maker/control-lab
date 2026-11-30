const $ = (id) => document.getElementById(id);
let state = null, activeBrowser = null, refreshTimer = null;
const token = localStorage.getItem('controlLabToken') || '';
async function api(path, options={}) {
  const headers = {'Content-Type':'application/json', ...(options.headers||{})};
  if (token) headers.Authorization = `Bearer ${token}`;
  const res = await fetch(path, {...options, headers});
  if (res.status === 401) { const t = prompt('Dashboard access token'); if (t) { localStorage.setItem('controlLabToken',t); location.reload(); } throw new Error('Authentication required'); }
  const data = await res.json().catch(()=>({detail:res.statusText}));
  if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
  return data;
}
function toast(msg){const el=$('toast');el.textContent=msg;el.classList.add('show');setTimeout(()=>el.classList.remove('show'),2600)}
function esc(s){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
async function load(){try{state=await api('/api/state');render();$('connection').textContent='API connected';$('connection').style.color='var(--green)'}catch(e){$('connection').textContent='Connection issue';toast(e.message)}}
function render(){
 const browsers=state.browsers||[]; $('totalCount').textContent=browsers.length;$('onlineCount').textContent=browsers.filter(b=>b.status==='online').length;$('siteCount').textContent=state.sites.length;
 $('browserGrid').innerHTML=browsers.length?browsers.map(b=>`<article class="browser-card" data-browser="${esc(b.id)}"><div class="card-top"><div class="browser-icon">${esc(b.id.slice(-2).toUpperCase())}</div><span class="status ${b.status}">${esc(b.status)}</span></div><h3>${esc(b.name)}</h3><div class="card-url">${esc(b.url)}</div><div class="card-bottom"><span>${b.tailscale?'◈ Tailscale route':'↗ Direct route'}</span><span>OPEN →</span></div></article>`).join(''):'<div class="empty">No browser environments configured.</div>';
 document.querySelectorAll('[data-browser]').forEach(el=>el.addEventListener('click',()=>openBrowser(el.dataset.browser)));
 const options=browsers.map(b=>`<option value="${esc(b.id)}">${esc(b.name)}</option>`).join('');$('macroSource').innerHTML=options;$('macroTargets').innerHTML=options;
 const macro=state.macro;$('macroEnabled').checked=macro.enabled;if(macro.source)$('macroSource').value=macro.source;[...$('macroTargets').options].forEach(o=>o.selected=macro.targets.includes(o.value));$('macroStatus').textContent=macro.enabled?`Active · ${macro.targets.length} targets`:'Disabled';
 $('siteList').innerHTML=state.sites.map(s=>`<div class="site-row"><div><strong>${esc(s.name)}</strong><small>${esc(s.url)}</small></div><span class="tag">${s.tailscale?'Tailscale':'Direct'}</span></div>`).join('');
 $('browserSite').innerHTML=state.sites.map(s=>`<option value="${esc(s.id)}">${esc(s.name)}</option>`).join('');
}
async function openBrowser(id){activeBrowser=id;const b=state.browsers.find(x=>x.id===id);$('browserDialog').showModal();$('browserWorkspace').innerHTML=`<div class="workspace-head"><div><p class="eyebrow">REMOTE BROWSER</p><h2>${esc(b.name)}</h2><small class="muted">${esc(b.url)}</small></div><button id="stopBrowser">Stop browser</button></div><div class="workspace-view" id="view"><span class="muted">Starting browser…</span></div><div class="workspace-actions"><input id="navigateUrl" type="url" value="${esc(b.url)}"><button id="goBrowser" class="primary">Navigate</button><button id="refreshShot">Refresh</button></div>`;
 $('stopBrowser').onclick=async()=>{await api(`/api/browsers/${id}/stop`,{method:'POST'});toast('Browser stopped');await load();};$('goBrowser').onclick=async()=>{try{await api(`/api/browsers/${id}/navigate`,{method:'POST',body:JSON.stringify({url:$('navigateUrl').value})});await updateShot()}catch(e){toast(e.message)}};$('refreshShot').onclick=updateShot;
 $('view').onclick=async ev=>{const img=$('view').querySelector('img');if(!img)return;const r=img.getBoundingClientRect();const x=Math.round((ev.clientX-r.left)*1365/r.width),y=Math.round((ev.clientY-r.top)*900/r.height);try{await api(`/api/browsers/${id}/click`,{method:'POST',body:JSON.stringify({x,y})});setTimeout(updateShot,450)}catch(e){toast(e.message)}};
 try{await api(`/api/browsers/${id}/start`,{method:'POST'});await updateShot()}catch(e){toast(e.message)}
 clearInterval(refreshTimer);refreshTimer=setInterval(()=>{if($('browserDialog').open)updateShot()},3000);
}
async function updateShot(){if(!activeBrowser)return;try{const r=await api(`/api/browsers/${activeBrowser}/screenshot`);$('view').innerHTML=`<img alt="Browser screenshot. Click to interact." src="data:image/jpeg;base64,${r.image}">`}catch(e){$('view').innerHTML=`<span class="muted">${esc(e.message)}</span>`}}
$('startAll').onclick=async()=>{try{await api('/api/browsers/start',{method:'POST'});toast('Start command sent');await load()}catch(e){toast(e.message)}};
$('saveMacro').onclick=async()=>{const targets=[...$('macroTargets').selectedOptions].map(o=>o.value);try{await api('/api/macro',{method:'PUT',body:JSON.stringify({enabled:$('macroEnabled').checked,source:$('macroSource').value,targets})});toast('Macro settings saved');await load()}catch(e){toast(e.message)}};
$('macroEnabled').onchange=()=>{$('macroStatus').textContent=$('macroEnabled').checked?'Ready to apply':'Disabled'};
$('addSite').onclick=()=>$('siteDialog').showModal();$('addBrowser').onclick=()=>$('browserAddDialog').showModal();
document.querySelectorAll('[data-close]').forEach(b=>b.onclick=()=>$(b.dataset.close).close());
$('siteForm').onsubmit=async e=>{e.preventDefault();const f=new FormData(e.target);const payload={id:f.get('id'),name:f.get('name'),url:f.get('url'),tailscale:f.get('tailscale')==='on',enabled:true};try{await api('/api/sites',{method:'POST',body:JSON.stringify(payload)});$('siteDialog').close();e.target.reset();toast('Domain saved')}catch(err){toast(err.message)}await load()};
$('browserForm').onsubmit=async e=>{e.preventDefault();const f=new FormData(e.target);const payload={id:f.get('id'),name:f.get('name'),site_id:f.get('site_id'),enabled:true};try{await api('/api/browsers',{method:'POST',body:JSON.stringify(payload)});$('browserAddDialog').close();e.target.reset();toast('Browser registered')}catch(err){toast(err.message)}await load()};
$('browserDialog').addEventListener('close',()=>{clearInterval(refreshTimer);activeBrowser=null});
load();setInterval(load,8000);

/* Standalone, theme-aware native panel and Lovelace card. No external assets. */
const DOMAIN = 'skylight_hyperspot';
const MAX = 10;
const esc = s => String(s ?? '').replace(/[&<>"']/g, v => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[v]));
const seconds = t => {if(!/^\d{2}:\d{2}(:\d{2})?$/.test(t||''))return NaN;const [h,m,s=0]=t.split(':').map(Number);return h<24&&m<60&&s<60?h*3600+m*60+s:NaN;};
const clock = t => [Math.floor(t/3600),Math.floor(t%3600/60),Math.floor(t%60)].map(n=>String(n).padStart(2,'0')).join(':');
const copy = p => p.map(x=>({...x}));
const normalize = p => JSON.stringify(p.map(x=>[seconds(x.time),x.colour,x.intensity]));
const valid = p => p.length>=2&&p.length<=MAX&&p.every((x,i)=>Number.isInteger(seconds(x.time))&&seconds(x.time)>=30&&seconds(x.time)<=86397&&(!i||seconds(x.time)-seconds(p[i-1].time)>=60)&&Number.isInteger(x.intensity)&&x.intensity>=0&&x.intensity<=100&&Number.isInteger(x.colour)&&x.colour>=0&&x.colour<=200);
const names = {
 en:{live:'Live preview',liveOff:'Stop live preview',liveHelp:'Temporarily changes the actual lamp to the selected point. Stopping resumes the saved schedule; unsaved edits stay here. Close the editor or lose the connection and the server attempts Auto after 20 seconds. Preview expires after 5 minutes.',liveActive:'LIVE · lamp follows selected point',liveError:'Preview interrupted. Automatic mode will be restored; check the lamp before saving.',liveWait:'Stop live preview before saving or switching lamps.',title:'Skylight • Light schedule',sub:'Native daily programme',desc:'Create gentle sunrise and sunset transitions. The lamp runs the saved schedule independently of Home Assistant.',lamp:'Lamp',reload:'Read from lamp',backup:'Load backup as draft',add:'Add point',del:'Remove',time:'Time',brightness:'Brightness',colour:'Colour mix',cold:'Cool',both:'Neutral',warm:'Warm',preview:'Daily preview',mode:'Mode',auto:'Automatic',manual:'Manual — resume Auto / Schedule before saving.',resume:'Resume Auto / Schedule',save:'Review & save',confirm:'Apply to lamp',cancel:'Cancel',review:'The lamp will start the edited schedule. A backup will be saved first. Do you want to apply these changes?',loading:'Reading lamp…',saving:'Sending, saving and verifying…',saved:'Saved and verified on lamp.',draft:'Unsaved changes',current:'Matches lamp',empty:'Choose a configured Skylight.',invalid:'Use 2–10 ordered points at least 1 minute apart, between 00:00:30 and 23:59:57.',noBackup:'No previous backup found.',backupLoaded:'Backup loaded as an editable draft. Nothing sent to lamp.',cancelDraft:'Discard current edits and load from lamp?',occupied:'No free minute between these points.',chartNote:'Preview interpolates the daily brightness and warm/cool mix, including the overnight transition. Actual light depends on the lamp.',unsupported:'Schedule not available. Only verified AQCT-3 firmware 1.6.5.U.0 is supported in this alpha.',points:'points',selected:'Selected point',discard:'Discard changes?',failed:'Save failed. Read the lamp again before retrying.',colourHelp:'0 = cool • 100 = both • 200 = warm'},
 de:{live:'Live-Vorschau',liveOff:'Live-Vorschau beenden',liveHelp:'Die echte Lampe folgt vorübergehend dem gewählten Punkt. Beim Beenden läuft der gespeicherte Zeitplan weiter; der Entwurf bleibt erhalten. Bei Verbindungsverlust versucht der Server nach 20 Sekunden wieder Automatik zu aktivieren. Die Vorschau endet spätestens nach 5 Minuten.',liveActive:'LIVE · Lampe folgt gewähltem Punkt',liveError:'Vorschau unterbrochen. Automatik wird wiederhergestellt; prüfe die Lampe vor dem Speichern.',liveWait:'Vor dem Speichern oder Wechseln der Lampe die Live-Vorschau beenden.',title:'Skylight · Lichtzeitplan',sub:'Nativer Tagesverlauf',desc:'Sanfte Sonnenauf- und Sonnenuntergänge einstellen. Die Lampe führt den gespeicherten Zeitplan unabhängig von Home Assistant aus.',lamp:'Lampe',reload:'Von Lampe laden',backup:'Backup als Entwurf laden',add:'Punkt hinzufügen',del:'Entfernen',time:'Uhrzeit',brightness:'Helligkeit',colour:'Farbmischung',cold:'Kalt',both:'Neutral',warm:'Warm',preview:'Tagesvorschau',mode:'Modus',auto:'Automatik',manual:'Manuell – vor dem Speichern Auto / Schedule aktivieren.',resume:'Auto / Zeitplan aktivieren',save:'Prüfen & speichern',confirm:'An Lampe senden',cancel:'Abbrechen',review:'Die Lampe übernimmt den geänderten Zeitplan. Zuvor wird das Original gesichert. Änderungen jetzt übertragen?',loading:'Lese Lampenplan…',saving:'Übertrage, speichere und prüfe…',saved:'Auf der Lampe gespeichert und verifiziert.',draft:'Nicht gespeichert',current:'Entspricht Lampe',empty:'Wähle die eingerichtete Skylight.',invalid:'2–10 sortierte Punkte mit mindestens einer Minute Abstand, zwischen 00:00:30 und 23:59:57.',noBackup:'Kein vorheriges Backup vorhanden.',backupLoaded:'Backup als bearbeitbarer Entwurf geladen. Nichts gesendet.',cancelDraft:'Änderungen verwerfen und von Lampe neu laden?',occupied:'Keine freie Minute zwischen diesen Punkten.',chartNote:'Die Vorschau interpoliert Helligkeit und Kalt-/Warm-Mischung einschließlich des Übergangs über Mitternacht. Reale Ausgabe hängt von der Lampe ab.',unsupported:'Zeitplan nicht verfügbar. Diese Alpha unterstützt nur die geprüfte AQCT-3-Firmware 1.6.5.U.0.',points:'Punkte',selected:'Gewählter Punkt',discard:'Änderungen verwerfen?',failed:'Speichern fehlgeschlagen. Lies die Lampe erneut aus, bevor du es wieder versuchst.',colourHelp:'0 = kalt • 100 = beide • 200 = warm'}
};
function mixColor(c){return c<=100?`rgb(${Math.round(98+1.57*c)},${Math.round(166+.88*c)},255)`:`rgb(255,${Math.round(254-.91*(c-100))},${Math.round(255-1.6*(c-100))})`;}
function chartPoints(p){
 if(!valid(p))return [];
 const a=p[0],b=p[p.length-1], gap=86400-seconds(b.time), f=gap/(gap+seconds(a.time));
 const base={colour:b.colour+(a.colour-b.colour)*f,intensity:b.intensity+(a.intensity-b.intensity)*f};
 return [{...base,t:0},...p.map(x=>({...x,t:seconds(x.time)})),{...base,t:86400}];
}
class SkylightSchedulePanel extends HTMLElement {
 constructor(){super();this.attachShadow({mode:'open'});this.entries=[];this.points=[];this.original=null;this.selected=0;this.notice='';this.bad=false;this.busy=false;this.review=false;this._initialized=false;this._request=0;this.liveToken=null;this.livePending=null;this.liveLast=0;this.liveTimer=null;this.liveHeartbeat=null;this.liveStarting=false;}
 set hass(h){this._hass=h;if(this.isConnected&&!this._initialized)this.initialize();}
 get dirty(){return this.original&&normalize(this.points)!==normalize(this.original.points);}
 get lang(){return this._hass?.language?.startsWith('de')?'de':'en';}
 get t(){return names[this.lang];}
 connectedCallback(){if(this._hass&&!this._initialized)this.initialize();else this.render();}
 disconnectedCallback(){if(this.liveToken)this.stopPreview().catch(()=>{});}
 async startPreview(){
  if(!this.original||this.busy||this.liveToken||this.liveStarting||this.original.mode!=='schedule')return;
  this.liveStarting=true;this.busy=true;this.review=false;this.notice='';this.bad=false;this.render();
  try{
   const data=await this.ws('preview_begin',{entry_id:this.entry,revision:this.original.revision});
   this.liveToken=data.token;this.liveEntry=this.entry;this.liveLast=0;
   if(!this.isConnected){await this.stopPreview();return;}
   this.liveHeartbeat=setInterval(()=>this.queuePreview(),5000);
   this.queuePreview();
  }catch(e){this.notice=e?.message||this.t.liveError;this.bad=true;}
  finally{this.liveStarting=false;this.busy=false;this.render();}
 }
 queuePreview(){
  if(!this.liveToken||this.livePending||this.liveTimer)return;
  this.liveTimer=setTimeout(()=>{this.liveTimer=null;this.flushPreview();},Math.max(0,350-(Date.now()-this.liveLast)));
 }
 async flushPreview(){
  const p=this.points[this.selected], token=this.liveToken;
  if(!token||!p||this.livePending)return;
  const entry=this.liveEntry, value={intensity:p.intensity,colour:p.colour};
  this.liveLast=Date.now();
  const pending=this.ws('preview_update',{entry_id:entry,token,...value});
  this.livePending=pending;
  try{await pending;}
  catch(e){
   if(this.liveToken===token){this.notice=e?.message||this.t.liveError;this.bad=true;
    this.livePending=null;await this.stopPreview(true);return;}
  }finally{if(this.livePending===pending)this.livePending=null;}
  const current=this.points[this.selected];
  if(this.liveToken===token&&current&&(current.intensity!==value.intensity||current.colour!==value.colour))this.queuePreview();
 }
 async stopPreview(failed=false){
  const token=this.liveToken,entry=this.liveEntry;if(!token)return;
  this.liveToken=null;clearTimeout(this.liveTimer);this.liveTimer=null;clearInterval(this.liveHeartbeat);this.liveHeartbeat=null;
  this.busy=true;if(this.isConnected)this.render();
  try{if(this.livePending)await this.livePending.catch(()=>{});
   await this.ws('preview_end',{entry_id:entry,token});
   if(!failed){this.notice='';this.bad=false;}
  }catch(e){this.notice=this.t.liveError+' '+(e?.message||'');this.bad=true;if(this.original)this.original={...this.original,mode:'manual'};}
  finally{this.busy=false;if(this.isConnected)this.render();}
 }
 async ws(type,data={}){return this._hass.callWS({type:`${DOMAIN}/${type}`,...data});}
 async initialize(){
  this._initialized=true;this.busy=true;this.render();
  try{this.entries=await this.ws('schedule_entries');this.entry=this.entries.find(e=>e.entry_id===this._config?.entry_id)?.entry_id||this.entries[0]?.entry_id;if(this.entry)await this.read(false);}
  catch(e){this.notice=e?.message||this.t.unsupported;this.bad=true;}
  finally{this.busy=false;this.render();}
 }
 async read(ask=true){
  if(this.liveToken)return;
  if(ask&&this.dirty&&!window.confirm(this.t.cancelDraft))return;
  const entry=this.entry, req=++this._request;this.busy=true;this.review=false;this.notice=this.t.loading;this.bad=false;this.render();
  try{const data=await this.ws('schedule_read',{entry_id:entry});if(req!==this._request)return;this.original=data;this.points=copy(data.points);this.selected=0;this.notice='';}
  catch(e){if(req!==this._request)return;this.notice=e?.message||this.t.unsupported;this.bad=true;this.original=null;this.points=[];}
  finally{if(req===this._request){this.busy=false;this.render();}}
 }
 async resume(){
  if(!this.original||this.busy||this.dirty&&!window.confirm(this.t.discard))return;
  this.busy=true;this.review=false;this.notice=this.t.loading;this.bad=false;this.render();
  try{const data=await this.ws('schedule_resume',{entry_id:this.entry});this.original=data;this.points=copy(data.points);this.selected=0;this.notice='';}
  catch(e){this.notice=e.message;this.bad=true;this.original=null;}
  finally{this.busy=false;this.render();}
 }
 async restore(){
  if(!this.entry||this.busy||this.liveToken)return;
  if(this.dirty&&!window.confirm(this.t.discard))return;
  this.busy=true;this.review=false;this.render();
  try{let b=await this.ws('schedule_backup',{entry_id:this.entry});if(!b){this.notice=this.t.noBackup;this.bad=false;}else{this.points=copy(b.points);this.selected=0;this.notice=this.t.backupLoaded;this.bad=false;}}
  catch(e){this.notice=e.message;this.bad=true;}
  finally{this.busy=false;this.render();}
 }
 async save(){
  if(this.busy||this.liveToken||!this.original||!this.review||!valid(this.points)||!this.dirty||this.original.mode!=='schedule')return;
  this.busy=true;this.review=false;this.notice=this.t.saving;this.bad=false;this.render();
  try{const data=await this.ws('schedule_save',{entry_id:this.entry,revision:this.original.revision,points:copy(this.points)});this.original=data;this.points=copy(data.points);this.notice=this.t.saved;}
  catch(e){this.notice=e?.message||this.t.failed;this.bad=true;this.original=null;/* require explicit fresh read after uncertain write */}
  finally{this.busy=false;this.render();}
 }
 add(){
  if(this.points.length>=MAX||!this.original)return;
  const i=this.selected,p=this.points[i],next=this.points[i+1],prev=this.points[i-1];let t;
  if(next&&seconds(next.time)-seconds(p.time)>=120)t=Math.floor((seconds(p.time)+seconds(next.time))/120)*60;
  else if(!next&&seconds(p.time)+3600<=86397)t=Math.floor((seconds(p.time)+3600)/60)*60;
  else if(prev&&seconds(p.time)-seconds(prev.time)>=120)t=Math.floor((seconds(prev.time)+seconds(p.time))/120)*60;
  else if(!prev&&seconds(p.time)>=120)t=Math.max(60,Math.floor((seconds(p.time)-60)/60)*60);
  if(!Number.isFinite(t)){this.notice=this.t.occupied;this.bad=true;this.render();return;}
  const point={time:clock(t),colour:p.colour,intensity:p.intensity};this.points.push(point);this.points.sort((a,b)=>seconds(a.time)-seconds(b.time));this.selected=this.points.indexOf(point);this.review=false;this.notice='';this.render();
 }
 chart(){
  const svg=this.shadowRoot.querySelector('svg.chart');if(!svg)return;
  const p=chartPoints(this.points),x=t=>48+t/86400*692,y=i=>18+(100-i)*1.72;
  const grids=[0,25,50,75,100].map(v=>`<line x1="48" x2="740" y1="${y(v)}" y2="${y(v)}" class="grid"/><text x="40" y="${y(v)+4}" text-anchor="end">${v}%</text>`).join('');
  const times=[0,4,8,12,16,20,24].map(h=>`<text x="${x(h*3600)}" y="214" text-anchor="middle">${String(h).padStart(2,'0')}:00</text>`).join('');
  const line=p.map(v=>`${x(v.t)},${y(v.intensity)}`).join(' ');
  const fill=p.length?`48,190 ${line} 740,190`:'';
  const stops=p.map(v=>`<stop offset="${v.t/86400*100}%" stop-color="${mixColor(v.colour)}"/>`).join('');
  const dots=this.points.map((v,i)=>Number.isFinite(seconds(v.time))?`<circle data-point="${i}" tabindex="0" role="button" aria-label="${esc(v.time)} ${v.intensity}%" cx="${x(seconds(v.time))}" cy="${y(v.intensity)}" r="${i===this.selected?8:6}" fill="${mixColor(v.colour)}" class="dot ${i===this.selected?'selected':''}"/>`:'').join('');
  svg.innerHTML=`<defs><linearGradient id="mix" x1="0%" x2="100%" y1="0%" y2="0%">${stops}</linearGradient></defs>${grids}${times}<polygon points="${fill}" fill="url(#mix)" opacity=".15"/><polyline points="${line}" stroke="url(#mix)" stroke-width="4" fill="none" stroke-linejoin="round"/>${dots}`;
 }
 syncControls(){
  const p=this.points[this.selected];if(!p)return;
  const root=this.shadowRoot;for(const field of ['time','intensity','colour']){const el=root.querySelector('#'+field);if(el)el.value=p[field];}
  const out=root.querySelector('#brightnessValue');if(out)out.textContent=p.intensity+'%';
  const mix=root.querySelector('#colourValue');if(mix){mix.textContent=p.colour+'/200';mix.style.color=mixColor(p.colour);}
  const info=root.querySelector('.state');if(info)info.textContent=this.dirty?this.t.draft:this.t.current;
  const save=root.querySelector('#save');if(save)save.disabled=!!this.liveToken||!this.dirty||!valid(this.points)||this.original?.mode!=='schedule';
  const row=root.querySelector(`[data-row="${this.selected}"]`);if(row){row.querySelector('b').textContent=p.time.slice(0,5);row.querySelector('span').textContent=p.intensity+'% · '+p.colour;}
  this.chart();this.queuePreview();
 }
 bindChart(){
  const svg=this.shadowRoot.querySelector('svg.chart');if(!svg)return;
  let dragging=null;
  svg.addEventListener('pointerdown',e=>{const dot=e.target.closest?.('[data-point]');if(!dot||this.busy)return;this.selected=Number(dot.dataset.point);dragging={id:e.pointerId,index:this.selected,startX:e.clientX,startY:e.clientY,moved:false};svg.setPointerCapture(e.pointerId);e.preventDefault();this.syncControls();});
  svg.addEventListener('pointermove',e=>{if(!dragging||e.pointerId!==dragging.id)return;if(Math.hypot(e.clientX-dragging.startX,e.clientY-dragging.startY)<3&&!dragging.moved)return;dragging.moved=true;const r=svg.getBoundingClientRect(),px=(e.clientX-r.left)/r.width*760,py=(e.clientY-r.top)/r.height*230,i=dragging.index;let time=Math.round((px-48)/692*1440)*60;const lo=i?seconds(this.points[i-1].time)+60:60,hi=i<this.points.length-1?seconds(this.points[i+1].time)-60:86340;time=Math.max(lo,Math.min(hi,time));this.points[i].time=clock(time);this.points[i].intensity=Math.max(0,Math.min(100,Math.round(100-(py-18)/1.72)));this.review=false;this.syncControls();});
  const end=e=>{if(dragging&&e.pointerId===dragging.id){dragging=null;this.render();}};
  svg.addEventListener('pointerup',end);svg.addEventListener('pointercancel',end);svg.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){const dot=e.target.closest?.('[data-point]');if(dot){e.preventDefault();this.selected=Number(dot.dataset.point);this.render();this.queuePreview();}}});
 }
 render(){
  const t=this.t, p=this.points[this.selected], canEdit=!!this.original&&!this.busy, canSave=canEdit&&!this.liveToken&&this.dirty&&valid(this.points)&&this.original.mode==='schedule';
  if(!this.shadowRoot)return;
  this.shadowRoot.innerHTML=`<style>
:host{display:block;color:var(--primary-text-color,#e8eef5);font-family:var(--paper-font-body1_-_font-family,system-ui,sans-serif);--bg:var(--card-background-color,#17242c);--line:var(--divider-color,#46525a);--accent:var(--primary-color,#58c6c1);--secondary:var(--secondary-text-color,#a6b6bf)}
*{box-sizing:border-box}.wrap{max-width:980px;margin:auto;padding:clamp(12px,3vw,30px)}.card{background:var(--bg);border:1px solid var(--line);border-radius:20px;padding:clamp(14px,3vw,26px);box-shadow:0 12px 30px #0000000c;margin-bottom:16px}.top{display:flex;align-items:flex-start;justify-content:space-between;gap:12px;flex-wrap:wrap}.eyebrow{letter-spacing:.13em;text-transform:uppercase;font-size:11px;font-weight:700;color:var(--accent)}h1{font-size:clamp(23px,4vw,36px);line-height:1.15;margin:7px 0}h2{font-size:18px;margin:0 0 12px}p{color:var(--secondary);line-height:1.5;margin:6px 0 14px}.pill{border-radius:99px;background:color-mix(in srgb,var(--accent) 15%,transparent);color:var(--accent);padding:7px 12px;font-size:12px;font-weight:700}.toolbar,.actions{display:flex;align-items:center;gap:8px;flex-wrap:wrap}.toolbar label{flex:1;min-width:170px}.toolbar label span{display:block;color:var(--secondary);font-size:12px;margin-bottom:5px}button,select,input{font:inherit;color:inherit}button,select,input[type=time],input[type=number]{border:1px solid var(--line);background:var(--bg);border-radius:10px;padding:10px 12px}button{cursor:pointer;min-height:42px;font-weight:600}button:hover:not(:disabled){border-color:var(--accent)}button.primary{background:var(--accent);color:var(--text-primary-color,#fff);border:none}button:disabled,select:disabled,input:disabled{opacity:.42;cursor:not-allowed}select{width:100%;max-width:100%}.notice{margin:12px 0 0;padding:12px;border-radius:10px;background:color-mix(in srgb,var(--accent) 14%,transparent);line-height:1.4}.notice.bad{background:color-mix(in srgb,var(--error-color,#e45b5b) 14%,transparent);color:var(--error-color,#e45b5b)}.chart{width:100%;height:auto;display:block;touch-action:pan-y}.chart .grid{stroke:var(--line);opacity:.5}.chart text{fill:var(--secondary);font-size:11px}.dot{cursor:grab;stroke:var(--bg);stroke-width:2;touch-action:none}.dot.selected{stroke:var(--primary-text-color);stroke-width:3}.dot:active{cursor:grabbing}.controls{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px}.controls label{display:flex;flex-direction:column;gap:8px;font-size:13px;font-weight:600;min-width:0}.controls input{width:100%;min-width:0}.controls input[type=range]{accent-color:var(--accent);height:30px;margin:0}.controls input#colour{accent-color:#e4b46c}.scale{display:flex;justify-content:space-between;font-size:11px;color:var(--secondary);line-height:1.2}.rows{display:flex;gap:8px;overflow-x:auto;padding:6px 0 12px}.row{display:flex;flex-direction:column;min-width:110px;text-align:left;gap:5px;font-weight:400}.row.sel{border-color:var(--accent);box-shadow:inset 0 0 0 1px var(--accent)}.row span{color:var(--secondary);font-size:12px}.row b{font-size:15px}.footer{display:flex;justify-content:space-between;gap:8px;align-items:center;flex-wrap:wrap;margin-top:12px}.state{color:var(--secondary);font-size:13px}.review{border:1px solid var(--accent);border-radius:12px;padding:14px;margin-top:14px}.small{font-size:12px;color:var(--secondary)}.livebar{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin:8px 0 12px}.livebar .small{flex:1;min-width:160px}.live-on{border-color:#43c487;color:#43c487;background:color-mix(in srgb,#43c487 14%,var(--bg))}.live-label{color:#43c487;font-weight:700}@media(max-width:600px){.controls{grid-template-columns:1fr}.toolbar button{flex:1}.wrap{padding:10px}.card{border-radius:15px}.chart text{font-size:15px}.rows{scrollbar-width:thin}}
</style><main class="wrap"><section class="card"><div class="top"><div><div class="eyebrow">${t.sub}</div><h1>${t.title}</h1></div><div class="pill">AQCT-3 · Alpha 4</div></div><p>${t.desc}</p><div class="toolbar"><label><span>${t.lamp}</span><select id="entry" ${this.busy||this.liveToken?'disabled':''}>${this.entries.map(e=>`<option value="${esc(e.entry_id)}" ${e.entry_id===this.entry?'selected':''}>${esc(e.name)}</option>`).join('')}</select></label><button id="reload" ${!this.entry||this.busy||this.liveToken?'disabled':''}>${t.reload}</button><button id="backup" ${!this.entry||this.busy||this.liveToken?'disabled':''}>${t.backup}</button></div>${this.original?`<p class="small">${t.mode}: ${this.original.mode==='schedule'?t.auto:t.manual} · ${esc(this.original.firmware)}</p>${this.original.mode==='manual'?`<button id="resume" ${this.busy?'disabled':''}>${t.resume}</button>`:''}`:''}${this.notice?`<div role="status" class="notice ${this.bad?'bad':''}">${esc(this.notice)}</div>`:''}</section>
${this.points.length?`<section class="card"><div class="top"><h2>${t.preview}</h2><span class="pill">${this.points.length}/10 ${t.points}</span></div><div class="livebar"><button id="live" class="${this.liveToken?'live-on':''}" ${!canEdit||(!this.liveToken&&this.original?.mode!=='schedule')?'disabled':''} aria-pressed="${!!this.liveToken}">${this.liveToken?'● '+t.liveOff:'◉ '+t.live}</button><span class="small ${this.liveToken?'live-label':''}">${this.liveToken?t.liveActive:t.liveHelp}</span></div><svg class="chart" viewBox="0 0 760 230" role="img" aria-label="${t.preview}" preserveAspectRatio="none"></svg><p class="small">${t.chartNote}</p><div class="rows">${this.points.map((v,i)=>`<button data-row="${i}" class="row ${i===this.selected?'sel':''}" ${this.busy?'disabled':''}><b>${esc(v.time.slice(0,5))}</b><span>${v.intensity}% · ${v.colour}</span></button>`).join('')}</div>
${p?`<h2>${t.selected}</h2><div class="controls"><label>${t.time}<input id="time" type="time" step="1" value="${esc(p.time)}" ${!canEdit?'disabled':''}></label><label>${t.brightness} <span id="brightnessValue">${p.intensity}%</span><input id="intensity" type="range" min="0" max="100" step="1" value="${p.intensity}" ${!canEdit?'disabled':''}><div class="scale"><span>0%</span><span>100%</span></div></label><label>${t.colour} <span id="colourValue" style="color:${mixColor(p.colour)}">${p.colour}/200</span><input id="colour" type="range" min="0" max="200" step="1" value="${p.colour}" ${!canEdit?'disabled':''}><div class="scale"><span>${t.cold}</span><span>${t.both}</span><span>${t.warm}</span></div></label></div>`:''}
<div class="footer"><div class="actions"><button id="add" ${!canEdit||this.points.length===MAX?'disabled':''}>${t.add}</button><button id="delete" ${!canEdit||this.points.length<=2?'disabled':''}>${t.del}</button></div><span class="state">${this.dirty?t.draft:t.current}</span><button class="primary" id="save" ${canSave?'':'disabled'}>${t.save}</button></div>${this.liveToken?`<p class="small">${t.liveWait}</p>`:''}${!valid(this.points)?`<p class="small">${t.invalid}</p>`:''}${this.review?`<div class="review" role="alert"><p>${t.review}</p><div class="actions"><button id="cancel">${t.cancel}</button><button class="primary" id="confirm">${t.confirm}</button></div></div>`:''}</section>`:(!this.busy&&!this.notice?`<p>${t.empty}</p>`:'')}</main>`;
  const r=this.shadowRoot,on=(id,event,fn)=>r.querySelector('#'+id)?.addEventListener(event,fn);
  on('entry','change',e=>{if(this.dirty&&!window.confirm(t.discard)){e.target.value=this.entry;return;}this.entry=e.target.value;this.original=null;this.points=[];this.read(false);});
  on('live','click',()=>this.liveToken?this.stopPreview():this.startPreview());on('reload','click',()=>this.read());on('backup','click',()=>this.restore());on('resume','click',()=>this.resume());
  r.querySelectorAll('[data-row]').forEach(el=>el.addEventListener('click',()=>{this.selected=Number(el.dataset.row);this.render();this.queuePreview();}));
  on('add','click',()=>this.add());on('delete','click',()=>{this.points.splice(this.selected,1);this.selected=Math.min(this.selected,this.points.length-1);this.review=false;this.render();this.queuePreview();});
  on('time','change',e=>{let point=this.points[this.selected];point.time=e.target.value.length===5?e.target.value+':00':e.target.value;this.points.sort((a,b)=>seconds(a.time)-seconds(b.time));this.selected=this.points.indexOf(point);this.review=false;this.render();this.queuePreview();});
  for(const field of ['intensity','colour'])on(field,'input',e=>{this.points[this.selected][field]=Number(e.target.value);this.review=false;this.shadowRoot.querySelector('.review')?.remove();this.syncControls();});
  on('save','click',()=>{if(!this.busy&&!this.liveToken&&this.original?.mode==='schedule'&&this.dirty&&valid(this.points)){this.review=true;this.render();}});on('cancel','click',()=>{this.review=false;this.render();});on('confirm','click',()=>this.save());
  this.chart();if(canEdit)this.bindChart();
 }
}
class SkylightScheduleCard extends SkylightSchedulePanel {
 setConfig(config){this._config=config||{};}
 getCardSize(){return 8;}
 static getStubConfig(){return {type:'custom:skylight-schedule-card'};}
}
if(!customElements.get('skylight-schedule-panel'))customElements.define('skylight-schedule-panel',SkylightSchedulePanel);
if(!customElements.get('skylight-schedule-card'))customElements.define('skylight-schedule-card',SkylightScheduleCard);
window.customCards=window.customCards||[];
if(!window.customCards.some(c=>c.type==='skylight-schedule-card'))window.customCards.push({type:'skylight-schedule-card',name:'Skylight Schedule Editor',description:'Edit the native lamp schedule (AQCT-3 experimental).'});

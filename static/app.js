const $=s=>document.querySelector(s),esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const calm=matchMedia('(prefers-reduced-motion:reduce)').matches;
const api=(p,o={})=>fetch('/api/'+p,{credentials:'same-origin',...o,headers:{'X-Requested-With':'fetch','Content-Type':'application/json'}}).then(async r=>{if(r.status===401){showLogin();throw 0}if(!r.ok)throw new Error((await r.json().catch(()=>({}))).detail||r.status);return r.json()});
let chart,map,layer,pl;
function showLogin(){$('#login').style.display='grid';if(!calm)anime({targets:'#lf',translateY:[30,0],opacity:[0,1],duration:600,easing:'easeOutExpo'})}
$('#lf').onsubmit=async e=>{e.preventDefault();try{await api('login',{method:'POST',body:JSON.stringify({username:$('#u').value,password:$('#p').value})});$('#login').style.display='none';$('#err').textContent='';boot()}catch(x){$('#err').textContent='Login gagal. Periksa nama pengguna dan kata sandi.'}};
async function boot(){
 const ov=await api('overview');
 $('#kpi').innerHTML=ov.map(i=>`<div class="card kpi"><small>${esc(i.label)}</small><b data-v="${i.IDN?i.IDN.value:0}">0</b><span>Dunia ${i.WLD?i.WLD.value.toFixed(1):'-'} (${i.IDN?i.IDN.year:'-'})${i.corr!==undefined?', korelasi perubahan '+i.corr:''}</span></div>`).join('');
 document.querySelectorAll('.kpi b').forEach(b=>{const o={v:0},t=+b.dataset.v,f=()=>b.textContent=o.v.toLocaleString('id-ID',{maximumFractionDigits:1});calm?(o.v=t,f()):anime({targets:o,v:t,duration:1600,easing:'easeOutExpo',update:f})});
 const sel=$('#sel');if(!sel.options.length){sel.innerHTML=ov.map(i=>`<option value="${esc(i.id)}">${esc(i.label)}</option>`).join('');sel.onchange=()=>draw(sel.value)}
 if(ov.length)draw(sel.value);quakes();monitor();media();plants();anom(ov)}
async function draw(id){
 const s=await api('series/'+id),k=o=>Object.keys(o).map(Number),yrs=[...new Set([...k(s.idn),...k(s.wld),...s.fc.map(f=>f[0])])].sort((a,b)=>a-b);
 const last=Math.max(...k(s.idn)),fc={};s.fc.forEach(f=>fc[f[0]]=f[1]);
 const ds=[['Indonesia',yrs.map(y=>s.idn[y]??null),'#5ee6c8',[]],['Dunia',yrs.map(y=>s.wld[y]??null),'#8fb0b5',[]],['Proyeksi Indonesia',yrs.map(y=>y===last?s.idn[y]:(fc[y]??null)),'#f2b84b',[6,4]]];
 if(chart)chart.destroy();
 chart=new Chart($('#ch'),{type:'line',data:{labels:yrs,datasets:ds.map(d=>({label:d[0],data:d[1],borderColor:d[2],borderDash:d[3],tension:.3,pointRadius:2,spanGaps:true}))},options:{animation:{duration:calm?0:1200},plugins:{legend:{labels:{color:'#e6f0ed'}}},scales:{x:{ticks:{color:'#8fb0b5'}},y:{ticks:{color:'#8fb0b5'}}}}})}
async function quakes(){
 if(!map){map=L.map('map').setView([-2.5,118],4);const osm=L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:9,referrerPolicy:'strict-origin-when-cross-origin',attribution:'© OpenStreetMap contributors'}).addTo(map);let te=0;osm.on('tileerror',()=>{if(++te===4){map.removeLayer(osm);L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png',{subdomains:'abcd',maxZoom:9,attribution:'© OpenStreetMap contributors © CARTO'}).addTo(map).bringToBack()}});layer=L.layerGroup().addTo(map);pl=L.layerGroup().addTo(map)}
 layer.clearLayers();const q=await api('quakes');
 q.forEach((e,i)=>{const m=L.circleMarker([e.lat,e.lon],{radius:calm?e.mag*2:0,color:e.mag>=5?'#ff6b57':'#f2b84b',fillOpacity:.5,weight:1}).bindPopup(`M${esc(e.mag)} · ${esc(e.place)}<br>${esc(e.t)}`).addTo(layer);
  if(!calm){const o={r:0};anime({targets:o,r:e.mag*2,delay:Math.min(i*8,1500),duration:900,easing:'easeOutElastic(1,.6)',update:()=>m.setRadius(o.r)})}});
 $('#qn').textContent=q.length+' kejadian M2.5+ (sumber USGS)'}
async function monitor(){
 const m=await api('monitor');
 $('#log').innerHTML=m.log.map(r=>`<tr class="${esc(r[2])}"><td>${esc(r[0])}</td><td>${esc(r[2])}</td><td>${r[1]}</td><td>${esc(r[4].replace('T',' ').slice(0,16))}</td><td>${esc(r[5])}</td><td>${esc(r[3])}</td></tr>`).join('');
 $('#mc').innerHTML=m.models.filter(r=>r[1]==='IDN').map(r=>`<tr><td>${esc(r[0])}</td><td>${esc(r[2])}</td><td>${r[3]}</td><td>${r[4]}</td></tr>`).join('')||'<tr><td colspan="4">Belum dilatih. Jalankan: python -m app.ml</td></tr>'}
$('#bi').onclick=async()=>{$('#bi').textContent='Mengambil data...';await api('ingest',{method:'POST'});setTimeout(()=>{$('#bi').textContent='Perbarui data';boot()},8000)};
const rep=q=>async()=>{try{const r=await api('report'+q,{method:'POST'});$('#rep').textContent=r.text+'\n\nSHA-256: '+r.sha256;if(!calm)anime({targets:'#rep',opacity:[0,1],duration:700,easing:'easeOutQuad'})}catch(e){$('#rep').textContent='Laporan gagal: '+e.message}};
$('#br').onclick=rep('');$('#bai').onclick=rep('?ai=1');
async function anom(ov){const L=Object.fromEntries(ov.map(i=>[i.id,i.label])),a=await api('anomalies');if(a.length)$('#an').innerHTML=a.map(r=>`<tr><td>${esc(L[r[0]]||r[0])}</td><td>${esc(r[1])}</td><td>${r[2]}</td><td>${r[3]}</td><td>${r[4]}</td></tr>`).join('')}
$('#bo').onclick=async()=>{await api('logout',{method:'POST'}).catch(()=>{});location.reload()};
async function media(){const m=await api('media');$('#mg').innerHTML=m.map(i=>i.mime==='application/pdf'?`<a href="${esc(i.url)}" target="_blank" rel="noopener">PDF ${i.id}</a>`:`<a href="${esc(i.url)}" target="_blank" rel="noopener"><img src="${esc(i.url)}" alt="Lampiran ${i.id}" loading="lazy"></a>`).join('');if(!calm)anime({targets:'#mg > *',opacity:[0,1],scale:[.9,1],delay:anime.stagger(60),duration:500})}
$('#fu').onchange=async e=>{const f=e.target.files[0];if(!f)return;const fd=new FormData();fd.append('file',f);$('#mn').textContent='';try{const r=await fetch('/api/media',{method:'POST',credentials:'same-origin',headers:{'X-Requested-With':'fetch'},body:fd});if(!r.ok)throw new Error((await r.json().catch(()=>({}))).detail||r.status);await media()}catch(x){$('#mn').textContent='Unggah gagal: '+x.message}e.target.value=''};
const W={mw:5,age:5,elev:5,quake:5},WL={mw:'Kapasitas',age:'Usia pembangkit',elev:'Elevasi',quake:'Keamanan gempa'};let P=[];
$('#wt').innerHTML=Object.entries(WL).map(([k,l])=>`<label>${l} <input type="range" min="0" max="10" value="5" data-k="${k}"></label>`).join('');
document.querySelectorAll('#wt input').forEach(i=>i.onchange=()=>{W[i.dataset.k]=+i.value;rank()});
const cl=x=>Math.max(0,Math.min(1,x)),sc=(x,w)=>{let s=0,t=0;x.forEach((v,i)=>{s+=v*w[i];t+=w[i]});return t?s/t:0};
async function plants(){const y=new Date().getFullYear(),n=(v,f)=>v==null?[.5,0]:[cl(f(v)),1];
 P=(await api('plants')).map(p=>{const c=[n(p.mw,v=>v/1000),n(p.start_year,v=>(y-v)/40),n(p.elev,v=>v/50),n(p.quake_n,v=>1-v/400)];return {...p,x:c.map(a=>a[0]),k:c.reduce((a,b)=>a+b[1],0)}});rank()}
function rank(){const w=Object.values(W);P.forEach(p=>p.s=sc(p.x,w));const top=[...P].sort((a,b)=>b.s-a.s),hit={};
 for(let i=0;i<300;i++){const r=w.map(()=>Math.random());P.map(p=>[sc(p.x,r),p.id]).sort((a,b)=>b[0]-a[0]).slice(0,10).forEach(e=>hit[e[1]]=(hit[e[1]]||0)+1)}
 $('#rk').innerHTML=top.slice(0,10).map((p,i)=>`<tr><td>${i+1}</td><td>${esc(p.name)}</td><td>${(p.s*100).toFixed(0)}</td><td>${Math.round((hit[p.id]||0)/3)}%</td><td>${p.k}/4</td></tr>`).join('')||'<tr><td colspan="5">Data PLTU belum ada. Klik "Perbarui data" lalu tunggu beberapa menit.</td></tr>';
 if(pl){pl.clearLayers();P.forEach(p=>L.circleMarker([p.lat,p.lon],{radius:4+p.s*8,color:'#5ee6c8',weight:1,fillOpacity:.35}).bindPopup(`${esc(p.name)}<br>Skor ${(p.s*100).toFixed(0)}, ${p.mw??'?'} MW, tahun ${p.start_year??'?'}, elevasi ${p.elev??'?'} m`).addTo(pl))}}
setInterval(()=>$('#login').style.display==='none'&&boot(),300000);
api('me').then(boot).catch(()=>{});

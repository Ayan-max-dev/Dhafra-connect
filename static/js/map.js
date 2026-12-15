(()=>{'use strict';
const holder=document.querySelector('[data-map]');if(!holder||!window.L)return;
const el=document.getElementById('map'),endpoint=holder.dataset.endpoint,isTrip=!!(holder.dataset.trip||el.dataset.trip);
const list=document.getElementById('maplist'),panel=document.getElementById('mappanel'),count=document.getElementById('mapcount'),search=document.getElementById('mapsearch'),filters=document.getElementById('mapfilters');
const TYPE={destination:'Destination',business:'Business',farm:'Farm or producer',event:'Event'};
const map=L.map(el,{scrollWheelZoom:false,zoomControl:true,attributionControl:true}).setView([24.1,53.0],8);
L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:17,attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'}).addTo(map);
map.on('click focus',()=>map.scrollWheelZoom.enable());map.on('mouseout blur',()=>map.scrollWheelZoom.disable());
const mk=(tag,cls,txt)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(txt!==undefined)n.textContent=txt;return n};
const icon=it=>L.divIcon({className:'pin t-'+it.type,html:'<span>'+(it.n||'')+'</span>',iconSize:[30,30],iconAnchor:[15,15]});
let items=[],markers={},active=null,line=null;

function showPanel(it){
 if(!panel)return;panel.replaceChildren();
 if(it.img){const i=mk('img','pimg');i.src=it.img;i.alt='';i.loading='lazy';panel.appendChild(i)}
 const b=mk('div','pbody2');const tags=mk('p','meta');tags.appendChild(mk('span','tag t-'+it.type,TYPE[it.type]||it.type));if(it.cat&&it.cat!==TYPE[it.type])tags.appendChild(mk('span','',it.cat));if(it.demo)tags.appendChild(mk('span','demo','Demo'));b.appendChild(tags);
 b.appendChild(mk('h3','',it.name));if(it.desc)b.appendChild(mk('p','',it.desc+(it.desc.length>=200?'\u2026':'')));
 b.appendChild(mk('p','demo-note',it.label));const a=mk('a','btn sm','View details');a.href=it.url;b.appendChild(a);panel.appendChild(b);
}
function select(it,fly){
 active=it.id;showPanel(it);
 document.querySelectorAll('#maplist button').forEach(x=>x.setAttribute('aria-current',x.dataset.id===it.id?'true':'false'));
 if(fly)map.flyTo([it.lat,it.lng],Math.max(map.getZoom(),11),{duration:.8});
 if(panel&&innerWidth<900&&fly)panel.scrollIntoView({behavior:'smooth',block:'nearest'});
}
function visible(it){
 if(filters){const on=[...filters.querySelectorAll('input:checked')].map(i=>i.value);if(!on.includes(it.type))return false}
 const t=(search&&search.value||'').trim().toLowerCase();return !t||(it.name+' '+(it.cat||'')+' '+(it.desc||'')).toLowerCase().includes(t);
}
function render(fit){
 const shown=items.filter(visible);
 items.forEach(it=>{const m=markers[it.id];if(!m)return;if(shown.includes(it)){if(!map.hasLayer(m))m.addTo(map)}else map.hasLayer(m)&&map.removeLayer(m)});
 if(list){list.replaceChildren();shown.forEach(it=>{const li=mk('li');const bt=mk('button','mlitem');bt.type='button';bt.dataset.id=it.id;bt.setAttribute('aria-current',it.id===active?'true':'false');
  const dot=mk('i','ldot t-'+it.type);const tx=mk('span','',it.name);const sm=mk('small','',TYPE[it.type]||'');bt.append(dot,tx,sm);bt.addEventListener('click',()=>select(it,true));li.appendChild(bt);list.appendChild(li)});
  if(!shown.length)list.appendChild(mk('li','muted','Nothing matches. Try another search or turn a filter back on.'))}
 if(count)count.textContent=shown.length+(shown.length===1?' place':' places');
 if(fit&&shown.length){const b=L.latLngBounds(shown.map(i=>[i.lat,i.lng]));map.fitBounds(b,{padding:[40,40],maxZoom:10})}
}
fetch(endpoint,{headers:{Accept:'application/json'},credentials:'same-origin'}).then(r=>{if(!r.ok)throw 0;return r.json()}).then(data=>{
 items=data;items.forEach(it=>{const m=L.marker([it.lat,it.lng],{icon:icon(it),title:it.name,keyboard:true,riseOnHover:true});m.on('click',()=>select(it,false));markers[it.id]=m});
 if(isTrip){if(items.length>1)line=L.polyline(items.map(i=>[i.lat,i.lng]),{color:'#65452F',weight:3,dashArray:'6 8',opacity:.8}).addTo(map);
  if(panel&&!items.length)panel.textContent='No mappable places in this trip yet.'}
 render(true);if(isTrip&&!items.length)el.classList.add('empty-map');
 const first=new URLSearchParams(location.search).get('place');const f=items.find(i=>i.id===first);if(f)select(f,true);
}).catch(()=>{if(list){list.replaceChildren(mk('li','muted','The map data could not be loaded. Please try again.'))}});
if(filters)filters.addEventListener('change',()=>render(true));if(search)search.addEventListener('input',()=>render(false));
addEventListener('resize',()=>map.invalidateSize());
})();

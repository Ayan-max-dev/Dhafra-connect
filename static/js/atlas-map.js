(()=>{'use strict';
const host=document.querySelector('[data-atlas-map]');
const el=document.getElementById('atlas-leaflet');
if(!host||!el||!window.L)return;
let pins=[];
try{pins=JSON.parse(host.dataset.pins||'[]')}catch(_){pins=[]}
if(!pins.length)return;
const map=L.map(el,{scrollWheelZoom:false,zoomControl:true,attributionControl:true}).setView([23.9,53.0],7);
L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{
 maxZoom:17,attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
}).addTo(map);
map.on('focus',()=>map.scrollWheelZoom.enable());
map.on('blur',()=>map.scrollWheelZoom.disable());
const bounds=[];
pins.forEach(p=>{
 const point=[Number(p.lat),Number(p.lng)];
 if(!Number.isFinite(point[0])||!Number.isFinite(point[1]))return;
 bounds.push(point);
 const marker=L.marker(point,{icon:L.divIcon({className:'atlas-marker-wrap',html:'<span class="atlas-pin"></span>',iconSize:[22,22],iconAnchor:[11,11]}),title:p.name,keyboard:true}).addTo(map);
 const popup=document.createElement('div');
 const title=document.createElement('strong');title.textContent=p.name;
 const coord=document.createElement('p');coord.textContent=p.coord||'Al Dhafra, Abu Dhabi';
 const link=document.createElement('a');link.href='/discover/'+encodeURIComponent(p.id);link.textContent='Explore destination';
 popup.append(title,coord,link);marker.bindPopup(popup,{closeButton:true});
 const tip=document.createElement('span');tip.textContent=p.name;marker.bindTooltip(tip,{direction:'top',offset:[0,-8],className:'atlas-label'});
});
if(bounds.length>1)map.fitBounds(bounds,{padding:[52,52],maxZoom:7});
else if(bounds.length)map.setView(bounds[0],9);
setTimeout(()=>map.invalidateSize(),180);
window.addEventListener('resize',()=>map.invalidateSize());
})();

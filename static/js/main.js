(()=>{'use strict';
const $=(s,r=document)=>r.querySelector(s),$$=(s,r=document)=>[...r.querySelectorAll(s)];
const reduce=matchMedia('(prefers-reduced-motion: reduce)').matches;
const esc=s=>s.replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
let lenis=null;

/* ---------- toasts ---------- */
const toasts=$('.toasts');
function toast(msg,kind='ok'){if(!toasts)return;const t=document.createElement('div');t.className='toast '+kind;t.setAttribute('role',kind==='error'?'alert':'status');
 t.innerHTML='<span></span><button type="button" class="x" aria-label="Dismiss">&times;</button>';t.firstChild.textContent=msg;toasts.appendChild(t);hook(t)}
function hook(t){const close=()=>{t.classList.add('out');setTimeout(()=>t.remove(),350)};$('.x',t).addEventListener('click',close);setTimeout(close,t.classList.contains('error')?9000:5500)}
$$('.toast').forEach(hook);

/* ---------- nav ---------- */
const nav=$('#nav'),mt=$('#mt');
const solid=()=>nav.classList.toggle('solid',scrollY>40);addEventListener('scroll',solid,{passive:true});solid();
const setMenu=o=>{nav.classList.toggle('open',o);mt.setAttribute('aria-expanded',o);document.documentElement.classList.toggle('menu-open',o);lenis&&(o?lenis.stop():lenis.start());if(!lenis)document.body.style.overflow=o?'hidden':''};
mt.addEventListener('click',()=>setMenu(!nav.classList.contains('open')));
$$('.links a').forEach(a=>a.addEventListener('click',()=>setMenu(false)));
addEventListener('keydown',e=>{if(e.key==='Escape'&&nav.classList.contains('open')){setMenu(false);mt.focus()}});
matchMedia('(min-width:961px)').addEventListener('change',e=>e.matches&&setMenu(false));

/* ---------- button pointer origin (fill grows from where you enter) ---------- */
document.addEventListener('pointerover',e=>{const b=e.target.closest&&e.target.closest('.btn');if(!b||b.contains(e.relatedTarget))return;const r=b.getBoundingClientRect();b.style.setProperty('--bx',(e.clientX-r.left)+'px');b.style.setProperty('--by',(e.clientY-r.top)+'px')});
document.addEventListener('pointerout',e=>{const b=e.target.closest&&e.target.closest('.btn');if(!b||b.contains(e.relatedTarget))return;const r=b.getBoundingClientRect();b.style.setProperty('--bx',(e.clientX-r.left)+'px');b.style.setProperty('--by',(e.clientY-r.top)+'px')});

/* ---------- confirm dialog + loading states ---------- */
let dlg;
function confirmBox(msg){return new Promise(res=>{
 if(typeof HTMLDialogElement!=='function')return res(window.confirm(msg));
 if(!dlg){dlg=document.createElement('dialog');dlg.className='confirm';dlg.innerHTML='<h3>Are you sure?</h3><p></p><div class="actions"><button type="button" class="btn alt" data-r="0">Cancel</button><button type="button" class="btn danger" data-r="1">Yes, continue</button></div>';document.body.appendChild(dlg)}
 $('p',dlg).textContent=msg;let out=false;
 const done=v=>{if(out)return;out=true;dlg.close();lenis&&lenis.start();res(v)};
 dlg.onclick=e=>{const r=e.target.dataset&&e.target.dataset.r;if(r!==undefined)done(r==='1');else if(e.target===dlg)done(false)};
 dlg.oncancel=e=>{e.preventDefault();done(false)};
 lenis&&lenis.stop();dlg.showModal();$('[data-r="0"]',dlg).focus()})}
document.addEventListener('submit',async e=>{const f=e.target;if(!(f instanceof HTMLFormElement))return;
 if(f.dataset.confirm&&!f.dataset.ok){e.preventDefault();const sub=e.submitter;if(await confirmBox(f.dataset.confirm)){f.dataset.ok='1';f.requestSubmit(sub)}return}
 if(f.dataset.loading!==undefined){const b=e.submitter||$('button[type=submit],button:not([type])',f);if(b){if(f.dataset.busy){e.preventDefault();return}f.dataset.busy='1';
  if(b.name&&!$('input[data-sub]',f)){const h=document.createElement('input');h.type='hidden';h.name=b.name;h.value=b.value;h.dataset.sub=1;f.appendChild(h)}
  requestAnimationFrame(()=>b.classList.add('is-loading'))}}});
addEventListener('pageshow',()=>{$$('form[data-busy]').forEach(f=>{delete f.dataset.busy;delete f.dataset.ok;$$('.is-loading',f).forEach(b=>b.classList.remove('is-loading'));$$('input[data-sub]',f).forEach(i=>i.remove())})});
document.addEventListener('change',e=>{const f=e.target.closest&&e.target.closest('form[data-autosubmit]');if(f&&e.target.tagName==='SELECT')f.requestSubmit()});

/* ---------- print, copy, share, file preview ---------- */
const copy=async t=>{try{await navigator.clipboard.writeText(t);return true}catch{const i=document.createElement('textarea');i.value=t;document.body.appendChild(i);i.select();let ok=false;try{ok=document.execCommand('copy')}catch{}i.remove();return ok}};
document.addEventListener('click',async e=>{
 const p=e.target.closest('[data-print]');if(p){e.preventDefault();print();return}
 const c=e.target.closest('[data-copy]');if(c){const el=$(c.dataset.copy);if(el)toast(await copy(el.textContent.trim())?'Link copied.':'Could not copy. Select the link and copy it by hand.',"ok");return}
 const s=e.target.closest('[data-share]');if(s){const d={title:s.dataset.title||document.title,url:location.href.split('#')[0]};
  if(navigator.share){try{await navigator.share(d)}catch{}}else toast(await copy(d.url)?'Page link copied.':'Could not copy the link.','ok')}});
document.addEventListener('change',e=>{const i=e.target;if(!i.matches||!i.matches('input[type=file][data-preview]'))return;const img=(i.closest('.upl')||i.closest('form')).querySelector('.prev');const f=i.files&&i.files[0];
 if(!f){img&&(img.hidden=true);return}
 if(f.size>6*1024*1024){toast('That image is over 6 MB. Choose a smaller one.','error');i.value='';img&&(img.hidden=true);return}
 if(!/^image\/(jpeg|png|webp)$/.test(f.type)){toast('Use a JPG, PNG or WebP image.','error');i.value='';img&&(img.hidden=true);return}
 if(img){img.src=URL.createObjectURL(f);img.hidden=false}});

/* ---------- discover accordion ---------- */
$$('.acc').forEach(a=>{const ps=[...a.children],on=p=>ps.forEach(x=>x.classList.toggle('on',x===p));
 ps.forEach(p=>{p.addEventListener('mouseenter',()=>{if(matchMedia('(hover:hover)').matches)on(p)});p.addEventListener('focus',()=>on(p));
  p.addEventListener('click',e=>{if(!p.classList.contains('on')){e.preventDefault();on(p)}})})});

/* ---------- motion ---------- */
const hasMotion=!reduce&&window.gsap&&window.ScrollTrigger;
if(hasMotion){
 gsap.registerPlugin(ScrollTrigger);ScrollTrigger.config({ignoreMobileResize:true});
 if(window.Lenis){lenis=new Lenis({lerp:.09,wheelMultiplier:.95});window.__lenis=lenis;lenis.on('scroll',ScrollTrigger.update);gsap.ticker.add(t=>lenis.raf(t*1000));gsap.ticker.lagSmoothing(0)}
 document.addEventListener('click',e=>{const a=e.target.closest('a[href^="#"]');if(!a||a.getAttribute('href').length<2||!lenis)return;const t=$(decodeURIComponent(a.getAttribute('href')));if(t){e.preventDefault();lenis.scrollTo(t,{offset:-96,duration:1.3});history.replaceState(null,'',a.getAttribute('href'))}});
 gsap.to('#prog',{scaleX:1,ease:'none',scrollTrigger:{start:0,end:'max',scrub:.2}});

 const split=el=>{const t=el.textContent.trim();el.setAttribute('aria-label',t);el.innerHTML=t.split(/\s+/).map(w=>'<span class="wd" aria-hidden="true">'+[...w].map(c=>'<span class="ch">'+esc(c)+'</span>').join('')+'</span>').join(' ');return $$('.ch',el)};

 /* Homepage destination panels stay in normal document flow. This avoids a long pinned scroll spacer. */

 /* how it works: the line between the four steps fills in */
 const steps=$('.steps');if(steps){gsap.fromTo(steps,{'--fill':0},{'--fill':1,ease:'none',scrollTrigger:{trigger:steps,start:'top 80%',end:'bottom 60%',scrub:.6}});
  gsap.from('.step',{y:30,autoAlpha:0,duration:.9,stagger:.14,ease:'power3.out',scrollTrigger:{trigger:steps,start:'top 85%',once:true}})}
 /* kinetic rows */
 const kts=$$('.kt');
 kts.forEach(r=>{const d=+r.dataset.dir;gsap.fromTo(r,{x:d<0?0:()=>-r.scrollWidth/2},{x:d<0?()=>-r.scrollWidth/2:0,ease:'none',scrollTrigger:{trigger:'.kin',start:'top bottom',end:'bottom top',scrub:.6,invalidateOnRefresh:true}});r._sk=gsap.quickTo(r,'skewX',{duration:.5,ease:'power3'})});
 if(kts.length&&lenis)lenis.on('scroll',e=>kts.forEach(r=>r._sk(gsap.utils.clamp(-10,10,-e.velocity*.5))));
 if(matchMedia('(hover:hover)').matches)$$('.jr .btn,.band .btn').forEach(b=>{const x=gsap.quickTo(b,'x',{duration:.4,ease:'power3'}),y=gsap.quickTo(b,'y',{duration:.4,ease:'power3'});
  b.addEventListener('mousemove',e=>{const r=b.getBoundingClientRect();x((e.clientX-r.left-r.width/2)*.22);y((e.clientY-r.top-r.height/2)*.3)});b.addEventListener('mouseleave',()=>{x(0);y(0)})});
 gsap.set('.rise,[data-reveal]',{opacity:0,y:46});
 ScrollTrigger.batch('.rise,[data-reveal]',{start:'top 90%',once:true,onEnter:b=>gsap.to(b,{opacity:1,y:0,duration:1,stagger:.12,ease:'power3.out'})});
}

/* ---------- live sky: the hero light follows the real sun over Al Dhafra ---------- */
(()=>{const sky=$('#sky'),txt=$('#skytext');if(!sky||!txt)return;const LAT=23.6,LON=53.7,R=Math.PI/180;
 const elev=ms=>{const d=ms/864e5+2440587.5-2451545,g=((357.529+.98560028*d)%360)*R,q=(280.459+.98564736*d)%360,L=(q+1.915*Math.sin(g)+.02*Math.sin(2*g))*R,e=(23.439-4e-7*d)*R;
  const ra=Math.atan2(Math.cos(e)*Math.sin(L),Math.cos(L))/R,dec=Math.asin(Math.sin(e)*Math.sin(L)),gm=(18.697374558+24.06570982441908*d)%24,ha=((((gm*15+LON)%360+360)%360-ra)%360+540)%360-180;
  return Math.asin(Math.sin(LAT*R)*Math.sin(dec)+Math.cos(LAT*R)*Math.cos(dec)*Math.cos(ha*R))/R};
 const fmt=new Intl.DateTimeFormat('en-GB',{hour:'2-digit',minute:'2-digit',timeZone:'Asia/Dubai'});
 const PH={day:['Daytime','transparent'],golden:['Golden hour','rgba(255,140,40,.26)'],morning:['Morning light','rgba(255,190,120,.16)'],dawn:['Dawn','rgba(255,150,140,.24)'],dusk:['Dusk','rgba(110,60,120,.38)'],night:['Night','rgba(8,16,52,.55)']};
 function tick(){const now=Date.now(),e=elev(now),rising=elev(now+6e5)>e;let k=e>=12?'day':e>=0?(rising?'morning':'golden'):e>=-6?(rising?'dawn':'dusk'):'night';
  let next='';for(let m=2;m<=1440;m+=2){const a=elev(now+(m-2)*6e4),b=elev(now+m*6e4);if((a<0)!==(b<0)){next=(b>=0?'sunrise ':'sunset ')+fmt.format(now+m*6e4);break}}
  sky.style.setProperty('--sky',PH[k][1]);txt.textContent=fmt.format(now)+' in Al Dhafra \u00b7 '+PH[k][0]+(next?' \u00b7 '+next:'')}
 tick();setInterval(tick,6e4)})();

/* ---------- drifting sand over the hero ---------- */
(()=>{const c=$('#dust');if(!c)return;if(reduce){c.remove();return}const x=c.getContext('2d');let W,H,ps=[],mx=.5,vis=true;const dpr=Math.min(devicePixelRatio||1,1.5);
 const size=()=>{W=c.width=c.clientWidth*dpr;H=c.height=c.clientHeight*dpr;const n=innerWidth<700?34:78;ps=Array.from({length:n},()=>({x:Math.random()*W,y:Math.random()*H,r:(.6+Math.random()*1.7)*dpr,vx:(.12+Math.random()*.5)*dpr,vy:(Math.random()-.5)*.1*dpr,a:.12+Math.random()*.4,z:Math.random()}))};
 size();addEventListener('resize',size);(c.closest('.jr-item')||c.parentElement).addEventListener('pointermove',e=>{mx=e.clientX/innerWidth});
 new IntersectionObserver(e=>{vis=e[0].isIntersecting;if(vis)requestAnimationFrame(f)}).observe(c);c.addEventListener('resume',()=>requestAnimationFrame(f));
 function f(){if(!vis||c.dataset.pause)return;x.clearRect(0,0,W,H);const off=(mx-.5)*40*dpr;
  for(const p of ps){p.x+=p.vx*(.5+p.z);p.y+=p.vy;if(p.x>W+10)p.x=-10;if(p.y<-10)p.y=H+10;if(p.y>H+10)p.y=-10;x.beginPath();x.arc(p.x+off*p.z,p.y,p.r,0,6.283);x.fillStyle='rgba(255,233,196,'+p.a+')';x.fill()}
  requestAnimationFrame(f)}requestAnimationFrame(f)})();

/* ---------- liquid hero image (WebGL, falls back silently) ---------- */
(()=>{const c=document.getElementById('liquid');if(!c)return;const bail=()=>c.remove();
if(reduce)return bail();const gl=c.getContext('webgl',{alpha:false});if(!gl)return bail();
const VS='attribute vec2 p;varying vec2 v;void main(){v=p*.5+.5;v.y=1.-v.y;gl_Position=vec4(p,0.,1.);}';
const FS=`#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
varying vec2 v;uniform sampler2D t;uniform vec2 r,m,ia;uniform float T,K;
float h(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453);}
float n(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h(i),h(i+vec2(1.,0.)),f.x),mix(h(i+vec2(0.,1.)),h(i+vec2(1.,1.)),f.x),f.y);}
void main(){vec2 uv=(v-.5)*ia+.5;float d=distance(v*r/r.y,m*r/r.y);
vec2 w=vec2(n(uv*6.+T*.15),n(uv*6.-T*.12+7.))-.5;float amp=.006+K*.05+.03*(1.-smoothstep(0.,.45,d));uv+=w*amp;
vec3 col=texture2D(t,uv).rgb;float ca=amp*.08;col.r=texture2D(t,uv+vec2(ca,0.)).r;col.b=texture2D(t,uv-vec2(ca,0.)).b;gl_FragColor=vec4(col,1.);}`;
const mk=(k,s)=>{const o=gl.createShader(k);gl.shaderSource(o,s);gl.compileShader(o);return gl.getShaderParameter(o,gl.COMPILE_STATUS)?o:null};
const a=mk(gl.VERTEX_SHADER,VS),b=mk(gl.FRAGMENT_SHADER,FS);if(!a||!b)return bail();
const pr=gl.createProgram();gl.attachShader(pr,a);gl.attachShader(pr,b);gl.linkProgram(pr);if(!gl.getProgramParameter(pr,gl.LINK_STATUS))return bail();gl.useProgram(pr);
gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,1,-1,-1,1,1,1]),gl.STATIC_DRAW);
const L=gl.getAttribLocation(pr,'p');gl.enableVertexAttribArray(L);gl.vertexAttribPointer(L,2,gl.FLOAT,false,0,0);
const U=n=>gl.getUniformLocation(pr,n),img=new Image();let ready=false,vis=true,mx=.5,my=.5,sx=.5,sy=.5,K=0,last=scrollY;
const size=()=>{const d=Math.min(devicePixelRatio||1,1.5);c.width=c.clientWidth*d;c.height=c.clientHeight*d;gl.viewport(0,0,c.width,c.height)};
img.onload=()=>{gl.bindTexture(gl.TEXTURE_2D,gl.createTexture());gl.texImage2D(gl.TEXTURE_2D,0,gl.RGB,gl.RGB,gl.UNSIGNED_BYTE,img);
 [gl.TEXTURE_WRAP_S,gl.TEXTURE_WRAP_T].forEach(k=>gl.texParameteri(gl.TEXTURE_2D,k,gl.CLAMP_TO_EDGE));
 gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);
 ready=true;size();c.classList.add('ready');requestAnimationFrame(f)};
img.onerror=bail;img.src=c.dataset.src;addEventListener('resize',()=>ready&&size());
(c.closest('.jr-item')||c.parentElement).addEventListener('pointermove',e=>{const r=c.getBoundingClientRect();mx=(e.clientX-r.left)/r.width;my=(e.clientY-r.top)/r.height});
new IntersectionObserver(e=>{vis=e[0].isIntersecting;if(vis&&ready)requestAnimationFrame(f)}).observe(c);
c.addEventListener('resume',()=>{if(ready)requestAnimationFrame(f)});
function f(t){if(!vis||c.dataset.pause)return;sx+=(mx-sx)*.06;sy+=(my-sy)*.06;K+=(Math.min(1,Math.abs(scrollY-last)/50)-K)*.08;last=scrollY;
 const ca=c.width/c.height,ar=img.width/img.height,s=ca>ar?[1,ar/ca]:[ca/ar,1];
 gl.uniform2f(U('r'),c.width,c.height);gl.uniform2f(U('m'),sx,sy);gl.uniform2f(U('ia'),s[0],s[1]);gl.uniform1f(U('T'),t/1000);gl.uniform1f(U('K'),K);
 gl.drawArrays(gl.TRIANGLE_STRIP,0,4);requestAnimationFrame(f)}})();
})();

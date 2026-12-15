/* Home only: each place slides over the last one, and its name rises into view. No added scroll length. */
(()=>{'use strict';
const jr=document.getElementById('journey');
if(!jr||matchMedia('(prefers-reduced-motion: reduce)').matches||!('IntersectionObserver' in window))return;
const items=[...jr.querySelectorAll('.jr-item')],liquid=document.getElementById('liquid'),dust=document.getElementById('dust');

/* split headings into letters (the full text stays readable to screen readers) */
jr.querySelectorAll('[data-split]').forEach(h=>{
 const text=h.textContent.trim();let n=0;h.setAttribute('aria-label',text);h.textContent='';
 text.split(/\s+/).forEach((word,i)=>{if(i)h.append(' ');const w=document.createElement('span');w.className='wd';w.setAttribute('aria-hidden','true');
  [...word].forEach(c=>{const s=document.createElement('span');s.className='ch';s.style.setProperty('--i',n++);s.textContent=c;w.append(s)});h.append(w)})});
jr.classList.add('is-stacked');

const seen=new IntersectionObserver(es=>es.forEach(e=>{if(e.isIntersecting){e.target.classList.add('in');seen.unobserve(e.target)}}),{threshold:.25});
items.forEach(i=>seen.observe(i));

let queued=false;
function paint(){queued=false;const vh=innerHeight;
 items.forEach((it,i)=>{const next=items[i+1];if(!next)return;
  const p=Math.min(1,Math.max(0,1-next.getBoundingClientRect().top/vh));
  it.style.setProperty('--cover',p.toFixed(3));
  if(i===0){const hidden=p>.98;[liquid,dust].forEach(c=>{if(!c||!c.isConnected)return;
    if(hidden)c.dataset.pause='1';else if(c.dataset.pause){delete c.dataset.pause;c.dispatchEvent(new Event('resume'))}})}})}
const queue=()=>{if(!queued){queued=true;requestAnimationFrame(paint)}};
/* a panel taller than the screen sticks only once its bottom is visible, so nothing is cut off */
function size(){items.forEach(it=>it.style.setProperty('--stick',Math.min(0,innerHeight-it.offsetHeight)+'px'));queue()}
addEventListener('scroll',queue,{passive:true});addEventListener('resize',size);addEventListener('load',size);
/* keyboard users: bring a focused panel fully into view rather than leaving it under the next one */
jr.addEventListener('focusin',e=>{if(!e.target.matches(':focus-visible'))return;const i=items.indexOf(e.target.closest('.jr-item'));if(i<0)return;
 const y=jr.getBoundingClientRect().top+scrollY+items.slice(0,i).reduce((t,x)=>t+x.offsetHeight,0);
 window.__lenis?window.__lenis.scrollTo(y,{immediate:true}):scrollTo(0,y)});
size();
})();

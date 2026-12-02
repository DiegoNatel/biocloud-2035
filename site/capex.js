/* Interactive footprint-based construction model. No external dependencies. */
(() => {
  'use strict';
  const root = document.getElementById('capex');
  if (!root) return;
  const $ = id => document.getElementById(id);
  const svgNS = 'http://www.w3.org/2000/svg';
  const count = $('cx-count'), sizes = Array.from(root.querySelectorAll('input[name="cx-size"]'));
  const DENSITY = 10, COST_PER_MW = 12.08;
  const left = $('cx-left'), right = $('cx-right'), moving = $('cx-moving'), scene = $('cx-scene');
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
  let raf = 0, seen = false, pending = 0, generation = 0;
  const money = m => {
    const value = m >= 1000 ? m / 1000 : m;
    return '$' + new Intl.NumberFormat('en-US',{maximumFractionDigits:2}).format(value) + (m >= 1000 ? 'B' : 'M');
  };
  const fmt = x => new Intl.NumberFormat('en-US',{maximumFractionDigits:2}).format(x);
  const calculate = () => {
    const n = +count.value, mw = +sizes.find(input=>input.checked).value, d = DENSITY, c = mw*COST_PER_MW;
    return {n,mw,d,c,f:n/d,before:n*c,after:n*c/d,saved:n*c*(1-1/d),smaller:100*(1-1/d)};
  };
  const set = (id, value) => { $(id).textContent = value; };
  function point(i, total, side) {
    const cols = Math.min(12, Math.ceil(Math.sqrt(total * 1.5)));
    const rows = Math.ceil(total / cols);
    const row = Math.floor(i / cols), rowCount = Math.min(cols,total-row*cols), col = i % cols;
    const dx = Math.min(72,330/cols), dy = Math.min(72,220/rows);
    const scale = Math.min(1,dx/58,dy/58);
    return {x:(side === 'left' ? 196 : 604)+(col-(rowCount-1)/2)*dx,y:125+(row-(rows-1)/2)*dy,scale};
  }
  function glyph(group, p, fractional=1) {
    const u = document.createElementNS(svgNS,'use');
    u.setAttribute('href','#cx-building');
    u.setAttribute('transform','translate('+p.x+' '+p.y+') scale('+p.scale+')');
    if(fractional<.999){u.setAttribute('opacity',String(Math.max(.25,fractional)));u.setAttribute('stroke-dasharray','2 2');}
    group.appendChild(u);
    return u;
  }
  function stop() {generation++;cancelAnimationFrame(raf);moving.replaceChildren();right.style.opacity='1';}
  function draw(model) {
    stop();left.replaceChildren();right.replaceChildren();
    const targetCount=Math.ceil(model.f-1e-10);
    for(let i=0;i<model.n;i++) glyph(left,point(i,model.n,'left'));
    for(let i=0;i<targetCount;i++) glyph(right,point(i,targetCount,'right'),Math.min(1,model.f-i));
    scene.setAttribute('aria-label',model.n+' conventional storage facilities compared with '+fmt(model.f)+' equivalent molecular storage facility footprints at the same storage capacity.');
  }
  function animate() {
    const model=calculate();draw(model);
    if(reduced.matches||!seen)return;
    const token=generation, targetCount=Math.ceil(model.f-1e-10);
    const flights=Array.from({length:model.n},(_,i)=>{
      const from=point(i,model.n,'left');
      const to=point(Math.min(targetCount-1,Math.floor(i/model.d)),targetCount,'right');
      return {from,to,el:glyph(moving,from),delay:i*16};
    });
    right.style.opacity='0.18';
    const start=performance.now(), duration=1000, end=duration+(model.n-1)*16;
    const tick=now=>{
      if(token!==generation)return;
      let complete=true;
      for(const {from,to,el,delay} of flights){
        const t=Math.min(1,Math.max(0,(now-start-delay)/duration));
        const e=t*t*(3-2*t);
        const x=from.x+(to.x-from.x)*e, y=from.y+(to.y-from.y)*e-Math.sin(Math.PI*e)*27;
        const scale=from.scale*(1-.68*e);
        el.setAttribute('transform','translate('+x+' '+y+') scale('+scale+')');
        el.setAttribute('opacity',String(t<.07?t/.07*.9:t>.65?(1-t)/.35*.9:.9));
        if(t<1)complete=false;
      }
      const progress=Math.min(1,(now-start)/end);
      right.style.opacity=String(.18+.82*Math.max(0,(progress-.35)/.65));
      if(!complete)raf=requestAnimationFrame(tick);
      else{moving.replaceChildren();right.style.opacity='1';}
    };
    raf=requestAnimationFrame(tick);
  }
  function render(replay) {
    const m=calculate();
    set('cx-count-val',m.n);set('cx-unit-cost',money(m.c));
    count.setAttribute('aria-valuetext',m.n+(m.n===1?' storage facility':' storage facilities'));
    set('cx-formula',m.n+' × '+fmt(m.mw)+' MW × $12.08M = '+money(m.before)+' conventional construction. At 10× density, the modeled footprint is 10% of the original; assuming proportional construction costs, gross avoided construction is '+money(m.saved)+'.');
    set('cx-before-label',m.n+(m.n===1?' facility':' facilities'));
    set('cx-after-label',fmt(m.f)+(Math.abs(m.f-1)<1e-9?' footprint':' footprints'));
    set('cx-before-cost',money(m.before));set('cx-after-cost',money(m.after));
    set('cx-saving',money(m.saved));set('cx-saving-detail',money(m.saved));
    set('cx-footprint',fmt(m.smaller)+'%');
    $('cx-after-bar').style.width=100/m.d+'%';
    draw(m);
    clearTimeout(pending);
    if(replay&&seen&&!reduced.matches)pending=setTimeout(animate,220);
  }
  count.addEventListener('input',()=>render(true));
  sizes.forEach(input=>input.addEventListener('change',()=>render(true)));
  $('cx-replay').addEventListener('click',()=>{clearTimeout(pending);seen=true;animate();});
  render(false);
  if('IntersectionObserver' in window){
    const io=new IntersectionObserver(entries=>{
      if(entries.some(e=>e.isIntersecting)){seen=true;io.disconnect();animate();}
    },{threshold:.35});
    io.observe($('cx-scene'));
  }else{seen=true;animate();}
  if(reduced.addEventListener)reduced.addEventListener('change',()=>{clearTimeout(pending);stop();});
})();

const $=id=>document.getElementById(id);
const ids=['hcards','hmBoundary','rate','hard_share','window','input_tokens','output_tokens','seqs','tokens','kv','policy','seed'];
let data=null,selected=null,time=0,playing=false,last=0,lastRender=0,preset='balanced';
const positions=new Map();
const fmt=(v,n=0)=>Number(v).toLocaleString('zh-CN',{minimumFractionDigits:n,maximumFractionDigits:n});
const name=n=>{let s='';do{s=String.fromCharCode(65+n%26)+s;n=Math.floor(n/26)-1}while(n>=0);return s};
function config(){
 const settings=Object.fromEntries(ids.map(id=>[id,['kv','policy'].includes(id)?$(id).value:Number($(id).value)]));
 const {hmBoundary,...parameters}=settings;
 return {preset,...parameters,mcards:hmBoundary-settings.hcards};
}
const splitBar=$('allocation-slider');
function labels(mark=true){
 const c=config();
 const middleEnd=c.hcards+c.mcards;
 splitBar.style.setProperty('--first',c.hcards/48*100+'%');
 splitBar.style.setProperty('--second',middleEnd/48*100+'%');
 splitBar.classList.toggle('close-handles',c.mcards<=4);
 for(const [key,count] of [['h',c.hcards],['m',c.mcards],['l',48-middleEnd]])$('alloc-'+key).textContent=count+'卡';
 $('hcards').setAttribute('aria-valuetext',`大模型 ${c.hcards} 卡，中模型 ${c.mcards} 卡`);
 $('hmBoundary').setAttribute('aria-valuetext',`中模型 ${c.mcards} 卡，小模型 ${48-middleEnd} 卡`);
 $('rate-v').textContent=`每秒 ${c.rate} 条`;
 const hard=Math.round(c.hard_share*100);$('hard_share-v').textContent=hard+'%';$('hard-fill').style.width=hard+'%';
 for(const key of ['input_tokens','output_tokens'])$(key+'-v').textContent=fmt(c[key])+' token';
 $('deployment').textContent=`H ${c.hcards/4}副本 × 4卡 · M ${c.mcards}副本 × 1卡 · L ${48-c.hcards-c.mcards}副本 × 1卡`;
 $('gpu').innerHTML=Array.from({length:48},(_,i)=>`<div class="gpu-cell ${i<c.hcards?'h':i<c.hcards+c.mcards?'m':''}" title="${i<c.hcards?'H':i<c.hcards+c.mcards?'M':'L'} GPU ${i+1}"></div>`).join('');
 $('difficulty-help').hidden=c.policy!=='difficulty';
 $('random-help').hidden=c.policy!=='random';
 if(data&&mark){const changed=Object.entries(c).some(([k,v])=>v!==data.config[k]);$('stale').hidden=!changed;$('status').textContent=changed?'参数待应用 · 当前回放仍是上一组配置':'当前配置已应用 · 可播放'}
}
// Native range inputs provide keyboard control. Pointer coordinates use one shared rail.
function constrainHandle(id){
 const left=$('hcards'),right=$('hmBoundary');
 if(id==='hcards')left.value=Math.min(Number(left.value),4*Math.floor(Number(right.value)/4));
 if(id==='hmBoundary')right.value=Math.max(Number(right.value),Number(left.value));
}
ids.forEach(id=>$(id).addEventListener('input',()=>{constrainHandle(id);labels()}));
let drag=null;
function railValue(event){
 const rect=splitBar.getBoundingClientRect();
 return Math.max(0,Math.min(48,48*(event.clientX-rect.left)/rect.width));
}
function moveHandle(event){
 if(!drag||event.pointerId!==drag.pointerId)return;
 const input=$(drag.id);
 const step=Number(input.step);
 input.value=Math.round(railValue(event)/step)*step;
 constrainHandle(input.id);
 labels();
}
splitBar.addEventListener('pointerdown',event=>{
 if(drag||$('hcards').disabled||event.button!==0)return;
 const point=railValue(event);
 const id=event.target.dataset.handle || (Math.abs(point-Number($('hcards').value))<Math.abs(point-Number($('hmBoundary').value))?'hcards':'hmBoundary');
 drag={id,pointerId:event.pointerId};
 splitBar.setPointerCapture(event.pointerId);
 $(id).focus({preventScroll:true});
 event.preventDefault();
 moveHandle(event);
});
splitBar.addEventListener('pointermove',moveHandle);
splitBar.addEventListener('lostpointercapture',()=>{drag=null});
document.querySelectorAll('[data-preset]').forEach(b=>b.onclick=()=>{
 preset=b.dataset.preset;const presets={light:{rate:2,input_tokens:2000,output_tokens:500},busy:{rate:12,input_tokens:5000,output_tokens:1000},docs:{rate:6,input_tokens:20000,output_tokens:2000}};
 Object.entries(presets[preset]).forEach(([k,v])=>$(k).value=v);
 document.querySelectorAll('[data-preset]').forEach(x=>x.classList.toggle('active',x===b));labels();
});
async function run(){
 playing=false;$('play').textContent='播放';$('run').disabled=true;ids.forEach(id=>$(id).disabled=true);document.querySelectorAll('[data-preset]').forEach(b=>b.disabled=true);
 $('status').textContent='正在生成请求流并计算两种路由…';const start=performance.now();
 try{const response=await fetch('/api/simulate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(config())});const value=await response.json();if(!response.ok)throw Error(value.error||response.status);
 data=value;selected=data.runs.find(r=>r.policy===data.config.policy);data.jobMap=new Map(data.jobs.map(j=>[j.id,j]));time=0;positions.clear();$('stale').hidden=true;$('seek').max=data.end;$('seek').value=0;$('endtime').textContent=fmt(data.end,1)+'s';
 $('applied').textContent=`持续输入 ${data.config.window}s · H ${data.config.hcards}卡 / M ${data.config.mcards}卡 / L ${data.layout.L}卡`;
 $('routeName').textContent=selected.label;const counts=data.difficulty_counts;$('difficulty-applied').textContent=`设定困难 ${Math.round(data.config.hard_share*100)}% · 本批困难 ${counts.hard}条 (${fmt(counts.hard/data.jobs.length*100)}%) / 简单 ${counts.easy}条`; $('repcount').textContent=`${data.layout.H+data.layout.M+data.layout.L}个副本`;document.querySelector('.workspace').classList.toggle('dense',data.layout.H+data.layout.M+data.layout.L>32);
 $('replicas').style.setProperty('--rep-columns',Math.min(24,data.layout.H+data.layout.M+data.layout.L));$('replicas').innerHTML=['H','M','L'].flatMap(k=>Array.from({length:data.layout[k]},(_,i)=>`<div class="replica ${k.toLowerCase()}" data-rep="${k}-${i}"><b>${k} · ${name(i)}</b><div class="load-column"><div class="active-fill"></div><div class="kv-rail"><i></i></div></div><div class="load-counts"><span class="active-n">0</span><span class="wait-n">0</span></div></div>`)).join('');
 render();draw();$('status').textContent=`已生成 ${data.jobs.length}条请求 · ${fmt((performance.now()-start)/1000,1)}s · 可播放`;
 }catch(e){$('status').textContent='生成失败：'+e.message}finally{$('run').disabled=false;ids.forEach(id=>$(id).disabled=false);document.querySelectorAll('[data-preset]').forEach(b=>b.disabled=false)}
}
function state(){const result={};if(!selected)return result;for(const e of selected.lifecycle){if(e.time>time)break;result[e.id]={...e,status:{route:'waiting',admit:'running',preempt:'waiting',complete:'complete'}[e.event]}}return result}
function snap(){let found=null;for(const s of selected.snapshots){if(s.time>time)break;found=s}return found}
function render(){if(!data)return;const values=Object.values(state()),snapshot=snap();const arrived=data.jobs.filter(j=>j.arrival<=time).length;const rejected=selected.trace.filter(j=>j.status==='rejected'&&j.arrival<=time).length;
 $('clock').textContent=fmt(time,1)+'s';$('seek').value=time;const ended=time>=data.end;$('observation-note').textContent=ended?`观察结束：仍有 ${selected.metrics.unfinished}条未完成（含运行与排队），${selected.metrics.rejected}条被拒绝。未追加排空，未完成不等于已超时。`:`全程持续输入 · 目标每秒 ${data.config.rate}条 · 观察 ${data.config.window}秒，结束后保留积压状态。`;
 $('livekpis').innerHTML=[['已进入',arrived],['运行中',values.filter(j=>j.status==='running').length],['等待中',values.filter(j=>j.status==='waiting').length],['已完成',values.filter(j=>j.status==='complete').length],['已拒绝',rejected]].map(([k,v])=>`<span>${k}<b>${v}</b></span>`).join('');
 document.querySelectorAll('[data-rep]').forEach(el=>{let [model,index]=el.dataset.rep.split('-');index=Number(index);const jobs=values.filter(j=>j.model===model&&j.replica===index),active=jobs.filter(j=>j.status==='running').length,waiting=jobs.filter(j=>j.status==='waiting').length,s=snapshot?.replicas.find(r=>r.model===model&&r.replica===index),kv=active&&s?s.kv/data.kv_budgets[model]*100:0;
 el.querySelector('.active-n').textContent=active;el.querySelector('.wait-n').textContent=waiting;el.querySelector('.active-fill').style.height=Math.min(100,100*active/data.config.seqs)+'%';el.querySelector('.wait-n').classList.toggle('busy',waiting>0);el.querySelector('.kv-rail i').style.height=Math.min(100,kv)+'%';el.title=`${model} · ${name(index)}：运行${active}，等待${waiting}，状态内存${fmt(kv)}%`;
 });
}
// A single sampled path drives both line drawing and every moving card.
function makePath(router,qx,y,dx,w){
 const pts=[router];const p0=router,p1={x:w*.28,y:router.y},p2={x:w*.29,y},p3={x:qx,y};
 for(let i=1;i<=48;i++){const u=i/48,v=1-u;pts.push({x:v*v*v*p0.x+3*v*v*u*p1.x+3*v*u*u*p2.x+u*u*u*p3.x,y:v*v*v*p0.y+3*v*v*u*p1.y+3*v*u*u*p2.y+u*u*u*p3.y})}
 const qindex=pts.length-1;pts.push({x:dx,y});let distance=[0];for(let i=1;i<pts.length;i++)distance.push(distance[i-1]+Math.hypot(pts[i].x-pts[i-1].x,pts[i].y-pts[i-1].y));const total=distance.at(-1);
 return {pts,q:distance[qindex]/total,at(u){let d=Math.max(0,Math.min(1,u))*total;for(let i=1;i<pts.length;i++)if(distance[i]>=d){let f=(d-distance[i-1])/(distance[i]-distance[i-1]||1);return{x:pts[i-1].x+(pts[i].x-pts[i-1].x)*f,y:pts[i-1].y+(pts[i].y-pts[i-1].y)*f}}return pts.at(-1)}};
}
// These source lanes depict arrivals already present in the simulated trace.
const sourceLocations = [[.055,.18],[.095,.31],[.038,.43],[.073,.58],[.032,.72],[.10,.83]];
const ingressSeconds = 1.25;

function sourceFor(id, seed){
 let hash = seed >>> 0;
 for(const char of String(id)) hash = Math.imul(hash ^ char.charCodeAt(0),16777619) >>> 0;
 return hash % sourceLocations.length;
}

function drawIngress(ctx,w,h,router){
 const paths = sourceLocations.map(([x,y])=>{
  const start={x:x*w,y:y*h};
  const point=u=>{
   const v=1-u;
   return {
    x:v*v*v*start.x+3*v*v*u*(start.x+w*.035)+3*v*u*u*(router.x-w*.055)+u*u*u*router.x,
    y:v*v*v*start.y+3*v*v*u*start.y+3*v*u*u*router.y+u*u*u*router.y
   };
  };
  ctx.beginPath();ctx.moveTo(start.x,start.y);
  ctx.bezierCurveTo(start.x+w*.035,start.y,router.x-w*.055,router.y,router.x,router.y);
  ctx.strokeStyle='#7797b77a';ctx.lineWidth=1.4;ctx.stroke();
  ctx.beginPath();ctx.arc(start.x,start.y,2.5,0,2*Math.PI);ctx.fillStyle='#91aac3';ctx.fill();
  return point;
 });
 // Locate just the current arrival interval, including when seeking backwards.
 let lo=0,hi=data.jobs.length;
 while(lo<hi){
  const mid=(lo+hi)>>>1;
  if(data.jobs[mid].arrival<time-ingressSeconds)lo=mid+1;else hi=mid;
 }
 for(let i=lo;i<data.jobs.length && data.jobs[i].arrival<=time;i++){
  const job=data.jobs[i],u=(time-job.arrival)/ingressSeconds;
  const point=paths[sourceFor(job.id,data.config.seed)](u);
  ctx.fillStyle='#b3c9e2';ctx.beginPath();ctx.roundRect(point.x-5,point.y-3.5,10,7,2);ctx.fill();
  ctx.fillStyle=job.difficulty==='hard'?'#ffc76b':job.work_type==='internal_qa'?'#5c8cfd':'#f2fffa';
  ctx.beginPath();ctx.arc(point.x,point.y,1.6,0,2*Math.PI);ctx.fill();
 }
 ctx.lineWidth=1;
}
function draw(){if(!data)return;const canvas=$('canvas'),w=canvas.clientWidth,h=canvas.clientHeight,dpr=Math.min(devicePixelRatio||1,2);
 if(canvas.width!==Math.round(w*dpr)||canvas.height!==Math.round(h*dpr)){canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr);positions.clear()}
 const c=canvas.getContext('2d');c.setTransform(dpr,0,0,dpr,0,0);c.clearRect(0,0,w,h);
 const router={x:w*.20,y:h*.52},laneX=w*.32,laneW=w*.65,models=['L','M','H'].filter(k=>data.layout[k]),values=Object.values(state()),visible=new Set();
 const small=w<500;
 function box(x,y,bw,bh,r,fill,stroke){c.beginPath();c.roundRect(x,y,bw,bh,r);if(fill){c.fillStyle=fill;c.fill()}if(stroke){c.strokeStyle=stroke;c.stroke()}}
 function text(s,x,y,color='#9aacc8',size=11,align='left'){c.fillStyle=color;c.textAlign=align;c.font=`${size>12?600:500} ${size}px system-ui`;c.fillText(s,x,y)}
 c.lineWidth=1;c.strokeStyle='#8ba3c00b';for(let x=0;x<w;x+=32){c.beginPath();c.moveTo(x,0);c.lineTo(x,h);c.stroke()}for(let y=0;y<h;y+=32){c.beginPath();c.moveTo(0,y);c.lineTo(w,y);c.stroke()}
 drawIngress(c,w,h,router);
 text('请求来源',w*.065,22,'#8da1bf',small?9:11,'center');text('ROUTER',router.x,22,'#8da1bf',10,'center');
 models.forEach((model,li)=>{
  const y=h*(.12+.86*(li+.5)/models.length),color=model==='H'?'#a78bfa':model==='M'?'#77b9ff':'#55e6c1',rgb=model==='H'?'167,139,250':model==='M'?'119,185,255':'85,230,193',height=Math.min(106,h*.80/models.length),qx=laneX+laneW*.14,dx=laneX+laneW*.94;
  box(laneX,y-height/2,laneW,height,12,'#070f1ab8',`rgba(${rgb},.2)`);
  const path=makePath(router,qx,y,dx,w),group=values.filter(j=>j.model===model),waiting=group.filter(j=>j.status==='waiting'),active=group.filter(j=>j.status==='running'),done=group.filter(j=>j.status==='complete');
  c.beginPath();path.pts.forEach((p,i)=>i?c.lineTo(p.x,p.y):c.moveTo(p.x,p.y));c.strokeStyle=`rgba(${rgb},.60)`;c.lineWidth=2;c.stroke();c.lineWidth=1;
  for(const u of [.58,.91]){let p=path.at(u),prev=path.at(u-.003),angle=Math.atan2(p.y-prev.y,p.x-prev.x);c.save();c.translate(p.x,p.y);c.rotate(angle);c.fillStyle=color;c.beginPath();c.moveTo(4,0);c.lineTo(-3,-3);c.lineTo(-3,3);c.fill();c.restore()}
  text(({H:'DeepSeek-V4-Flash',M:'Qwen4-35B-A3B',L:'Qwen3.5-4B'})[model],laneX+12,y-height/2+18,color,small?11:13);text(`等 ${waiting.length} · 运 ${active.length}`,laneX+laneW-12,y-height/2+18,color,small?10:12,'right');
  text('队列',qx+12,y+Math.min(28,height*.37),'#9aacc8',10,'center');text('执行',qx+(dx-qx)*.57,y+Math.min(28,height*.37),'#9aacc8',10,'center');text('完成',dx,y+Math.min(28,height*.37),'#9aacc8',10,'center');
  function card(job,goal,alpha=1){if(time-data.jobMap.get(job.id).arrival<ingressSeconds)return;visible.add(job.id);let u=positions.get(job.id)??0;if(!playing)u=goal;else u+=Math.max(-.04,Math.min(.04,(goal-u)*.16));positions.set(job.id,u);const p=path.at(u);c.save();c.globalAlpha=alpha;c.shadowColor=color;c.shadowBlur=8;box(p.x-7,p.y-5,14,10,3,color);c.shadowBlur=0;c.fillStyle=data.jobMap.get(job.id)?.difficulty==='hard'?'#ffc76b':data.jobMap.get(job.id)?.work_type==='internal_qa'?'#5c8cfd':'#f2fffa';c.beginPath();c.arc(p.x,p.y,1.8,0,Math.PI*2);c.fill();c.restore()}
  waiting.slice(0,6).forEach((j,i)=>card(j,path.q+(1-path.q)*(.02+i*.035)));
  active.slice(0,6).forEach((j,i)=>card(j,path.q+(1-path.q)*(.48+i*.05)));
  done.filter(j=>time-j.time<1.8).slice(-4).forEach(j=>card(j,1,Math.max(0,1-(time-j.time)/1.8)));
  if(waiting.length>6)text('+'+(waiting.length-6),qx+(dx-qx)*.25,y-13,color,10);
  if(active.length>6)text('+'+(active.length-6),qx+(dx-qx)*.83,y-13,color,10);
 });
 box(router.x-17,router.y-18,34,36,10,'#15243c','#8cb9f8');text('R',router.x,router.y+5,'#b5d4ff',15,'center');
 for(const key of positions.keys())if(!visible.has(key))positions.delete(key);
}
$('run').onclick=run;$('play').onclick=()=>{if(!data)return;if(time>=data.end){time=0;positions.clear()}playing=!playing;$('play').textContent=playing?'暂停':'播放';render();draw()};
$('reset').onclick=()=>{time=0;positions.clear();playing=false;$('play').textContent='播放';render();draw()};$('seek').oninput=()=>{time=Number($('seek').value);positions.clear();playing=false;$('play').textContent='播放';render();draw()};
$('fullscreen').onclick=async()=>{try{if(document.fullscreenElement)await document.exitFullscreen();else await $('live').requestFullscreen()}catch(e){$('status').textContent='可使用浏览器全屏快捷键'}};
function frame(now){if(playing&&data){time=Math.min(data.end,time+Math.min(.1,(now-last)/1000)*Number($('speed').value));if(time>=data.end){playing=false;$('play').textContent='播放'}}last=now;draw();if(now-lastRender>120){render();lastRender=now}requestAnimationFrame(frame)}
labels(false);new ResizeObserver(draw).observe($('canvas').parentElement);requestAnimationFrame(frame);run();

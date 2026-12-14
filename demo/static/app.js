const $=id=>document.getElementById(id);
const ids=['hcards','hmBoundary','rate','hard_share','window','input_tokens','output_tokens','seqs','tokens','kv','policy','seed'];
let data=null,selected=null,time=0,playing=false,last=0,preset='balanced';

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
// Week 1 uses single requests. Color encodes the kind of request throughout its route.
const tiers = [
  {id: 'H', name: 'DeepSeek-V4-Flash', color: '#b398ff', cards: 4},
  {id: 'M', name: 'Qwen4-35B-A3B', color: '#75baff', cards: 1},
  {id: 'L', name: 'Qwen3.5-4B', color: '#5de2ca', cards: 1},
];
const sources = ['复杂研判', '常规分析', '简单内部问答'];
const pools = new Map();
let packets = [];
let eventIndex = 0;
let snapshotIndex = -1;
let drawnTime = -1;
let counts;
let geometry;
let animationFrame;
const metrics = ['已进入', '运行中', '排队中', '已完成', '已拒绝'];
$('livekpis').innerHTML = metrics.map(label => '<span>' + label + '<b>0</b></span>').join('');
const counters = $('livekpis').querySelectorAll('b');

function sourceIndex(job) {
  if (job.difficulty === 'hard') return 0;
  return job.work_type === 'internal_qa' ? 2 : 1;
}

function sourceBranch(id, seed) {
  let hash = seed;
  for (const char of String(id)) hash = Math.imul(hash ^ char.charCodeAt(0), 16777619);
  return (hash >>> 8) & 1;
}

function makePool(tier) {
  const count = data.layout[tier.id];
  const panel = document.createElement('section');
  panel.className = 'pool' + (count ? '' : ' offline');
  panel.style.setProperty('--tone', tier.color);
  panel.dataset.pool = tier.id;
  panel.innerHTML = `
    <div class="pool-heading"><strong>${tier.name}</strong>
      <small>${count ? count * tier.cards + ' 张卡 · ' + count + ' 个副本' : '未部署'}</small>
    </div>
    <div class="meters"></div>
    <div class="totals"><span>运行中 <b>0</b></span><span>排队中 <b>0</b></span>
      <span>已完成 <b>0</b></span></div>`;
  const bank = panel.querySelector('.meters');
  bank.style.setProperty('--columns', Math.min(24, Math.max(1, count)));
  bank.classList.toggle('double', count > 24);
  bank.classList.toggle('crowded', count > 14);
  const replicas = Array.from({length: count}, (_, index) => {
    const meter = document.createElement('div');
    meter.className = 'meter';
    meter.dataset.rep = tier.id + '-' + index;
    meter.innerHTML = `<div class="slots">${'<i></i>'.repeat(data.config.seqs)}</div>
      <div class="kv"><i></i></div><small>${name(index)}</small>`;
    bank.append(meter);
    return {meter, slots: meter.querySelector('.slots').children, kv: meter.querySelector('.kv i'),
      active: new Map(), waiting: 0};
  });
  $('pools').append(panel);
  return {panel, replicas, totals: panel.querySelectorAll('.totals b'), completed: 0};
}

function rewind() {
  counts = [0, 0, 0, 0, 0];
  eventIndex = 0;
  snapshotIndex = -1;
  drawnTime = -1;
  for (const pool of pools.values()) {
    pool.completed = 0;
    for (const rep of pool.replicas) {
      rep.active.clear();
      rep.waiting = 0;
    }
  }
}

function loadReplay(response) {
  data = response;
  selected = data.runs.find(run => run.policy === data.config.policy);
  const jobs = new Map(data.jobs.map(job => [job.id, job]));
  const routes = new Map(selected.trace.map(row => [row.id, row]));
  packets = [];
  for (const event of selected.lifecycle) {
    if (event.event !== 'route') continue;
    const job = jobs.get(event.id);
    const source = sourceIndex(job);
    const branch = sourceBranch(job.id, data.config.seed);
    const finish = routes.get(job.id).completion ?? data.end;
    const duration = Math.min(1.65, finish - job.arrival);
    packets.push({source, branch, pool: event.model, start: job.arrival, duration});
  }
  // Rejections have no route event. Keep them in the time-aligned totals.
  selected.events = selected.lifecycle.map(event => ({...event, source: sourceIndex(jobs.get(event.id))}));
  for (const row of selected.trace) {
    if (row.status === 'rejected') selected.events.push({time: row.arrival, event: 'reject'});
  }
  selected.events.sort((a,b) => a.time - b.time);
  $('pools').replaceChildren();
  pools.clear();
  for (const tier of tiers) pools.set(tier.id, makePool(tier));
  const total = Object.values(data.layout).reduce((sum,n) => sum+n,0);
  $('routeName').textContent = selected.label;
  $('applied').textContent = `${data.config.rate} 条/秒 · ${data.config.window} 秒 · 48 张 H100`;
  $('seq-note').textContent = `${total} 个副本 · 每列最多 ${data.config.seqs} 条并发`;
  const difficulty = data.difficulty_counts;
  $('difficulty-applied').textContent = `设定困难占比 ${fmt(data.config.hard_share*100)}% · 本批困难 ${difficulty.hard} 条，简单 ${difficulty.easy} 条`;
  $('seek').max = data.end;
  $('endtime').textContent = fmt(data.end,1) + 's';
  time = 0;
  rewind();
  resize();
}

async function run() {
  if ($('run').disabled) return;
  pause();
  const controls = [...ids.map($), ...document.querySelectorAll('[data-preset]'), $('run'), $('play'), $('reset'), $('seek')];
  controls.forEach(el => el.disabled = true);
  $('board').setAttribute('aria-busy','true');
  $('loading').textContent = '正在计算请求流…';
  $('status').textContent = '正在生成请求流并计算两种路由…';
  const start = performance.now();
  try {
    const response = await fetch('/api/simulate', {
      method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(config())
    });
    const value = await response.json();
    if (!response.ok) throw Error(value.error || response.status);
    loadReplay(value);
    $('stale').hidden = true;
    $('status').textContent = `已生成 ${data.jobs.length} 条请求 · ${fmt((performance.now()-start)/1000,1)}s · 可播放`;
  } catch (error) {
    $('status').textContent = '生成失败：' + error.message;
    $('loading').textContent = '生成失败，请重新生成请求流';
  } finally {
    $('board').setAttribute('aria-busy',String(!data));
    controls.forEach(el => el.disabled = false);
  }
}

function applyEvent(event) {
  if (event.event === 'reject') {
    counts[0]++;
    counts[4]++;
    return;
  }
  const pool = pools.get(event.model);
  const rep = pool.replicas[event.replica];
  switch (event.event) {
    case 'route':
      counts[0]++;
      counts[2]++;
      rep.waiting++;
      break;
    case 'admit':
      counts[2]--;
      counts[1]++;
      rep.waiting--;
      rep.active.set(event.id,event.source);
      break;
    case 'preempt':
      counts[1]--;
      counts[2]++;
      rep.active.delete(event.id);
      rep.waiting++;
      break;
    case 'complete':
      counts[1]--;
      counts[3]++;
      rep.active.delete(event.id);
      pool.completed++;
      break;
  }
}

function renderMeters() {
  const snapshot = selected.snapshots[snapshotIndex];
  for (const [id,pool] of pools) {
    let running = 0, queued = 0;
    pool.replicas.forEach((rep,i) => {
      running += rep.active.size;
      queued += rep.waiting;
      const sample = snapshot?.replicas.find(s => s.model === id && s.replica === i);
      const percent = rep.active.size && sample ? 100*sample.kv/data.kv_budgets[id] : 0;
      const sourcesHere = Array.from(rep.active.values());
      const key = sourcesHere.join('') + '/' + rep.waiting + '/' + fmt(percent,1);
      if (rep.meter.dataset.state === key) return;
      rep.meter.dataset.state = key;
      rep.meter.classList.toggle('backed-up',rep.waiting > 0);
      rep.meter.title = `${id} · ${name(i)}　运行中 ${rep.active.size}　排队中 ${rep.waiting}　状态内存 ${fmt(percent,1)}%`;
      rep.kv.style.height = percent + '%';
      for (let j=0; j<rep.slots.length; j++) {
        rep.slots[j].style.background = tiers[sourcesHere[j]]?.color || '';
      }
    });
    [running,queued,pool.completed].forEach((n,i) => {
      pool.totals[i].textContent = fmt(n);
    });
  }
}

function updateState() {
  if (time < drawnTime) rewind();
  let changed = drawnTime < 0;
  while (eventIndex < selected.events.length && selected.events[eventIndex].time <= time) {
    applyEvent(selected.events[eventIndex++]);
    changed = true;
  }
  while (selected.snapshots[snapshotIndex+1]?.time <= time) {
    snapshotIndex++;
    changed = true;
  }
  if (changed) {
    counters.forEach((el,i) => el.textContent=fmt(counts[i]));
    renderMeters();
  }
  $('clock').textContent = fmt(time,1)+'s';
  $('seek').value = time;
  if (drawnTime < 0 || (drawnTime >= data.end) !== (time >= data.end)) {
    $('observation-note').textContent = time >= data.end
      ? `观察结束，仍有 ${selected.metrics.unfinished} 条请求在运行或排队，${selected.metrics.rejected} 条被拒绝。`
      : '持续接收请求，观察结束时保留积压状态。';
  }
  drawnTime = time;
}

// The same cubic defines the guides and the particles, including after a seek.
function point(a,b,t) {
  const v=1-t;
  return [a[0]+(b[0]-a[0])*(1.5*v*t+t*t*t), a[1]+(b[1]-a[1])*(3*v*t*t+t*t*t)];
}
function curve(ctx,a,b,color) {
  const mid=(a[0]+b[0])/2;
  ctx.beginPath();
  ctx.moveTo(...a);
  ctx.bezierCurveTo(mid,a[1],mid,b[1],...b);
  ctx.lineWidth=1.65;
  ctx.strokeStyle=color;
  ctx.stroke();
}
function glow(ctx,x,y,color,radius) {
  ctx.save();
  ctx.fillStyle=color;
  ctx.shadowColor=color;
  ctx.shadowBlur=10;
  ctx.beginPath();
  ctx.arc(x,y,radius,0,2*Math.PI);
  ctx.fill();
  ctx.restore();
}

function resize() {
  const canvas=$('canvas');
  const bounds=canvas.getBoundingClientRect();
  const w=bounds.width,h=bounds.height;
  if (!data || !w || !h) return;
  const scale=Math.min(devicePixelRatio || 1,2);
  canvas.width=Math.round(w*scale);
  canvas.height=Math.round(h*scale);
  const ctx=canvas.getContext('2d');
  ctx.setTransform(scale,0,0,scale,0,0);
  const stacked=getComputedStyle(canvas).position === "relative";
  const hub=[stacked ? w*.54 : Math.max(166,w*.25), h/2];
  const origins=[],dest={};
  for (const [index,tier] of tiers.entries()) {
    const boundsPool=pools.get(tier.id).panel.getBoundingClientRect();
    const y=(index+.5)*h/3;
    const x = stacked ? Math.min(101, w * .30) : Math.max(106, Math.min(118, w * .112));
    origins.push([[x-5,y-h*.045],[x+6,y+h*.045]]);
    if (data.layout[tier.id]) {
      dest[tier.id]=stacked?[w-32,y]:[boundsPool.left-bounds.left,boundsPool.top-bounds.top+boundsPool.height/2];
    }
  }
  geometry={ctx,w,h,hub,origins,dest,stacked};
  draw();
}

function draw() {
  if (!geometry || !data) return;
  updateState();
  const {ctx,w,h,hub,origins,dest,stacked}=geometry;
  ctx.clearRect(0,0,w,h);
  ctx.textBaseline='middle';
  ctx.textAlign='right';
  ctx.font=(stacked?'12':'13')+'px system-ui, sans-serif';
  tiers.forEach((tier,i)=>{
    const pair=origins[i];
    for (const source of pair) {
      curve(ctx,source,hub,tier.color+'70');
      glow(ctx,...source,tier.color,2.6);
    }
    ctx.fillStyle='#d5e2f0';
    ctx.fillText(sources[i],pair[0][0]-9,(pair[0][1]+pair[1][1])/2);
    const target=dest[tier.id];
    if (!target) return;
    curve(ctx,hub,target,tier.color+'ba');
    glow(ctx,...target,tier.color,3.8);
    if (stacked) {
      ctx.fillStyle=tier.color;
      ctx.fillText(tier.id,w-8,target[1]);
    }
  });
  let lo=0,hi=packets.length;
  while(lo<hi) {
    const mid=(lo+hi)>>>1;
    if(packets[mid].start<time-1.65)lo=mid+1;
    else hi=mid;
  }
  for(let i=lo;i<packets.length && packets[i].start<=time;i++) {
    const packet=packets[i];
    if (!packet.duration || time>=packet.start+packet.duration) continue;
    const progress=(time-packet.start)/packet.duration;
    const [from,to,f]=progress<.44
      ? [origins[packet.source][packet.branch],hub,progress/.44]
      : [hub,dest[packet.pool],(progress-.44)/.56];
    const color=tiers[packet.source].color;
    const pos=point(from,to,f);
    ctx.strokeStyle=color;
    ctx.lineWidth=2.5;
    ctx.beginPath();
    ctx.moveTo(...point(from,to,Math.max(0,f-.07)));
    ctx.lineTo(...pos);
    ctx.stroke();
    glow(ctx,...pos,color,3.6);
  }
  const radius = Math.min(stacked ? 36 : 48, w * .066 + (stacked ? 14 : 0), h * .19);
  const gradient=ctx.createRadialGradient(...hub,0,...hub,radius*1.75);
  gradient.addColorStop(0,'#174c52');
  gradient.addColorStop(.57,'#102e3d');
  gradient.addColorStop(.59,'#5de2ca33');
  gradient.addColorStop(1,'#5de2ca00');
  ctx.fillStyle=gradient;
  ctx.fillRect(hub[0]-radius*2,hub[1]-radius*2,radius*4,radius*4);
  for (const r of [radius,radius+7]) {
    ctx.beginPath();
    ctx.arc(...hub,r,0,2*Math.PI);
    ctx.strokeStyle=r===radius?'#5de2ca':'#5de2ca69';
    ctx.lineWidth=1.5;
    ctx.stroke();
  }
  glow(ctx,hub[0]+Math.cos(time*1.3)*(radius+7),hub[1]+Math.sin(time*1.3)*(radius+7),'#5de2ca',3);
  ctx.fillStyle='#b9ffef';
  ctx.textAlign='center';
  ctx.font='600 '+Math.min(16,radius*.39)+'px system-ui, sans-serif';
  ctx.fillText(data.config.policy==='difficulty'?'难度优先':'随机路由',...hub);
}

function pause(){
  playing=false;
  cancelAnimationFrame(animationFrame);
  $('play').textContent='播放';
}
function frame(now){
  if(!playing)return;
  time=Math.min(data.end,time+Math.min(.1,(now-last)/1000)*Number($('speed').value));
  last=now;
  draw();
  if(time>=data.end)pause();
  else animationFrame=requestAnimationFrame(frame);
}
$('run').onclick=run;
$('play').onclick=()=>{
  if(!data)return;
  if(playing){pause();return;}
  if(time>=data.end)time=0;
  playing=true;
  last=performance.now();
  $('play').textContent='暂停';
  animationFrame=requestAnimationFrame(frame);
};
$('reset').onclick=()=>{
  pause();
  time=0;
  draw();
};
$('seek').oninput=()=>{
  pause();
  time=Number($('seek').value);
  draw();
};
$('fullscreen').onclick=async()=>{
  try {
    if(document.fullscreenElement)await document.exitFullscreen();
    else await $('live').requestFullscreen();
  } catch {
    $('status').textContent='可使用浏览器全屏快捷键';
  }
};
labels(false);
new ResizeObserver(resize).observe($('network'));
run();

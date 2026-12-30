import { createLab } from './lab.js';
import { paths } from './icons.js';
import { plot, spark, network, poolSnapshot, recentPage, nextRecent } from './charts.js';
const $ = (id) => document.getElementById(id),
  $$ = (s) => Array.from(document.querySelectorAll(s));
const icon = (n, s = 17) =>
  '<svg class="icon" aria-hidden="true" width="' +
  s +
  '" height="' +
  s +
  '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">' +
  paths[n] +
  '</svg>';
const esc = (x) =>
  String(x ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
const btn = (k, label, i = '', cls = '', arg = '') =>
  `<button class="${cls}" data-act="${k}" data-val="${esc(arg)}">${i ? icon(i, 16) : ''}${label}</button>`;
const link = (id, label, i = '') => `<a href="#${id}">${i ? icon(i) : ''}${label}</a>`;
const fmt = (x, n = 2) =>
    x == null
      ? '—'
      : Number(x).toLocaleString('en-US', { minimumFractionDigits: n, maximumFractionDigits: n }),
  pct = (x) => fmt(100 * x, 1) + '%',
  sum = (arr) => arr.reduce((x, y) => x + y, 0),
  mean = (a) => sum(a) / (a.length || 1);
const copy = structuredClone,
  keys = ['H', 'M', 'L'],
  colors = { H: '#605be6', M: '#218ce7', L: '#10b59a' },
  models = { H: '大模型', M: '中模型', L: '小模型' },
  flowNames = { segments: '分时流量', steady: '持续请求', fixed: '固定并发', people: '用户交互' };
const pages = {
  home: ['layoutDashboard', '集群概览'],
  play: ['workflow', '调度实况'],
  monitor: ['activity', '性能监控'],
  trace: ['listTree', '请求追踪'],
  policy: ['gitFork', '路由策略'],
  sim: ['slidersHorizontal', '任务与流量'],
  hardware: ['cpu', '硬件与性能'],
  compare: ['gitCompareArrows', '方案对比'],
  history: ['history', '方案与记录'],
  lab: ['flaskConical', '测试与评测'],
};
const sections = {
  观测平台: ['home', 'play', 'monitor', 'trace'],
  路由控制: ['policy'],
  仿真控制: ['sim', 'hardware'],
  实验管理: ['compare', 'history', 'lab'],
};
const observing = () => sections['观测平台'].includes(page);
const LOAD_WINDOW = 40;
let compareTab = 'pairs',
  monitorTab = 'load',
  simTab = 'traffic',
  hwModel = 'H',
  returnFlow = true;
let meta,
  draft,
  run,
  page,
  historyLog = [],
  plans = [],
  undoStack = [],
  busy = false,
  metric = 'load',
  second = 1,
  playing = false,
  speed = 1,
  frame = 0,
  elapsed = 0,
  focus = 'all',
  search = '',
  sort = 'last',
  offset = 0,
  filter = 'all',
  cursorOnly = false,
  range = LOAD_WINDOW,
  summaryMode = false,
  trace,
  turn = 0,
  traceToken = 0,
  A = null,
  B = null;
const store = (k, v) => {
  try {
    localStorage.setItem('fin4.' + k, JSON.stringify(v));
  } catch (e) {
    notify('本地存储已满，请导出方案', true);
  }
};
function read(k, f) {
  try {
    return JSON.parse(localStorage.getItem('fin4.' + k)) ?? f;
  } catch {
    return f;
  }
}
const routerName = (v) => meta.routers[v]?.label || { simulated: '模拟预测', custom: '自定义预测' }[v];
const dot = (m) => `<i class="dot" style="background:${colors[m]}"></i>`;
const tier = (m) => `<span class="tier" style="--tone:${colors[m]}">${m}</span>`;
const entity = (m) => `<span class="entity">${dot(m)}${esc(meta.models[m].name.replace('-FP8', ''))}</span>`;
const taskId = (i) => 'T-' + String(i + 1).padStart(5, '0');
const options = (o, v) =>
  Object.entries(o)
    .map(([k, x]) => `<option value="${esc(k)}" ${String(v) === k ? 'selected' : ''}>${esc(x)}</option>`)
    .join('');
const tabs = (act, o, v) =>
  '<div class="tabs">' +
  Object.entries(o)
    .map(([k, x]) => btn(act, x, '', k === String(v) ? 'on' : '', k))
    .join('') +
  '</div>';
let groupIndex = 0;
const fleet = (c) => [c, ...(c.extra || [])];
const selectedGroup = (c = draft) => fleet(c)[groupIndex] || c;
const prefix = () => (groupIndex ? 'extra.' + (groupIndex - 1) + '.' : '');
const cardCount = (c) => sum(fleet(c).map((g) => g.total));
const poolCards = (c, m) => sum(fleet(c).map((g) => g.pools[m].cards));
const gpuName = (c) => (fleet(c).length > 1 ? fleet(c).length + ' 组 GPU' : c.gpu);
const gpuLabel = (name) => (name === 'A100 SXM' ? 'A100 SXM 80GB' : name);
const groupTitle = (c, i) => 'G' + (i + 1) + ' · ' + gpuLabel(fleet(c)[i].gpu);
const limits = (r, m) =>
  (r.replicaGroups?.[m] ?? Array(r.layout[m]).fill(0)).map((i) => fleet(r.config)[i].pools[m].limit);
const strip = (c) =>
  '<div class="strip">' +
  keys.map((m) => `<i style="flex:${poolCards(c, m)};background:${colors[m]}"></i>`).join('') +
  `<i style="flex:${sum(fleet(c).map((g) => g.idle || 0))};background:#b5c2d4"></i></div>`;
const line = (name, x) => `<div class="line"><span>${name}</span><b>${x}</b></div>`;
const title = (name, right = '') => `<div class="panel-top"><h2>${name}</h2>${right}</div>`;
const panel = (content, cls = '') => `<section class="panel ${cls}">${content}</section>`;
const tile = (label, v) => `<div class="tile"><small>${label}</small><strong>${v}</strong></div>`;
const method = (c) =>
  meta.methods[c.method] + (c.method === 'cluster' ? (c.dynamic ? ' · 动态 α' : ' · α ' + c.alpha) : '');
const describe = (c) => [routerName(c.router), method(c), flowNames[c.flow], '种子 ' + c.seed].join('　/　');
const allocation = (c) => keys.map((m) => poolCards(c, m)).join(' / ');
const changed = () => run && JSON.stringify(draft) !== JSON.stringify(run.config);
function heading(name, text, actions = '') {
  return `<div class="heading"><div><h1>${name}</h1><p>${esc(text)}</p></div><div class="row">${actions}</div></div>`;
}
function notify(txt, bad = false) {
  const t = $('toast');
  t.textContent = txt;
  t.className = bad ? 'err' : '';
  t.hidden = false;
  clearTimeout(t.timer);
  t.timer = setTimeout(() => (t.hidden = true), bad ? 6500 : 2900);
}
async function api(path, c) {
  const res = await fetch(
    '/api/' + path,
    c ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(c) } : {},
  );
  const data = await res.json();
  if (!res.ok) throw Error(data.error || '读取失败');
  return data;
}
function download(name, data) {
  const a = document.createElement('a');
  a.download = name;
  a.href = URL.createObjectURL(
    new Blob([typeof data === 'string' ? data : JSON.stringify(data, null, 2)], {
      type: 'application/octet-stream',
    }),
  );
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 3000);
}
function chrome() {
  const c = ['policy', 'sim', 'hardware'].includes(page) ? draft : run?.config || draft;
  $('burger').innerHTML = icon('menu');
  $('save').innerHTML = icon('bookmark', 16) + '保存方案';
  $('undo').innerHTML = icon('undo2');
  $('undo').disabled = !undoStack.length || busy;
  $('run').innerHTML = busy ? '<i class="spin"></i>计算中' : icon('zap', 15) + '运行仿真';
  $('run').disabled = busy || !!placement;
  $('crumb').innerHTML =
    icon('chevronRight', 14) + pages[page][1] + (changed() ? '<span class="tag warn">配置待运行</span>' : '');
  $('group').textContent = Object.keys(sections).find((k) => sections[k].includes(page));
  $('nav').innerHTML = Object.entries(sections)
    .map(
      ([label, links]) =>
        '<small>' +
        label +
        '</small>' +
        links
          .map((key) => {
            const [ic, l] = pages[key];
            return `<a href="#${key}" class="${page === key ? 'on' : ''}" ${page === key ? 'aria-current="page"' : ''}>${icon(ic, 18)}${l}</a>`;
          })
          .join(''),
    )
    .join('');
  const bar = $('transport');
  bar.hidden = !observing() || !run;
  if (run && bar.dataset.snapshot !== run.id) {
    bar.innerHTML = player();
    bar.dataset.snapshot = run.id;
  }
  $('env').innerHTML =
    `<div class="between"><b>${esc(gpuName(c))}</b>${icon('cpu', 17)}</div>${strip(c)}<small>${cardCount(c)} 卡　·　${allocation(c)}</small>`;
}
function nav(to) {
  document.body.classList.remove('menu');
  $('mask').hidden = true;
  if (location.hash === '#' + to) render();
  else location.hash = to;
}
function remember() {
  undoStack.push(copy(draft));
  if (undoStack.length > 30) undoStack.shift();
}
function addLog(m) {
  historyLog = [{ ...m, when: Date.now() }, ...historyLog.filter((x) => x.id !== m.id)].slice(0, 20);
  store('log', historyLog);
}
// The fixed experiment backs A/B, CSV and full-period KPIs. A disposable live
// session advances the same event clock and only keeps a rolling history.
let experiment, live;
// Hold at the first live boundary if a very large configuration is still priming.
const endOfBuffer = () => (run === experiment ? Math.min(90, run.series.length) : run.series.at(-1).t);
const wallSeries = (span) => run.series.slice(Math.max(0, second - span - run.offset), second - run.offset);
function releaseSession() {
  const old = live;
  live = null;
  if (old?.session)
    fetch('/api/live', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ op: 'close', session: old.session }),
      keepalive: true,
    }).catch(() => {});
}
window.addEventListener('pagehide', (event) => {
  if (!event.persisted) releaseSession();
});
setInterval(() => {
  if (live?.session && !live.busy) api('live', { op: 'ping', session: live.session }).catch(() => {});
}, 60000);
function beginLive(fromStart = false) {
  releaseSession();
  live = {
    busy: false,
    session: null,
    failed: false,
    ready: null,
    prime: !fromStart && experiment.series.length < LOAD_WINDOW,
  };
  run = experiment;
  second = fromStart ? 1 : Math.min(LOAD_WINDOW, run.series.length);
  elapsed = 0;
  playing = true;
}
async function extend(session) {
  session.busy = true;
  try {
    if (!session.session) {
      const info = await api('live', { op: 'open', config: experiment.config });
      if (live !== session) {
        api('live', { op: 'close', session: info.session }).catch(() => {});
        return;
      }
      session.session = info.session;
    }
    const data = await api('live', { op: 'next', session: session.session });
    if (session !== live) return;
    if (data.error) throw Error(data.error);
    for (const e of data.events) {
      if (e[4] == null) e[4] = Infinity;
      if (e[5] == null) e[5] = Infinity;
    }
    data.rows = new Map(data.tasks.map((t) => [t[0], t]));
    session.ready = { ...experiment, ...data };
  } catch (err) {
    if (live !== session) return;
    session.failed = true;
    notify(err.message + '，点击重新开始可重试', true);
  } finally {
    session.busy = false;
  }
}
function refill() {
  if (!live) return;
  if (live.ready) {
    // Keep the original observation intact if a user has scrubbed backwards.
    if (live.ready.offset && second < live.ready.offset + 60) return;
    run = live.ready;
    live.ready = null;
    if (live.prime) {
      second = LOAD_WINDOW;
      elapsed = 0;
      live.prime = false;
    }
    for (const spec of chartStore.values()) {
      spec.offset = run.offset;
      for (const line of spec.lines) line.data = run.series.map(line.sample);
    }
    sync();
  }
  if (!live.busy && !live.failed && (!live.session || endOfBuffer() - second <= 20)) extend(live);
}

async function loadRun(id) {
  const res = await api('run/' + id);
  experiment = { id, ...res, offset: 0 };
  beginLive();
  range = LOAD_WINDOW;
  summaryMode = false;

  focus = 'all';
  search = '';
  sort = 'last';
  filter = 'all';
  offset = 0;
  cursorOnly = false;
}
async function simulate(compare = false) {
  if (busy || placement) return;
  pause();
  busy = true;
  chrome();
  const c = copy(draft);
  if (run) notify('正在计算仿真，当前仍显示上次结果');
  try {
    const m = await api('run', c);
    addLog(m);
    await loadRun(m.id);
    if ($('toast').textContent.startsWith('正在计算仿真')) $('toast').hidden = true;
    if (compare) {
      compareTab = 'pairs';
      B = m;
      store('B', B);
      nav('compare');
    } else nav('home');
  } catch (e) {
    notify(e.message, true);
    if (!run)
      $('main').innerHTML = panel(
        '<h2>未能启动仿真</h2><p>' + esc(e.message) + '</p>' + link('sim', '检查配置'),
      );
  } finally {
    busy = false;
    chrome();
    if (run) render();
  }
}
const selected = () => run.series[second - run.offset - 1];
const cap = (m) => sum(limits(run, m));
const load = (s, m) => (cap(m) ? (s[m].active / cap(m)) * 100 : 0);
const total = (s, f) => sum(keys.map((m) => s[m][f]));
const chartStore = new Map();
function chart(id, lines, max = null, digits = 0, unit = '') {
  const span = page === 'monitor' ? range : page === 'home' ? LOAD_WINDOW : 15;
  for (const line of lines) line.data = run.series.map(line.sample);
  chartStore.set(id, { lines, max, digits, unit, span, offset: run.offset });
  return `<div class="legend">${lines.map((l) => `<span><i class="dot" style="background:${l.color}"></i>${l.name}</span>`).join('')}</div><div class="chart"><canvas id="${id}" aria-label="${lines.map((l) => l.name).join(' / ')}"></canvas><div class="tip" hidden></div></div>`;
}
function redraw() {
  chartStore.forEach((spec, id) => {
    if (!$(id)) return;
    plot(
      $(id),
      spec,
      second + elapsed,
      (t) => {
        second = run.offset ? Math.max(run.offset + 60, t) : t;
        elapsed = 0;
        pause();
        sync();
      },
      playing,
    );
  });
}
function byPool(field) {
  const names = {
    load: '并发槽占用率',
    queue: '排队调用',
    output: '生成吞吐',
    batch: '平均解码批量',
    incoming: '入池调用',
    cache: '缓存命中率',
    prefill: '预填充吞吐',
  };
  const lines = keys
    .filter((m) => focus === 'all' || focus === m)
    .map((m) => ({
      name: models[m] + ' ' + m,
      color: colors[m],
      sample: (s) =>
        field === 'load'
          ? load(s, m)
          : field === 'cache'
            ? (s[m].hit * 100) / Math.max(1, s[m].prompt)
            : s[m][field],
    }));
  return chart(
    'trend' + field,
    lines,
    ['load', 'cache'].includes(field) ? 100 : null,
    ['load', 'cache', 'batch'].includes(field) ? 1 : 0,
    ['load', 'cache'].includes(field) ? '%' : ['output', 'prefill'].includes(field) ? ' tok/s' : '',
  );
}
const sk = (label, v, unit, extra, ic, col, ys) =>
  `<div class="kpi" style="--tone:${col}"><div class="row">${icon(ic, 17)}${label}</div><div class="big">${v}<small>${unit}</small></div>${spark(ys, col)}<small>${extra}</small></div>`;
function summaryKpis() {
  const k = run.kpi,
    s = experiment.series;
  const metrics = s.map(() => [[], [], []]);
  experiment.tasks.forEach((t) => {
    const i = Math.floor(t[3]);
    if (i >= 0 && metrics[i]) {
      metrics[i][0].push(t[4]);
      metrics[i][1].push(100 * t[6]);
      metrics[i][2].push(t[5]);
    }
  });
  const trend = (i) =>
    metrics.map((_, n) => mean(metrics.slice(Math.max(n - 4, 0), n + 1).flatMap((r) => r[i])));
  return (
    sk('平均完成时间', fmt(k.time), 's', 'P95　' + fmt(k.p95) + ' s', 'clock3', '#5855dc', trend(0)) +
    sk(
      '模拟准确率',
      fmt(k.accuracy * 100, 1),
      '%',
      '共 ' + fmt(k.n, 0) + ' 段对话',
      'target',
      '#009e87',
      trend(1),
    ) +
    sk(
      '平均排队时间',
      fmt(k.wait, k.wait < 1 ? 3 : 2),
      's',
      '平均首 Token　' + fmt(k.ttft, 3) + ' s',
      'hourglass',
      '#d68e29',
      trend(2),
    ) +
    sk(
      '生成吞吐',
      fmt(k.speed, 0),
      'tok/s',
      '完成 ' + fmt(k.throughput, 1) + ' 段 / 秒',
      'zap',
      '#218ce7',
      s.map((x) => total(x, 'output')),
    )
  );
}
function liveKpis() {
  const since = Math.max(0, second - 15),
    s = wallSeries(15);
  const rows = run.tasks.filter((r) => r[3] != null && r[3] >= since && r[3] < second);
  const buckets = s.map(() => []);
  for (const r of rows) buckets[Math.floor(r[3]) - since].push(r);
  const trend = (k) =>
    buckets.map((_, i) =>
      mean(
        buckets
          .slice(Math.max(i - 4, 0), i + 1)
          .flat()
          .map((r) => r[k]),
      ),
    );
  const avg = (k, scale = 1) => (rows.length ? mean(rows.map((r) => r[k])) * scale : null);
  const p95 = rows.map((r) => r[4]).sort((a, b) => a - b)[Math.ceil(rows.length * 0.95) - 1];
  const rates = s.map((v) => total(v, 'output'));
  return (
    sk('平均完成时间', fmt(avg(4)), 's', 'P95　' + fmt(p95) + ' s', 'clock3', '#5855dc', trend(4)) +
    sk(
      '模拟准确率',
      fmt(avg(6, 100), 1),
      '%',
      '完成 ' + fmt(rows.length, 0) + ' 段对话',
      'target',
      '#009e87',
      trend(6),
    ) +
    sk(
      '平均排队时间',
      fmt(avg(5), 3),
      's',
      '当前排队　<span id="currentQueue"></span> 次',
      'hourglass',
      '#d68e29',
      trend(5),
    ) +
    sk(
      '生成吞吐',
      fmt(mean(rates), 0),
      'tok/s',
      '完成 ' + fmt(rows.length / s.length, 1) + ' 段 / 秒',
      'zap',
      '#218ce7',
      rates,
    )
  );
}
function updateLiveKpis() {
  const host = $('homeKpis');
  if (!host || summaryMode) return;
  const next = document.createElement('template');
  next.innerHTML = liveKpis();
  if (!host.children.length) {
    host.replaceChildren(next.content);
    return;
  }
  for (const [i, card] of [...host.children].entries()) {
    const fresh = next.content.children[i];
    const oldSpark = card.querySelector('.spark'),
      newSpark = fresh.querySelector('.spark');
    if (oldSpark && newSpark) {
      const paths = newSpark.querySelectorAll('path');
      oldSpark
        .querySelectorAll('path')
        .forEach((path, j) => path.setAttribute('d', paths[j].getAttribute('d')));
    } else if (oldSpark) oldSpark.remove();
    else if (newSpark) card.lastElementChild.before(newSpark);
    card.querySelector('.big').firstChild.nodeValue = fresh.querySelector('.big').firstChild.nodeValue;
    if (!card.querySelector('#currentQueue'))
      card.lastElementChild.textContent = fresh.lastElementChild.textContent;
  }
}
function player() {
  return `<div class="player"><span class="streamStatus" id="streamStatus"></span>
 <span id="clock" class="mono"></span>
 <button class="plain" data-act="play" id="toggle"></button>
 <button class="plain restart" data-act="restart" title="从第 1 秒开始" aria-label="从第 1 秒开始">${icon('rotateCcw', 15)}</button>
 <select id="speed" aria-label="仿真倍速">${options({ '.5': '0.5×', 1: '1×', 2: '2×', 4: '4×' }, speed === 0.5 ? '.5' : speed)}</select>
 ${btn('locate', '定位请求', 'scan', 'plain')}</div>`;
}
function pools() {
  const groups = fleet(run.config);
  const rows = keys
    .map((m) => {
      const n = run.layout[m],
        capacity = cap(m);
      const chips = groups
        .map((g) => (g.pools[m].cards ? gpuLabel(g.gpu) + ' × ' + g.pools[m].cards : ''))
        .filter(Boolean)
        .join(' · ');
      const mix = groups
        .map((g, i) =>
          g.pools[m].cards
            ? (groups.length > 2 ? 'G' + (i + 1) : g.gpu.split(' ')[0]) + ' × ' + g.pools[m].cards
            : '',
        )
        .filter(Boolean);
      const compact =
        mix.length > 3 ? mix.slice(0, 2).join(' · ') + ' 等 ' + mix.length + ' 组' : mix.join(' · ');
      const name = meta.models[m].name.replace('-FP8', '');
      return `<button class="poolRow" style="--tone:${colors[m]}" data-act="pool" data-val="${m}" title="${esc(chips)}　·　${n} 副本　·　${capacity} 个并发槽，点击查看请求">
    <span class="gauge"><b></b></span>
    <span class="poolInfo"><span class="poolName">${esc(name)}</span>
    <span class="poolSpec">${poolCards(run.config, m)} 卡 · ${n} 副本 · ${capacity} 槽</span>
    ${groups.length > 1 && chips ? '<span class="gpuMix">' + esc(compact) + '</span>' : ''}
    <span class="poolStat">运行 <b></b><i></i>排队 <b></b></span></span>
    ${icon('chevronRight', 15)}</button>`;
    })
    .join('');
  return panel(
    title('模型池负载', '<small id="pTime"></small>') + '<div id="poolList">' + rows + '</div>',
    'poolCard',
  );
}
function updatePools() {
  const list = $('poolList');
  if (!list) return;
  const time = second + elapsed;
  const s = poolSnapshot(run, time);
  const at = '第 ' + second + ' 秒';
  if ($('pTime').textContent !== at) $('pTime').textContent = at;
  for (const row of list.children) {
    const m = row.dataset.val,
      { active, queue } = s[m];
    if (row.activeCount === active && row.waitCount === queue) continue;
    row.activeCount = active;
    row.waitCount = queue;
    const gauge = row.querySelector('.gauge'),
      pct = load(s, m);
    gauge.style.setProperty('--arc', pct * 3.6 + 'deg');
    gauge.firstElementChild.textContent = run.layout[m] ? Math.round(pct) + '%' : '—';
    const [running, waiting] = row.querySelectorAll('.poolStat b');
    running.textContent = active;
    waiting.textContent = queue;
    waiting.classList.toggle('queued', queue > 0);
  }
  const count = $('currentQueue');
  if (count) {
    const value = String(total(s, 'queue'));
    if (count.textContent !== value) count.textContent = value;
  }
}
function home() {
  const c = run.config;
  return (
    heading(
      '集群概览',
      describe(c),
      tabs('statMode', { live: '近 15 秒', full: '实验结果' }, summaryMode ? 'full' : 'live') +
        (A
          ? btn('pinB', '设为 B 组', 'gitCompareArrows', '', run.id) +
            btn('pin', A.id === run.id ? '已设为 A 组' : '重设 A 组', '', 'plain', run.id)
          : btn('pin', '设为 A 组', 'gitCompareArrows', '', run.id)),
    ) +
    '<div class="kpis" id="homeKpis">' +
    (summaryMode ? summaryKpis() : '') +
    '</div>' +
    '<div class="grid">' +
    panel(
      title('负载趋势', tabs('metric', { load: '并发占用', queue: '排队', output: '吞吐' }, metric)) +
        byPool(metric),
    ) +
    pools() +
    '</div>' +
    listPanel(true) +
    '<p class="caption">' +
    (summaryMode
      ? '实验结果与 A/B 对照按原配置的固定窗口统计，持续演示不改写结果。'
      : '近 15 秒统计已完成对话，包含预热阶段提交的对话。') +
    `负载趋势显示最近 ${LOAD_WINDOW} 秒，悬停查看数值，点击定位请求时刻。</p>`
  );
}
function playView() {
  return (
    heading(
      '调度实况',
      describe(run.config),
      btn('returns', returnFlow ? '回流线路已开' : '回流线路已关', 'route', returnFlow ? 'pillBtn' : ''),
    ) +
    '<div class="sceneGrid">' +
    panel(
      `<div class="between replayHead"><h2>多轮请求分流</h2><span id="live"></span></div>
     <div class="networkWrap"><canvas id="network" aria-label="任务来源、路由决策和三个模型池的实时副本负载"></canvas></div>
     <div class="flowLegend">${['关闭或轻档', '高档', '切换模型', '重新生成'].map((txt, i) => '<span><i class="dot" style="background:' + ['#66e5cb', '#b9a1ff', '#76beff', '#ffb563'][i] + '"></i>' + txt + '</span>').join('')}
       <small>每列一个副本 · 按请求显示并发槽 · 点击模型池追踪任务</small></div>
`,
      'dark stageBoard',
    ) +
    pools() +
    '</div>' +
    '<div class="sceneTrends">' +
    [
      ['平均完成时间', 'duration', 's', '#655ee6', (r) => r.latency],
      ['排队调用', 'backlog', '次', '#dd8c31', (r) => total(r, 'queue')],
      ['同批延迟权重 α', 'priority', 'α', '#00a88e', (r) => r.alpha],
    ]
      .map(([name, id, unit, color, fn]) =>
        panel(
          title(name, '<strong id="now-' + id + '" style="color:' + color + '"></strong>') +
            chart(
              'scene-' + id,
              [{ name, color, sample: fn }],
              id === 'priority' ? 2 : null,
              id === 'backlog' ? 0 : 2,
              unit === 'α' ? '' : unit,
            ),
          'liveChart',
        ),
      )
      .join('') +
    '</div>'
  );
}
function monitors() {
  const scalar = (key, name, color) => ({ name, color, sample: (x) => x[key] });
  return (
    heading(
      '性能监控',
      describe(run.config),
      `<select id="window" aria-label="统计窗口">${options({ 10: '近 10 秒', 15: '近 15 秒', 30: '近 30 秒', [LOAD_WINDOW]: '近 40 秒', 60: '近 60 秒' }, range)}</select><select id="focus" aria-label="模型池">${options({ all: '全部模型池', H: '大模型 H', M: '中模型 M', L: '小模型 L' }, focus)}</select>`,
    ) +
    '<div class="between monitorTools">' +
    tabs('monitorTab', { load: '负载与排队', tokens: '吞吐与缓存', requests: '对话与调度' }, monitorTab) +
    '<small>悬停查看数值 · 点击定位时刻</small></div>' +
    '<div class="pair monitorGrid">' +
    (monitorTab !== 'requests'
      ? (monitorTab === 'load'
          ? [
              ['并发槽占用率', 'load'],
              ['排队调用数', 'queue'],
              ['解码批量 · 按步加权', 'batch'],
              ['入池调用 / 秒', 'incoming'],
            ]
          : [
              ['输出 Token/s', 'output'],
              ['预填充 Token/s', 'prefill'],
              ['输入缓存命中率', 'cache'],
              ['解码批量 · 按步加权', 'batch'],
            ]
        )
          .map(([n, f]) => panel(title(n) + byPool(f)))
          .join('')
      : panel(
          title('对话流量 · 全集群') +
            chart('io', [
              scalar('arrivals', '提交 / 秒', colors.M),
              scalar('completed', '完成 / 秒', colors.L),
            ]),
        ) +
        panel(
          title('每秒完成对话的平均耗时') +
            chart('lat', [scalar('latency', '系统耗时', colors.H)], null, 2, ' s'),
        ) +
        panel(
          title('同批权重 · 全集群') + chart('alpha', [scalar('alpha', '每秒决策平均 α', colors.H)], 2, 2),
        ) +
        panel(title('对话统计', '<small>近 ' + range + ' 秒</small>') + '<div id="liveStats"></div>')) +
    '</div>'
  );
}
function updateTransport() {
  if (!$('toggle') || !run) return;
  const ended = live?.failed && (live.prime || second >= endOfBuffer());
  const label = playing ? '暂停' : ended ? '重新开始' : '继续';
  // A pointer may still be down on the SVG during a tick or a live refill.
  // Replacing that target between down and up cancels the browser's click.
  const toggle = $('toggle');
  if (toggle.title !== label) {
    toggle.innerHTML = icon(playing ? 'pause' : 'play');
    toggle.title = label;
    toggle.setAttribute('aria-label', label);
  }
  $('streamStatus').classList.toggle('active', playing);
  $('streamStatus').textContent = playing
    ? second >= endOfBuffer()
      ? '续算中'
      : '仿真中'
    : ended
      ? '已中断'
      : '已暂停';
  $('clock').textContent = [Math.floor(second / 60), second % 60]
    .map((n) => String(n).padStart(2, '0'))
    .join(':');
  $('speed').value = speed === 0.5 ? '.5' : speed;
}
function pause() {
  playing = false;
  updateTransport();
}
function sync() {
  if (!run) return;
  updateTransport();
  updateLiveKpis();
  if ($('liveStats')) {
    const s = wallSeries(range);
    const stats = (k) => sum(s.map((v) => total(v, k)));
    $('liveStats').innerHTML =
      line('提交 / 完成对话', sum(s.map((v) => v.arrivals)) + ' / ' + sum(s.map((v) => v.completed))) +
      line('切换模型 / 重新生成', stats('switch') + ' / ' + stats('retry')) +
      line('输入缓存命中率', pct(stats('hit') / Math.max(1, stats('prompt')))) +
      line('模型调用', fmt(stats('incoming'), 0) + ' 次') +
      line('输出合计', fmt(stats('output'), 0) + ' tokens');
  }
  updatePools();
  redraw();
  const s = selected();
  if ($('now-duration')) {
    $('now-duration').textContent = s.latency == null ? '—' : fmt(s.latency) + ' s';
    $('now-backlog').textContent = total(s, 'queue') + ' 次';
    $('now-priority').textContent = s.alpha == null ? '—' : fmt(s.alpha);
  }
  if (page === 'home') updateRecent();
  if (page === 'trace' && $('tasks') && $('tasks').dataset.at !== String(second)) {
    const info = $('main').querySelector('.heading button');
    if (info && cursorOnly) info.lastChild.textContent = '第 ' + second + ' 秒在途 · 清除';
    if (cursorOnly) {
      offset = 0;
      drawTasks();
    }
    $('tasks').dataset.at = second;
  }
  if ($('network')) drawNetwork();
}
function drawNetwork() {
  const data = network(
    $('network'),
    run,
    Math.min(second + elapsed, endOfBuffer()) - 0.00001,
    routerName(run.config.router),
    locate,
    returnFlow,
  );
  if (data) {
    const status =
      '提交 ' + selected().arrivals + ' 段/s　·　运行 ' + data.running + '　·　排队 ' + data.queued;
    if ($('live').textContent !== status) $('live').textContent = status;
  }
}
function loop(now) {
  if (
    playing &&
    observing() &&
    run &&
    $('toggle') &&
    !document.hidden &&
    !document.querySelector('dialog[open]')
  ) {
    refill();
    if (second >= endOfBuffer() || live?.prime) {
      if (live?.failed) pause();
      frame = now;
      return;
    }
    elapsed += Math.min(0.1, (now - frame) / 1000) * speed;
    if (elapsed >= 1) {
      elapsed %= 1;
      second++;
      if (second === endOfBuffer()) elapsed = 0;
      sync();
    } else {
      redraw();
      updatePools();
      if (page === 'home') updateRecent();
      if ($('network')) drawNetwork();
    }
  }
  frame = now;
  requestAnimationFrame(loop);
}
requestAnimationFrame(loop);
function locate(m = focus) {
  pause();
  focus = m;
  cursorOnly = true;
  offset = 0;
  search = '';
  filter = 'all';
  sort = 'wait';
  nav('trace');
}
function listPanel(compact = false) {
  return panel(
    title(
      compact ? '近期请求' : '任务明细',
      compact
        ? btn('all', '查看全部', 'chevronRight', 'link')
        : `<div class="row">
  <label class="search">${icon('search', 16)}<input type="search" id="search" placeholder="任务 ID 或财报" value="${esc(search)}"></label>
  <select id="focus" aria-label="模型池">${options({ all: '全部模型池', H: '大模型 H', M: '中模型 M', L: '小模型 L' }, focus)}</select>
  <select id="result" aria-label="结果筛选">${options({ all: '全部状态', good: '正确', bad: '错误', retry: '重新生成', switch: '切换模型', waiting: '发生排队' }, filter)}</select>
  <select id="sort" aria-label="排序">${options({ last: '最近提交', time: '耗时最长', wait: '排队最长' }, sort)}</select>
  ${btn('csv', '导出', 'download')}</div>`,
    ) + '<div id="tasks"></div>',
    'tablePanel',
  );
}
// Do not reveal decisions or final correctness from the prefetched interval.
function asOf(row, lastCall) {
  if (row[3] != null && row[3] <= second) return row;
  const path = row[8].slice(0, lastCall + 1);
  return [row[0], row[1], row[2], null, null, null, null, row[7], path, null, null, null, null];
}
function taskRows() {
  const m = focus;
  let visible = null;
  if (cursorOnly) {
    visible = new Map();
    for (const e of run.events) {
      if (e[3] >= second) break;
      if (e[5] > second - 1 && (m === 'all' || keys[e[1]] === m)) visible.set(e[0], e[9]);
      else if (visible.has(e[0])) visible.set(e[0], e[9]);
    }
  }
  const rows = visible
    ? run.tasks.filter((r) => visible.has(r[0])).map((r) => asOf(r, visible.get(r[0])))
    : experiment.tasks;
  return rows
    .filter((r) => {
      if (!visible && r[2] < 0) return false;
      if (m !== 'all' && !r[8].includes(m)) return false;
      if (search && !(taskId(r[0]) + ' ' + r[1]).toLowerCase().includes(search.toLowerCase().trim()))
        return false;
      return (
        filter === 'all' ||
        (filter === 'good' && r[6]) ||
        (filter === 'bad' && r[6] === 0) ||
        (filter === 'retry' && r[9]) ||
        (filter === 'switch' && r[10]) ||
        (filter === 'waiting' && r[5] > 0)
      );
    })
    .sort(
      (a, b) =>
        b[sort === 'last' ? 2 : sort === 'time' ? 4 : 5] - a[sort === 'last' ? 2 : sort === 'time' ? 4 : 5],
    );
}
function taskRow(r) {
  const path = r[8]
    .split('')
    .map((m) => `<span style="--tone:${colors[m]}">${m}</span>`)
    .join(icon('chevronRight', 11));
  return `<tr tabindex="0" data-act="inspect" data-val="${r[0]}"><td class="mono" style="color:var(--main)">${taskId(r[0])}</td><td>${esc(r[1])}</td><td>${r[7]} 轮</td>
   <td><div class="path">${path}</div></td><td>${fmt(r[4])} s</td><td>${fmt(r[5], 3)} s</td>
   <td><span class="${r[6] ? 'status' : 'negative'}"><i class="dot" style="background:${r[6] ? '#19b59a' : '#da665e'}"></i> ${r[6] == null ? '进行中' : r[6] ? '正确' : '错误'}</span></td><td>${icon('chevronRight', 15)}</td></tr>`;
}
function taskTable(tr) {
  return `<div class="tableWrap"><table><thead><tr>${['任务 ID', '对话来源', '轮数', '调用路径', '完成耗时', '排队时间', '模拟结果', ''].map((h) => '<th>' + h + '</th>').join('')}</tr></thead><tbody>${tr}</tbody></table></div>`;
}
const recentFeeds = new WeakMap();
const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
const recentLimit = 5;
function mountRecent(host, rows, end, time) {
  const latest = rows.slice(Math.max(0, end - recentLimit), end).reverse();
  host.innerHTML =
    taskTable(latest.map(taskRow).join('')) +
    '<div class="empty" ' +
    (latest.length ? 'hidden' : '') +
    '>等待请求完成</div>';
  recentFeeds.set(host, {
    body: host.querySelector('tbody'),
    latest: latest[0]?.[0],
    time,
    progress: 1,
    duration: 0,
    frame: performance.now(),
  });
}

function updateRecent() {
  const host = $('tasks');
  if (!host || page !== 'home') return;
  const time = second + elapsed;
  const { rows, end } = recentPage(run, time);
  const feed = recentFeeds.get(host);
  if (!feed || time < feed.time) return mountRecent(host, rows, end, time);
  feed.time = time;
  const { body } = feed;
  const now = performance.now();
  const dt = Math.min(40, now - feed.frame);
  feed.frame = now;

  // Never move a pressed row or replace the target of a keyboard action.
  if (body.matches(':active, :focus-within')) return;
  const held = body.matches(':hover');
  let carry = 0;
  if (feed.progress < 1) {
    feed.progress = playing ? feed.progress + dt / feed.duration : 1;
    if (feed.progress >= 1) {
      carry = (feed.progress - 1) * feed.duration;
      if (body.children.length > recentLimit) body.lastElementChild.remove();
      body.style.transform = '';
      body.firstElementChild.style.opacity = '';
    }
  }
  if (feed.progress >= 1 && playing && !held && end && feed.latest !== rows[end - 1][0]) {
    if (reducedMotion.matches && now < (feed.nextAllowed || 0)) return;
    const next = nextRecent(rows, end, feed.latest, time, speed);
    feed.latest = rows[next][0];
    host.querySelector('.empty').hidden = true;
    body.insertAdjacentHTML('afterbegin', taskRow(rows[next]));
    if (reducedMotion.matches) {
      if (body.children.length > recentLimit) body.lastElementChild.remove();
      feed.nextAllowed = now + 250;
      return;
    }
    // Carry sub-frame time into the next row so a burst glides continuously.
    feed.duration = Math.max(52, 145 / Math.sqrt((end - next) * speed));
    feed.progress = carry / feed.duration;
    feed.single = end - next === 1;
  }
  if (feed.progress < 1) {
    const p = feed.progress;
    const y = feed.single ? p * p * (3 - 2 * p) : p;
    body.style.transform = 'translate3d(0,' + ((y - 1) * 100) / body.children.length + '%,0)';
    body.firstElementChild.style.opacity = Math.min(1, 1.6 * y);
  }
}

function drawTasks() {
  if (!$('tasks')) return;
  const rows = taskRows(),
    limit = 12;
  const tr = rows
    .slice(offset, offset + limit)
    .map(taskRow)
    .join('');
  $('tasks').innerHTML =
    taskTable(tr) +
    (!rows.length ? '<div class="empty">没有匹配的任务</div>' : '') +
    `<div class="pager"><span>共 ${fmt(rows.length, 0)} 段对话</span><div class="row"><button data-act="prev" ${offset ? '' : 'disabled'}>上一页</button>${1 + offset / limit} / ${Math.max(1, Math.ceil(rows.length / limit))}<button data-act="next" ${offset + limit >= rows.length ? 'disabled' : ''}>下一页</button></div></div>`;
}
function traces() {
  return (
    heading(
      '请求追踪',
      '按整段对话查看每一轮预测、实际执行和最终结果。',
      cursorOnly ? btn('all', '第 ' + second + ' 秒在途 · 清除', 'x', 'pillBtn') : '',
    ) +
    listPanel() +
    `<p class="caption">${cursorOnly ? '筛选该秒与排队或运行区间相交的任务，含预热带入。' : '展示固定实验窗口内的任务，实况请求可通过顶部「定位请求」查看。'} 调用路径含重新生成。结果按末轮判定。</p>`
  );
}
async function inspect(id) {
  pause();
  const token = ++traceToken;
  const d = $('drawer');
  if (d.open) return;
  d.innerHTML = '<div class="loading">读取逐轮决策…</div>';
  d.showModal();
  try {
    const realtime = run.rows && (page === 'home' || cursorOnly);
    const x = realtime
      ? await api('live', { op: 'trace', session: live.session, task: id })
      : await api('run/' + experiment.id + '/' + id);
    if (token !== traceToken) return;
    if (x.error) throw Error(x.error);
    if (page === 'trace' && cursorOnly)
      x.steps = x.steps.filter((step) => step.at + step.elapsed / 1000 <= second + 0.0001);
    if (!x.steps.length) {
      d.innerHTML =
        title('任务 ' + taskId(id), btn('closeDrawer', '', 'x', 'plain')) +
        '<p>当前请求仍在执行或排队，尚无已完成的步骤。</p>';
      return;
    }
    x.realtime = !!realtime;
    trace = x;
    turn = 0;
    showStep();
  } catch (e) {
    d.close();
    notify(e.message, true);
  }
}
function explain(dec, chosen, c) {
  const reason = {
    strong: '始终选择大模型最高档',
    rule: '按问题线索映射，目标不可用时改选合格方案中预计最快的档位',
    all10: '在启用的档位中等概率抽取，忽略质量门槛',
    random: '先随机选择可行模型，再取其预计最快档位',
    queue: '优先选择等待请求最少的副本',
    load: '选择运行与排队总数相对上限最低的副本',
    wait: '优先最小化本次预计排队，含重答',
    expected: '在可行档位中选择预计完成时间最短的一项',
    cluster: '最小化预计完成时间与加权同批延迟之和',
  }[c.method];
  const gate = !['all10', 'strong', 'rule'].includes(c.method);
  return (
    (gate && dec.fallback ? '没有方案达到 ' + c.target + '% 门槛，先保留预测答对率最高的候选。' : '') +
    reason +
    '。' +
    (c.method === 'cluster'
      ? `T + αD = ${fmt(chosen[3], 3)} + ${fmt(dec.alpha, 4)} × ${fmt(chosen[4], 3)} ≈ ${fmt(chosen[5], 3)} 秒。`
      : '')
  );
}
function showStep() {
  const row = trace.realtime ? run.rows.get(trace.id) : experiment.tasks[trace.id],
    r = page === 'trace' && cursorOnly ? asOf(row, trace.steps.length - 1) : row,
    x = trace.steps[turn],
    c = run.config;
  const dec = x.decision || trace.steps[turn - 1].decision;
  const chosen = dec.options.find((a) => meta.actions[a[0]] === x.action);
  const timeParts = [
    ['路由', x.router, '#7a93a8'],
    ['排队', x.wait, '#e19439'],
    ['传输', x.transfer, '#d983bb'],
    ['预填充', x.prefill, colors.M],
    ['解码', x.decode, colors.H],
  ];
  const isFixed = ['all10', 'strong', 'rule'].includes(c.method);
  const sorted = [...dec.options].sort(
    (a, b) => Number(b === chosen) - Number(a === chosen) || b[2] - a[2] || a[5] - b[5],
  );
  const bestTime = sorted.filter((a) => a[2]).sort((a, b) => a[3] - b[3])[0];
  const counter =
    bestTime && bestTime[0] !== chosen[0] && c.method === 'cluster'
      ? '与本次预计最快的 ' +
        meta.actions[bestTime[0]] +
        ' 相比，多用 ' +
        fmt(1000 * (chosen[3] - bestTime[3]), 1) +
        ' ms，同批预计少等 ' +
        fmt(1000 * (bestTime[4] - chosen[4]), 1) +
        ' ms。'
      : '';
  const pred = dec.belief
    ? '难度分布　' + dec.belief.map((p, i) => ['查值', '单步', '复合'][i] + ' ' + pct(p)).join(' · ')
    : '使用逐档预测答对率';
  $('drawer').innerHTML =
    `<div class="between"><div><h2>任务 ${taskId(trace.id)}　<span class="tag ${r[6] ? '' : 'bad'}">${r[6] == null ? '进行中' : r[6] ? '末轮正确' : '末轮错误'}</span></h2><p class="mono wraptext">${esc(trace.case)}</p></div>${btn('traceJSON', '导出', 'download')}${btn('closeDrawer', '', 'x', 'close')}</div>
 <div class="turns">${trace.steps.map((y, i) => btn('turn', (y.retry ? '重答' : '第 ' + y.turn + ' 轮') + ' · ' + y.action.split('/')[0], y.switch ? 'arrowRightLeft' : '', i === turn ? 'on' : '', i)).join('')}</div>
 <div class="stack">
 ${panel(`<div class="between wrap"><h2>${tier(x.action[0])} ${esc(meta.models[x.action[0]].name)} · ${x.action.split('/')[1]}</h2><span class="chip">${esc(groupTitle(c, x.group ?? 0))}　·　副本 ${x.replica + 1}　·　${fmt(x.at)} s 发起</span></div>
 ${x.question ? '<p>' + esc(x.question) + '</p>' : ''}<div class="caption">${x.retry ? '用户重新生成，沿用原选择。' : x.switch ? '本轮已切换模型。' : x.turn > 1 ? '沿用上一轮模型。' : '新对话。'}${x.inherited ? '前序依赖错误。' : ''}本次${x.correct ? '正确' : '错误'}。整段系统耗时 ${fmt(r[4])} 秒，用户间隔 ${fmt(r[3] == null ? null : Math.max(0, r[3] - r[2] - r[4]))} 秒。</div>
 <div class="breakdown">${timeParts.map(([n, v, col]) => `<i style="flex:${v};background:${col}"></i>`).join('')}</div><div class="legend">${timeParts.map(([n, v, col]) => `<span><i class="dot" style="background:${col}"></i>${n} ${fmt(v, 1)} ms</span>`).join('')}</div>
 <div class="triple section">${tile('本次实际耗时', fmt(x.elapsed / 1000, 3) + ' s')}${tile('首 Token', fmt(x.first, 1) + ' ms')}${tile('输入 / 复用 Token', x.prompt + ' / ' + x.cache)}</div>
 <div class="caption">生成 ${x.visible + x.thinking} Token　·　回答 ${x.visible}　·　思考 ${x.thinking}　·　入队至首 Token 含混合组批时间</div>`)}
 ${panel(`<div class="between wrap"><h2>${x.retry ? '原首答的决策' : '候选方案'} · ${routerName(c.router)}</h2><span class="tag">${meta.methods[c.method]}　${isFixed ? '' : '门槛 ' + c.target + '%'}</span></div>
 <p>${pred}　·　${esc(dec.signal)}</p>
 <div class="callout">${explain(dec, chosen, c)}${counter}</div>
 <div class="tableWrap"><table class="traceTable"><thead><tr>${['模型 / 档位', '预计答对', '队列', '复用', '排队 s', '预填充 s', '解码 s', 'T (s)', 'D (s)', 'T + αD', '决策'].map((h) => '<th>' + h + '</th>').join('')}</tr></thead><tbody>
 ${sorted.map((a) => `<tr class="${a === chosen ? 'picked' : !a[2] && !isFixed ? 'off' : ''}"><td>${meta.actions[a[0]]}</td><td>${pct(a[1])}</td><td>${a[12]}</td><td>${a[10]}</td>${[6, 7, 8, 3, 4, 5].map((i) => '<td>' + fmt(a[i], 3) + '</td>').join('')}<td>${a === chosen ? '选中' : isFixed ? '—' : a[2] ? '候选' : '未入选'}</td></tr>`).join('')}</tbody></table></div>
 <p class="caption">选中方案预测复用 ${chosen[10]} Token，预计传输 ${fmt(chosen[9] * 1000, 1)} ms，预计入批 ${chosen[14]} 条。T 含重答期望，D 是对同批其他请求的额外影响，不计入本次实际耗时。共 ${10 - sorted.length} 档未启用或未配卡。</p>`)}
 </div>`;
}
function bands(key, label) {
  const rows = draft[key];
  return (
    `<div class="section"><div class="between"><h3>${label}长度分布</h3>${btn('addBand', '添加区间', 'plus', 'link', key)}</div>` +
    (rows.length
      ? '<div class="band"><small>最少 Token</small><small>最多 Token</small><small>概率 %</small><span></span></div>'
      : '') +
    rows
      .map(
        (_, i) =>
          '<div class="band">' +
          [0, 1, 2]
            .map((j) =>
              field(key + '.' + i + '.' + j, '', 1, j === 2 ? 100 : key === 'inputBands' ? 16384 : 2048),
            )
            .join('') +
          btn('delBand', '', 'trash2', 'plain', key + '-' + i) +
          '</div>',
      )
      .join('') +
    '<p class="caption">' +
    (rows.length
      ? '按概率抽取区间，在区间内均匀采样。当前合计 ' + sum(rows.map((r) => r[2])) + '%。'
      : '未启用，沿用上方设置。') +
    '</p></div>'
  );
}
const get = (path, c = draft) => path.split('.').reduce((v, k) => v[k], c);
function put(path, value, c = draft) {
  const parts = path.split('.'),
    k = parts.pop();
  parts.reduce((v, n) => v[n], c)[k] = value;
}
const field = (path, name, min = 0, max = 10000, step = 1) =>
  `<label class="field">${name}<input data-key="${path}" type="number" min="${min}" max="${max}" step="${step}" value="${esc(/\.(decode|prefill)$/.test(path) ? Number(get(path).toFixed(2)) : get(path))}"></label>`;
const select = (path, name, opts) =>
  `<label class="field">${name}<select data-key="${path}">${options(opts, get(path))}</select></label>`;
const tick = (path, title) =>
  `<label class="option"><input type="checkbox" data-key="${path}" ${get(path) ? 'checked' : ''}>${title}</label>`;
function workHead(label, sub) {
  return heading(
    label,
    sub,
    btn('loadPlan', '加载方案', 'files') + btn('reset', '重置', 'rotateCcw', 'plain'),
  );
}
function block(label, ic, body, action = '', cls = '') {
  return panel(
    title('<span class="blockLabel">' + icon(ic, 18) + label + '</span>', action) + body,
    'workBlock ' + cls,
  );
}
function statusPanel() {
  const c = draft;
  const groups = fleet(c);
  const idle = sum(groups.map((g) => g.idle || 0));
  return `<div class="workStatus"><div id="validation"><small>检查配置中…</small></div>
 <span class="summaryInfo">全局 · ${groups.length} 组　<b>${cardCount(c)} 卡</b>　·　H / M / L　${allocation(c)}${idle ? '　·　待分配 ' + idle + ' 卡' : ''}</span>
 ${btn('restoreSnapshot', '恢复上次运行', 'rotateCcw', 'plain')}</div>`;
}
function groupPicker() {
  return `<select id="groupPicker" aria-label="选择 GPU 卡组">${options(Object.fromEntries(fleet(draft).map((g, i) => [i, groupTitle(draft, i) + ' × ' + g.total])), groupIndex)}</select>`;
}
function boxTitle(m) {
  return (
    '<span class="modelHead">' +
    tier(m) +
    '<b>' +
    esc(meta.models[m].name.replace('-FP8', '')) +
    '</b></span>'
  );
}
function policy() {
  const c = draft,
    g = selectedGroup(),
    base = prefix();
  const routers = {
    ...Object.fromEntries(Object.entries(meta.routers).map(([k, v]) => [k, v.label])),
    simulated: '模拟预测',
    custom: '导入自有预测',
  };
  const custom =
    c.router === 'custom'
      ? '<div class="row wrap">' +
        btn('template', '下载模板', 'download', 'link') +
        btn('pred', '导入预测', 'upload', 'link') +
        '<small>已载入 ' +
        Object.keys(c.custom).length +
        ' 段</small></div>'
      : '';
  const decision = block(
    '路由决策',
    'gitFork',
    '<div class="formTwo">' +
      select('router', '预测来源', routers) +
      select('method', '调度目标', meta.methods) +
      '</div>' +
      custom +
      '<div class="calibr">' +
      (meta.routers[c.router] ? tick('calibrate', '独立校准') : '') +
      '<small>' +
      (meta.routers[c.router] ? '427 轮离线预测' : '仅真实 Router 支持校准') +
      '</small></div>' +
      '<div class="zone">' +
      title('答对率门槛', '<small>按轮筛选</small>') +
      `<div class="range"><input type="range" min="0" max="100" step="1" value="${c.target}" data-key="target" aria-label="答对率门槛"><div class="unitBox">${field('target', '', 0, 100)}%</div></div>
  <p class="caption">${['strong', 'all10', 'rule'].includes(c.method) ? '此对照策略不强制筛选。' : '未达标时，保留预测答对率最高的候选。'}</p></div>` +
      (c.method === 'cluster'
        ? '<div class="zone">' +
          title(
            '同批延迟权重',
            tabs('alpha', { boost: '动态 α', fixed: '固定 α' }, c.dynamic ? 'boost' : 'fixed'),
          ) +
          (c.dynamic
            ? '<div class="formula">α = g [1 + 4u(1 − u)]<small>有空余容量时提高分流权重，满载时回落。</small></div>'
            : `<div class="range"><input aria-label="调整 α" data-key="alpha" type="range" min="0" max="2" step=".05" value="${c.alpha}">${field('alpha', '', 0, 2, 0.05)}</div><p class="caption">0 只考虑自身耗时，1 同等计入同批延迟。</p>`) +
          '</div>'
        : '') +
      '<div class="zone tipLine">' +
      icon('info', 15) +
      '<span>重新生成概率和 Router 耗时在 <a href="#sim" class="link">任务与流量</a> 中设置。</span></div>',
  );
  const allocationPanel = block(
    'GPU 分配',
    'cpu',
    `<div class="splitbar">${keys.map((m) => `<i style="flex:${g.pools[m].cards};background:${colors[m]}"></i>`).join('')}<i style="flex:${g.idle || 0};background:#ccd4df"></i></div>
 <div class="between desc"><small>已分配 ${sum(keys.map((m) => g.pools[m].cards))} / ${g.total} 卡　·　空闲 ${g.idle || 0} 卡</small><div class="row">${btn('autoGroup', '自动配卡', 'refreshCw', 'link')}${link('hardware', '编辑卡组', 'settings2')}</div></div>` +
      keys
        .map((m) => {
          const p = g.pools[m],
            n = p.cards / p.size;
          return `<section class="modelLine" style="--tone:${colors[m]}">
   <div class="between">${boxTitle(m)}<small>${p.size} 卡 / 副本　·　${Number.isInteger(n) ? n : '—'} 副本</small></div>
   <div class="range"><input type="range" data-alloc="${m}" min="0" max="${g.total}" step="${p.size}" aria-label="调拨 ${m} 池卡数" value="${p.cards}" style="accent-color:var(--tone)">${field(base + 'pools.' + m + '.cards', '', 0, g.total, p.size)}</div>
   <div class="switches">${meta.models[m].levels.map((k) => `<label><input data-effort="${k}" type="checkbox" ${c.enabled.includes(k) ? 'checked' : ''}>${k.split('/')[1]}</label>`).join('')}</div>
  </section>`;
        })
        .join('') +
      '<small class="desc">滑块自动调拨，输入卡数可留空闲卡。思考档位跨卡组生效。</small>',
    groupPicker(),
  );
  return (
    workHead('路由策略', '指定预测来源和选模规则，按卡组分配模型副本。') +
    '<div class="workGrid">' +
    decision +
    allocationPanel +
    '</div>' +
    statusPanel()
  );
}
// Preserve the reference cycle's 726.74 expected arrivals and 60 s duration.
// Start at the shoulder rate, since the first stage also sets the warm-up rate.
const peakSteps = [
  { seconds: 28, rate: 6.58 },
  { seconds: 18, rate: 26.25 },
  { seconds: 14, rate: 5 },
];
function trafficPresets(steps) {
  const matches = (plan) =>
    steps.length === plan.length &&
    steps.every((s, i) => s.rate === plan[i].rate && s.seconds === plan[i].seconds);
  const key = matches(meta.defaults.steps) ? 'base' : matches(peakSteps) ? 'peak' : '';
  return (
    '<div class="row"><select id="trafficPreset" aria-label="流量曲线预设">' +
    (key ? '' : '<option value="" disabled selected>自定义</option>') +
    options({ base: '默认分时', peak: '周期高峰' }, key) +
    '</select>' +
    btn('addStage', '添加阶段', 'plus', 'link') +
    '</div>'
  );
}
function stepsChart(c) {
  const duration = sum(c.steps.map((s) => s.seconds));
  const top = Math.max(1, ...c.steps.map((s) => s.rate));
  return (
    '<div class="loadshape">' +
    c.steps
      .map(
        (s, i) =>
          `<div style="flex:${s.seconds};--fill:${(s.rate / top) * 74}%;--tone:${Object.values(colors)[i % 3]}"><span>${s.rate}</span></div>`,
      )
      .join('') +
    '</div><div class="between desc"><small>0 s</small><small>新对话 / 秒</small><small>' +
    duration +
    ' s</small></div>'
  );
}
function trafficSummary(c) {
  const segmented = c.flow === 'segments',
    seconds = segmented ? sum(c.steps.map((s) => s.seconds)) : c.duration;
  const open = segmented || c.flow === 'steady';
  const rate = segmented ? sum(c.steps.map((s) => s.rate * s.seconds)) / seconds : c.rate;
  const stats = [
    ['观测时长', seconds + ' s'],
    ...(open
      ? [
          ['平均新对话', fmt(rate, 2) + ' / s'],
          ['预计新对话', fmt(rate * seconds, 0) + ' 段'],
        ]
      : [
          [
            c.flow === 'people' ? '活跃用户' : '在途对话',
            c.flow === 'people' ? c.people + ' 人' : c.parallel + ' 段',
          ],
          ['预热时长', c.warmup + ' s'],
        ]),
  ];
  return (
    '<div class="miniStats">' +
    stats.map(([key, v]) => '<div><small>' + key + '</small><strong>' + v + '</strong></div>').join('') +
    '</div>'
  );
}
function sim() {
  const c = draft;
  const left = block(
    '任务与用户行为',
    'listTree',
    select('source', '任务来源', { ConvFinQA: 'ConvFinQA · 财报多轮问答', synthetic: '模拟金融对话' }) +
      '<div class="zone">' +
      title('难度分布', '<small>合计 ' + sum(c.mix) + '%</small>') +
      '<div class="splitbar">' +
      c.mix
        .map((v, i) => `<i style="flex:${v};background:${['#16b09a', '#3689ef', '#795ee3'][i]}"></i>`)
        .join('') +
      '</div>' +
      '<div class="formThree">' +
      ['简单', '中等', '困难'].map((n, i) => field('mix.' + i, n + ' %', 0, 100)).join('') +
      '</div><p class="caption">' +
      (c.source === 'synthetic' ? '按轮采样，使用模拟路由器。' : '按整段对话抽样，保留追问依赖。') +
      '</p></div>' +
      '<div class="zone">' +
      title('用户重新生成概率', '<small>每轮最多一次</small>') +
      `<div class="range"><input type="range" data-key="retry" aria-label="用户重新生成概率" min="0" max="10" value="${c.retry}"><div class="unitBox">${field('retry', '', 0, 10)}%</div></div></div>` +
      '<div class="calibr">' +
      (meta.routers[c.router] ? tick('historical', '使用 Router 历史中位耗时') : '') +
      '<small>默认 8 ms</small></div>' +
      trafficSummary(c),
  );
  const modes = { ...flowNames };
  if (!meta.routers.luna && c.router !== 'custom') delete modes.people;
  const mode = select('flow', '请求模式', modes);
  const loadBody =
    '<div class="formThree">' +
    mode +
    field('seed', '随机种子', 1, 999999) +
    field('warmup', '预热（秒）', 0, 300) +
    '</div>' +
    (c.flow === 'segments'
      ? '<div class="zone">' +
        title('流量曲线', trafficPresets(c.steps)) +
        stepsChart(c) +
        '<div class="stage"><small></small><small>持续秒数</small><small>新对话 / 秒</small><small></small></div>' +
        c.steps
          .map(
            (s, i) =>
              `<div class="stage"><small>${String(i + 1).padStart(2, '0')}</small>${field('steps.' + i + '.seconds', '', 1, 300)}${field('steps.' + i + '.rate', '', 0.1, 40, 0.01)}${btn('removeStage', '', 'trash2', 'plain', i)}</div>`,
          )
          .join('') +
        '<p class="caption">首段流量用于预热。实况按顺序循环各阶段，队列和缓存保留。</p></div>'
      : '<div class="formTwo zone">' +
        field('duration', '提交时长（秒）', 10, 300) +
        (c.flow === 'people'
          ? field('people', '活跃用户数', 60, 5600) +
            select('pace', '阅读与打字节奏', { normal: '常规阅读', fast: '快速浏览', careful: '仔细核对' })
          : c.flow === 'steady'
            ? field('rate', '每秒新对话', 0.1, 40, 0.01)
            : field('parallel', '目标在途对话', 1, 2400)) +
        '</div>');
  const tokenBody =
    '<div class="formThree">' +
    field('prompt', '输入 Token', 0, 16384) +
    field('visible', '回答 Token', 0, 2048) +
    field('thinking', '思考预算 %', 0, 250) +
    '</div><p class="caption">输入和回答为 0 时沿用题库分布。添加区间后按概率采样。</p>' +
    bands('inputBands', '输入') +
    bands('answerBands', '回答');
  return (
    workHead('任务与流量', '配置任务难度、用户行为、请求节奏和 Token 长度。') +
    '<div class="workGrid">' +
    left +
    block(
      '仿真输入',
      'activity',
      simTab === 'traffic' ? loadBody : tokenBody,
      tabs('simTab', { traffic: '流量', length: 'Token 长度' }, simTab),
    ) +
    '</div>' +
    statusPanel()
  );
}
function deviceCapacity(g) {
  return (
    '<div class="deviceCaps">' +
    keys
      .map((m) => {
        const p = g.pools[m],
          count = Math.floor(p.cards / p.size);
        return `<button data-act="hw" data-val="${m}" style="--tone:${colors[m]}">
     <span><i></i>${m} · ${p.cards} 卡</span><b>${count} 副本</b><small>${count * p.limit} 个并发槽</small></button>`;
      })
      .join('') +
    '</div>'
  );
}
function deviceRow(g, i) {
  const path = i ? 'extra.' + (i - 1) + '.' : '';
  const models = Object.fromEntries(Object.keys(meta.devices).map((k) => [k, gpuLabel(k)]));
  const memory =
    g.gpu === '自定义'
      ? field(path + 'memory', '显存 GB', 8, 512)
      : `<label class="field">显存 GB<input type="number" data-key="${path}memory" value="${g.memory}" readonly title="由卡型决定"></label>`;
  return `<div class="device ${groupIndex === i ? 'selectedDevice' : ''}">
   <button class="deviceId" data-act="group" data-val="${i}" title="编辑本组性能">G${i + 1}</button>
   <div class="deviceForm">${select(path + 'gpu', '型号', models)}${memory}${field(path + 'total', '数量', 1, 256)}</div>
   ${i ? btn('removeGroup', '', 'trash2', 'plain', i) : '<span></span>'}</div>`;
}
function performanceHint(g, m) {
  const profile = meta.deviceProfiles[g.gpu],
    p = profile.pools[m];
  if (!profile.bandwidth) return '<p class="caption">自定义卡按显存选取参考规格，吞吐请按实测校准。</p>';
  const manual = p.size !== g.pools[m].size;
  return `<div class="perfHint"><div class="between"><b>${esc(gpuLabel(g.gpu))} · ${profile.bandwidth} GB/s</b><small>标称显存带宽</small></div>
 <div class="between"><span>${p.size} 卡参考值 · 仿真假设</span><span>Prefill ${fmt(p.prefill, 0)}　Decode ${fmt(p.decode, 1)}</span></div>
 ${manual ? '<small>当前副本卡数有变化，请核对吞吐。</small>' : ''}</div>`;
}
function hardware() {
  const c = draft,
    g = selectedGroup(),
    base = prefix(),
    m = hwModel,
    p = g.pools[m],
    k = base + 'pools.' + m + '.';
  const inventory = block(
    'GPU 卡组',
    'cpu',
    '<div class="inventoryLabels" aria-hidden="true"><span>型号</span><span>显存 GB</span><span>数量</span></div><div class="inventory">' +
      fleet(c).map(deviceRow).join('') +
      '</div>' +
      '<div class="between desc"><small>当前 G' +
      (groupIndex + 1) +
      ' · ' +
      esc(gpuLabel(g.gpu)) +
      ' · ' +
      g.total +
      ' 卡</small>' +
      '<div class="row">' +
      btn('autoGroup', '自动配卡', 'refreshCw', 'link') +
      link('policy', '手动调整', 'slidersHorizontal') +
      '</div>' +
      '</div>' +
      deviceCapacity(g) +
      '<p class="caption">按全局容量与本组性能自动配卡，其他卡组保持不变。</p>' +
      '<div class="zone">' +
      title('组批与缓存') +
      '<div class="formTwo">' +
      field('batch', '每步 Token 预算', 128, 16384) +
      field('ttl', '前缀保留（秒）', 1, 600) +
      '</div><div class="calibr">' +
      tick('cache', '复用同档前缀缓存') +
      '</div></div>',
    btn('addGroup', '添加卡组', 'plus', 'pillBtn'),
  );
  const profile = block(
    '副本性能',
    'gauge',
    '<div class="between profileHead">' +
      tabs('hw', { H: '大模型', M: '中模型', L: '小模型' }, m) +
      groupPicker() +
      '</div>' +
      performanceHint(g, m) +
      '<div class="between zone"><h3>' +
      entity(m) +
      '</h3>' +
      btn('stock', '恢复参考值', 'rotateCcw', 'plain', m) +
      '</div>' +
      `<div class="formThree">${field(k + 'size', '每副本卡数', 1, 16)}${field(k + 'limit', '最大并发', 1, 256)}${field(k + 'kv', 'KV / 卡 (GiB)', 0.1, 512, 0.1)}
    ${field(k + 'prefill', 'Prefill tok/s', 1, 1e7, 0.1)}${field(k + 'decode', 'Decode tok/s', 0.1, 10000, 0.1)}<label class="field">来源说明<input maxlength="100" data-key="${k}source" value="${esc(p.source)}"></label></div>
    <div id="budget${m}" class="budget"></div>
    <details ${p.curve.length ? 'open' : ''}><summary>多点吞吐曲线 · ${p.curve.length ? p.curve.length + ' 个测点' : '未启用'}</summary>
    <p class="caption">H100 参考批量 / 副本总 tok/s　${meta.models[m].reference
      .slice(0, 6)
      .map((r) => r[0] + '/' + Math.round(r[1]))
      .join('　')}</p>
    <label class="field">输入 [批量, 副本总 tok/s] 数组，覆盖 1 至并发上限。<textarea data-curve="${m}" rows="2" placeholder="[[1,110],[8,650],[24,1250]]">${p.curve.length ? esc(JSON.stringify(p.curve)) : ''}</textarea></label></details>
    <p class="caption">参考上下文 2,048 Token。Prefill 为整副本吞吐，Decode 为单序列速度。多点曲线优先。导入导出仅针对选中卡组。</p>`,
    '<div class="row">' +
      btn('exportPerf', '导出', 'download', 'link') +
      btn('importPerf', '导入', 'upload', 'link') +
      '</div>',
  );
  return (
    workHead('硬件与性能', '按卡组设置副本和吞吐。预设型号锁定显存，选「自定义」可手填。') +
    '<div class="workGrid">' +
    inventory +
    profile +
    '</div>' +
    statusPanel()
  );
}
let validation = 0;
async function validate() {
  const id = ++validation;
  if (!$('validation')) return;
  try {
    const result = await api('check', draft);
    if (id !== validation || !$('validation')) return;
    $('validation').innerHTML = '<span class="pill">' + icon('circleCheck', 14) + '配置校验通过</span>';
    for (const m of keys) {
      const a = (result.groupCaps?.[groupIndex] || result.capacity)[m];
      if ($('budget' + m)) {
        const pct = Math.min(100, (100 * a.need) / a.memory);
        $('budget' + m).innerHTML =
          '<div class="between"><b>每卡显存占用</b><b>' +
          fmt(a.need, 1) +
          ' / ' +
          fmt(a.memory, 1) +
          ' GiB</b></div>' +
          '<div class="vram"><i style="width:' +
          pct +
          '%"></i></div>' +
          '<div class="between"><span>' +
          esc(meta.models[m].precision) +
          '</span><span>KV 最多容纳 ' +
          a.maxBatch +
          ' 条序列</span></div>';
      }
    }
  } catch (e) {
    if (id === validation && $('validation'))
      $('validation').innerHTML = '<div class="banner bad">' + esc(e.message) + '</div>';
  }
}
function allocate(m, n) {
  const full = copy(draft),
    c = selectedGroup(full),
    others = keys.filter((k) => k !== m);
  const [l, r] = others,
    total = c.total - n,
    step = c.pools[l].size,
    unit = c.pools[r].size;
  if (![step, unit].every((v) => Number.isInteger(v) && v > 0 && v <= 16)) {
    notify('请先在仿真控制中修正每副本卡数', true);
    return;
  }
  // Preserve the other assignments where possible. Leave indivisible cards idle.
  let best;
  for (let i = 0; i <= total; i += step) {
    const j = Math.floor((total - i) / unit) * unit;
    const cost =
      (total - i - j) * 1000 +
      Math.abs(i - c.pools[l].cards) +
      Math.abs(j - c.pools[r].cards) +
      (i === 0 || j === 0 ? 0.5 : 0);
    if (!best || cost < best.cost) best = { i, j, cost };
  }
  if (!best) return;
  remember();
  c.pools[m].cards = n;
  c.pools[l].cards = best.i;
  c.pools[r].cards = best.j;
  c.idle = total - best.i - best.j;
  draft = full;
  render();
}
// Planning is local to the editor. Stored plans and the runtime router only see
// whole replica counts. The demand prior is the 48-H100 baseline (seed 301).
const planningDemand = { H: 1053, M: 1227, L: 392 };
const planningLengths = { H: [771, 145, 221], M: [982, 136, 204], L: [1135, 167, 209] };
function replicaRate(c, m, p) {
  const [input, answer, thinking] = planningLengths[m];
  const average = (bands, fallback) =>
    bands.length ? sum(bands.map(([a, b, w]) => ((a + b) * w) / 200)) : fallback;
  const prompt = average(c.inputBands, c.prompt || input);
  const output = average(c.answerBands, c.visible || answer) + (thinking * c.thinking) / 100;
  const curve = p.curve.length ? p.curve : meta.models[m].reference;
  const batch = Math.min(p.limit, curve.at(-1)[0]);
  const hi = curve.findIndex(([b]) => b >= batch);
  const [b1, t1] = curve[Math.max(0, hi)],
    [b0, t0] = curve[Math.max(0, hi - 1)];
  const fraction = (batch - b0) / (b1 - b0 || 1);
  const step =
    (((1 - fraction) * b0) / t0 + (fraction * b1) / t1) * (p.curve.length ? 1 : curve[0][1] / p.decode);
  return 1 / (prompt / p.prefill + (Math.max(0, output - 1) * step) / batch);
}
function planCards(c, index, caps) {
  const devices = fleet(c),
    g = devices[index];
  const existing = {},
    units = {},
    rates = {};
  for (const m of keys) {
    const p = g.pools[m],
      cap = caps[m];
    const enabled = c.enabled.some((a) => a.startsWith(m + '/')) && (c.method !== 'strong' || m === 'H');
    const fits =
      enabled &&
      cap.need <= cap.memory &&
      cap.maxBatch >= p.limit &&
      p.size <= g.total &&
      ((g.gpu !== 'L4' && !(g.gpu === '自定义' && g.memory < 40 && p.source === '自定义 · 待校准')) ||
        m === 'L');
    existing[m] = sum(
      devices.map((other, i) => {
        const pool = other.pools[m];
        return i === index || !enabled ? 0 : Math.floor(pool.cards / pool.size) * replicaRate(c, m, pool);
      }),
    );
    units[m] = fits ? p.size : g.total + 1;
    rates[m] = fits ? replicaRate(c, m, p) : 0;
  }
  // Max-min fairness across the entire fleet, normalized by demand per pool.
  // For fixed H/M, adding every possible L replica can only improve the score.
  let best;
  for (let h = 0; h <= g.total; h += units.H) {
    for (let m = 0; m <= g.total - h; m += units.M) {
      const left = g.total - h - m,
        l = Math.floor(left / units.L) * units.L;
      const cards = { H: h, M: m, L: l };
      const ratios = keys.map((k) => (existing[k] + (cards[k] / units[k]) * rates[k]) / planningDemand[k]);
      const served = keys.filter((k, i) => ratios[i] > 0);
      const rank = [
        sum(served.map((k) => planningDemand[k])),
        Math.min(...ratios.filter((v) => v > 0)),
        h + m + l,
        sum(ratios.map((v, i) => planningDemand[keys[i]] * Math.log1p(v * 1000))),
      ];
      const diff = best ? rank.findIndex((v, i) => v !== best.rank[i]) : 0;
      if (!best || (diff >= 0 && rank[diff] > best.rank[diff])) best = { cards, rank };
    }
  }
  return best.cards;
}
// A custom card has no vendor performance data. Seed unedited pools from a
// conservative memory tier, preserving user-entered measurements and curves.
function seedCustomPools(g) {
  const tier =
    ['L4', 'A100 SXM 40GB', 'L40S', 'H100 SXM'].filter((name) => meta.devices[name] <= g.memory).at(-1) ||
    'L4';
  for (const m of keys) {
    const p = g.pools[m];
    if (p.source !== '自定义 · 待校准' || p.curve.length) continue;
    g.pools[m] = { ...copy(meta.deviceProfiles[tier].pools[m]), cards: p.cards, source: '自定义 · 待校准' };
  }
}
let placement = null;
async function autoPlace(index, keepModel = false) {
  const c = copy(draft),
    g = fleet(c)[index];
  const operation = { draft, group: fleet(draft)[index] };
  placement = operation;
  $('run').disabled = true;
  $('save').disabled = true;
  try {
    // Ask the same validator as the simulator for all three memory/KV budgets.
    // It reports inactive pools too, provided at least one replica fits.
    let caps, error;
    const probe = {
      ...c,
      gpu: g.gpu,
      memory: g.memory,
      pools: g.pools,
      extra: [],
      idle: 0,
      method: 'expected',
      enabled: meta.defaults.enabled,
    };
    for (const m of ['L', 'M', 'H']) {
      if (g.pools[m].size > g.total) continue;
      probe.total = g.pools[m].size;
      keys.forEach((k) => (probe.pools[k].cards = k === m ? probe.total : 0));
      try {
        caps = (await api('check', probe)).capacity;
        break;
      } catch (e) {
        if (!(e.message.includes('每卡约需') || e.message.includes('KV 预算最多支持'))) throw e;
        error = e;
      }
    }
    if (placement !== operation || operation.draft !== draft || operation.group !== fleet(draft)[index])
      return;
    if (!caps) throw error || Error('当前卡组放不下一个完整副本');
    const base = meta.defaults;
    const stock =
      g.gpu === base.gpu &&
      g.total === base.total &&
      index === 0 &&
      c.method !== 'strong' &&
      keys.every(
        (m) =>
          c.enabled.some((a) => a.startsWith(m + '/')) &&
          caps[m].maxBatch >= g.pools[m].limit &&
          JSON.stringify({ ...g.pools[m], cards: base.pools[m].cards }) === JSON.stringify(base.pools[m]),
      );
    const cards = stock
      ? Object.fromEntries(keys.map((m) => [m, base.pools[m].cards]))
      : planCards(c, index, caps);
    const current = fleet(draft)[index];
    keys.forEach((m) => (current.pools[m].cards = cards[m]));
    current.idle = current.total - sum(Object.values(cards));
    if (!keepModel && !cards[hwModel]) hwModel = keys.find((m) => cards[m]) || 'H';
    if (current.idle === current.total)
      notify('当前卡组无法部署已启用的模型，已留空。请检查卡数、显存和档位。', true);
  } catch (e) {
    if (placement !== operation || operation.draft !== draft || operation.group !== fleet(draft)[index])
      return;
    const current = fleet(draft)[index];
    if (keepModel && sum(keys.map((m) => current.pools[m].cards)) + (current.idle || 0) === current.total) {
      notify('自动配卡未完成 · ' + e.message, true);
      return;
    }
    keys.forEach((m) => (current.pools[m].cards = 0));
    current.idle = current.total;
    notify('本组暂未配卡 · ' + e.message, true);
  } finally {
    if (placement === operation) {
      placement = null;
      $('save').disabled = false;
      render();
    }
  }
}
function audit() {
  return (
    heading(
      '方案与记录',
      '方案保存在当前浏览器，回放文件位于本机 runs/week4。',
      btn('importPlan', '导入方案', 'upload') + btn('exportDraft', '导出当前配置', 'download'),
    ) +
    '<div class="stack">' +
    panel(
      title('已保存方案', '<small>加载后可编辑，运行后生成新记录</small>') +
        (plans.length
          ? plans
              .map(
                (p, i) =>
                  `<div class="line wrap"><div><b>${esc(p.name)}</b><p class="caption">${esc(describe(p.config))} · ${cardCount(p.config)} 卡</p></div><div class="row">${btn('use', '加载', '', 'pillBtn', i)}${btn('exportPlan', '导出', 'download', 'plain', i)}${btn('delete', '删除', 'trash2', 'plain', i)}</div></div>`,
              )
              .join('')
          : '<p class="muted">点击右上角「保存方案」，可在这里恢复路由与仿真配置。</p>'),
    ) +
    panel(
      title('最近运行', '<small>最多显示最近 20 份不同配置</small>') +
        '<div class="tableWrap"><table><thead><tr><th>时间 / 记录</th><th>路由器与策略</th><th>设备分配</th><th>准确率</th><th>完成耗时</th><th>操作</th></tr></thead><tbody>' +
        historyLog
          .map(
            (r) =>
              `<tr><td>${new Date(r.when).toLocaleString('zh-CN')}<br><small class="mono">${r.id.slice(0, 10)}</small></td><td>${routerName(r.config.router)}<br><small>${method(r.config)}</small></td><td>${gpuName(r.config)}<br><small>${allocation(r.config)}</small></td><td>${pct(r.kpi.accuracy)}</td><td>${fmt(r.kpi.time)} s</td><td>${btn('reopen', '回看', '', 'link', r.id)}${btn('reuse', '载入设置', '', 'plain', r.id)}${btn('pin', 'A', '', 'pillBtn', r.id)} ${btn('pinB', 'B', '', 'pillBtn', r.id)}</td></tr>`,
          )
          .join('') +
        '</tbody></table></div>',
      'tablePanel',
    ) +
    '</div>'
  );
}
function display(key, v) {
  if (key === 'router') return routerName(v);
  if (key === 'method') return meta.methods[v];
  if (key === 'flow') return flowNames[v];
  if (key === 'steps') return v.map((s) => s.seconds + 's × ' + s.rate).join('、');
  if (typeof v === 'boolean') return v ? '开启' : '关闭';
  return typeof v === 'string' ? v : JSON.stringify(v);
}
function diffs(a, b, prefix = '') {
  const labels = {
    gpu: '卡型',
    total: '卡组数量（张）',
    idle: '空闲卡数',
    memory: '显存',
    router: 'Router',
    method: '调度策略',
    target: '质量门槛',
    alpha: '固定 α',
    dynamic: '动态 α',
    enabled: '启用档位',
    calibrate: '校准',
    historical: '历史耗时',
    source: '来源',
    flow: '模式',
    rate: '流量',
    people: '人数',
    parallel: '固定并发',
    steps: '流量曲线',
    duration: '时长',
    seed: '种子',
    mix: '难度',
    prompt: '输入',
    visible: '回答',
    thinking: '思考',
    retry: '重答率',
    warmup: '预热',
    ttl: '缓存保留',
    cache: '缓存',
    batch: 'Token 预算',
    size: '副本卡数',
    cards: '卡数',
    curve: '曲线',
    kv: 'KV',
    limit: '并发',
    pace: '用户节奏',
    custom: '预测数据',
    inputBands: '输入分布',
    answerBands: '回答分布',
  };
  return [...new Set([...Object.keys(a), ...Object.keys(b)])].flatMap((k) => {
    if (JSON.stringify(a[k]) === JSON.stringify(b[k])) return [];
    if (k === 'extra')
      return Array.from(
        { length: Math.max(a.extra?.length || 0, b.extra?.length || 0) },
        (_, i) => i,
      ).flatMap((i) => {
        const left = a.extra?.[i],
          right = b.extra?.[i],
          label = 'G' + (i + 2) + ' · ';
        return left && right
          ? diffs(left, right, label)
          : [label + (left ? '移除 ' : '新增 ') + (left || right).gpu + ' × ' + (left || right).total];
      });
    if (k === 'pools') return keys.flatMap((m) => diffs(a[k][m], b[k][m], prefix + m + ' · '));
    const label = prefix + (labels[k] || k);
    return [
      k === 'custom' || k === 'curve'
        ? label + ' 已改变'
        : label + ' ' + display(k, a[k]) + ' → ' + display(k, b[k]),
    ];
  });
}
let gridRate = '15',
  gridRows = [];
const cases = {
  expected: '只计自身 · α = 0',
  cluster: '固定 α = 1',
  double: '固定 α = 2',
  boost: '动态 α · 36 / 10 / 2',
  'alt-cards': '动态 α · 32 / 12 / 4',
  'alt-speed': '动态 α · 大池预填充 +20%',
};
function gridPanel() {
  if (!gridRows.length)
    return panel(title('配卡与性能对照', tabs('gridRate', {'7.5':'7.5 段/s','13.3333':'13.33 段/s','15':'15 段/s'}, gridRate)) +
      '<p class="caption">使用相同的请求流，比较 36 / 10 / 2 和 32 / 12 / 4 两组配卡。</p>' +
      btn('example', '运行配卡对照', 'play', 'pillBtn'));
  const rates = [...new Set(gridRows.map((x) => x.rate))];
  const rows = Object.entries(cases)
    .map(([k, label]) => {
      const g = gridRows.filter((x) => x.rate === gridRate && x.scenario === k);
      const avg = (f) => mean(g.map((x) => Number(x[f])));
      return `<tr class="${k === 'boost' ? 'selectedRow' : ''}"><td>${label}</td><td>${fmt(avg('time'), 3)} s</td><td>${fmt(avg('wait'), 3)} s</td><td>${fmt(avg('p95'))} s</td><td>${fmt(avg('accuracy') * 100, 2)}%</td></tr>`;
    })
    .join('');
  return (
    '<div class="section">' +
    panel(
      title(
        '配卡与性能对照',
        tabs('gridRate', Object.fromEntries(rates.map((r) => [r, fmt(+r, 2) + ' 段/s'])), gridRate),
      ) +
        '<p class="caption">内置 90 次多轮仿真 · Luna · H100 × 48 · 180 秒提交 · 每行五个种子均值。除标明配卡外均为 36 / 10 / 2，预填充提速为敏感性假设。</p>' +
        '<div class="tableWrap"><table><thead><tr><th>实验设置</th><th>平均完成</th><th>平均排队</th><th>P95</th><th>模拟准确率</th></tr></thead><tbody>' +
        rows +
        '</tbody></table></div>' +
        '<div class="between wrap section"><small>载入选定流量，按相同种子对比两种配卡。结果独立于上面的运行记录。</small>' +
        btn('example', '运行配卡对照', 'play', 'pillBtn') +
        '</div>',
    ) +
    '</div>'
  );
}
async function example() {
  if (busy || placement) return;
  pause();
  busy = true;
  chrome();
  notify('正在复现两次配卡实验，种子 301…');
  try {
    const c = copy(meta.defaults);
    Object.assign(c, { duration: 180, warmup: 0, flow: 'steady', rate: Number(gridRate) });
    const a = await api('run', c);
    [32, 12, 4].forEach((n, i) => (c.pools[keys[i]].cards = n));
    const b = await api('run', c);
    addLog(a);
    addLog(b);
    A = a;
    B = b;
    store('A', a);
    store('B', b);
    await loadRun(b.id);
    remember();
    draft = copy(c);
    compareTab = 'pairs';
    nav('compare');
    notify('两组已完成，输入指纹已核对');
  } finally {
    busy = false;
    render();
  }
}
function compare() {
  const controls = tabs('compareTab', { pairs: 'A/B 方案', grid: '配卡与性能' }, compareTab);
  if (compareTab === 'grid')
    return heading('方案对比', '相同流量下的策略与配卡实验。', controls) + gridPanel();
  const cards = [A, B]
    .map((r, i) => {
      const id = i ? 'B' : 'A',
        opts = Object.fromEntries(
          [...new Map([r, ...historyLog].filter(Boolean).map((m) => [m.id, m])).values()].map((m) => [
            m.id,
            m.id.slice(0, 6) + ' · ' + routerName(m.config.router) + ' · ' + method(m.config),
          ]),
        );
      return panel(
        title('方案 ' + id, btn('current' + id, '用当前结果', 'copy', 'plain')) +
          `<select id="pick${id}" aria-label="选择方案 ${id}" class="w100">${options({ '': '选择一条运行记录', ...opts }, r?.id || '')}</select>` +
          (r
            ? line('硬件', gpuName(r.config) + '　' + allocation(r.config)) +
              line('任务流', flowNames[r.config.flow] + ' · ' + r.kpi.n + ' 段') +
              line('输入指纹', '<span class="mono">' + r.stream.slice(0, 12) + '</span>') +
              btn('reuse', '载入设置并修改', 'slidersHorizontal', 'link', r.id)
            : '<p class="caption">先设 A 组，再修改配置并运行 B 组。</p>'),
      );
    })
    .join('');
  let out =
    heading(
      '方案对比',
      '比较已完成的实验。配对检查会核对对话 ID、提交时间、种子和输入设置。',
      controls + btn('paired', '运行 B 组', 'zap', 'primary'),
    ) +
    '<div class="pair">' +
    cards +
    '</div>';
  if (!A || !B)
    return (
      out +
      '<div class="section">' +
      panel(
        '<h2>快速对照</h2><p>将当前回放作为 A 组，保持请求流与硬件配置相同，单独更换调度策略后运行 B 组。</p><div class="row section">' +
          btn('baseline', '对照期望完成', 'gitCompareArrows', 'pillBtn', 'expected') +
          btn('baseline', '对照动态 α', 'gitCompareArrows', '', 'cluster') +
          '</div>',
      ) +
      '</div>'
    );
  const diff = diffs(A.config, B.config);
  const exact =
    A.stream === B.stream &&
    [
      'seed',
      'warmup',
      'flow',
      'source',
      'prompt',
      'visible',
      'inputBands',
      'answerBands',
      'mix',
      'retry',
      'thinking',
      'pace',
    ].every((k) => JSON.stringify(A.config[k]) === JSON.stringify(B.config[k]));
  const feedback = ['people', 'fixed'].includes(A.config.flow) || ['people', 'fixed'].includes(B.config.flow);
  const message =
    A.id === B.id
      ? 'A 与 B 使用同一条记录'
      : exact
        ? '相同任务流 · 已配对'
        : feedback
          ? '交互或并发反馈会改变到达时间，仅作场景对照'
          : '输入或任务流不同，仅作场景对照';
  const metrics = [
    ['accuracy', '模拟准确率', '%', 1],
    ['time', '平均完成时间', 's', -1],
    ['wait', '平均排队', 's', -1],
    ['p95', '完成时间 P95', 's', -1],
    ['ttft', '首 Token', 's', -1],
    ['throughput', '窗口完成吞吐', '段/s', 1],
    ['speed', '生成吞吐', 'tok/s', 1],
    ['cache', '缓存命中', '%', 1],
    ['switches', '跨模型切换', '次', 0],
    ['retries', '重新生成', '次', 0],
    ['late', '窗口末未完成', '段', 0],
  ];
  return (
    out +
    '<div class="stack section">' +
    panel(
      `<div class="between wrap"><span class="pill ${!exact ? 'warn' : ''}">${message}</span>${btn('exportAB', '导出对照', 'download', 'link')}</div><p class="caption wraptext">${esc(diff.join('　/　') || '方案配置一致')}</p>`,
    ) +
    panel(
      title('指标变化', '<small>差值为 B − A，百分比指标按百分点计</small>') +
        '<div class="tableWrap"><table><thead><tr><th>指标</th><th>方案 A</th><th>方案 B</th><th>差值</th><th>相对大小</th></tr></thead><tbody>' +
        metrics
          .map(([k, name, unit, dir]) => {
            const a = A.kpi[k] * (unit === '%' ? 100 : 1),
              b = B.kpi[k] * (unit === '%' ? 100 : 1),
              mx = Math.max(a, b, 1e-10);
            const digits = ['次', '段', 'tok/s'].includes(unit) ? 0 : unit === '%' ? 2 : 3;
            const bar = (v, color) =>
              `<div style="height:7px;margin:3px 0;width:${(100 * v) / mx}%;background:${color};border-radius:2px"></div>`;
            return `<tr><td>${name}</td><td>${fmt(a, digits)} ${unit}</td><td>${fmt(b, digits)} ${unit}</td><td class="${(b - a) * dir > 0 ? 'ok' : (b - a) * dir < 0 ? 'negative' : ''}">${b > a ? '+' : ''}${fmt(b - a, digits)} ${unit === '%' ? 'pp' : unit}</td><td style="width:25%">${bar(a, '#a6b5ca')}${bar(b, '#545fe1')}</td></tr>`;
          })
          .join('') +
        '</tbody></table></div>',
      'tablePanel',
    ) +
    '</div>'
  );
}
const lab = createLab({
  hasArchive: () => meta.hasArchive,
  api,
  heading,
  esc,
  icon,
  fmt,
  notify,
  download,
  getHardware: () => ({
    gpu: selectedGroup().gpu,
    memory: selectedGroup().memory,
    referenceContext: 2048,
    models: hardwareNames(),
    pools: selectedGroup().pools,
  }),
  applyHardware: async (profile, pool) => {
    const whole = copy(draft),
      c = selectedGroup(whole);
    if (
      c.gpu !== profile.gpu ||
      c.memory !== profile.memory ||
      c.pools[pool].size !== profile.pools[pool].size
    )
      throw Error('当前硬件与测点不符，请先在仿真控制中核对卡型、显存和副本卡数');
    const p = c.pools[pool];
    const { curve, prefill, decode, source } = profile.pools[pool];
    Object.assign(p, { curve, prefill, decode, source });
    await api('check', whole);
    remember();
    draft = whole;
    hwModel = pool;
    nav('hardware');
    notify('性能曲线已载入草稿，运行仿真后生效');
  },
});
function render() {
  page = location.hash.slice(1);
  if (!Object.hasOwn(pages, page)) page = 'home';
  if (!meta) return;
  if (!fleet(draft)[groupIndex]) groupIndex = 0;
  $('main').dataset.page = page;
  chartStore.clear();
  chrome();
  if (page === 'lab') {
    lab.mount($('main'));
    return;
  }
  if (!run && !['policy', 'sim', 'hardware', 'history'].includes(page)) return;
  const scrollState = $$('.workBlock').map((x) => x.scrollTop);
  const invTop = document.querySelector('.inventory')?.scrollTop || 0;
  const fn = {
    home,
    play: playView,
    monitor: monitors,
    trace: traces,
    policy,
    sim,
    hardware,
    compare,
    history: audit,
  };
  $('main').innerHTML = fn[page]();
  const inventory = document.querySelector('.inventory');
  if (inventory) {
    inventory.scrollTop = invTop;
    const selected = inventory.querySelector('.selectedDevice');
    if (selected) {
      const box = inventory.getBoundingClientRect(),
        row = selected.getBoundingClientRect();
      inventory.scrollTop += Math.min(0, row.top - box.top) + Math.max(0, row.bottom - box.bottom);
    }
  }
  for (const slider of $$('.workBlock input[type=range]')) {
    const paint = () =>
      slider.style.setProperty('--pct', (100 * Number(slider.value)) / Math.max(1, Number(slider.max)) + '%');
    slider.addEventListener('input', paint);
    paint();
  }
  $$('.workBlock').forEach((x, i) => (x.scrollTop = scrollState[i] || 0));
  if (run && changed() && !['sim', 'hardware', 'policy', 'history'].includes(page))
    $('main').insertAdjacentHTML(
      'afterbegin',
      '<div class="banner warn">当前显示已运行的快照。新设置将在点击「运行仿真」后生效。</div>',
    );
  if (page === 'sim' && simTab === 'length') {
    for (const [key, field] of [
      ['inputBands', 'prompt'],
      ['answerBands', 'visible'],
    ]) {
      document.querySelector('[data-key="' + field + '"]').disabled = !!draft[key].length;
    }
  }
  if (page === 'trace' && !cursorOnly) drawTasks();
  sync();
  validate();
}
function save() {
  const modal = $('modal');
  modal.innerHTML = `<form id="store"><h2>保存方案</h2><p>同时保存路由策略、硬件和任务设置。</p><div class="fields"><label class="field wide">方案名称<input id="plan-name" required maxlength="50" value="方案 ${plans.length + 1} · ${esc(routerName(draft.router))}"></label></div><div class="row">${btn('cancel', '取消')}<button class="primary" type="submit">确认保存</button></div></form>`;
  modal.showModal();
  $('store').onsubmit = async (e) => {
    e.preventDefault();
    let name = $('plan-name').value.trim();
    if (!name) return;
    try {
      await api('check', draft);
      plans.unshift({ name, config: copy(draft) });
      store('plans', plans);
      modal.close();
      notify('已保存 ' + name);
      if (page === 'history') render();
    } catch (e) {
      $('plan-name').setCustomValidity(e.message);
      $('plan-name').reportValidity();
      $('plan-name').oninput = () => $('plan-name').setCustomValidity('');
    }
  };
}
function hardwareNames() {
  return Object.fromEntries(keys.map((m) => [m, [meta.models[m].name, meta.models[m].precision]]));
}
function openPlans() {
  const d = $('modal');
  d.innerHTML =
    title('选择方案', btn('cancel', '', 'x', 'plain')) +
    '<div class="line"><span>H100 · 48 卡基线</span>' +
    btn('defaultFleet', '载入', '', 'link') +
    '</div>' +
    '<div class="line"><span>H100 + A100 + H200 · 116 卡</span>' +
    btn('mixedDemo', '载入', '', 'link') +
    '</div>' +
    (plans
      .map(
        (p, i) => `<div class="line"><span>${esc(p.name)}</span>${btn('use', '载入', '', 'link', i)}</div>`,
      )
      .join('') || '') +
    '<div class="section">' +
    btn('importPlan', '导入 JSON', 'upload') +
    '</div>';
  d.showModal();
}
function upload(fn) {
  $('modal').close();
  const el = document.createElement('input');
  el.type = 'file';
  el.accept = '.json,application/json';
  el.onchange = async () => {
    try {
      const f = el.files[0];
      if (!f || f.size > 512000) throw Error('仅支持小于 500 KB 的 JSON');
      const c = copy(draft);
      await fn(JSON.parse(await f.text()), c);
      await api('check', c);
      remember();
      draft = c;
      render();
      notify('已导入并校验，点击运行仿真生效');
    } catch (e) {
      notify(e.message, true);
    }
  };
  el.click();
}
function record(id) {
  return [...historyLog, A, B].find((x) => x?.id === id);
}
function pin(id, k) {
  const r = record(id);
  if (!r) return;
  if (k === 'A') {
    A = r;
    store(k, A);
  } else {
    B = r;
    store(k, B);
  }
  if (page === 'home') {
    if (k === 'B') {
      compareTab = 'pairs';
      nav('compare');
      return;
    }
    render();
    notify('已设为 A 组，运行另一套配置后可设为 B 组');
    return;
  }
  if (page === 'compare') render();
  else notify('已设为 ' + k + ' 组，可在「方案对比」查看');
}
// Keep a clicked button actionable if blur commits a numeric field first.

document.addEventListener('pointerdown', (e) => {
  const b = e.target.closest('button[data-act]');
  if (!b || !document.activeElement?.matches('input[data-key],textarea[data-curve]')) return;
  if (b.closest('#main')) {
    e.preventDefault();
    const k = b.dataset.act,
      val = b.dataset.val;
    document.activeElement.blur();
    if (!b.isConnected) {
      const replacement = $$('#main button[data-act]').find(
        (v) => v.dataset.act === k && v.dataset.val === val,
      );
      if (replacement) replacement.click();
    }
  }
});
function change(e) {
  const el = e.target;
  if (el.dataset.alloc) return allocate(el.dataset.alloc, +el.value);
  if (el.dataset.effort) {
    remember();
    draft.enabled = draft.enabled.filter((x) => x !== el.dataset.effort);
    if (el.checked) draft.enabled.push(el.dataset.effort);
    render();
    return;
  }
  if (el.dataset.curve) {
    try {
      const curve = JSON.parse(el.value.trim() || '[]');
      if (
        !Array.isArray(curve) ||
        curve.some((row) => !Array.isArray(row) || row.length !== 2 || row.some((n) => !Number.isFinite(n)))
      )
        throw Error();
      remember();
      const p = selectedGroup().pools[el.dataset.curve];
      p.curve = curve;
      p.source = '手填曲线';
      return autoPlace(groupIndex, true);
    } catch {
      el.setCustomValidity('请输入合法的 JSON 数组');
      el.reportValidity();
      el.oninput = () => el.setCustomValidity('');
    }
    return;
  }
  const path = el.dataset.key;
  if (path) {
    const value =
      el.type === 'checkbox'
        ? el.checked
        : el.type === 'range' || el.type === 'number'
          ? Number(el.value)
          : el.value;
    if (
      el.type === 'number' &&
      (!Number.isFinite(value) || el.value === '' || value < +el.min || value > +el.max)
    ) {
      el.value = get(path);
      notify('请填写 ' + el.min + ' 至 ' + el.max + ' 之间的有效数值', true);
      return;
    }
    if (el.type === 'number' && el.step === '1' && !Number.isInteger(value)) {
      el.value = get(path);
      notify('请填写整数', true);
      return;
    }
    if (value === get(path)) return;
    remember();
    put(path, value);
    const match = path.match(/^extra\.(\d+)\./);
    const local = path.replace(/^extra\.\d+\./, '');
    const g = match ? draft.extra[Number(match[1])] : draft;
    if (['total', 'memory', 'gpu'].includes(local)) groupIndex = match ? Number(match[1]) + 1 : 0;
    if (local === 'gpu') {
      g.memory = meta.devices[value];
      g.pools = copy(meta.deviceProfiles[value].pools);
    }
    if (local === 'memory' && g.gpu === '自定义') seedCustomPools(g);
    if (['gpu', 'memory', 'total'].includes(local)) return autoPlace(groupIndex);
    if (local.startsWith('pools.')) {
      const p = g.pools[local.split('.')[1]];
      if (local.endsWith('cards')) g.idle = Math.max(0, g.total - sum(keys.map((m) => g.pools[m].cards)));
      if (local.endsWith('size') && Number.isInteger(value)) {
        p.cards = Math.floor(p.cards / value) * value;
        g.idle = Math.max(0, g.total - sum(keys.map((m) => g.pools[m].cards)));
      }
      if (!local.endsWith('source') && !local.endsWith('cards')) {
        p.source = '手填假设';
        if (local.endsWith('decode')) p.curve = [];
        return autoPlace(groupIndex, true);
      }
    }
    if (path === 'source') {
      if (value === 'synthetic') {
        draft.router = 'simulated';
        draft.calibrate = false;
        draft.mix = [55, 35, 10];
        if (draft.flow === 'people') draft.flow = 'steady';
      } else {
        draft.router = meta.defaults.router;
        draft.mix = [39, 33, 28];
      }
    }
    if (path === 'router') {
      if (value !== 'simulated') {
        draft.source = 'ConvFinQA';
      } else if (draft.flow === 'people') draft.flow = 'steady';
      if (!meta.routers[value]) draft.calibrate = false;
    }
    if (path === 'flow' && value === 'people') {
      draft.source = 'ConvFinQA';
      if (draft.router === 'simulated') draft.router = meta.defaults.router;
    }
    render();
    return;
  }
  const v = el.value;
  if (el.id === 'trafficPreset') {
    remember();
    draft.steps = copy(v === 'peak' ? peakSteps : meta.defaults.steps);
    render();
    return;
  }
  if (el.id === 'groupPicker') {
    groupIndex = Number(v);
    render();
    return;
  }
  if (el.id === 'focus') {
    focus = v;
    offset = 0;
    render();
  }
  if (el.id === 'window') {
    range = +v;

    render();
  }
  if (el.id === 'sort') {
    sort = v;
    offset = 0;
    drawTasks();
  }
  if (el.id === 'result') {
    filter = v;
    offset = 0;
    drawTasks();
  }
  if (el.id === 'speed') speed = +v;
  if (el.id === 'pickA' || el.id === 'pickB') {
    const k = el.id.at(-1),
      r = record(v);
    if (k === 'A') A = r;
    else B = r;
    store(k, r || null);
    render();
  }
}
document.addEventListener('input', (e) => {
  const t = e.target;
  if (t.id === 'search') {
    search = t.value;
    offset = 0;
    drawTasks();
  }
  if (t.type === 'range' && t.dataset.alloc)
    document.querySelector('[data-key="' + prefix() + 'pools.' + t.dataset.alloc + '.cards"]').value =
      t.value;
  if (t.type === 'range' && t.dataset.key)
    document.querySelector('input[type=number][data-key=' + t.dataset.key + ']').value = t.value;
});
document.addEventListener('change', change);
document.addEventListener('keydown', (e) => {
  if (e.target.matches('tr[data-act]') && e.key === 'Enter') e.target.click();
});
document.addEventListener('click', async (e) => {
  const target = e.target.closest('[data-act]');
  if (!target) return;
  e.preventDefault();
  const k = target.dataset.act,
    v = target.dataset.val;
  try {
    switch (k) {
      case 'menu':
        document.body.classList.add('menu');
        $('mask').hidden = false;
        break;
      case 'closeMenu':
        document.body.classList.remove('menu');
        $('mask').hidden = true;
        break;
      case 'compareTab':
        compareTab = v;
        render();
        break;
      case 'gridRate':
        gridRate = v;
        render();
        break;
      case 'example':
        await example();
        break;
      case 'run':
        await simulate();
        break;
      case 'paired':
        if (!A) pin(run.id, 'A');
        await simulate(true);
        break;
      case 'baseline':
        if (busy) return;
        pin(run.id, 'A');
        remember();
        draft = copy(run.config);
        draft.method = v;
        draft.dynamic = true;
        await simulate(true);
        break;
      case 'save':
        save();
        break;
      case 'restoreSnapshot':
        if (run) {
          remember();
          draft = copy(run.config);
          render();
          notify('已恢复上次运行配置');
        } else notify('尚无运行记录');
        break;
      case 'loadPlan':
        openPlans();
        break;
      case 'cancel':
        $('modal').close();
        break;
      case 'undo':
        if (undoStack.length) {
          draft = undoStack.pop();
          render();
        }
        break;
      case 'mixedDemo':
        remember();
        draft = copy(meta.defaults);
        draft.extra = ['A100 SXM', 'H200 SXM'].map((gpu, i) => {
          const g = {
            gpu,
            total: i ? 60 : 8,
            memory: meta.devices[gpu],
            pools: copy(meta.deviceProfiles[gpu].pools),
            idle: 0,
          };
          // Frozen 116-card experiment. Editing a group opts it into automatic placement.
          keys.forEach((m, j) => (g.pools[m].cards = (i ? [44, 12, 4] : [4, 1, 3])[j]));
          return g;
        });
        groupIndex = 2;
        hwModel = 'H';
        $('modal').close();
        render();
        break;
      case 'defaultFleet':
        $('modal').close();
      // fall through
      case 'reset':
        groupIndex = 0;
        hwModel = 'H';
        remember();
        draft = copy(meta.defaults);
        render();
        break;
      case 'group':
        groupIndex = Number(v);
        render();
        break;
      case 'autoGroup':
        remember();
        await autoPlace(groupIndex, true);
        break;
      case 'addGroup': {
        if (fleet(draft).length >= 8 || cardCount(draft) >= 256) {
          notify('当前最多 8 组、256 张卡', true);
          break;
        }
        const gpu = Object.keys(meta.devices).find((k) => !fleet(draft).some((g) => g.gpu === k)) || '自定义';
        const g = {
          gpu,
          total: Math.min(8, 256 - cardCount(draft)),
          memory: meta.devices[gpu],
          pools: copy(meta.deviceProfiles[gpu].pools),
          idle: 0,
        };

        remember();
        (draft.extra ??= []).push(g);
        groupIndex = draft.extra.length;
        await autoPlace(groupIndex);
        break;
      }
      case 'removeGroup':
        remember();
        draft.extra.splice(+v - 1, 1);
        groupIndex = 0;
        render();
        break;
      case 'stock':
        remember();
        {
          const g = selectedGroup(),
            ref = copy(meta.deviceProfiles[g.gpu].pools[v]);
          ref.cards = Math.floor(g.pools[v].cards / ref.size) * ref.size;
          g.pools[v] = ref;
          if (g.gpu === '自定义') seedCustomPools(g);
        }
        await autoPlace(groupIndex, true);
        break;
      case 'alpha':
        remember();
        draft.dynamic = v === 'boost';
        render();
        break;
      case 'addBand':
        if (draft[v].length < 8) {
          remember();
          const field = v === 'inputBands' ? 'prompt' : 'visible';
          if (!draft[v].length) {
            draft[field] = 0;
            draft[v] =
              v === 'inputBands'
                ? [
                    [500, 1200, 70],
                    [1201, 2500, 30],
                  ]
                : [
                    [80, 160, 70],
                    [161, 480, 30],
                  ];
          } else draft[v].push([100, 200, 10]);
          render();
        }
        break;
      case 'delBand': {
        let [key, i] = v.split('-');
        remember();
        draft[key].splice(+i, 1);
        render();
        break;
      }
      case 'addStage':
        if (draft.steps.length < 8) {
          remember();
          draft.steps.push({ seconds: 10, rate: 10 });
          render();
        }
        break;
      case 'removeStage':
        if (draft.steps.length > 1) {
          remember();
          draft.steps.splice(+v, 1);
          render();
        }
        break;
      case 'metric':
        metric = v;
        render();
        break;
      case 'pool':
        locate(v);
        break;
      case 'locate':
        locate();
        break;
      case 'all':
        focus = 'all';
        offset = 0;
        filter = 'all';
        cursorOnly = false;
        search = '';
        nav('trace');
        break;
      case 'monitorTab':
        monitorTab = v;
        render();
        break;
      case 'simTab':
        simTab = v;
        render();
        break;
      case 'hw':
        hwModel = v;
        render();
        break;
      case 'returns':
        returnFlow = !returnFlow;
        render();
        break;
      case 'statMode':
        summaryMode = v === 'full';
        render();
        break;
      case 'restart':
        beginLive(true);
        offset = 0;
        render();
        break;
      case 'play':
        playing = !playing;
        if (playing && live?.failed) {
          beginLive(true);
          render();
          break;
        }
        sync();
        break;
      case 'inspect':
        await inspect(+v);
        break;
      case 'turn':
        turn = +v;
        showStep();
        break;
      case 'closeDrawer':
        $('drawer').close();
        break;
      case 'traceJSON':
        download(taskId(trace.id) + '.json', { run: run.id, config: run.config, trace });
        break;
      case 'prev':
        offset = Math.max(0, offset - 12);
        drawTasks();
        break;
      case 'next':
        offset += 12;
        drawTasks();
        break;
      case 'csv':
        download(
          'finroute-' + run.id + '.csv',
          '\ufeffID,Source,Arrival,End,SystemSeconds,QueueSeconds,Correct,Turns,Path,Retries,Switches,OutputTokens,CachedTokens\n' +
            taskRows()
              .map((r) => [taskId(r[0]), ...r.slice(1)].join(','))
              .join('\n'),
        );
        break;
      case 'pin':
        pin(v, 'A');
        break;
      case 'pinB':
        pin(v, 'B');
        break;
      case 'currentA':
        pin(run.id, 'A');
        break;
      case 'currentB':
        pin(run.id, 'B');
        break;
      case 'reopen':
        await loadRun(v);
        remember();
        draft = copy(run.config);
        nav('home');
        break;
      case 'reuse':
      case 'use':
        $('modal').close();
        remember();
        draft = copy((k === 'use' ? plans[+v] : record(v)).config);
        nav(['sim', 'hardware'].includes(page) ? page : 'policy');
        break;
      case 'delete':
        if (confirm('删除该保存方案？')) {
          plans.splice(+v, 1);
          store('plans', plans);
          render();
        }
        break;
      case 'exportAB':
        download('finroute-AB.json', { A, B });
        break;
      case 'exportPlan':
      case 'exportDraft':
        download('finroute-plan.json', k === 'exportPlan' ? plans[+v].config : draft);
        break;
      case 'exportPerf':
        download('hardware.json', {
          gpu: selectedGroup().gpu,
          memory: selectedGroup().memory,
          referenceContext: 2048,
          models: hardwareNames(),
          pools: selectedGroup().pools,
        });
        break;
      case 'importPerf':
        upload((x, full) => {
          const c = selectedGroup(full);
          if (x.gpu !== c.gpu || x.memory !== c.memory) throw Error('GPU 型号或显存不匹配');
          for (const m of keys) {
            if (
              x.referenceContext !== 2048 ||
              JSON.stringify(x.models?.[m]) !== JSON.stringify(hardwareNames()[m])
            )
              throw Error(m + ' 池模型、精度或上下文不匹配');
            c.pools[m] = { ...x.pools[m], cards: c.pools[m].cards };
          }
        });
        break;
      case 'importPlan':
        upload((x, c) => {
          if (!x || typeof x !== 'object') throw Error('请选择方案文件');
          for (const k in c) delete c[k];
          for (const k of Object.keys(x)) {
            if (!Object.hasOwn(meta.defaults, k)) throw Error('不支持的字段');
            c[k] = x[k];
          }
        });
        break;
      case 'template':
        download('router-template.json', await api('template'));
        break;
      case 'pred':
        upload((x, c) => {
          c.custom = x;
          c.router = 'custom';
          c.calibrate = false;
          c.source = 'ConvFinQA';
        });
        break;
    }
  } catch (e) {
    notify(e.message, true);
  }
});
window.onhashchange = () => {
  if (
    !run &&
    !busy &&
    meta &&
    !['#lab', '#sim', '#hardware', '#history', '#policy'].includes(location.hash)
  ) {
    simulate();
  }
  if (!sections['观测平台'].includes(location.hash.slice(1))) pause();
  if (location.hash !== '#trace' && location.hash !== '#monitor') focus = 'all';
  document.body.classList.remove('menu');
  $('mask').hidden = true;
  $('main').scrollTop = 0;
  $$('.workBlock').forEach((x) => (x.scrollTop = 0));
  render();
};
// Chart dimensions also change when navigation wraps or a draft warning appears.
const chartResize = new ResizeObserver(() => {
  redraw();
  if ($('network')) drawNetwork();
});
chartResize.observe($('main'));
window.onresize = () => {
  redraw();
  if ($('network')) drawNetwork();
};
async function init() {
  const current = await api('meta');
  if (!current.deviceProfiles || !Array.isArray(current.defaults?.extra)) {
    $('run').disabled = true;
    throw Error('后端版本过旧。请在项目根目录运行 python3 -m finroute 重启服务，再刷新页面。');
  }
  meta = current;
  gridRows = await api('grid').catch(() => []);
  draft = copy(meta.defaults);
  historyLog = read('log', []);
  plans = read('plans', []);
  A = read('A', null);
  B = read('B', null);
  render();
  if (historyLog.length) {
    try {
      await loadRun(historyLog[0].id);
      draft = copy(run.config);
      render();
      return;
    } catch {}
  }
  if (page !== 'lab') await simulate();
}
init().catch((e) => {
  $('main').textContent = e.message;
  notify(e.message, true);
});

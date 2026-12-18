import { FORWARD_SECONDS, PREVIEW_SECONDS, traceSources, phase, geometry, drawReturn } from "./return-flow.js";
const $ = (id) => document.getElementById(id);
const tiers = [
  { id: "H", name: "DeepSeek-V4-Flash", cards: 36, count: 9, color: "#b398ff" },
  { id: "M", name: "Qwen4-35B-A3B", cards: 10, count: 10, color: "#75baff" },
  { id: "L", name: "Qwen3.5-4B", cards: 2, count: 2, color: "#5de2ca" },
];
const tones = { low: "#5de2ca", high: "#b398ff", repair: "#ffb568", upgrade: "#75baff" };
const sources = ["新任务", "沿用模型", "切换模型", "重新生成"];
const SWITCH = 2, REGENERATE = 3;
const predictive = (policy) => policy === "predict";
const policies = {
  predict: "每一步都从答对率达标的方案中，选出预计耗时最短的一个。",
  joint: "根据问题关键词粗略判断任务难度，选择模型和思考档位。",
  model: "查值、运算、比例分别用小、中、大模型。保持轻档。",
  entry_step: "首问决定模型，后续只调思考强度。",
  H: "全程使用大模型高档，包括重新生成。中、小模型不参与。",
};
// The existing API calls this field "users". Open traffic uses tasks/min,
// while fixed concurrency uses the number of outstanding tasks.
const loads = { light: 450, busy: 650, near: 945 };
const concurrency = { light: 450, busy: 650, near: 800, heavy: 900 };
const population = { light:800, busy:2400, near:4000 };
const presetsFor = cfg => cfg.pace ? population : cfg.fixed ? concurrency : loads;
export const phaseNames = ["高峰", "低峰", "中流量"];
const phaseLabel = (p, people) => people ? fmtCount(p.count) + " 人" : (p.count / 60).toFixed(2) + " 项/秒";
const fmtCount = n => n.toLocaleString("en-US");
const alphaNames = {boost:"余量增强", guard:"排队保护", ramp:"按批量调节", fixed:"固定 α"};
const alphaNotes = {
  boost: "有空余容量时，提高同批延迟的权重，接近饱和时恢复至 1。",
  guard: "若分流会增加当前请求的预计排队时间，本次 α 降为 0。",
  ramp: "根据候选副本的请求数调整 α，全部需要排队时降低权重。",
  fixed: "拖动滑块调节 α。值越大，越重视其他请求的额外等待。",
};

// A decision is visible only after its simulated timestamp. The trace includes
// warm-up, and is searchable in either direction when scrubbing the player.
function displayAlpha(trace, seconds) {
  const now = Math.floor(seconds * 1e6);
  let lo = 0, hi = trace.length;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (trace[mid][0] <= now) lo = mid + 1;
    else hi = mid;
  }
  const i = lo - 1;
  const line = $("alpha-line");
  if (line.index === i && line.trace === trace) return;
  line.index = i;
  line.trace = trace;
  const val = i < 0 ? null : trace[i][1];
  $("alpha-value").textContent = val === null ? "—" : val.toFixed(2);
  const points = [];
  for (let j = Math.max(0, i - 19); j <= i; j++) {
    points.push((59 - (i - j) * 3) + "," + (21 - trace[j][1] * 9).toFixed(2));
  }
  line.setAttribute("d", points.length ? "M" + points.join(" L") : "");
  $("alpha-point").setAttribute("visibility", i < 0 ? "hidden" : "visible");
  if (i >= 0) $("alpha-point").setAttribute("cy", 21 - val * 9);
}
const paceNames = {fast:"快速浏览", normal:"常规阅读", careful:"仔细核对"};
const newSeed = () => 1 + crypto.getRandomValues(new Uint32Array(1))[0] % 999999;
const routerNames = {keyword:"关键词估计",simulated:"模拟预测"};
const routerInfo = new Map();
const sourceNotes = {
  routefm:"RouteFM 预测十个档位的答对率，系统从达标方案中选出预计耗时最短的一个。",
  keyword:"按关键词估计每轮难度，再从达标方案中选出预计耗时最短的一个。",
  simulated:policies.predict,
};
const defaults = { synthetic:false, historical:false, seed:newSeed(), regenerate: null, local: true, tuned: 3, users: loads.near, fixed: false, input: null, visible: null, horizon: 30, warmup: 180, gap: 1, cache: true, mix: [39, 33, 28], target: null };
const field = (k) => $(k === "cache" ? "warm" : k);
const editable = Object.keys(defaults).filter(k => !["mix","fixed","local","target"].includes(k));
const baseCards = tiers.map((tier) => tier.cards);

function allocationControl(commit, difficulty = false) {
  const rail = $(difficulty ? "difficulty-slider" : "allocation-slider");
  const left = $(difficulty ? "easy" : "hcards"),
    right = $(difficulty ? "easyMedium" : "hmBoundary");
  const total = Number(left.max);
  let drag = null;
  function read() {
    const h = Number(left.value),
      end = Number(right.value);
    return [h, end - h, total - end];
  }
  function preview() {
    const [h, m, l] = read();
    const ids = difficulty ? ["mix-e","mix-m","mix-h"] : ["alloc-h","alloc-m","alloc-l"];
    ids.forEach((id,i) => $(id).textContent = [h,m,l][i] + (difficulty ? "%" : ""));
    rail.style.setProperty("--first", (h / total) * 100 + "%");
    rail.style.setProperty("--second", ((h + m) / total) * 100 + "%");
    rail.classList.toggle("close-handles", (m * rail.clientWidth) / total < 21);
    if (difficulty) {
      left.setAttribute("aria-valuetext", `简单 ${h}%，中等 ${m}%`);
      right.setAttribute("aria-valuetext", `中等 ${m}%，困难 ${l}%`);
      return;
    }
    left.setAttribute("aria-valuetext", "大模型 " + h + " 卡，中模型 " + m + " 卡");
    right.setAttribute("aria-valuetext", "中模型 " + m + " 卡，小模型 " + l + " 卡");
  }
  function set(cards) {
    left.value = cards[0];
    right.value = cards[0] + cards[1];
    preview();
  }
  function update(input) {
    if (Number(left.value) > Number(right.value)) {
      if (input === left) right.value = left.value;
      else left.value = Math.floor(Number(right.value) / Number(left.step)) * Number(left.step);
    }
    preview();
  }
  function position(event) {
    const rect = rail.getBoundingClientRect();
    return Math.min(total, Math.max(0, (total * (event.clientX - rect.left)) / rect.width));
  }
  function move(event) {
    if (drag?.pointer !== event.pointerId) return;
    const input = drag.input;
    input.value = Math.round(position(event) / Number(input.step)) * Number(input.step);
    update(input);
  }
  rail.onpointerdown = (event) => {
    if (drag || event.button !== 0) return;
    const p = position(event);
    const nearest = Math.abs(p - left.value) < Math.abs(p - right.value) ? left : right;
    const input = event.target.dataset.handle ? $(event.target.dataset.handle) : nearest;
    drag = { input, pointer: event.pointerId, original: read() };
    rail.setPointerCapture(event.pointerId);
    input.focus({ preventScroll: true });
    event.preventDefault();
    move(event);
  };
  rail.onpointermove = move;
  rail.onpointerup = (event) => {
    if (drag?.pointer !== event.pointerId) return;
    move(event);
    drag = null;
    commit(read());
  };
  rail.onlostpointercapture = () => {
    if (drag) set(drag.original);
    drag = null;
  };
  for (const input of [left, right]) {
    input.oninput = () => update(input);
    input.onchange = () => commit(read());
  }
  if (!difficulty) $("reset-allocation").onclick = () => {
    set(baseCards);
    commit(read());
  };
  new ResizeObserver(preview).observe(rail);
  set(difficulty ? defaults.mix : baseCards);
  return difficulty ? { set, read } : set;
}

function unpack(raw) {
  // Timestamps are microseconds. Waiting calls and unfinished calls have open ends.
  const calls = raw.calls.map(
    ([
      task,
      turn,
      pool,
      replica,
      high,
      arrival,
      start,
      done,
      last,
      correct,
      retry,
      switched,
      cached,
      level,
      visible,
      thinking,
    ]) => ({
      task,
      turn,
      pool,
      replica,
      level: (level ?? (high ? "高档" : "轻档")) + (retry ? " · 重新生成" : "") + (switched ? " · 切换模型" : "") + ` · 回答 ${visible} / 思考 ${thinking}`,
      effort: retry ? "repair" : high ? "high" : "low",
      switched,
      correct,
      cached,
      arrival: arrival / 1e6,
      start: start === null ? Infinity : start / 1e6,
      done: done === null ? Infinity : done / 1e6,
      last,
      source: retry ? REGENERATE : turn === 1 ? 0 : switched ? SWITCH : 1,
    }),
  );
  traceSources(calls);
  const first = raw.arrivals
    ? raw.arrivals.map((t) => ({ arrival: t / 1e6 }))
    : calls.filter((c) => c.source === 0);
  return { calls, first, cases: raw.cases, rate: raw.rate, horizon: raw.horizon };
}

function makePool(tier) {
  const el = document.createElement("div");
  el.className = "pool";
  el.style.setProperty("--color", tier.color);
  el.innerHTML =
    '<div class="pool-name">' +
    tier.name +
    "<small>" +
    tier.cards +
    " 张卡 · " +
    tier.count +
    " 个副本</small></div>" +
    '<div class="bank"></div><div class="counts">运行<b></b><br>排队<b class="wait"></b></div>';
  $("pools").append(el);
  return { ...tier, el, meters: [], counts: el.querySelectorAll(".counts b") };
}

function resizePool(pool, cards) {
  const concurrency = pool.limit;
  // One CSS pixel for each request and one for each separator, plus pool insets.
  pool.el.parentElement.style.setProperty("--min-" + pool.id, (2 * concurrency + 9) + "px");
  pool.cards = cards;
  pool.count = pool.id === "H" ? cards / 4 : cards;
  pool.el.querySelector("small").textContent = cards + " 张卡 · " + pool.count + " 个副本";
  pool.el.classList.toggle("offline", !cards);
  const bank = pool.el.querySelector(".bank");
  bank.replaceChildren();
  bank.classList.toggle("compact", pool.count > 14);
  pool.meters = Array.from({ length: pool.count }, () => {
    const meter = document.createElement("div");
    meter.className = "meter";
    meter.innerHTML = "<i></i>".repeat(concurrency);
    bank.append(meter);
    return meter;
  });
  for (const counter of pool.counts) counter.textContent = "–";
}

function renderPool(pool, active, waiting) {
  const running = active.reduce((total, items) => total + items.length, 0);
  pool.counts[0].textContent = running;
  const summary = pool.el.querySelector("small");
  const label = pool.cards + " 卡 · " + pool.count + " 副本" +
    (pool.count ? " · 并发 " + Math.round(100 * running / (pool.count * pool.limit)) + "%" : "");
  if (summary.textContent !== label) summary.textContent = label;
  summary.title = "运行中的调用数占并发槽位的比例";
  pool.counts[1].textContent = waiting.reduce((sum, n) => sum + n, 0);
  pool.meters.forEach((meter, i) => {
    const items = active[i];
    const signature = items.map((c) => c.id + c.level).join(",") + "|" + waiting[i];
    if (meter.dataset.state === signature) return;
    meter.dataset.state = signature;
    const label = pool.id + "-" + String(i).padStart(2, "0");
    meter.title =
      label +
      " · 运行 " +
      items.length + " / " + pool.limit +
      " · 排队 " +
      waiting[i] +
      items.map((c) => "\n" + c.id + " · " + c.level + " · " + c.caseId).join("");
    for (let j = 0; j < meter.children.length; j++) {
      meter.children[j].style.background = j < items.length ? tones[items[j].effort] : "#25354b";
    }
  });
}

// The packet and its guide share the same cubic path.
function point(a, b, t) {
  const u = 1 - t;
  return [
    a[0] + (b[0] - a[0]) * (1.5 * t * u * u + 1.5 * t * t * u + t * t * t),
    a[1] + (b[1] - a[1]) * (3 * u * t * t + t * t * t),
  ];
}
function curve(ctx, a, b, color) {
  const mid = (a[0] + b[0]) / 2;
  ctx.beginPath();
  ctx.moveTo(...a);
  ctx.bezierCurveTo(mid, a[1], mid, b[1], ...b);
  ctx.strokeStyle = color;
  ctx.lineWidth = 1.6;
  ctx.stroke();
}

export function createCluster({ surface, particle, stat, fmt, change, redraw }) {
  const toggle = $("return-flow");
  const storageKey = "finroute.w2.showReturn";
  let loop = true;
  let layoutKey, rail;
  const returnColors = { 1: "#b0cada", [SWITCH]: tones.upgrade, [REGENERATE]: tones.repair };
  for (const tier of tiers) returnColors[tier.id] = tier.color;
  function syncLoop() {
    toggle.setAttribute("aria-checked", String(loop));
    $("streams").parentElement.classList.toggle("show-return", loop);
    $("streams").setAttribute("aria-label", loop
      ? "首轮从左侧进入，后续请求从上一次执行的模型池沿外侧回流，再经过路由器"
      : "按每一步的路由结果流向目标模型池");
  }
  try { loop = localStorage.getItem(storageKey) !== "off"; } catch { /* Private mode */ }
  syncLoop();
  toggle.onclick = () => {
    loop = !loop;
    syncLoop();
    try { localStorage.setItem(storageKey, loop ? "on" : "off"); } catch { /* Session only */ }
    redraw();
  };

  const loadButtons = [...$("loads").children];
  const levels = new Map(loadButtons.filter(b => b.dataset.load in loads).map(b => [loads[b.dataset.load], b.textContent]));
  const levelName = count => levels.get(count) ?? "自定义";
  const levelPicker = $("traffic-level");
  for (const [count, name] of levels) levelPicker.add(new Option(name, count));
  const custom = new Option("自定义", "");
  custom.disabled = true;
  levelPicker.add(custom);
  const waveDefaults = {horizon: 40, warmup: 300};
  const waveTiming = {...waveDefaults};
  const isWave = () => load === "heavy" && !settings.fixed;
  let load = "near",
    data;
  const cache = new Map();
  let settings = { ...defaults, pace:null };
  const pools = Object.fromEntries(tiers.map((t) => [t.id, makePool(t)]));
  const slotSummary = () => tiers.map(tier=>pools[tier.id].limit).join(" / ");
  const metrics = [
    "在途任务",
    "回放已完成",
    "排队调用",
    "切换模型",
    "重新生成",
    "近60秒 · 正确/秒",
    "近60秒 · 准确率",
    "近60秒 · 均耗时",
  ];
  $("metrics").innerHTML = metrics.map((label) => stat(label, "—")).join("");
  $("settings").disabled = true;
  const values = $("metrics").querySelectorAll("b");

  let cards = baseCards;
  function layout(next) {
    return next.map((n, i) => [n, i === 0 ? n / 4 : n]);
  }
  function updatePools(next) {
    tiers.forEach((tier, i) => resizePool(pools[tier.id], next[i]));
    $("rep-total").textContent = layout(next).reduce((sum, [, count]) => sum + count, 0);
  }
  const setCards = allocationControl((next) => {
    if (cards.every((n, i) => n === next[i])) return;
    cards = next;
    updatePools(next);
    change(undefined, 450);
  });

  const mixSlider = allocationControl(() => {}, true);
  let presets;
  let draft, initial;
  function restoreForm(config, reference, reset = false) {
    const wave = isWave();
    draft = wave ? {...config, ...(reset ? waveDefaults : waveTiming)} : {...config};
    for (const option of $("horizon").options) {
      option.hidden = wave ? +option.value === 30 : [40, 240].includes(+option.value);
      option.disabled = option.hidden;
    }
    $("phase-info").hidden = !wave;
    if (wave) $("phase-info").textContent = "分时流量 · " + phaseSummary(data);
    mixSlider.set(config.mix);
    const smart = predictive($("policy").value);
    $("synthetic").disabled = Boolean(config.pace);
    $("gap").parentElement.hidden = smart;
    $("warm").parentElement.classList.toggle("wide-field", smart);
    for (const k of editable)
      field(k).value = ["cache","local","tuned","synthetic","historical"].includes(k) ? Number(draft[k]) : (draft[k] ?? reference[k]);
    sourceLabel();
    updateTiming();
    $("regenerate").oninput();
    $("quality-note").textContent=config.pace ? "上一轮回复后再阅读、思考和输入。选择使用节奏会改变请求间隔。" : "使用同一批任务比较调度方式。仿真按实际回答传递上游错误。";
    $("pace-field").hidden=!config.pace;
    $("pace").value=config.pace || "normal";
    $("flow-label").parentElement.hidden=wave || Boolean(config.pace);
    $("count-label").textContent=config.pace ? "活跃人数（60–5,600）" : "在途任务数（60–2,400）";
    $("users").max=config.pace ? 5600 : 2400;
    $("concurrency-field").hidden = wave || !(config.fixed || config.pace);
    $("level-field").hidden = wave || Boolean(config.fixed || config.pace);
    $("users").disabled = wave || !(config.fixed || config.pace);
    levelPicker.value = levels.has(config.users) ? config.users : "";
    $("flow-label").textContent = config.fixed ? "压测方式" : "每秒新任务（项）";
    $("request-rate").disabled = wave || Boolean(config.fixed || config.pace);
    $("request-rate").placeholder = config.fixed ? "30 秒升至目标，完成即补入" : "";
    $("request-rate").value = config.fixed ? "" : (draft.users / 60).toFixed(2);
    initial = Object.fromEntries(editable.map((k) => [k, Number(field(k).value)]));
    for (const k of ["input", "visible"])
      $(k + "-mode").textContent = draft[k] === null ? "模拟均值" : "固定";
  }
  function valueFor(k) {
    const value = Number(field(k).value);
    if (["cache","local","synthetic","historical"].includes(k)) return Boolean(value);
    return draft[k] === null && value === initial[k] ? null : value;
  }
  for (const k of ["input", "visible"])
    field(k).oninput = () => {
      $(k + "-mode").textContent = valueFor(k) === null ? "模拟均值" : "固定";
    };
  $("regenerate").oninput = () => {
    const slider = $("regenerate");
    $("regenerate-out").value = slider.value + "%";
    slider.style.setProperty("--fill", (100 * slider.valueAsNumber / Number(slider.max)) + "%");
  };
  levelPicker.onchange = () => {
    $("users").value = levelPicker.value;
    $("request-rate").value = (Number(levelPicker.value) / 60).toFixed(2);
  };
  $("request-rate").oninput = () => {
    const perMinute = Math.round($("request-rate").valueAsNumber * 60);
    $("users").value = Number.isFinite(perMinute) ? perMinute : "";
    levelPicker.value = levels.has(perMinute) ? perMinute : "";
  };
  $("request-rate").onchange = () => {
    if ($("request-rate").validity.valid && $("users").value)
      $("request-rate").value = ($("users").valueAsNumber / 60).toFixed(2);
  };
  function updateTiming() {
    const external = predictive($("policy").value) && $("router").value !== "simulated";
    const original = $("synthetic").value === "0";
    const router = $("router").value;
    $("tuned").disabled = external && original;
    if ($("tuned").disabled) $("tuned").value = "3";
    $("timing-row").hidden = !(external && original && router !== "keyword");
    const item = routerInfo.get(router);
    $("timing-note").textContent = item ? item.label + " 约 " + Math.round(item.ms) + " ms / 轮" : "";
    if (external && !original) $("mix-help").textContent = "模拟对话没有离线预测，应用后将自动切换到模拟预测。";
  }
  function sourceLabel() {
    const synthetic = $("synthetic").value === "1";
    $("mix-label").textContent = synthetic ? "每轮难度概率" : "整题难度占比";
    $("mix-help").textContent = synthetic ? "每轮都可能变简单或变难。实际比例随抽样波动。" : "按整段对话抽题，保留原始轮次和依赖。";
  }
  $("synthetic").onchange = () => {
    sourceLabel();
    updateTiming();
    const simulated = $("synthetic").value === "1";
    mixSlider.set(simulated === draft.synthetic ? draft.mix : simulated ? [55,35,10] : defaults.mix);
  };
  $("resample").onclick = () => {
    let seed;
    do { seed = newSeed(); } while (seed === settings.seed);
    settings.seed = seed;
    change();
  };
  $("settings").onclick = () => {
    restoreForm(settings, data.reference);
    $("config").showModal();
  };
  $("tune").onreset = (e) => {
    e.preventDefault();
    restoreForm({ ...defaults, seed: settings.seed, fixed: settings.fixed, pace:settings.pace ? "normal":null, users: presetsFor(settings)[isWave() ? "near" : load] }, presets[isWave() ? "near" : load], true);
  };
  $("tune").onsubmit = (e) => {
    e.preventDefault();
    for (const k of editable) {
      if (isWave() && Object.hasOwn(waveTiming, k)) waveTiming[k] = valueFor(k);
      else settings[k] = valueFor(k);
    }
    settings.mix = mixSlider.read();
    if(settings.pace) settings.pace=$("pace").value;
    if (settings.synthetic || settings.tuned !== 3) $("router").value = "simulated";
    syncRouter();
    if (!isWave()) load = selectedLevel();
    $("config").close();
    markLoad();
    change();
  };
  function selectedLevel() {
    const counts = presetsFor(settings);
    return Object.keys(counts).find(key => counts[key] === settings.users) ?? "near";
  }
  function markLoad() {
    $("flow-mode").value = settings.pace ? "people" : settings.fixed ? "fixed" : "open";
    for (const b of loadButtons) {
      if (b.dataset.load === "heavy" && !settings.fixed) {
        b.textContent = "分时流量";
        b.title = "高峰 → 低峰 → 中流量，时长比例为 4 : 3 : 5";
        b.setAttribute("aria-pressed", isWave());
        continue;
      }
      const count = presetsFor(settings)[b.dataset.load];
      b.setAttribute("aria-pressed", !isWave() && settings.users === count);
      b.textContent = settings.pace ? fmt(count) + " 人" : settings.fixed ? String(count) : levelName(count);
      b.title = settings.pace ? fmt(count) + " 位独立用户，逐轮等待回复" : settings.fixed ? count + " 项在途" : "平均每秒 " + (count / 60).toFixed(2) + " 项新任务";
    }
  }
  markLoad();
  for (const btn of loadButtons)
    btn.onclick = () => {
      load = btn.dataset.load;
      settings.users = presetsFor(settings)[isWave() ? "near" : load];
      markLoad();
      change();
    };
  $("flow-mode").onchange = () => {
    const people = $("flow-mode").value === "people";
    const previous = presetsFor(settings);
    const wasWave = isWave();
    settings.pace=people ? "normal" : null;
    settings.fixed = $("flow-mode").value === "fixed";
    const next = presetsFor(settings);
    // Map the selected level across modes, without treating a rate as a concurrency limit.
    if (wasWave || isWave() || settings.users === previous[load] || previous === population || next === population)
      settings.users = next[isWave() ? "near" : load];
    if (people) {
      $("policy").value = "predict";
      if (!routerInfo.has($("router").value)) $("router").value="luna";
    }
    syncRouter();
    markLoad();
    change();
  };
  function syncRouter() {
    const smart=predictive($("policy").value);
    $("router-label").hidden=!smart;
    $("policy").disabled=Boolean(settings.pace);
    for (const op of $("router").options) op.disabled = Boolean(settings.pace) && !routerInfo.has(op.value);
    $("alpha-control").hidden = !smart;
    const fixed = $("alpha-mode").value === "fixed";
    $("alpha-trend").toggleAttribute("hidden", fixed);
    $("alpha-slider").hidden = !fixed;
    $("alpha-meter").title = fixed ? "固定 α，范围 0 至 2，松开滑块后重算" : "最近一次路由决策的 α · 折线显示最近 20 次决策";
    $("alpha-mode").title = alphaNotes[$("alpha-mode").value];
    if (fixed) showFixed();
    if (smart && $("router").value !== "simulated") {
      if (settings.synthetic) settings.mix=[...defaults.mix];
      settings.synthetic=false;
      settings.tuned=3;
    }
  }
  function showFixed() {
    const slider = $("alpha-slider");
    $("alpha-value").textContent = slider.valueAsNumber.toFixed(2);
    slider.style.setProperty("--fill", (slider.valueAsNumber * 50) + "%");
  }
  $("alpha-slider").oninput = showFixed;
  $("alpha-slider").onchange = () => { showFixed(); change(); };
  $("alpha-mode").onchange = $("router").onchange = $("policy").onchange = () => {syncRouter(); change()};
  syncRouter();

  async function fetchScenario() {
    const policy = $("policy").value;
    const params = { ...settings, policy, cards, router: $("router").value, local:true };
    if (isWave()) {
      params.wave = true;
      Object.assign(params, waveTiming);
    }
    if (predictive(policy)) {
      params.alpha_mode = $("alpha-mode").value;
      if (params.alpha_mode === "fixed") params.alpha = $("alpha-slider").valueAsNumber;
    }
    const key = JSON.stringify(params);
    if (cache.has(key)) return cache.get(key);
    if (!presets) presets = await (await fetch("/defaults.json")).json();
    const request = { ...params, tuned: params.tuned > 0, refined: params.tuned >= 2, optimized: params.tuned === 3 };
    if (predictive(policy)) request.gap = 1;
    else {
      delete request.pace;
      delete request.target;
      delete request.router;
      delete request.historical;
    }
    const response = await fetch(predictive(policy) ? "/predict" : "/simulate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request),
    });
    if (!response.ok) throw new Error(response.status === 400 ? await response.text() : "仿真生成失败");
    const raw = await response.json();
    if (params.wave && !raw.phases?.length) throw new Error("请重启 W3 Demo 以使用分时流量");
    const replay = { ...unpack(raw), phases: raw.phases || [], trace: raw.alpha_trace, machine:raw.machine_s, stats:raw.stats, routerMs: raw.router_ms, dialogues: raw.dialogues, distribution: raw.distribution, means: raw.answer_means, counts: raw.task_counts, params, reference: raw.reference };
    if (cache.size >= 8) cache.delete(cache.keys().next().value);
    cache.set(key, replay);
    return replay;
  }
  function restore() {
    if (!data) return;
    const { policy, router, alpha_mode, alpha, wave, cards: applied, ...config } = data.params;
    cards = applied;
    setCards(cards);
    if (wave) {
      for (const k of Object.keys(waveTiming)) {
        waveTiming[k] = config[k];
        config[k] = settings[k];
      }
    }
    settings = config;
    load = wave ? "heavy" : selectedLevel();
    updatePools(cards);
    $("policy").value = policy;
    $("router").value = router;
    if (alpha_mode) $("alpha-mode").value = alpha_mode;
    if (alpha != null) $("alpha-slider").value = alpha;
    syncRouter();
    markLoad();
  }
  function phaseSummary(replay) {
    return replay.phases.map((p,i) => phaseNames[i] + " " + phaseLabel(p, replay.params.pace)).join(" → ");
  }
  function details() {
    if (!data) return [];
    const cfg = data.params;
    return [
      [
        cfg.pace ? "用户交互" : cfg.fixed ? "固定并发压测" : "持续请求",
        cfg.wave ? phaseSummary(data) : cfg.pace ? fmt(cfg.users)+" 人 · "+paceNames[cfg.pace]+" · "+data.rate.toFixed(2)+" 段新对话/秒 · "+data.stats.call_rate.toFixed(2)+" 次调用/秒" : cfg.fixed ? fmt(cfg.users) + " 项在途 · 30 秒升至目标，完成即补入" : levelName(cfg.users) + " · " + data.rate.toFixed(2) + " 项/秒 · " + data.horizon + " 秒",
      ],
      [
        "每轮输入 / 可见输出",
        (cfg.input ?? "均值 " + fmt(data.reference.input)) +
          " / " +
          (cfg.visible ?? "均值 " + data.reference.visible) +
          " · 另计思考",
      ],
      ["预热 / 回放", cfg.warmup + " 秒 / " + data.horizon + " 秒"],
      ["任务来源 / 种子", (cfg.synthetic ? "模拟用户对话" : "ConvFinQA 原题") + " · " + cfg.seed],
      [cfg.synthetic ? "每轮概率 · 简 / 中 / 难" : "整题占比 · 简 / 中 / 难", cfg.mix.join("% / ") + "%"],
      ["组批 / 缓存", slotSummary() + " 条 · 2,048 token · " + (cfg.cache ? "同档同副本 30 秒" : "冷启动")],
      ["动画示意", loop ? "外侧回流至多提前 2.3 秒展示，统计按实际入队更新" : "直达路径提前 0.85 秒展示，统计按实际入队更新"],
      ["用户重新生成", `每轮 ${cfg.regenerate}% · 同模型同档 · 最多一次`],
      predictive(cfg.policy)
        ? ["路由方式", routerNames[cfg.router]+" · "+(cfg.alpha_mode === "fixed" ? "固定 α " + cfg.alpha.toFixed(2) : "动态 α · " + alphaNames[cfg.alpha_mode])+" · "+Math.round(data.routerMs)+" ms / 轮"]
        : ["切换 / 能力差距", "2 ms + 传输 + 完整预填充 · " + cfg.gap + "×"],
    ];
  }

  function drawNetwork(t, packets) {
    const el = $("streams");
    const { ctx, w, h } = surface(el);
    const small = w <= 900 && matchMedia("(max-width:900px)").matches;
    const box = el.getBoundingClientRect();
    const hub = [w * (small ? 0.51 : 0.31), h / 2];
    const radius = Math.min(h * 0.18, small ? 35 : 51);
    const labels = sources;
    const origins = labels.map((_, i) => [
      loop ? (small ? 87 : Math.max(120, Math.min(134, w * 0.109))) :
        (small ? 68 : Math.min(130, w * 0.103)),
      h * (0.2 + (0.6 * i) / (labels.length - 1)),
    ]);
    const dest = {}, outlets = {};
    ctx.font = (small ? "11" : "13") + 'px -apple-system, "PingFang SC", sans-serif';
    ctx.textBaseline = "middle";
    ctx.textAlign = "right";
    origins.forEach((a, i) => {
      curve(ctx, a, hub, i === SWITCH ? "#467dad" : i === REGENERATE ? "#84603b" : "#405b75");
      ctx.fillStyle = i === SWITCH ? tones.upgrade : i === REGENERATE ? tones.repair : "#bacbe0";
      ctx.fillText(labels[i], a[0] - 12, a[1]);
      particle(ctx, ...a, ctx.fillStyle, 3);
    });
    for (const [i, pool] of Object.values(pools).entries()) {
      if (!pool.count) continue;
      const rect = pool.el.getBoundingClientRect();
      const target = small
        ? [w - (loop ? 52 : 38), h * (0.2 + 0.3 * i)]
        : [rect.left - box.left, rect.top - box.top + rect.height / 2];
      dest[pool.id] = target;
      if (loop) outlets[pool.id] = [small ? w - 26 : rect.right - box.left, target[1]];
      curve(ctx, hub, target, pool.color + "99");
      particle(ctx, ...target, pool.color, 3);
      if (small) {
        ctx.fillStyle = pool.color;
        ctx.fillText(pool.id, w - (loop ? 33 : 14), target[1]);
      }
    }
    if (loop) {
      const key = JSON.stringify([w, h, small, outlets]);
      if (layoutKey !== key) {
        rail = geometry(w, h, small, outlets, origins);
        layoutKey = key;
      }
      drawReturn(ctx, rail, origins, outlets, packets.filter(p => p.returning), returnColors, small);
    }
    for (const { call: c, returning, progress: fraction } of packets) {
      if (returning) continue;
      const [a, b, f] =
        fraction < 0.48
          ? [origins[c.source], hub, fraction / 0.48]
          : [hub, dest[c.pool], (fraction - 0.48) / 0.52];
      const pt = point(a, b, f);
      ctx.globalAlpha = 0.65;
      ctx.strokeStyle = c.switched ? tones.upgrade : tones[c.effort];
      ctx.lineWidth = 2.3;
      ctx.beginPath();
      ctx.moveTo(...point(a, b, Math.max(0, f - 0.055)));
      ctx.lineTo(...pt);
      ctx.stroke();
      ctx.globalAlpha = 1;
      if (c.switched) particle(ctx, ...pt, tones.upgrade, 4.4);
      particle(ctx, ...pt, tones[c.effort], c.source === REGENERATE ? 3.6 : 2.6);
    }
    ctx.save();
    ctx.translate(...hub);
    const gradient = ctx.createRadialGradient(0, 0, 1, 0, 0, radius * 1.7);
    gradient.addColorStop(0, "#174c52");
    gradient.addColorStop(0.58, "#102e3d");
    gradient.addColorStop(0.59, "#5de2ca33");
    gradient.addColorStop(1, "#5de2ca00");
    ctx.fillStyle = gradient;
    ctx.fillRect(-radius * 2, -radius * 2, radius * 4, radius * 4);
    for (const r of [radius, radius + 7]) {
      ctx.strokeStyle = r === radius ? "#5de2ca" : "#5de2ca69";
      ctx.beginPath();
      ctx.arc(0, 0, r, 0, Math.PI * 2);
      ctx.stroke();
    }
    particle(ctx, Math.cos(t * 1.3) * (radius + 7), Math.sin(t * 1.3) * (radius + 7), tones.low, 3);
    ctx.textAlign = "center";
    ctx.fillStyle = "#a3fbe9";
    ctx.font = "600 " + (small ? 12 : 15) + 'px -apple-system, "PingFang SC", sans-serif';
    ctx.fillText(
      {
        predict: routerNames[data.params.router],
        H: "固定大模型",
        joint: "固定规则",
        model: "只换模型",
        entry_step: "只调思考",
      }[data.params.policy] ?? "固定路由",
      0,
      0,
      radius * 1.8,
    );
    ctx.restore();
  }

  function draw(t) {
    if (!data || $("cluster").hasAttribute("aria-busy")) return;
    const active = {},
      waiting = {};
    for (const pool of Object.values(pools)) {
      active[pool.id] = Array.from({ length: pool.count }, () => []);
      waiting[pool.id] = Array(pool.count).fill(0);
    }
    if (data.phases.length) {
      const i = data.phases.findLastIndex(p => t >= p.start);
      const stage = data.phases[i];
      if (data.stage !== i) {
        data.stage = i;
        $("rate").textContent = phaseNames[i] + " · " + phaseLabel(stage, data.params.pace);
        $("rate").title = phaseSummary(data);
        Array.from($("phase-nav").children).forEach((btn,j) => btn.setAttribute("aria-current", i === j ? "step" : "false"));
      }
    }
    const start = data.params.warmup;
    t += start;
    if (data.trace && data.params.alpha_mode !== "fixed") displayAlpha(data.trace, t);
    const recentStart = t - 60;
    let prior = 0, recent = 0, rolling = 0, cumulative = 0;
    let entered = 0,
      complete = 0,
      correct = 0,
      queued = 0,
      repairs = 0,
      switches = 0;
    while (entered < data.first.length && data.first[entered].arrival <= t) entered++;
    const packets = [];
    for (const c of data.calls) {
      if (c.arrival > t) {
        if (c.arrival > t + (loop ? PREVIEW_SECONDS : FORWARD_SECONDS)) break;
        const motion = phase(c, t, loop);
        if (motion) packets.push({ call: c, ...motion });
        continue;
      }

      if (c.arrival >= start) {
        if (c.source === REGENERATE) repairs++;
        if (c.switched) switches++;
      }
      if (c.done <= t) {
        if (c.last) {
          const elapsed = data.machine ? data.machine[c.task] : c.done - data.first[c.task].arrival;
          cumulative += elapsed;
          if (c.done < start) prior++;
          else complete++;
          if (c.done > recentStart) {
            recent++;
            correct += c.correct;
            rolling += elapsed;
          }
        }
      } else if (c.start <= t) {
        active[c.pool][c.replica].push({
          id: "T" + c.task + " / " + c.turn,
          level: c.level,
          effort: c.effort,
          caseId: data.dialogues ? data.cases[c.task] + " · " + data.dialogues[c.task][c.turn-1].slice(0,2).join(" · ") : data.cases[c.task],
        });
      } else {
        queued++;
        waiting[c.pool][c.replica]++;
      }
    }
    for (const p of Object.values(pools)) renderPool(p, active[p.id], waiting[p.id]);
    if (data.params.fixed) {
      $("rate").textContent = fmt(entered - complete - prior) + " 项在途 · " + (t < 30 ? "升压中" : "完成即补入");
    }
    const figures = [entered - complete - prior, complete, queued, switches, repairs].map(fmt);
    figures.push(
      t ? (correct / Math.min(60,t)).toFixed(2) : "—",
      recent ? ((correct / recent) * 100).toFixed(1) + "%" : "—",
    );
    figures.push(recent ? (rolling / recent).toFixed(2) + " s" : "—");
    figures.forEach((v, i) => {
      if (values[i].textContent !== v) values[i].textContent = v;
    });
    values[0].title = data.params.pace ? "从首问提交到末轮回复，含阅读和追问准备中的对话" : "已提交但尚未完成，包含预热阶段带入的任务";
    values[1].title = "回放开始后完成的任务，包含预热阶段带入的任务";
    values[5].title = "最近 60 秒内每秒答对的任务数；启动不足 60 秒时按实际时长计算";
    values[6].title = `近 60 秒答对 ${fmt(correct)} / 已完成 ${fmt(recent)}`;
    values[7].title = `近 60 秒完成 ${fmt(recent)} 项，含排队与重新生成。含预热的累计均耗时 ${complete+prior ? (cumulative/(complete+prior)).toFixed(2)+" s":"—"}`;
    drawNetwork(t, packets);
  }

  return {
    configure(values, models, menu) {
      for (const [id, item] of Object.entries(menu)) {
        routerInfo.set(id, item);
        routerNames[id] = item.label;
        const option = new Option(item.label, id);
        option.title = item.version;
        $("full-options").append(option);
        sourceNotes[id] ??= item.label + " 预测每轮难度，系统结合排队和缓存选择达标的最快方案。";
      }
      $("router").value = "luna";
      syncRouter();
      // A page refreshed against the previous in-memory service must retain its 16 slots.
      models.forEach((model,i) => { pools[tiers[i].id].limit = model.limit ?? 16; });
      updatePools(cards);
      const {optimized, refined, ...base} = values;
      values = {...base, tuned: optimized ? 3 : refined ? 2 : Number(base.tuned)};
      Object.assign(defaults, values);
      Object.assign(settings, values);
      $("regenerate").value = defaults.regenerate;
      $("regenerate").oninput();
    },
    allocation: () => layout(data?.params.cards ?? baseCards),
    load: fetchScenario,
    summary: () => data,
    restore,
    details,
    draw,
    apply(raw) {
      data = raw;
      data.stage = -1;
      $("settings").disabled = false;
      const cfg = data.params;
      $("batch-name").textContent = (cfg.synthetic ? "模拟对话" : "ConvFinQA · 427 轮题库") + " · " + cfg.seed;
      $("rate").title = cfg.pace ? "回放期均值，含追问和重新生成的调用单独计数" : "";
      $("seq-note").textContent = "每列一个副本 · 大 / 中 / 小上限 " + slotSummary();
      const smart = predictive(cfg.policy);
      $("policy-note").textContent = smart
        ? sourceNotes[cfg.router] + (cfg.local ? "" : " 已计入上游风险。")
        : policies[cfg.policy];
      const item = routerInfo.get(cfg.router);
      const method = cfg.router === "routefm"
        ? "根据当前及此前问句预测十档成功率，分数按独立财报校准。"
        : "根据财报、当前问句和标准历史估计运算难度，由代码独立选档。";
      $("source-detail").textContent = !smart ? policies[cfg.policy] : item
        ? item.version + " · 离线预测覆盖 120 段对话、427 轮。" + method + " 调整长度只影响仿真执行，不会重新请求模型。"
        : cfg.router === "keyword" ? "使用 40 段校准对话估计各类关键词对应的难度分布。" : "用假设的难度分类器模拟预测。";
      $("source-detail").textContent += " 执行模型的答题结果来自仿真。";
      if (smart) {
        $("policy-note").textContent = alphaNotes[cfg.alpha_mode];
        $("source-detail").textContent += " α 表示同批其他请求额外等待的权重。" + alphaNotes[cfg.alpha_mode];
      }
      $("metrics").querySelector(".stat small").textContent = cfg.pace ? "进行中对话" : "在途任务";
      values[7].parentElement.querySelector("small").textContent = cfg.pace ? "近60秒 · 系统耗时" : "近60秒 · 均耗时";
      $("policy-note").title = $("policy-note").textContent;
      if (cfg.pace) {
        const [read,type,think,idle]=({normal:[238,52,20,60],fast:[300,65,10,30],careful:[180,40,35,120]})[cfg.pace];
        $("source-detail").textContent += ` 每位用户同一时刻只处理一段对话。阅读和输入基准分别为每分钟 ${read} 和 ${type} 个英文词，每轮平均思考 ${think} 秒，对话间平均休息 ${idle} 秒。仅阅读可见回答。`;
      }
      $("length-note").textContent =
        (cfg.input ? "固定输入 " : "平均输入 ") +
        fmt(cfg.input ?? data.reference.input) +
        (cfg.visible ? " · 固定回答 " : " · 平均回答 ") +
        fmt(cfg.visible ?? data.reference.visible) +
        " · 思考另计 · " +
        (cfg.cache ? "前缀缓存" : "冷启动");
      updatePools(cfg.cards);
      if (!cfg.wave) $("rate").textContent = cfg.pace ? data.rate.toFixed(2)+" 对话/秒 · "+data.stats.call_rate.toFixed(2)+" 调用/秒" : cfg.fixed ? fmt(cfg.users) + " 并发 · 完成即补入" : levelName(cfg.users) + " · " + data.rate.toFixed(2) + " 项 / 秒";
    },
  };
}

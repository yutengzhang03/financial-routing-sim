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
const loads = { light: 450, busy: 650, near: 800, heavy: 900 };
const newSeed = () => 1 + crypto.getRandomValues(new Uint32Array(1))[0] % 999999;
const routerNames = {drex:"Drex Finance", joey:"Joey 1", jev:"Jev",routefm:"RouteFM",keyword:"关键词估计",simulated:"模拟预测"};
const pilotModes = new Map();
const isPilot = cfg => predictive(cfg.policy) && pilotModes.has(cfg.router);
const sourceNotes = {
  drex:"Drex Finance 预测每轮运算难度，系统结合排队和缓存选择达标的最快方案。",
  joey:"Joey 1 预测每轮运算难度，系统结合排队和缓存选择达标的最快方案。",
  jev:"Jev 根据财报和对话判断每轮难度，系统从达标方案中选出预计耗时最短的一个。",
  routefm:"RouteFM 预测十个档位的答对率，系统从达标方案中选出预计耗时最短的一个。",
  keyword:"按关键词估计每轮难度，再从达标方案中选出预计耗时最短的一个。",
  simulated:policies.predict,
};
const defaults = { synthetic:false, historical:false, seed:newSeed(), regenerate: null, local: true, tuned: 3, users: loads.near, fixed: false, input: null, visible: null, horizon: 180, warmup: 300, gap: 1, cache: true, mix: [39, 33, 28], target: null };
const field = (k) => $(k === "cache" ? "warm" : k);
const editable = Object.keys(defaults).filter(k => k !== "mix" && k !== "fixed");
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
  const levels = new Map(loadButtons.map(b => [loads[b.dataset.load], b.textContent]));
  const levelName = count => levels.get(count) ?? "自定义";
  const levelPicker = $("traffic-level");
  for (const [count, name] of levels) levelPicker.add(new Option(name, count));
  const custom = new Option("自定义", "");
  custom.disabled = true;
  levelPicker.add(custom);
  let load = "near",
    data;
  const cache = new Map();
  let settings = { ...defaults };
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
  function restoreForm(config, reference) {
    draft = { ...config };
    mixSlider.set(config.mix);
    const smart = predictive($("policy").value);
    $("target-field").hidden = $("local-field").hidden = !smart;
    $("gap").parentElement.hidden = smart;
    $("warm").parentElement.classList.toggle("wide-field", smart);
    for (const k of editable)
      field(k).value = ["cache","local","tuned","synthetic","historical"].includes(k) ? Number(draft[k]) : (draft[k] ?? reference[k]);
    sourceLabel();
    updateTiming();
    $("regenerate").oninput();
    $("local").onchange();
    $("concurrency-field").hidden = !config.fixed;
    $("level-field").hidden = config.fixed;
    $("users").disabled = !config.fixed;
    levelPicker.value = levels.has(config.users) ? config.users : "";
    $("flow-label").textContent = config.fixed ? "压测方式" : "每秒新任务（项）";
    $("request-rate").disabled = config.fixed;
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
  $("local").onchange = () => {
    $("quality-note").textContent = $("local-field").hidden
      ? "固定规则使用所选解题率与预算，重新生成沿用原模型和档位。"
      : $("local").value === "1"
        ? "按上游正确时的本步能力选模。实际作答仍传递上游错误。"
        : "用上一轮的预计错误率折减本步得分。无方案达标时选得分最高的方案。";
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
    const small = external && original && pilotModes.has(router);
    $("pilot-notice").hidden = !small;
    document.querySelector(".difficulty-control").hidden = small;
    $("tuned").disabled = external && original;
    if ($("tuned").disabled) $("tuned").value = "3";
    $("timing-row").hidden = !(external && original && router !== "keyword");
    $("timing-note").textContent = router === "jev" ? "Jev API 约 819 ms / 轮" : "RouteFM 本机约 254 ms / 轮";
    if (router === "joey" || router === "drex")
      $("timing-note").textContent = routerNames[router] + " 约 " + (router === "joey" ? 934 : 1062) + " ms / 轮";
    if (small) $("timing-note").textContent = routerNames[router] + " 约 " + Math.round(pilotModes.get(router).ms) + " ms / 轮";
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
    restoreForm({ ...defaults, seed: settings.seed, fixed: settings.fixed, users: loads[load] }, presets[load]);
  };
  $("tune").onsubmit = (e) => {
    e.preventDefault();
    for (const k of editable) settings[k] = valueFor(k);
    settings.mix = mixSlider.read();
    if (settings.synthetic || settings.tuned !== 3) $("router").value = "simulated";
    load = Object.keys(loads).find(key => loads[key] === settings.users) ?? load;
    $("config").close();
    markLoad();
    change();
  };
  function markLoad() {
    $("flow-mode").value = settings.fixed ? "fixed" : "open";
    for (const b of loadButtons) {
      const count = loads[b.dataset.load];
      b.setAttribute("aria-pressed", settings.users === count);
      b.textContent = settings.fixed ? String(count) : levelName(count);
      b.title = settings.fixed ? count + " 项在途" : "平均每秒 " + (count / 60).toFixed(2) + " 项新任务";
    }
  }
  markLoad();
  for (const btn of loadButtons)
    btn.onclick = () => {
      load = btn.dataset.load;
      settings.users = loads[load];
      markLoad();
      change();
    };
  $("flow-mode").onchange = () => {
    settings.fixed = $("flow-mode").value === "fixed";
    markLoad();
    change();
  };
  function syncRouter() {
    const smart=predictive($("policy").value);
    $("router-label").hidden=!smart;
    $("router").classList.toggle("long-option", $("router").value === "pilot-drex");
    if (smart && $("router").value !== "simulated") {
      if (settings.synthetic) settings.mix=[...defaults.mix];
      settings.synthetic=false;
      settings.tuned=3;
    }
  }
  $("router").onchange = $("policy").onchange = () => {syncRouter(); change()};
  syncRouter();

  async function fetchScenario() {
    const policy = $("policy").value;
    const params = { ...settings, policy, cards, router: $("router").value };
    const key = JSON.stringify(params);
    if (cache.has(key)) return cache.get(key);
    if (!presets) presets = await (await fetch("/defaults.json")).json();
    const request = { ...params, tuned: params.tuned > 0, refined: params.tuned >= 2, optimized: params.tuned === 3 };
    if (predictive(policy)) request.gap = 1;
    else {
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
    const replay = { ...unpack(raw), routerMs: raw.router_ms, dialogues: raw.dialogues, distribution: raw.distribution, means: raw.answer_means, counts: raw.task_counts, params, reference: raw.reference };
    if (cache.size >= 8) cache.delete(cache.keys().next().value);
    cache.set(key, replay);
    return replay;
  }
  function restore() {
    if (!data) return;
    const { policy, router, cards: applied, ...config } = data.params;
    cards = applied;
    setCards(cards);
    settings = config;
    updatePools(cards);
    $("policy").value = policy;
    $("router").value = router;
    syncRouter();
    markLoad();
  }
  function details() {
    if (!data) return [];
    const cfg = data.params;
    return [
      [
        cfg.fixed ? "固定并发压测" : "持续请求",
        cfg.fixed ? fmt(cfg.users) + " 项在途 · 30 秒升至目标，完成即补入" : levelName(cfg.users) + " · " + data.rate.toFixed(2) + " 项/秒 · " + data.horizon + " 秒",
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
      isPilot(cfg) ? ["共同样本", "4 份财报 · 12 轮，查值、单运算和复合运算各 4 轮"] :
      [cfg.synthetic ? "每轮概率 · 简 / 中 / 难" : "整题占比 · 简 / 中 / 难", cfg.mix.join("% / ") + "%"],
      ["组批 / 缓存", slotSummary() + " 条 · 2,048 token · " + (cfg.cache ? "同档同副本 30 秒" : "冷启动")],
      ["动画示意", loop ? "外侧回流至多提前 2.3 秒展示，统计按实际入队更新" : "直达路径提前 0.85 秒展示，统计按实际入队更新"],
      ["用户重新生成", `每轮 ${cfg.regenerate}% · 同模型同档 · 最多一次`],
      predictive(cfg.policy)
        ? ["首答门槛 / 决策", cfg.target + "% · " + (cfg.local ? "仅评估本步" : "计入上游风险") + " · " + routerNames[cfg.router] + " · " + Math.round(data.routerMs) + " ms / 轮"]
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
    const start = data.params.warmup;
    t += start;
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
          const elapsed = c.done - data.first[c.task].arrival;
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
    values[0].title = "已提交但尚未完成，包含预热阶段带入的任务";
    values[1].title = "回放开始后完成的任务，包含预热阶段带入的任务";
    values[5].title = "最近 60 秒内每秒答对的任务数；启动不足 60 秒时按实际时长计算";
    values[6].title = `近 60 秒答对 ${fmt(correct)} / 已完成 ${fmt(recent)}`;
    values[7].title = `近 60 秒完成 ${fmt(recent)} 项，含排队与重新生成。含预热的累计均耗时 ${complete+prior ? (cumulative/(complete+prior)).toFixed(2)+" s":"—"}`;
    drawNetwork(t, packets);
  }

  return {
    configure(values, models, menu) {
      for (const [id, item] of Object.entries(menu)) {
        pilotModes.set(id, item);
        routerNames[id] = item.label;
        $("pilot-options").append(new Option(item.label + (["pilot-jev","pilot-routefm","pilot-joey","pilot-drex"].includes(id) ? " · 12轮" : ""), id));
        sourceNotes[id] = id === "pilot-routefm" ? sourceNotes.routefm :
          item.label + " 预测每轮难度，系统结合排队和缓存选择达标的最快方案。";
      }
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
      $("settings").disabled = false;
      const cfg = data.params;
      $("batch-name").textContent = (isPilot(cfg) ? "共同样本 · 12 轮" : cfg.synthetic ? "模拟对话" : "ConvFinQA") + " · " + cfg.seed;
      $("seq-note").textContent = "每列一个副本 · 大 / 中 / 小上限 " + slotSummary();
      const smart = predictive(cfg.policy);
      $("policy-note").textContent = smart
        ? sourceNotes[cfg.router] + (cfg.local ? "" : " 已计入上游风险。")
        : policies[cfg.policy];
      $("source-detail").textContent = !smart ? policies[cfg.policy] : ({
        drex:"Drex Max Finance（OpenRouter）离线回放。按财报、当前问句和标准历史预测三类难度，代码独立选档。",
        joey:"Joey 1（OpenRouter）离线回放。按财报、当前问句和标准历史预测三类难度，代码独立选档。",
        jev:"Jev 1.14.0 离线回放。输入包括财报、当前问句和标准历史。使用三类难度分布推算成功率，未使用直接选档结果。",
        routefm:"RouteFM-BGE 本地离线推理。输入为当前和此前问句。十档分数按独立财报校准，关键词先验只用于估计思考长度。",
        keyword:"使用 40 段独立校准对话统计每类关键词对应的难度分布。",
        simulated:"用假设的难度分类器模拟预测，仅用于对照。",
      })[cfg.router] + " 执行模型的答题结果来自仿真。";
      if (smart && ["jev","routefm","drex","joey"].includes(cfg.router)) $("source-detail").textContent += " 120 段对话，共 427 轮。修改长度只影响执行仿真，预测不会重新生成。";
      if (isPilot(cfg)) {
        $("source-detail").textContent = routerNames[cfg.router] + " · 共同样本仅含 4 份财报的 12 个问题。"
          + (cfg.router === "pilot-routefm" ? "复用 RouteFM 已校准的逐档预测。" : "用三类难度分布估算各档答对率，不直接采用模型推荐。")
          + " 每次打乱后循环回放，不增加独立题量。执行模型答题结果来自仿真。";
      }
      $("decision-rule").textContent = smart ? `首答门槛 ${cfg.target}%` + (data.routerMs > 8 ? " · " + Math.round(data.routerMs) + " ms" : "") : "";
      $("policy-note").title = smart
        ? "预计耗时包括排队、模型推理和可能的重新生成。若没有方案达标，就选预计答对率最高的方案。"
        : policies[cfg.policy];
      $("length-note").textContent =
        (cfg.input ? "固定输入 " : "平均输入 ") +
        fmt(cfg.input ?? data.reference.input) +
        (cfg.visible ? " · 固定回答 " : " · 平均回答 ") +
        fmt(cfg.visible ?? data.reference.visible) +
        " · 思考另计 · " +
        (cfg.cache ? "前缀缓存" : "冷启动");
      updatePools(cfg.cards);
      $("rate").textContent = cfg.fixed ? fmt(cfg.users) + " 并发 · 完成即补入" : levelName(cfg.users) + " · " + data.rate.toFixed(2) + " 项 / 秒";
    },
  };
}

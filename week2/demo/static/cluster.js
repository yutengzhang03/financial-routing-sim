const $ = (id) => document.getElementById(id);
const tiers = [
  { id: "H", name: "DeepSeek-V4-Flash", cards: 28, count: 7, color: "#b398ff" },
  { id: "M", name: "Qwen4-35B-A3B", cards: 16, count: 16, color: "#75baff" },
  { id: "L", name: "Qwen3.5-4B", cards: 4, count: 4, color: "#5de2ca" },
];
const tones = { low: "#5de2ca", high: "#b398ff", repair: "#ffb568", upgrade: "#75baff" };
const sources = ["首轮提问", "原池续答", "失败重试", "跨池切换"];
const predictive = (policy) => ["predict", "ideal"].includes(policy);
const policies = {
  predict: "模拟难度信号，按质量约束选择期望耗时最短的方案。",
  ideal: "已知模拟成功概率，按当前快照逐步求解。",
  joint: "按当前问句选择模型与思考档位，重试时升级。",
  model: "按当前问句换模型，始终使用轻档。",
  entry: "首问定模型，全程轻档。",
  entry_step: "首问定模型，每一步独立选档。",
  fixed: "按参考容量绑定模型，全程轻档。",
  step: "按参考容量绑定模型，每一步独立选档。",
  task: "首轮确定模型与思考档位，整段沿用。",
  cascade: "从小模型轻档开始，检出错误后升一级重试。",
  random: "每轮随机选择模型与思考档位。",
  H: "全程大模型高档。",
  M: "全程中模型高档。",
  L: "全程小模型高档。",
};
const loads = { light: 300, near: 900, heavy: 1500 };
const defaults = { users: 900, input: null, visible: null, horizon: 180, gap: 1, cache: true, target: 95 };
const field = (k) => $(k === "cache" ? "warm" : k);
const editable = Object.keys(defaults);
const baseCards = tiers.map((tier) => tier.cards);

function allocationControl(commit) {
  const rail = $("allocation-slider");
  const left = $("hcards"),
    right = $("hmBoundary");
  let drag = null;
  function read() {
    const h = Number(left.value),
      end = Number(right.value);
    return [h, end - h, 48 - end];
  }
  function preview() {
    const [h, m, l] = read();
    $("alloc-h").textContent = h;
    $("alloc-m").textContent = m;
    $("alloc-l").textContent = l;
    rail.style.setProperty("--first", (h / 48) * 100 + "%");
    rail.style.setProperty("--second", ((h + m) / 48) * 100 + "%");
    rail.classList.toggle("close-handles", (m * rail.clientWidth) / 48 < 21);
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
      else left.value = Math.floor(Number(right.value) / 4) * 4;
    }
    preview();
  }
  function position(event) {
    const rect = rail.getBoundingClientRect();
    return Math.min(48, Math.max(0, (48 * (event.clientX - rect.left)) / rect.width));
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
  $("reset-allocation").onclick = () => {
    set(baseCards);
    commit(read());
  };
  new ResizeObserver(preview).observe(rail);
  set(baseCards);
  return set;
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
    ]) => ({
      task,
      turn,
      pool,
      replica,
      level: (level ?? (high ? "高档" : "轻档")) + (retry ? " · 重试" : "") + (switched ? " · 跨池" : ""),
      effort: retry ? "repair" : high ? "high" : "low",
      switched,
      correct,
      cached,
      arrival: arrival / 1e6,
      start: start === null ? Infinity : start / 1e6,
      done: done === null ? Infinity : done / 1e6,
      last,
      source: retry ? 2 : turn === 1 ? 0 : switched ? 3 : 1,
    }),
  );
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

function resizePool(pool, cards, concurrency) {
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
    meter.style.gap = concurrency > 20 ? "0" : "1px";
    bank.append(meter);
    return meter;
  });
  for (const counter of pool.counts) counter.textContent = "–";
}

function renderPool(pool, active, waiting) {
  pool.counts[0].textContent = active.reduce((total, items) => total + items.length, 0);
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
      items.length +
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

export function createCluster({ surface, particle, stat, fmt, change }) {
  let load = "near",
    data;
  const cache = new Map();
  let settings = { ...defaults };
  const pools = Object.fromEntries(tiers.map((t) => [t.id, makePool(t)]));
  const metrics = [
    "累计任务",
    "已完成",
    "排队调用",
    "跨池切换",
    "重试",
    "正确任务 / 秒",
    "模拟准确率",
    "平均耗时",
  ];
  $("metrics").innerHTML = metrics.map((label) => stat(label, "—")).join("");
  $("settings").disabled = true;
  const values = $("metrics").querySelectorAll("b");

  let cards = baseCards;
  function layout(next) {
    return next.map((n, i) => [n, i === 0 ? n / 4 : n]);
  }
  function updatePools(next) {
    tiers.forEach((tier, i) => resizePool(pools[tier.id], next[i], 16));
    $("rep-total").textContent = layout(next).reduce((sum, [, count]) => sum + count, 0);
  }
  const setCards = allocationControl((next) => {
    if (cards.every((n, i) => n === next[i])) return;
    cards = next;
    updatePools(next);
    change(undefined, 450);
  });

  let presets;
  let draft, initial;
  function restoreForm(config, reference) {
    draft = { ...config };
    const smart = predictive($("policy").value);
    $("target-field").hidden = !smart;
    $("gap").parentElement.hidden = smart;
    for (const k of editable)
      field(k).value = k === "cache" ? Number(draft.cache) : (draft[k] ?? reference[k]);
    $("request-rate").value = (draft.users / 60).toFixed(2);
    initial = Object.fromEntries(editable.map((k) => [k, Number(field(k).value)]));
    for (const k of ["input", "visible"])
      $(k + "-mode").textContent = draft[k] === null ? "原题均值" : "固定";
  }
  function valueFor(k) {
    const value = Number(field(k).value);
    if (k === "cache") return Boolean(value);
    return draft[k] === null && value === initial[k] ? null : value;
  }
  for (const k of ["input", "visible"])
    field(k).oninput = () => {
      $(k + "-mode").textContent = valueFor(k) === null ? "原题均值" : "固定";
    };
  $("users").oninput = () => {
    $("request-rate").value = $("users").value ? ($("users").valueAsNumber / 60).toFixed(2) : "";
  };
  $("request-rate").oninput = () => {
    $("users").value = $("request-rate").value ? Math.round($("request-rate").valueAsNumber * 60) : "";
  };
  $("request-rate").onchange = () => {
    if ($("users").value) $("request-rate").value = ($("users").valueAsNumber / 60).toFixed(2);
  };
  $("settings").onclick = () => {
    restoreForm(settings, data.reference);
    $("config").showModal();
  };
  $("tune").onreset = (e) => {
    e.preventDefault();
    restoreForm({ ...defaults, users: loads[load] }, presets[load]);
  };
  $("tune").onsubmit = (e) => {
    e.preventDefault();
    for (const k of editable) settings[k] = valueFor(k);
    $("config").close();
    markLoad();
    change();
  };
  function markLoad() {
    for (const b of $("loads").children)
      b.setAttribute("aria-pressed", settings.users === loads[b.dataset.load]);
  }
  for (const btn of $("loads").children)
    btn.onclick = () => {
      load = btn.dataset.load;
      settings.users = loads[load];
      markLoad();
      change();
    };
  $("policy").onchange = () => change();

  async function fetchScenario() {
    const policy = $("policy").value;
    const params = { ...settings, policy, cards };
    const key = JSON.stringify(params);
    if (cache.has(key)) return cache.get(key);
    if (!presets) presets = await (await fetch("/defaults.json")).json();
    const request = { ...params };
    if (predictive(policy)) request.gap = 1;
    else delete request.target;
    const response = await fetch(predictive(policy) ? "/predict" : "/simulate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request),
    });
    if (!response.ok) throw new Error(response.status === 400 ? await response.text() : "仿真生成失败");
    const raw = await response.json();
    const replay = { ...unpack(raw), params, reference: raw.reference };
    if (cache.size >= 8) cache.delete(cache.keys().next().value);
    cache.set(key, replay);
    return replay;
  }
  function restore() {
    if (!data) return;
    const { policy, cards: applied, ...config } = data.params;
    cards = applied;
    setCards(cards);
    settings = config;
    updatePools(cards);
    $("policy").value = policy;
    markLoad();
  }
  function details() {
    if (!data) return [];
    const cfg = data.params;
    return [
      [
        "活跃用户 / 任务",
        fmt(cfg.users) + " 人 · " + data.rate.toFixed(2) + " 项/秒 · " + data.horizon + " 秒",
      ],
      [
        "每轮输入 / 可见输出",
        (cfg.input ?? "均值 " + fmt(data.reference.input)) +
          " / " +
          (cfg.visible ?? "均值 " + data.reference.visible) +
          " · 另计思考",
      ],
      ["组批 / 缓存", "16 条 · 2,048 token · " + (cfg.cache ? "同档同副本 30 秒" : "冷启动")],
      ["核查 / 重试", "检出 80% · 误报 5% · 每步至多重试 1 次"],
      predictive(cfg.policy)
        ? ["预测门槛 / 决策", cfg.target + "% · 8 ms / 次 · 最多 100 种方案"]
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
      small ? 68 : Math.min(130, w * 0.103),
      h * (0.2 + (0.6 * i) / (labels.length - 1)),
    ]);
    const dest = {};
    ctx.font = (small ? "11" : "13") + 'px -apple-system, "PingFang SC", sans-serif';
    ctx.textBaseline = "middle";
    ctx.textAlign = "right";
    origins.forEach((a, i) => {
      curve(ctx, a, hub, i === 3 ? "#467dad" : i === 2 ? "#84603b" : "#405b75");
      ctx.fillStyle = i === 3 ? tones.upgrade : i === 2 ? tones.repair : "#bacbe0";
      ctx.fillText(labels[i], a[0] - 12, a[1]);
      particle(ctx, ...a, ctx.fillStyle, 3);
    });
    for (const [i, pool] of Object.values(pools).entries()) {
      if (!pool.count) continue;
      const rect = pool.el.getBoundingClientRect();
      const target = small
        ? [w - 38, h * (0.2 + 0.3 * i)]
        : [rect.left - box.left, rect.top - box.top + rect.height / 2];
      dest[pool.id] = target;
      curve(ctx, hub, target, pool.color + "99");
      particle(ctx, ...target, pool.color, 3);
      if (small) {
        ctx.fillStyle = pool.color;
        ctx.fillText(pool.id, w - 14, target[1]);
      }
    }
    for (const c of packets) {
      const fraction = 1 - (c.arrival - t) / 0.85;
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
      particle(ctx, ...pt, tones[c.effort], c.source === 2 ? 3.6 : 2.6);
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
        predict: "概率路由",
        ideal: "理想概率",
        joint: "联合路由",
        model: "模型选择",
        entry_step: "逐步选档",
        cascade: "失败级联",
        random: "随机路由",
        task: "首轮定档",
        step: "逐步选档",
      }[data.params.policy] ?? "固定路由",
      0,
      0,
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
    let entered = 0,
      complete = 0,
      correct = 0,
      queued = 0,
      repairs = 0,
      switches = 0,
      latency = 0;
    while (entered < data.first.length && data.first[entered].arrival <= t) entered++;
    const packets = [];
    for (const c of data.calls) {
      if (c.arrival > t) {
        if (c.arrival > t + 0.85) break;
        packets.push(c);
        continue;
      }

      if (c.source === 2) repairs++;
      if (c.switched) switches++;
      if (c.done <= t) {
        if (c.last) {
          complete++;
          correct += c.correct;
          latency += c.done - data.first[c.task].arrival;
        }
      } else if (c.start <= t) {
        active[c.pool][c.replica].push({
          id: "T" + c.task + " / " + c.turn,
          level: c.level,
          effort: c.effort,
          caseId: data.cases[c.task],
        });
      } else {
        queued++;
        waiting[c.pool][c.replica]++;
      }
    }
    for (const p of Object.values(pools)) renderPool(p, active[p.id], waiting[p.id]);
    const figures = [entered, complete, queued, switches, repairs].map(fmt);
    figures.push(
      t ? (correct / t).toFixed(2) : "—",
      complete ? ((correct / complete) * 100).toFixed(1) + "%" : "—",
    );
    figures.push(complete ? (latency / complete).toFixed(2) + " s" : "—");
    figures.forEach((v, i) => {
      if (values[i].textContent !== v) values[i].textContent = v;
    });
    values[1].title = entered
      ? "完成覆盖率 " + ((complete / entered) * 100).toFixed(1) + "%"
      : "尚无到达任务";
    values[6].title = "答对 " + correct + " / 已完成 " + complete;
    values[7].title = "已完成任务从进入到最终回答的平均耗时，含排队和重试";
    drawNetwork(t, packets);
  }

  return {
    allocation: () => layout(data?.params.cards ?? baseCards),
    load: fetchScenario,
    restore,
    details,
    draw,
    apply(raw) {
      data = raw;
      $("settings").disabled = false;
      const cfg = data.params;
      $("seq-note").textContent = "每列一个副本 · 每副本最多 16 条并发";
      $("policy-note").textContent =
        (predictive(cfg.policy) ? cfg.target + "% 门槛 · " : "") + policies[cfg.policy];
      $("length-note").textContent =
        "输入 " +
        fmt(cfg.input ?? data.reference.input) +
        " · 可见输出 " +
        fmt(cfg.visible ?? data.reference.visible) +
        " · " +
        (cfg.cache ? "前缀缓存" : "冷启动");
      updatePools(cfg.cards);
      $("rate").textContent = fmt(cfg.users) + " 人 · " + data.rate.toFixed(2) + " 项 / 秒";
    },
  };
}

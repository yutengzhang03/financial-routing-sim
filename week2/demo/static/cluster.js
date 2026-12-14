const $ = (id) => document.getElementById(id);
const tiers = [
  { id: "H", name: "DeepSeek-V4-Flash", cards: 32, count: 8, color: "#b398ff" },
  { id: "M", name: "Qwen4-35B-A3B", cards: 12, count: 12, color: "#75baff" },
  { id: "L", name: "Qwen3.5-4B", cards: 4, count: 4, color: "#5de2ca" },
];
const tones = { low: "#5de2ca", high: "#b398ff", repair: "#ffb568", upgrade: "#75baff" };
const sources = ["首轮提问", "后续追问", "校正返工"];
const policies = {
  task: "按首轮问句定档，整段沿用。",
  step: "每轮读当前问句，独立选择轻档或高档。",
  cascade: "先走轻档，检出错误再高档重答，仍错则校正。",
  light: "全程轻档，检出错误后直接校正。",
};
const defaults = {
  rate: null,
  input: null,
  visible: null,
  concurrency: 16,
  batch: 2048,
  horizon: 180,
  detection: 80,
};
const field = (k) => $(k === "rate" ? "request-rate" : k);
const editable = ["rate", "horizon", "input", "visible"];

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
  const calls = raw.calls.map(([task, turn, pool, replica, level, arrival, start, done, last]) => {
    const effort =
      level === "upgrade"
        ? "upgrade"
        : level === "repair"
          ? "repair"
          : level === "high" || level === "on_long"
            ? "high"
            : "low";
    return {
      task,
      turn,
      pool,
      replica,
      level,
      effort,
      arrival: arrival / 1e6,
      start: start === null ? Infinity : start / 1e6,
      done: done === null ? Infinity : done / 1e6,
      last,
      source: level === "upgrade" ? 3 : level === "repair" ? 2 : turn === 1 ? 0 : 1,
    };
  });
  const first = calls.filter((c) => c.source === 0);
  return { calls, first, cases: raw.cases, rate: raw.rate, deadline: raw.deadline, horizon: raw.horizon };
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
  let load = "heavy",
    data;
  const cache = new Map();
  let settings = { ...defaults };
  const pools = Object.fromEntries(tiers.map((t) => [t.id, makePool(t)]));
  const metrics = ["累计任务", "已完成", "运行调用", "排队调用", "累计返工", "60 秒按时率"];
  $("metrics").innerHTML = metrics.map((label) => stat(label, "—")).join("");
  $("settings").disabled = true;
  const values = $("metrics").querySelectorAll("b");

  let cards = baseCards;
  function layout(next) {
    return next.map((n, i) => [n, i === 0 ? n / 4 : n]);
  }
  function updatePools(next) {
    tiers.forEach((tier, i) => resizePool(pools[tier.id], next[i], settings.concurrency));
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
    for (const k of editable) field(k).value = draft[k] ?? reference[k];
    initial = Object.fromEntries(editable.map((k) => [k, Number(field(k).value)]));
    for (const k of ["input", "visible"]) {
      $(k + "-mode").textContent = draft[k] === null ? "原题均值" : "固定";
    }
  }
  function valueFor(k) {
    const value = Number(field(k).value);
    return draft[k] === null && value === initial[k] ? null : value;
  }
  for (const k of ["input", "visible"]) {
    field(k).oninput = () => {
      $(k + "-mode").textContent = valueFor(k) === null ? "原题均值" : "固定";
    };
  }
  $("settings").onclick = () => {
    restoreForm(settings, data.reference);
    $("config").showModal();
  };
  $("tune").onreset = (e) => {
    e.preventDefault();
    restoreForm(defaults, presets[load]);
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
      b.setAttribute("aria-pressed", settings.rate === null && b.dataset.load === load);
  }
  let preferredDrop = 20;
  function risks() {
    const fixed = $("policy").value === "light";
    const previous = preferredDrop;
    const drops = fixed ? [0] : [0, 20, 25, 30, 40];
    $("risk").innerHTML = drops.map((d) => '<option value="' + d + '">' + (40 - d) + "%</option>").join("");
    $("risk").value = fixed ? 0 : drops.includes(previous) ? previous : 20;
    $("risk").disabled = fixed;
    $("risk").parentElement.firstChild.textContent = fixed ? "轻档核查错误率" : "高档核查错误率";
  }
  risks();
  $("loads")
    .querySelectorAll("button")
    .forEach(
      (btn) =>
        (btn.onclick = () => {
          load = btn.dataset.load;
          settings.rate = null;
          markLoad();
          risks();
          change();
        }),
    );
  $("policy").onchange = () => {
    risks();
    change();
  };
  $("risk").onchange = () => {
    preferredDrop = Number($("risk").value);
    change();
  };

  async function fetchScenario() {
    const policy = $("policy").value,
      drop = Number($("risk").value);
    const params = { ...settings, load, policy, risk: 40 - drop, cards };
    const key = JSON.stringify(params);
    if (cache.has(key)) return cache.get(key);
    const preset =
      cards.every((n, i) => n === baseCards[i]) &&
      Object.keys(defaults).every((k) => params[k] === defaults[k]) &&
      !(load === "light" && [25, 30].includes(drop));
    const file = load + "-" + (policy === "light" ? "light" : policy + drop);
    const res = preset
      ? await fetch("/" + file + ".json")
      : await fetch("/simulate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: key,
        });
    if (!res.ok) throw new Error(res.status === 400 ? await res.text() : "该配置回放不可用");
    const raw = await res.json();
    if (!presets) {
      const response = await fetch("/defaults.json");
      if (!response.ok) throw new Error("无法读取负载参数");
      presets = await response.json();
    }
    const reference = { ...presets[params.load], ...raw.reference };
    const replay = { ...unpack(raw), params, reference };
    if (cache.size >= 12) cache.delete(cache.keys().next().value);
    cache.set(key, replay);
    return replay;
  }

  function restore() {
    if (!data) return;
    const { policy, risk, load: active, cards: applied, ...config } = data.params;
    cards = applied;
    setCards(cards);
    load = active;
    settings = config;
    updatePools(cards);
    $("policy").value = policy;
    preferredDrop = 40 - risk;
    risks();
    markLoad();
  }

  function details() {
    if (!data) return [];
    const cfg = data.params;
    return [
      ["流量 / 窗口", data.rate.toFixed(2) + " 项/秒 · " + data.horizon + " 秒 · 种子 101"],
      [
        "每轮输入 / 可见输出",
        (cfg.input ? fmt(cfg.input) : "均值 " + fmt(data.reference.input)) +
          " / " +
          (cfg.visible ? fmt(cfg.visible) : "均值 " + fmt(data.reference.visible)) +
          " · 另计思考",
      ],
      ["每副本 / 每步", cfg.concurrency + " 条并发 · " + fmt(cfg.batch) + " token · 冷缓存"],
      [
        "轻档 / 高档错误率",
        "40% / " + (cfg.policy === "light" ? "未启用" : cfg.risk + "%") + " · 检出 " + cfg.detection + "%",
      ],
      ["服务期限 / 校正", data.deadline + " 秒 · 3,000 token / 次"],
    ];
  }

  function drawNetwork(t, packets) {
    const el = $("streams");
    const { ctx, w, h } = surface(el);
    const small = w <= 900 && matchMedia("(max-width:900px)").matches;
    const box = el.getBoundingClientRect();
    const hub = [w * (small ? 0.51 : 0.31), h / 2];
    const radius = Math.min(h * 0.18, small ? 35 : 51);
    const labels = data.params.policy === "cascade" ? [...sources, "高档重答"] : sources;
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
      ctx.strokeStyle = tones[c.effort];
      ctx.lineWidth = 2.3;
      ctx.beginPath();
      ctx.moveTo(...point(a, b, Math.max(0, f - 0.055)));
      ctx.lineTo(...pt);
      ctx.stroke();
      ctx.globalAlpha = 1;
      particle(ctx, ...pt, tones[c.effort], c.source === 2 ? 4 : 2.8);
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
      { task: "首轮定档", step: "逐步选档", cascade: "级联重答", light: "全程轻档" }[data.params.policy],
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
      running = 0,
      queued = 0,
      repairs = 0,
      upgrades = 0,
      mature = 0,
      met = 0;
    const packets = [];
    for (const c of data.calls) {
      if (c.arrival > t) {
        if (c.arrival > t + 0.85) break;
        packets.push(c);
        continue;
      }
      if (c.source === 0) {
        entered++;
        if (c.arrival + data.deadline <= t) mature++;
      }
      if (c.source === 2) repairs++;
      if (c.source === 3) upgrades++;
      if (c.done <= t) {
        if (c.last) {
          complete++;
          const due = data.first[c.task].arrival + data.deadline;
          if (due <= t && c.done <= due) met++;
        }
      } else if (c.start <= t) {
        running++;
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
    const figures = [entered, complete, running, queued, repairs].map(fmt);
    if (data.params.policy === "cascade") figures[4] = fmt(upgrades) + " / " + fmt(repairs);
    figures.push(mature ? ((met / mature) * 100).toFixed(1) + "%" : "—");
    figures.forEach((v, i) => {
      if (values[i].textContent !== v) values[i].textContent = v;
    });
    values[5].title = mature ? "按时完成 " + met + " / 到期 " + mature : "尚无任务到期";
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
      const cascade = cfg.policy === "cascade";
      $("up-key").hidden = !cascade;
      values[4].previousElementSibling.textContent = cascade ? "高档重答 / 其中再校正" : "累计校正";
      $("seq-note").textContent = "每列一个副本 · 每副本最多 " + cfg.concurrency + " 条并发";
      $("policy-note").textContent = policies[cfg.policy] + " 检出率 " + cfg.detection + "%。";
      $("length-note").textContent =
        "输入 " +
        (cfg.input ? fmt(cfg.input) : "原题") +
        " · 可见输出 " +
        (cfg.visible ? fmt(cfg.visible) : "参考答案") +
        " · 每步 " +
        fmt(cfg.batch) +
        " token";
      updatePools(cfg.cards);
      $("rate").textContent = data.rate.toFixed(2) + " 项任务 / 秒";
    },
  };
}

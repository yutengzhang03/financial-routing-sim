const $ = (id) => document.getElementById(id);
const tiers = [
  { id: "H", name: "DeepSeek-V4-Flash", cards: 32, count: 8, color: "#b398ff" },
  { id: "M", name: "Qwen4-35B-A3B", cards: 12, count: 12, color: "#75baff" },
  { id: "L", name: "Qwen3.5-4B", cards: 4, count: 4, color: "#5de2ca" },
];
const tones = { low: "#5de2ca", high: "#b398ff", repair: "#ffb568" };
const sources = ["首轮提问", "后续追问", "校正返工"];

function unpack(raw) {
  // Timestamps are microseconds. Waiting calls and unfinished calls have open ends.
  const calls = raw.calls.map(([task, turn, pool, replica, level, arrival, start, done, last]) => {
    const effort = level === "repair" ? "repair" : level === "high" || level === "on_long" ? "high" : "low";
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
      source: level === "repair" ? 2 : turn === 1 ? 0 : 1,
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
  const meters = Array.from({ length: tier.count }, () => {
    const meter = document.createElement("div");
    meter.className = "meter";
    meter.innerHTML = "<i></i>".repeat(16);
    el.querySelector(".bank").append(meter);
    return meter;
  });
  $("pools").append(el);
  return { ...tier, el, meters, counts: el.querySelectorAll(".counts b") };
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
    for (let j = 0; j < 16; j++) {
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
  const pools = Object.fromEntries(tiers.map((t) => [t.id, makePool(t)]));
  const metrics = ["累计任务", "已完成", "运行调用", "排队调用", "累计返工", "60 秒按时率"];
  $("metrics").innerHTML = metrics.map((label) => stat(label, "—")).join("");
  const values = $("metrics").querySelectorAll("b");

  let preferredDrop = 20;
  function risks() {
    const fixed = $("policy").value === "light";
    const previous = preferredDrop;
    const drops = fixed ? [0] : load === "light" ? [0, 20, 40] : [0, 20, 25, 30, 40];
    $("risk").innerHTML = drops.map((d) => '<option value="' + d + '">' + (40 - d) + "%</option>").join("");
    $("risk").value = fixed ? 0 : drops.includes(previous) ? previous : 20;
    $("risk").disabled = fixed;
  }
  risks();
  $("loads")
    .querySelectorAll("button")
    .forEach(
      (btn) =>
        (btn.onclick = () => {
          load = btn.dataset.load;
          for (const b of $("loads").children) b.setAttribute("aria-pressed", b === btn);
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
    const policy = $("policy").value;
    const key = load + "-" + (policy === "light" ? "light" : "step" + $("risk").value);
    if (!cache.has(key)) {
      const res = await fetch("/" + key + ".json");
      if (!res.ok) throw new Error(key);
      const raw = await res.json();
      cache.set(key, unpack(raw));
    }
    return cache.get(key);
  }

  function drawNetwork(t, packets) {
    const el = $("streams");
    const { ctx, w, h } = surface(el);
    const small = w <= 900 && matchMedia("(max-width:900px)").matches;
    const box = el.getBoundingClientRect();
    const hub = [w * (small ? 0.51 : 0.31), h / 2];
    const radius = Math.min(h * 0.18, small ? 35 : 51);
    const origins = sources.map((_, i) => [small ? 68 : Math.min(130, w * 0.103), h * (0.2 + 0.3 * i)]);
    const dest = {};
    ctx.font = (small ? "11" : "13") + 'px -apple-system, "PingFang SC", sans-serif';
    ctx.textBaseline = "middle";
    ctx.textAlign = "right";
    origins.forEach((a, i) => {
      curve(ctx, a, hub, i === 2 ? "#84603b" : "#405b75");
      ctx.fillStyle = i === 2 ? tones.repair : "#bacbe0";
      ctx.fillText(sources[i], a[0] - 12, a[1]);
      particle(ctx, ...a, ctx.fillStyle, 3);
    });
    for (const [i, pool] of Object.values(pools).entries()) {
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
    ctx.fillText("思考选档", 0, 0);
    ctx.restore();
  }

  function draw(t) {
    if (!data || $("cluster").hasAttribute("aria-busy")) return;
    const active = {},
      waiting = {};
    for (const pool of tiers) {
      active[pool.id] = Array.from({ length: pool.count }, () => []);
      waiting[pool.id] = Array(pool.count).fill(0);
    }
    let entered = 0,
      complete = 0,
      running = 0,
      queued = 0,
      repairs = 0,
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
    figures.push(mature ? ((met / mature) * 100).toFixed(1) + "%" : "—");
    figures.forEach((v, i) => {
      if (values[i].textContent !== v) values[i].textContent = v;
    });
    values[5].title = mature ? "按时完成 " + met + " / 到期 " + mature : "尚无任务到期";
    drawNetwork(t, packets);
  }

  return {
    load: fetchScenario,
    draw,
    apply(raw) {
      data = raw;
      $("rate").textContent = data.rate.toFixed(2) + " 项任务 / 秒";
    },
  };
}

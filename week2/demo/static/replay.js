import { createCluster } from "./cluster.js";

import { examples } from "./cases.js";

const $ = (id) => document.getElementById(id);
const icons = {
  sliders:
    '<path d="M3 6h5m4 0h9M3 12h11m4 0h3M3 18h3m4 0h11"/><circle cx="10" cy="6" r="2"/><circle cx="16" cy="12" r="2"/><circle cx="8" cy="18" r="2"/>',
  route:
    '<circle cx="5" cy="6" r="3"/><circle cx="19" cy="18" r="3"/><path d="M8 6h9a3 3 0 1 1 0 6H7a3 3 0 1 0 0 6h9"/>',
  cluster:
    '<rect x="8" y="2" width="8" height="7" rx="2"/><rect x="2" y="15" width="8" height="7" rx="2"/><rect x="14" y="15" width="8" height="7" rx="2"/><path d="M12 9v3M6 15v-3h12v3"/>',
  full: '<path d="M9 4H4v5m11-5h5v5M4 15v5h5m6 0h5v-5"/>',
  chip: '<rect x="5" y="5" width="14" height="14" rx="3"/><path d="M9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3M9 9h6v6H9z"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-9v.5"/>',
  play: '<path d="M6 4l13 8-13 8z" fill="currentColor"/>',
  pause: '<path d="M8 5v14m8-14v14" stroke-width="4"/>',
  restart: '<path d="M4 11a8 8 0 1 1 1 6M4 4v7h7"/>',
  loop: '<path d="m16 2 4 4-4 4M4 11V9a3 3 0 0 1 3-3h13M8 22l-4-4 4-4m12-1v2a3 3 0 0 1-3 3H4"/>',
  check: '<path d="m5 12 4 4 10-10"/>',
  file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zm0 0v6h6M8 12h8m-8 4h6"/>',
  search: '<circle cx="10" cy="10" r="7"/><path d="m15 15 6 6M7 10h6m-3-3v6"/>',
  diff: '<rect x="4" y="2" width="16" height="20" rx="3"/><path d="M8 6h8M8 11h1m3 0h1m3 0h.1M8 15h1m3 0h1m3 0v3M8 18h1m3 0h1"/>',
  percent: '<circle cx="7" cy="7" r="3"/><circle cx="17" cy="17" r="3"/><path d="M5 19 19 5"/>',
};
const icon = (key) => '<svg aria-hidden="true" viewBox="0 0 24 24">' + icons[key] + "</svg>";
document.querySelectorAll("[data-icon]").forEach((el) => (el.outerHTML = icon(el.dataset.icon)));

export function surface(el) {
  const w = el.clientWidth,
    h = el.clientHeight;
  const ratio = Math.min(devicePixelRatio, 2);
  if (el.width !== Math.round(w * ratio) || el.height !== Math.round(h * ratio)) {
    el.width = Math.round(w * ratio);
    el.height = Math.round(h * ratio);
  }
  const ctx = el.getContext("2d");
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  ctx.clearRect(0, 0, w, h);
  return { ctx, w, h };
}

export function particle(ctx, x, y, tone, r = 3) {
  ctx.save();
  ctx.shadowBlur = r * 4;
  ctx.fillStyle = ctx.shadowColor = tone;
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
}

const strategies = {
  step_warm: "按步升档 · 热缓存",
  light_warm: "全程轻档 · 热缓存",
  step_cold: "按步升档 · 冷启动",
};
let example, turns;
const colors = { low: "#5de2ca", high: "#b398ff", repair: "#ffb568" };
const fmt = (n) => n.toLocaleString("en-US");
const stat = (label, value) => '<div class="stat"><small>' + label + "</small><b>" + value + "</b></div>";
const taskClock = { time: 0, duration: 0, speed: 0.5, loop: true };
const clusterClock = { time: 0, duration: 180, speed: 0.5, loop: false };
let clock = clusterClock,
  playing = false,
  last = 0,
  held = 0;
let trace,
  current,
  nodes,
  longestDuration,
  active = -1,
  loadId = 0;
const cluster = createCluster({ surface, particle, stat, fmt, change: loadCluster });

function playback(on) {
  playing = on;
  last = performance.now();
  held = 0;
  $("play").innerHTML = icon(on ? "pause" : "play");
  $("play").setAttribute("aria-label", on ? "暂停" : "播放");
  $("play").title = on ? "暂停" : "播放";
}

function controls() {
  $("speed").innerHTML = (clock === taskClock ? [0.25, 0.5, 1, 2, 4] : [0.25, 0.5, 1, 2, 4, 8])
    .map((n) => '<option value="' + n + '">' + n + "×</option>")
    .join("");
  $("speed").value = clock.speed;
  $("end").textContent = clock.duration.toFixed(2) + "s";
  $("loop").setAttribute("aria-pressed", clock.loop);
  $("caption").textContent =
    clock === taskClock
      ? "ConvFinQA · " + trace.cohort_size.toLocaleString("en-US") + " 项任务 · " + trace.id + " · 参考答案"
      : "ConvFinQA · 种子 101 · 按时率仅统计已满 60 秒的任务";
}

function seek(t, play = false) {
  clock.time = Math.max(0, Math.min(t, clock.duration));
  playback(play);
  draw();
}

function timeline() {
  const longest = longestDuration;
  for (const [key, label] of Object.entries(strategies)) {
    const s = trace.scenarios[key];
    const button = document.createElement("button");
    button.textContent = label;
    button.dataset.id = key;
    const lane = document.createElement("button");
    lane.className = "lane";
    lane.dataset.id = key;
    const segments = s.calls.map((c) => {
      const start = (100 * c.begin) / longest,
        width = (100 * (c.finish - c.begin)) / longest;
      const tag = c.level === "repair" ? "<b>返工 · 3,000 token</b>" : "";
      return (
        '<span class="segment ' +
        c.level +
        '" style="left:' +
        start +
        "%;width:calc(" +
        width +
        '% - 1px)"><i></i>' +
        tag +
        "</span>"
      );
    });
    lane.innerHTML =
      "<span>" +
      label +
      '</span><span class="track">' +
      segments.join("") +
      '<i class="cursor"></i></span><span>' +
      fmt(s.totals.output) +
      "</span><strong>" +
      s.latency_s.toFixed(2) +
      " s</strong>";
    lane.setAttribute(
      "aria-label",
      label + "，生成 " + s.totals.output + " token，" + s.latency_s.toFixed(2) + " 秒",
    );
    lane.title = "点击选择方案，或点击条形图定位到对应时间";
    button.onclick = () => select(key, 0, true);
    lane.onclick = (e) => {
      const track = lane.querySelector(".track");
      const inTrack = track.contains(e.target);
      const box = track.getBoundingClientRect();
      select(key, inTrack ? ((e.clientX - box.left) / box.width) * longest : 0, !inTrack);
    };
    $("scenarios").append(button);
    $("lanes").append(lane);
  }
}

function select(key, time, autoplay) {
  current = trace.scenarios[key];
  taskClock.duration = current.latency_s;
  active = -1;
  $("replica").textContent = "固定副本 M-" + String(current.calls[0].replica).padStart(2, "0");
  document
    .querySelectorAll("[data-id]")
    .forEach((el) => el.setAttribute("aria-pressed", el.dataset.id === key));
  nodes = current.calls.map((c) => {
    const repair = c.level === "repair";
    const el = document.createElement("button");
    const [type, title] = turns[c.turn - 1];
    el.className = "step " + c.level;
    el.innerHTML =
      '<span class="step-label">' +
      (repair ? "第 " + c.turn + " 轮校正" : "第 " + c.turn + " 轮") +
      '<span class="level">' +
      (repair ? "RETRY" : c.level.toUpperCase()) +
      "</span></span>" +
      '<span class="orb">' +
      icon(repair ? "restart" : type) +
      '<span class="tick">' +
      icon("check") +
      "</span></span>" +
      '<span class="answer">' +
      (repair ? "重新核对" : title) +
      "<b></b></span>";
    el.title = "定位到" + (repair ? "返工调用" : "第 " + c.turn + " 轮");
    el.onclick = () => seek(c.begin + (c.finish - c.begin) * 0.45);
    return el;
  });
  $("steps").replaceChildren(...nodes);
  if (clock !== taskClock) return;
  controls();
  seek(time, autoplay);
}

function showCall(index) {
  const c = current.calls[index],
    repair = c.level === "repair";
  const cold = current === trace.scenarios.step_cold;
  let reason = turns[c.turn - 1][3];
  if (repair) reason = "本次抽样触发校正，追加 3,000 个生成 token。";
  else if (current === trace.scenarios.light_warm) {
    reason =
      current.calls[index + 1]?.level === "repair"
        ? "轻档核查未通过，下一步进行校正。"
        : "对照方案全程使用轻档。";
  }
  if (!repair) {
    if (cold) reason += " 冷启动，完整预填充。";
    else if (c.cached) reason += " 命中前缀，仅预填充 " + c.prefill + " token。";
    else if (index && current.calls[index - 1].level !== c.level) reason += " 模板改变，重新预填充。";
  }
  $("question").textContent = repair ? "重新核对第 " + c.turn + " 轮的结果" : turns[c.turn - 1][2];
  $("reason").textContent = reason;
  $("phase").textContent = repair ? "返工" : "第 " + c.turn + " 轮";
  document.querySelector(".detail").style.setProperty("--tone", colors[c.level]);
  $("costs").innerHTML =
    stat("输入 token", fmt(c.input)) +
    stat("缓存命中", fmt(c.cached)) +
    stat("思考 token", fmt(c.thinking)) +
    stat("可见输出", fmt(c.visible));
}

function flow(index) {
  const { ctx, w, h } = surface($("flow"));
  const tiny = matchMedia("(max-width:660px)").matches;
  const n = nodes.length,
    y = h * (tiny ? 0.45 : 0.44);
  const center = (i) => w * (tiny ? (i + 0.5) / n : 0.02 + (0.96 * (i + 0.5)) / n);
  const phase = taskClock.time * 2.4;
  for (let i = 0; i <= n; i++) {
    const x0 = i ? center(i - 1) : -12,
      x1 = i < n ? center(i) : w + 12;
    const live = i === index || (i === n && index === n - 1);
    const from = colors[current.calls[Math.max(i - 1, 0)].level];
    const to = colors[current.calls[Math.min(i, n - 1)].level];
    const gradient = ctx.createLinearGradient(x0, 0, x1, 0);
    gradient.addColorStop(0, from);
    gradient.addColorStop(1, to);
    const count = tiny ? 3 : 7;
    for (let k = -count; k <= count; k++) {
      const pos = (t) => {
        const envelope = i === 0 ? 1 - t : i === n ? t : Math.sin(Math.PI * t);
        const wave = Math.sin(t * Math.PI * 2 - phase + k * 0.19 + i) * 0.6 + 0.85;
        const amp = ((i === 0 || i === n ? h * 0.3 : h * 0.1) * k) / count;
        return [x0 + (x1 - x0) * t, y + envelope * wave * amp];
      };
      ctx.beginPath();
      for (let a = 0; a <= 60; a++) ctx.lineTo(...pos(a / 60));
      ctx.strokeStyle = gradient;
      ctx.globalAlpha = (live ? 0.48 : i < index ? 0.29 : 0.15) * (k === 0 ? 1.9 : 0.82);
      ctx.lineWidth = k === 0 ? 1.7 : 1;
      ctx.stroke();
      if (live && k % 2 === 0) {
        ctx.globalAlpha = 0.92;
        const t = (phase * 0.36 + (k + count) * 0.27) % 1;
        particle(ctx, ...pos(t), to, k === 0 ? 3 : 1.8);
      }
    }
  }
  ctx.globalAlpha = 1;
}

function drawTask() {
  const t = taskClock.time,
    calls = current.calls;
  const index = calls.findIndex((c) => t < c.finish);
  const focus = index < 0 ? calls.length - 1 : index;
  if (focus !== active) {
    showCall(focus);
    active = focus;
  }
  nodes.forEach((node, i) => {
    const c = calls[i],
      complete = t >= c.finish;
    const status = complete ? "done" : i === focus ? "current" : "future";
    if (node.dataset.status !== status) {
      node.dataset.status = status;
      node.className = "step " + c.level + " " + status;
      const v = trace.benchmark.answers[c.turn - 1];
      const value = example.percent.includes(c.turn) ? (v * 100).toFixed(2) + "%" : fmt(v);
      const invalid = calls[i + 1]?.level === "repair";
      node.querySelector(".answer b").textContent = complete
        ? invalid
          ? "需校正"
          : value
        : i === focus
          ? c.level === "repair"
            ? "校正中"
            : "推理中"
          : "待执行";
    }
    if (i === focus) node.style.setProperty("--arc", (100 * (t - c.begin)) / (c.finish - c.begin) + "%");
  });
  const longest = longestDuration;
  document.querySelectorAll(".lane").forEach((lane) => {
    const s = trace.scenarios[lane.dataset.id];
    const cursor = lane.querySelector(".cursor");
    cursor.hidden = t > s.latency_s;
    cursor.style.left = (100 * t) / longest + "%";
    lane.querySelectorAll(".segment i").forEach((bar, i) => {
      const c = s.calls[i];
      const part = Math.min(1, Math.max(0, (t - c.begin) / (c.finish - c.begin)));
      bar.style.width = 100 * part + "%";
    });
  });
  flow(focus);
}

function draw() {
  if (!clock.duration || !trace) return;
  $("now").textContent = clock.time.toFixed(2) + "s";
  const fraction = clock.time / clock.duration;
  $("seek").value = fraction * 10000;
  $("seek").style.setProperty("--pos", fraction * 100 + "%");
  $("seek").setAttribute("aria-valuetext", clock.time.toFixed(2) + " 秒");
  if (clock === taskClock) drawTask();
  else cluster.draw(clock.time);
}

function frame(now) {
  if (playing && !document.hidden) {
    const dt = Math.max(0, Math.min(0.1, (now - last) / 1000));
    clock.time = Math.min(clock.duration, clock.time + clock.speed * dt);
    if (clock.time >= clock.duration) {
      if (clock.loop) {
        held += dt;
        if (held > 1.8) {
          clock.time = 0;
          held = 0;
        }
      } else playback(false);
    }
    draw();
  }
  last = now;
  requestAnimationFrame(frame);
}

function message(error) {
  playback(false);
  $("error").textContent = "回放读取失败，请重新加载。" + error.message;
  $("error").hidden = false;
}

let resumeAfterLoad = false;
async function loadCluster(startPlaying = playing, delay = 0) {
  if (!$("cluster").hasAttribute("aria-busy")) resumeAfterLoad = startPlaying;
  const id = ++loadId;
  playback(false);
  $("error").hidden = true;
  $("cluster").setAttribute("aria-busy", "true");
  $("loading").hidden = false;
  $("info").disabled = true;
  $("play").disabled = $("seek").disabled = $("restart").disabled = true;
  try {
    if (delay) await new Promise((resolve) => setTimeout(resolve, delay));
    if (id !== loadId) return;
    const data = await cluster.load();
    if (id !== loadId) return;
    cluster.apply(data);
    $("loading").hidden = true;
    $("cluster").removeAttribute("aria-busy");
    clock.duration = data.horizon;
    controls();
    seek(clock.time, resumeAfterLoad && clock.time < clock.duration);
  } catch (e) {
    if (id === loadId) {
      cluster.restore();
      $("cluster").removeAttribute("aria-busy");
      draw();
      message(e);
    }
  } finally {
    if (id === loadId) {
      $("loading").hidden = true;
      $("cluster").removeAttribute("aria-busy");
      $("info").disabled = false;
      $("play").disabled = $("seek").disabled = $("restart").disabled = false;
    }
  }
}

function view(showCluster) {
  if (!trace || (clock === clusterClock) === showCluster) return;
  ++loadId;
  $("task").hidden = showCluster;
  $("cluster").hidden = !showCluster;
  $("task-tab").setAttribute("aria-pressed", !showCluster);
  $("cluster-tab").setAttribute("aria-pressed", showCluster);
  $("error").hidden = true;
  clock = showCluster ? clusterClock : taskClock;
  $("cluster").removeAttribute("aria-busy");
  if (showCluster) loadCluster(clock.time < clock.duration);
  else {
    $("info").disabled = false;
    $("play").disabled = $("seek").disabled = $("restart").disabled = false;
    controls();
    seek(clock.time, clock.time < clock.duration);
  }
}

$("task-tab").onclick = () => view(false);
$("cluster-tab").onclick = () => view(true);
$("seek").oninput = (e) => seek(clock.duration * (Number(e.target.value) / 10000));
$("speed").onchange = (e) => {
  clock.speed = Number(e.target.value);
};
$("play").onclick = () => (clock.time >= clock.duration ? seek(0, true) : playback(!playing));
$("restart").onclick = () => seek(0, true);
$("loop").onclick = () => {
  clock.loop = !clock.loop;
  controls();
};
$("full").onclick = () =>
  document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen();
$("info").onclick = () => {
  playback(false);
  const isTask = clock === taskClock;
  const allocation = isTask ? baseAllocation : cluster.allocation();
  document
    .querySelectorAll("#models tr")
    .forEach((tr, i) => (tr.cells[1].textContent = allocation[i].join(" / ")));
  $("scope").textContent = isTask ? "单任务 · " + example.company + " / " + trace.id : "集群 · 当前设置";
  const rows = isTask
    ? [
        ["案例来源", trace.benchmark.case],
        ["输入 / 输出", "原题与历史 / 参考答案 + 思考"],
        ["样本", trace.cohort_size + " 项 · 种子 " + trace.seed],
        ["缓存", "热缓存 256 MiB / 卡 · 30 秒 · 16 token 整块 · 同档同副本"],
        ["错误率 / 检出率", "轻档 40% · 高档 20% / 检出 80%"],
        ["校正代价", "额外生成 3,000 token"],
      ]
    : cluster.details();
  $("assumptions").innerHTML = rows
    .map(([label, val]) => "<tr><th>" + label + "</th><td>" + val + "</td></tr>")
    .join("");
  $("notes").showModal();
};
window.addEventListener("resize", draw);
document.addEventListener("keydown", (e) => {
  if (e.code === "Space" && e.target === document.body && !$("notes").open) {
    e.preventDefault();
    $("play").click();
  }
});
function showExample(item) {
  trace = item;
  example = examples[trace.id];
  turns = example.turns;
  $("heading").innerHTML = example.company + " <span>" + example.topic + "</span>";
  $("year").textContent = trace.benchmark.case.split("/")[1] + " 年报";
  $("unit").textContent = "点击时间轴定位 · " + example.unit;
  $("scenarios").replaceChildren();
  $("lanes").replaceChildren();
  for (const scenario of Object.values(trace.scenarios)) {
    const origin = scenario.calls[0].arrival;
    for (const c of scenario.calls) {
      c.begin = c.arrival - origin;
      c.finish = c.done - origin;
    }
  }
  longestDuration = Math.max(...Object.values(trace.scenarios).map((s) => s.latency_s));
  timeline();
  select("step_warm", 0, !matchMedia("(prefers-reduced-motion: reduce)").matches);
}
let baseAllocation;
async function init() {
  const [items, models] = await Promise.all(
    ["examples", "models"].map(async (key) => {
      const response = await fetch("/" + key + ".json");
      if (!response.ok) throw new Error(key);
      return response.json();
    }),
  );
  for (const item of items) {
    const e = examples[item.id];
    $("case").add(new Option(e.company + " · " + e.topic, item.id));
  }
  $("case").onchange = () => showExample(items.find((t) => t.id === $("case").value));
  baseAllocation = models.map((m) => [m.cards, m.replicas]);
  $("models").innerHTML = models
    .map(
      (m) =>
        "<tr><th>" +
        m.name +
        "</th><td>" +
        m.cards +
        " / " +
        m.replicas +
        "</td><td>" +
        fmt(m.prefill) +
        "</td><td>" +
        m.decode.map(fmt).join(" / ") +
        "</td><td>" +
        m.kv +
        " GiB</td><td>" +
        m.low +
        " / " +
        m.high +
        "</td></tr>",
    )
    .join("");
  document
    .querySelectorAll("dialog .close")
    .forEach((btn) => (btn.onclick = () => btn.closest("dialog").close()));
  showExample(items[0]);
  controls();
  loadCluster(!matchMedia("(prefers-reduced-motion: reduce)").matches);
  requestAnimationFrame(frame);
}
init().catch(message);

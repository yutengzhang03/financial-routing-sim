import { setupDistribution, showQuality } from "./distribution.js";
import { createCluster, phaseNames } from "./cluster.js";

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
  wrong: '<path d="M6 6l12 12M18 6 6 18"/>',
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

const fmt = (n) => n.toLocaleString("en-US");
const stat = (label, value) => '<div class="stat"><small>' + label + "</small><b>" + value + "</b></div>";
const clock = { time: 0, duration: 30, speed: 1, loop: false };
const playbackSpeeds = { regular: 1, wave: 0.5 };
let playing=false,last=0,held=0,loadId=0;
const cluster = createCluster({ surface, particle, stat, fmt, change: loadCluster, redraw: draw });

function playback(on) {
  playing = on;
  last = performance.now();
  held = 0;
  $("play").innerHTML = icon(on ? "pause" : "play");
  $("play").setAttribute("aria-label", on ? "暂停" : "播放");
  $("play").title = on ? "暂停" : "播放";
}

function controls() {
  $("speed").innerHTML = [0.25, 0.5, 1, 2, 4, 8]
    .map((n) => '<option value="' + n + '">' + n + "×</option>")
    .join("");
  $("speed").value = clock.speed;
  $("end").textContent = clock.duration.toFixed(2) + "s";
  $("loop").setAttribute("aria-pressed", clock.loop);
  const replay = cluster.summary();
  const nav = $("phase-nav");
  nav.replaceChildren();
  nav.hidden = !replay?.phases.length;
  if (!nav.hidden) {
    replay.phases.forEach((phase, i) => {
      const button = document.createElement("button");
      button.textContent = phaseNames[i] + " " + phase.start + "–" + phase.end + "s";
      button.title = "跳转到第 " + phase.start + " 秒";
      button.onclick = () => seek(phase.start, playing);
      nav.append(button);
    });
    $("caption").textContent = replay.params.pace ? "系统耗时不含用户读写与离线时间。" : "阶段切换时保留队列和缓存。";
    return;
  }
  const warm = replay?.params.warmup || 0;
  $("caption").textContent = (warm ? `已预热 ${warm} 秒，保留在途任务。` : "从空集群开始。") +
    (cluster.summary()?.params.pace ? "显示整段的系统耗时，扣除用户阅读、思考和输入。流量取回放期均值。" : "均耗时按最近 60 秒完成的任务计算，悬停可看累计均值。");
}

function seek(t, play = false) {
  clock.time = Math.max(0, Math.min(t, clock.duration));
  playback(play);
  draw();
}

function draw() {
  if (!clock.duration || !cluster.summary()) return;
  $("now").textContent = clock.time.toFixed(2) + "s";
  const fraction = clock.time / clock.duration;
  $("seek").value = fraction * 10000;
  $("seek").style.setProperty("--pos", fraction * 100 + "%");
  $("seek").setAttribute("aria-valuetext", clock.time.toFixed(2) + " 秒");
  cluster.draw(clock.time);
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
  $("charts").disabled = $("resample").disabled = $("settings").disabled = $("info").disabled = true;
  $("play").disabled = $("seek").disabled = $("restart").disabled = true;
  try {
    if (delay) await new Promise((resolve) => setTimeout(resolve, delay));
    if (id !== loadId) return;
    const data = await cluster.load();
    if (id !== loadId) return;
    const switchWave = Boolean(cluster.summary()?.params.wave) !== Boolean(data.params.wave);
    cluster.apply(data);
    $("charts").disabled = false;

    $("loading").hidden = true;
    $("cluster").removeAttribute("aria-busy");
    if (switchWave || clock.duration !== data.horizon) {
      clock.time = 0;
    }
    clock.duration = data.horizon;
    clock.speed = playbackSpeeds[data.params.wave ? "wave" : "regular"];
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
      $("resample").disabled = false;
      $("charts").disabled = $("settings").disabled = !cluster.summary();
      $("info").disabled = false;
      $("play").disabled = $("seek").disabled = $("restart").disabled = false;
    }
  }
}

$("seek").oninput = (e) => seek(clock.duration * (Number(e.target.value) / 10000));
$("speed").onchange = (e) => {
  clock.speed = Number(e.target.value);
  playbackSpeeds[cluster.summary()?.params.wave ? "wave" : "regular"] = clock.speed;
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
  const allocation = cluster.allocation();
  document
    .querySelectorAll("#models tr")
    .forEach((tr, i) => (tr.cells[1].textContent = allocation[i].join(" / ")));
  $("scope").textContent = "集群 · 当前设置";
  const rows = cluster.details();
  $("assumptions").innerHTML = rows
    .map(([label, val]) => "<tr><th>" + label + "</th><td>" + val + "</td></tr>")
    .join("");
  const scenario = cluster.summary().params;
  const tuned = scenario.tuned;
  $("matrix-title").textContent = "十档首答正确率假设 · " + ["原假设","上一版","微调版","高档优化"][tuned];
  showQuality(qualityTables[tuned]);
  const extended = scenario.synthetic;
  const context = scenario.input ? `输入固定为 ${fmt(scenario.input)} token。` :
    extended ? "每段对话附带 1,536 token 参考材料，同一段内可复用前缀。" : "输入按原题材料与已采纳的历史回答计算。";
  const scales = extended ? "简答 120–200、说明 330–550、详述 600–1,000" : "简答 48–80、说明 144–240、详述 384–640";
  $("material-note").textContent = context + (scenario.visible ? `回答固定为 ${fmt(scenario.visible)} token。` :
    `${scales} token，概率分别为 60%、30%、10%。思考量另计。`);
  $("length-rows").innerHTML = lengthTables[Number(extended) + (tuned === 3 ? 2 : 0)].map(([label,...counts],i) =>
    "<tr><th>" + label + "</th>" + counts.map(v => "<td>" + (!i && scenario.visible ? fmt(scenario.visible) : v) + "</td>").join("") + "</tr>").join("");
  $("notes").showModal();
};
window.addEventListener("resize", draw);
document.addEventListener("keydown", (e) => {
  if (e.code === "Space" && e.target === document.body && !document.querySelector("dialog[open]")) {
    e.preventDefault();
    $("play").click();
  }
});
let qualityTables, lengthTables;
async function init() {
  const [models, verification, lengths, actions, previous, refined, extendedLengths, optimized, highLengths, highExtended] = await Promise.all(
    ["models", "controls", "lengths", "quality", "quality-previous", "quality-refined", "extended-lengths","quality-high","high-lengths","high-extended-lengths"].map(async (key) => {
      const response = await fetch("/" + key + ".json");
      if (!response.ok) throw new Error(key);
      return response.json();
    }),
  );
  qualityTables = [previous,actions,refined,optimized];
  const routerResponse = await fetch("/router-menu.json");
  if (!routerResponse.ok) throw new Error("路由器目录加载失败");
  const menu = await routerResponse.json();
  cluster.configure(verification, models, menu);
  const legacy = models.some(m => m.limit == null);
  if (legacy) {
    $("seq-note").title = "请重新启动服务以使用分模型上限";
  }
  $("batch-note").textContent = legacy ? "当前仍是统一 16 条的旧服务。重新启动后可查看各池上限。" :
    `每列代表一个副本，按需组批。以每条序列 ${fmt(models[0].reserve)} token 校验状态空间，并按 2,048 上下文、纯解码每步不超过 ${models[0].step_ms} ms 筛选档位。吞吐为 token/s 的模拟值。`;
  lengthTables = [lengths, extendedLengths, highLengths, highExtended];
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
        (m.limit ?? 16) +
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
  const breakdown = setupDistribution(actions, cluster);
  const assets = await (await fetch("/local-figures.json")).json();
  for (const tab of $("figure-tabs").children) {
    const id = tab.dataset.fig;
    tab.hidden = id !== "distribution" && (id === "luna" ? !menu.luna : !assets.includes("/" + id + ".png"));
  }
  for (const a of document.querySelectorAll('#report-footer a[href$=".pdf"]'))
    a.hidden = !assets.includes(a.getAttribute("href"));
  const figures = {
    diagnostics: "运算类别 · ConvFinQA 427 轮",
    paired: "固定请求流 · 四种策略 · 8 个路由器等权",
    calibration: "按财报划分 · 五折交叉校准 · 仿真能力标签",
    impact: "高流量 · 相同任务流和种子 · 五次配对",
    people: "模拟用户 · Decider 1.2 · 常规阅读 · 三次平均",
    rhythm: "模拟用户 · Decider 1.2 · 使用节奏对照"
  };
  const modes = $("luna-modes").querySelectorAll("button");
  let lunaData;
  async function showLuna(mode) {
    for (const b of modes) b.setAttribute("aria-pressed", b.dataset.mode === mode);
    const view = $("luna-readout");
    if (!lunaData) {
      view.textContent = "正在读取本地记录…";
      try {
        const res = await fetch("/luna-summary.json");
        if (!res.ok) throw new Error();
        lunaData = await res.json();
      } catch {
        view.textContent = "未能读取 Luna 的本地记录，请重新打开此页。";
        return;
      }
    }
    if ($("luna-modes").querySelector('[aria-pressed="true"]').dataset.mode !== mode) return;
    const d = lunaData, counts = d[mode], original = mode === "reference";
    const total = a => a.reduce((sum, n) => sum + n, 0);
    const hits = total(counts.map((a, i) => a[i]));
    const pct = (n, m) => (100 * n / m).toFixed(2) + "%";
    const classes = ["查值", "单步运算", "复合运算"];
    const rows = counts.map((a, i) => `<tr><th scope="row">${classes[i]}</th>
      ${a.map((v,j)=>`<td class="${i===j ? 'match' : ''}">${v}</td>`).join("")}
      <td>${a[i]} / ${total(a)}</td></tr>`).join("");
    view.innerHTML = `
      <div class="luna-result"><strong>${pct(hits,d.n)}</strong>
        <div><b>难度判断命中 ${hits} / ${d.n} 轮</b>
        <span>${original ? "按原始计算程序的总运算数评分，与主实验一致。" : "扣除可复用的历史运算，仅用于事后分析。"}</span></div>
      </div>
      <div class="table-scroll"><table aria-label="参考类别和预测类别的交叉统计">
        <thead><tr><th>参考类别</th><th>判为查值</th><th>判为单步</th><th>判为复合</th><th>命中 / 总数</th></tr></thead>
        <tbody>${rows}</tbody></table></div>
      <div class="luna-explain"><b>${original ? "为什么会把复合题判成单步？" : "为什么命中率提高了？"}</b>
        <p>${original ? `原题中有 ${d.missed} 轮复合运算被判为单步，其中 ${d.reusable} 轮可以复用前文结果。例如，已算出租金差额，再问涨幅时只需做除法。` :
        `扣除前文已经完成的运算后，复合题从 ${total(d.reference[2])} 轮减至 ${total(d.remaining[2])} 轮。模型的预测没有变化，不能据此推断它更擅长解复合题。`}</p>
      </div>
      <div class="luna-source">离线记录 · ${d.n} 次请求 · ${d.tokens.toLocaleString("en-US")} 输入 token · 中位耗时 ${d.ms.toLocaleString("en-US")} ms · 估算 $${Number(d.estimated).toFixed(5)}</div>
      <div class="luna-note">切换评分口径只影响本页统计，集群仍按累计运算评分。</div>`;
  }
  for (const b of modes) b.onclick = () => showLuna(b.dataset.mode);
  const tabs = $("figure-tabs").querySelectorAll("button");

  function panel(key) {
    for (const b of tabs) b.setAttribute("aria-pressed", b.dataset.fig === key);

    const local = key === "distribution";
    $("luna-panel").hidden = key !== "luna";
    $("figure").hidden = $("report-footer").hidden = local || key === "luna";
    $("distribution").hidden = !local;
    if (local) return breakdown();
    if (key === "luna") return showLuna("reference");
    $("report-type").textContent = figures[key] || "历史实验 · 自动核验版 · 短回答 · 36 / 9 / 3 卡 · 五个种子";
    $("figure").src = "/" + key + ".png";
    $("figure").alt = [...tabs].find(b=>b.dataset.fig===key).textContent;
  }
  for (const tab of tabs) tab.onclick = () => panel(tab.dataset.fig);

  $("charts").onclick = () => {
    playback(false);
    $("figure-tabs").firstElementChild.click();
    $("results").showModal();
  };
  controls();
  loadCluster(!matchMedia("(prefers-reduced-motion: reduce)").matches);
  requestAnimationFrame(frame);
}
init().catch(message);

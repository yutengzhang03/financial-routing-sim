const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

const TASKS = {
  benchmark: [
    { label: "FQC", name: "定量计算", color: "#55e6c1", weight: 31 },
    { label: "ELR", name: "事件逻辑", color: "#a78bfa", weight: 60 },
    { label: "CI", name: "反事实", color: "#60a5fa", weight: 9 },
  ],
  production: [
    { label: "completion", name: "代码补全", color: "#55e6c1", weight: 50 },
    { label: "code_ask", name: "代码问答", color: "#a78bfa", weight: 30 },
    { label: "agent_step", name: "Agent 步骤", color: "#fbbf24", weight: 20 },
  ],
};

const STRATEGIES = {
  all_qwen: ["全弱模型", "All Qwen"],
  all_deepseek: ["全强模型", "All DeepSeek"],
  mixed_rule: ["静态任务规则", "Task rule"],
  random_mixed: ["容量平衡随机", "Random"],
  queue_aware: ["队列感知", "Queue-aware"],
};

const state = {
  staticScenario: "benchmark",
  dynamicScenario: "benchmark",
  staticController: null,
  staticTimer: null,
  animation: null,
};

function toast(message, error = false) {
  const el = $("#toast");
  el.textContent = message;
  el.className = `toast show${error ? " error" : ""}`;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => el.className = "toast", 2800);
}

function normalizeWeights(values) {
  const sum = values.reduce((a, b) => a + b, 0);
  return sum > 0 ? values.map(v => v / sum) : values.map(() => 1 / values.length);
}

function renderTaskSliders(prefix, scenario) {
  const root = $(`#${prefix}-task-sliders`);
  root.innerHTML = TASKS[scenario].map((task, index) => `
    <label class="task-row">
      <i class="task-dot" style="background:${task.color}"></i>
      <span title="${task.name}">${task.label}</span>
      <input type="range" min="0" max="100" step="1" value="${task.weight}" data-task="${index}" aria-label="${task.name}权重" />
      <output data-task-output="${index}">${task.weight}%</output>
    </label>`).join("");
  $$("input", root).forEach(input => input.addEventListener("input", () => {
    const values = $$("input", root).map(el => Number(el.value));
    const normalized = normalizeWeights(values);
    $$("output", root).forEach((el, i) => el.textContent = `${Math.round(normalized[i] * 100)}%`);
    const summary = $(`#${prefix}-task-summary`);
    if (summary) summary.textContent = normalized.map(v => Math.round(v * 100)).join(" / ");
  }));
}

function setScenario(prefix, scenario) {
  state[`${prefix}Scenario`] = scenario;
  $$(`#${prefix}-scenario-switch button`).forEach(btn => btn.classList.toggle("active", btn.dataset.scenario === scenario));
  renderTaskSliders(prefix, scenario);
  if (prefix === "static") {
    $("#static-load").value = scenario === "production" ? "0.5" : "0.3";
    updateStaticLabels();
    scheduleStatic();
  } else {
    $("#dynamic-load").value = "1.2";
    updateDynamicLabels();
  }
}

function updateGpuStrip(strongReplicas) {
  const strip = $("#static-gpu-strip");
  strip.innerHTML = Array.from({ length: 12 }, (_, i) => `<i class="gpu-unit${i >= 12 - strongReplicas ? " strong" : ""}"></i>`).join("");
  const weak = 12 - strongReplicas;
  $("#static-gpu-value").textContent = `${Math.round(strongReplicas / 12 * 100)}%`;
  $("#static-weak-count").textContent = weak ? `${weak * 4} × Qwen` : "无 Qwen";
  $("#static-strong-count").textContent = strongReplicas ? `${strongReplicas} × DeepSeek` : "无 DeepSeek";
}

function updateStaticLabels() {
  const strong = Number($("#static-gpu").value);
  updateGpuStrip(strong);
  $("#static-load-value").textContent = `${Number($("#static-load").value).toFixed(2)}×`;
  $("#static-input-value").textContent = `${Number($("#static-input").value).toFixed(2).replace(/0$/, "")}×`;
  $("#static-output-value").textContent = `${Number($("#static-output").value).toFixed(2).replace(/0$/, "")}×`;
  const hit = { release: 0, "30s": 15, "5m": 35 }[$("#static-cache").value];
  $("#static-cache-value").textContent = `${hit}% 命中`;
  const values = $$("#static-task-sliders input").map(el => Number(el.value));
  const normalized = normalizeWeights(values);
  $("#static-task-summary").textContent = normalized.map(v => Math.round(v * 100)).join(" / ");
  $$("#static-task-sliders output").forEach((el, i) => el.textContent = `${Math.round(normalized[i] * 100)}%`);
}

function updateDynamicLabels() {
  const strong = Number($("#dynamic-gpu").value);
  $("#dynamic-gpu-value").textContent = `${strong * 4} / 48`;
  $("#dynamic-load-value").textContent = `${Number($("#dynamic-load").value).toFixed(2)}×`;
  $("#dynamic-input-value").textContent = `${Number($("#dynamic-input").value).toFixed(2).replace(/0$/, "")}×`;
  $("#dynamic-output-value").textContent = `${Number($("#dynamic-output").value).toFixed(2).replace(/0$/, "")}×`;
  const values = $$("#dynamic-task-sliders input").map(el => Number(el.value));
  const normalized = normalizeWeights(values);
  $("#dynamic-task-summary").textContent = normalized.map(v => Math.round(v * 100)).join(" / ");
  $$("#dynamic-task-sliders output").forEach((el, i) => el.textContent = `${Math.round(normalized[i] * 100)}%`);
}

function collectSettings(prefix) {
  const scenario = state[`${prefix}Scenario`];
  const settings = {
    scenario,
    strong_gpus: Number($(`#${prefix}-gpu`).value) * 4,
    load: Number($(`#${prefix}-load`).value),
    input_scale: Number($(`#${prefix}-input`).value),
    output_scale: Number($(`#${prefix}-output`).value),
    cache_policy: $(`#${prefix}-cache`).value,
  };
  $$(`#${prefix}-task-sliders input`).forEach((el, i) => settings[`weight_${i}`] = Number(el.value) / 100);
  if (prefix === "static") settings.quality_scenario = $("#static-quality").value;
  return settings;
}

async function postJSON(url, payload) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "仿真请求失败");
  return data;
}

function scheduleStatic() {
  clearTimeout(state.staticTimer);
  state.staticController?.abort();
  state.staticTimer = setTimeout(runStatic, 420);
}

async function runStatic() {
  const controller = new AbortController();
  state.staticController = controller;
  $("#insight-text").textContent = "正在基于当前设定计算五种策略…";
  try {
    const response = await fetch("/api/static", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(collectSettings("static")),
      signal: controller.signal,
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "仿真请求失败");
    renderStatic(data);
  } catch (error) {
    if (error.name !== "AbortError") {
      $("#insight-text").textContent = "计算失败，请检查参数或服务状态。";
      toast(error.message, true);
    }
  }
}

function formatCompact(value) {
  if (value >= 1000000) return `${(value / 1000000).toFixed(1)}M`;
  if (value >= 1000) return `${(value / 1000).toFixed(value >= 10000 ? 0 : 1)}K`;
  return Math.round(value).toString();
}

function renderStatic(data) {
  const rows = [...data.summary].sort((a, b) => b.correct_on_time_rate - a.correct_on_time_rate);
  const best = rows[0];
  $("#metric-cot").textContent = `${(best.correct_on_time_rate * 100).toFixed(1)}%`;
  $("#metric-p95").textContent = `${best.p95_latency_seconds.toFixed(1)}s`;
  $("#metric-ontime").textContent = `${(best.on_time_rate * 100).toFixed(1)}%`;
  $("#metric-timeout").textContent = `${(best.timeout_rate * 100).toFixed(1)}%`;
  const unit = data.config.scenario === "production" ? "调用/s" : "req/s";
  $("#arrival-label").textContent = `${data.arrival_rate.toFixed(1)} ${unit}`;
  $("#token-label").textContent = `${formatCompact(data.mean_input_tokens)} in / ${formatCompact(data.mean_output_tokens)} out`;
  const selectedCapacity = data.capacities.queue_aware ?? data.capacities[Object.keys(data.capacities)[0]];
  $("#capacity-value").textContent = `${selectedCapacity.toFixed(2)} ${unit}`;

  const max = Math.max(...rows.map(row => row.correct_on_time_rate), 0.01);
  $("#strategy-chart").innerHTML = rows.map(row => {
    const [name, english] = STRATEGIES[row.strategy];
    return `<div class="strategy-row${row.strategy === best.strategy ? " best" : ""}">
      <div class="strategy-name"><b>${name}</b><small>${english} · P95 ${row.p95_latency_seconds.toFixed(1)}s</small></div>
      <div class="bar-track"><div class="bar-fill" style="width:${row.correct_on_time_rate / max * 100}%"></div></div>
      <div class="strategy-value">${(row.correct_on_time_rate * 100).toFixed(1)}%</div>
    </div>`;
  }).join("");

  const weights = data.task_weights;
  const circumference = 2 * Math.PI * 48;
  let offset = 0;
  $("#donut-segments").innerHTML = TASKS[data.config.scenario].map((task, i) => {
    const length = weights[i] * circumference;
    const segment = `<circle class="donut-segment" cx="60" cy="60" r="48" stroke="${task.color}" stroke-dasharray="${length} ${circumference - length}" stroke-dashoffset="${-offset}"></circle>`;
    offset += length;
    return segment;
  }).join("");
  $("#task-legend").innerHTML = TASKS[data.config.scenario].map((task, i) => `
    <div class="legend-row"><span><i class="task-dot" style="background:${task.color}"></i>${task.name}</span><b>${Math.round(weights[i] * 100)}%</b></div>`).join("");

  const strongPct = Math.round(data.config.strong_gpus / 48 * 100);
  const bestName = STRATEGIES[best.strategy][0];
  const pressure = data.config.load >= 1 ? "已进入过载区" : data.config.load >= 0.7 ? "已接近容量边界" : "当前仍有容量余量";
  const kvWarning = data.config.kv_warning ? " 注意：当前最长请求 × DeepSeek 参考并发已超过公开 KV 余量，结果外推风险较高。" : "";
  $("#insight-text").textContent = `在强模型占 ${strongPct}% GPU、负载 ${data.config.load.toFixed(2)}× 的设定下，${pressure}；${bestName}的“正确且按时完成率”最高，为 ${(best.correct_on_time_rate * 100).toFixed(1)}%。缓存策略按 ${Math.round(data.config.cache_hit_rate * 100)}% 等效 prefill 命中率计入。${kvWarning}`;
}

function resetStatic() {
  const scenario = state.staticScenario;
  $("#static-gpu").value = 4;
  $("#static-load").value = scenario === "production" ? 0.5 : 0.3;
  $("#static-input").value = 1;
  $("#static-output").value = 1;
  $("#static-cache").value = "release";
  $("#static-quality").value = "complementary";
  renderTaskSliders("static", scenario);
  updateStaticLabels();
  scheduleStatic();
}

function resetDynamic() {
  const scenario = state.dynamicScenario;
  $("#dynamic-gpu").value = 4;
  $("#dynamic-load").value = 1.2;
  $("#dynamic-input").value = 1;
  $("#dynamic-output").value = 1;
  $("#dynamic-cache").value = "release";
  renderTaskSliders("dynamic", scenario);
  updateDynamicLabels();
}

class FlowAnimation {
  constructor(canvas, data) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.data = data;
    this.requests = new Map();
    this.positions = new Map();
    this.drawn = [];
    this.time = 0;
    this.speed = Number($("#play-speed").value);
    this.playing = true;
    this.last = 0;
    this.hoverId = null;
    this.buildRequests();
    this.startTime = this.requests[0]?.arrival || 0;
    this.time = this.startTime;
    this.resize();
    this.observer = new ResizeObserver(() => this.resize());
    this.observer.observe(canvas.parentElement);
    canvas.addEventListener("mousemove", event => this.onHover(event));
    canvas.addEventListener("mouseleave", () => { $("#canvas-tooltip").style.display = "none"; });
    this.frame = this.frame.bind(this);
    requestAnimationFrame(this.frame);
  }

  buildRequests() {
    for (const event of this.data.events) {
      if (!this.requests.has(event.id)) this.requests.set(event.id, { id: event.id });
      const request = this.requests.get(event.id);
      if (event.type === "arrive") Object.assign(request, event, { arrival: event.t });
      if (event.type === "route") request.model = event.model;
      if (event.type === "start") Object.assign(request, event, { start: event.t });
      if (event.type === "finish") Object.assign(request, event, { finish: event.t });
    }
    this.requests = [...this.requests.values()].sort((a, b) => a.arrival - b.arrival);
  }

  resize() {
    const rect = this.canvas.parentElement.getBoundingClientRect();
    this.w = rect.width;
    this.h = rect.height;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.canvas.width = Math.round(this.w * dpr);
    this.canvas.height = Math.round(this.h * dpr);
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  frame(timestamp) {
    const dt = this.last ? Math.min((timestamp - this.last) / 1000, 0.06) : 0;
    this.last = timestamp;
    if (this.playing) {
      this.time = Math.min(this.data.duration, this.time + dt * this.speed);
      if (this.time >= this.data.duration) {
        this.playing = false;
        $("#play-toggle").textContent = "▷";
        $("#play-toggle").setAttribute("aria-label", "播放");
      }
    }
    this.draw();
    this.updateMetrics();
    requestAnimationFrame(this.frame);
  }

  layout() {
    const both = Object.keys(this.data.deployments).length === 2;
    const lanes = {};
    if (both) {
      lanes.qwen = { y: this.h * 0.34, color: "#55e6c1", rgb: "85,230,193", name: "Qwen4 · 弱模型", x: this.w * 0.31 };
      lanes.deepseek = { y: this.h * 0.69, color: "#a78bfa", rgb: "167,139,250", name: "DeepSeek V4 · 强模型", x: this.w * 0.31 };
    } else {
      const name = Object.keys(this.data.deployments)[0];
      lanes[name] = { y: this.h * 0.52, color: name === "qwen" ? "#55e6c1" : "#a78bfa", rgb: name === "qwen" ? "85,230,193" : "167,139,250", name: name === "qwen" ? "Qwen4 · 弱模型" : "DeepSeek V4 · 强模型", x: this.w * 0.31 };
    }
    return { lanes, queueX: this.w * 0.43, serviceX: this.w * 0.64, doneX: this.w * 0.93, ingressX: this.w * 0.11 };
  }

  draw() {
    const ctx = this.ctx;
    const { lanes, queueX, serviceX, doneX, ingressX } = this.layout();
    ctx.clearRect(0, 0, this.w, this.h);
    ctx.save();
    ctx.strokeStyle = "rgba(148,163,184,0.045)";
    ctx.lineWidth = 1;
    for (let x = 0; x < this.w; x += 36) { ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, this.h); ctx.stroke(); }
    for (let y = 0; y < this.h; y += 36) { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(this.w, y); ctx.stroke(); }

    ctx.font = "600 10px Inter, system-ui, sans-serif";
    ctx.fillStyle = "#667994";
    ctx.letterSpacing = "1px";
    ctx.fillText("请求入口", ingressX - 18, 30);
    ctx.fillText("模型池 / 队列 / 执行槽", this.w * 0.39, 30);
    ctx.fillText("完成", doneX - 10, 30);

    for (const [name, lane] of Object.entries(lanes)) {
      const dep = this.data.deployments[name];
      ctx.fillStyle = "rgba(8,15,28,0.62)";
      ctx.strokeStyle = `rgba(${lane.rgb},0.13)`;
      ctx.lineWidth = 1;
      this.roundRect(this.w * 0.285, lane.y - 74, this.w * 0.65, 148, 18);
      ctx.fill(); ctx.stroke();

      ctx.strokeStyle = `rgba(${lane.rgb},0.18)`;
      ctx.setLineDash([4, 7]);
      ctx.beginPath(); ctx.moveTo(ingressX + 16, this.h * 0.52); ctx.bezierCurveTo(this.w * 0.25, this.h * 0.52, this.w * 0.28, lane.y, queueX - 18, lane.y); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(queueX + 120, lane.y); ctx.lineTo(serviceX - 16, lane.y); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(serviceX + 190, lane.y); ctx.lineTo(doneX - 16, lane.y); ctx.stroke();
      ctx.setLineDash([]);

      ctx.fillStyle = lane.color;
      ctx.font = "600 13px Inter, system-ui, sans-serif";
      ctx.fillText(lane.name, lane.x, lane.y - 40);
      ctx.fillStyle = "#70829e";
      ctx.font = "10px Inter, system-ui, sans-serif";
      ctx.fillText(`${dep.replicas} 副本 · ${dep.slots} 有效并发槽`, lane.x, lane.y - 22);
      ctx.fillStyle = "#4e607b";
      ctx.fillText("FIFO 队列", queueX - 4, lane.y - 48);
      ctx.fillText("执行槽", serviceX - 4, lane.y - 48);

      for (let i = 0; i < 6; i++) {
        const x = serviceX + i * 30;
        ctx.fillStyle = `rgba(${lane.rgb},0.055)`;
        ctx.strokeStyle = `rgba(${lane.rgb},0.16)`;
        this.roundRect(x, lane.y - 14, 22, 28, 6); ctx.fill(); ctx.stroke();
      }
      ctx.fillStyle = "#465973";
      ctx.font = "9px Inter, system-ui, sans-serif";
      ctx.fillText("+", serviceX + 184, lane.y + 3);
    }

    const active = this.requests.filter(r => r.start !== undefined && r.finish !== undefined && r.start <= this.time && r.finish > this.time);
    const waiting = this.requests.filter(r => r.start !== undefined && r.arrival <= this.time && r.start > this.time);
    for (const [name, lane] of Object.entries(lanes)) {
      const a = active.filter(r => r.model === name).length;
      const q = waiting.filter(r => r.model === name).length;
      ctx.fillStyle = `rgba(${lane.rgb},0.12)`;
      this.roundRect(this.w * 0.285 + this.w * 0.65 - 142, lane.y - 66, 126, 24, 8); ctx.fill();
      ctx.fillStyle = lane.color;
      ctx.font = "600 9px Inter, system-ui, sans-serif";
      ctx.fillText(`执行 ${a}  ·  排队 ${q}`, this.w * 0.285 + this.w * 0.65 - 132, lane.y - 50);
    }

    this.drawn = [];
    const waitingByModel = {};
    const activeByModel = {};
    const finishedByModel = {};
    for (const request of this.requests) {
      if (request.arrival > this.time || request.finish === undefined || request.model === undefined) continue;
      if (request.finish < this.time - 1.4) continue;
      let x, y, alpha = 1, scale = 1;
      if (this.time < request.start) {
        const rank = (waitingByModel[request.model] || 0);
        waitingByModel[request.model] = rank + 1;
        if (rank >= 12) continue;
        x = queueX + (rank % 4) * 24;
        y = laneY(lanes[request.model].y) - 20 + Math.floor(rank / 4) * 18;
      } else if (this.time < request.finish) {
        const rank = (activeByModel[request.model] || 0);
        activeByModel[request.model] = rank + 1;
        if (rank >= 6) continue;
        x = serviceX + rank * 30 + 11;
        y = lanes[request.model].y;
        scale = 1.08;
      } else {
        const rank = (finishedByModel[request.model] || 0);
        finishedByModel[request.model] = rank + 1;
        if (rank >= 8) continue;
        x = doneX;
        y = lanes[request.model].y + Math.sin(request.id * 1.7) * 28;
        alpha = Math.max(0, 1 - (this.time - request.finish) / 1.4);
      }
      this.moveCard(request, x, y, alpha, scale);
      this.drawCard(request, lanes[request.model].color, alpha, scale);
    }

    if (!this.requests.length || this.time < this.startTime + 0.2) {
      ctx.fillStyle = "#70829e";
      ctx.font = "12px Inter, system-ui, sans-serif";
      ctx.textAlign = "center";
      ctx.fillText("请求即将进入路由层", this.w / 2, this.h - 28);
      ctx.textAlign = "left";
    }
    ctx.restore();
  }

  moveCard(request, x, y, alpha, scale) {
    let position = this.positions.get(request.id);
    if (!position) {
      position = { x: this.w * 0.11, y: this.h * 0.52, alpha: 0, scale: 0.7 };
      this.positions.set(request.id, position);
    }
    position.x += (x - position.x) * 0.16;
    position.y += (y - position.y) * 0.16;
    position.alpha += (alpha - position.alpha) * 0.18;
    position.scale += (scale - position.scale) * 0.18;
    request._x = position.x; request._y = position.y; request._alpha = position.alpha; request._scale = position.scale;
  }

  drawCard(request, color, alpha, scale) {
    const ctx = this.ctx;
    const w = 20 * scale, h = 13 * scale;
    ctx.save();
    ctx.globalAlpha = request._alpha;
    ctx.shadowColor = color;
    ctx.shadowBlur = request.start <= this.time && request.finish > this.time ? 12 : 4;
    ctx.fillStyle = color;
    this.roundRect(request._x - w / 2, request._y - h / 2, w, h, 4); ctx.fill();
    ctx.shadowBlur = 0;
    const taskColor = TASKS[this.data.config.scenario].find(t => t.label === request.task)?.color || "#ffffff";
    ctx.fillStyle = taskColor;
    ctx.beginPath(); ctx.arc(request._x, request._y, 2.1, 0, Math.PI * 2); ctx.fill();
    ctx.restore();
    this.drawn.push({ request, x: request._x, y: request._y });
  }

  roundRect(x, y, w, h, r) {
    const ctx = this.ctx;
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.arcTo(x + w, y, x + w, y + h, r);
    ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r);
    ctx.arcTo(x, y, x + w, y, r);
    ctx.closePath();
  }

  updateMetrics() {
    const arrived = this.requests.filter(r => r.arrival <= this.time).length;
    const active = this.requests.filter(r => r.start <= this.time && r.finish > this.time).length;
    const queued = this.requests.filter(r => r.arrival <= this.time && r.start > this.time).length;
    const done = this.requests.filter(r => r.finish <= this.time).length;
    const routed = this.requests.filter(r => r.arrival <= this.time && r.model);
    const qwen = routed.filter(r => r.model === "qwen").length;
    $("#live-arrived").textContent = arrived;
    $("#live-active").textContent = active;
    $("#live-queued").textContent = queued;
    $("#live-done").textContent = done;
    $("#live-qwen").textContent = routed.length ? `${Math.round(qwen / routed.length * 100)}%` : "0%";
    $("#live-ds").textContent = routed.length ? `${Math.round((routed.length - qwen) / routed.length * 100)}%` : "0%";
    $("#timeline-fill").style.width = `${(this.time - this.startTime) / Math.max(0.001, this.data.duration - this.startTime) * 100}%`;
  }

  onHover(event) {
    const rect = this.canvas.getBoundingClientRect();
    const x = event.clientX - rect.left, y = event.clientY - rect.top;
    let nearest = null, distance = 15;
    for (const item of this.drawn) {
      const d = Math.hypot(item.x - x, item.y - y);
      if (d < distance) { nearest = item; distance = d; }
    }
    const tooltip = $("#canvas-tooltip");
    if (!nearest) { tooltip.style.display = "none"; return; }
    const r = nearest.request;
    const status = this.time < r.start ? "排队中" : this.time < r.finish ? "执行中" : r.on_time ? "按时完成" : "已超时";
    tooltip.innerHTML = `<b>#${r.id} · ${r.task}</b><br>${r.model === "qwen" ? "Qwen" : "DeepSeek"} · ${status}<br>输入 ${formatCompact(r.input)} / 输出 ${formatCompact(r.output)} token`;
    tooltip.style.display = "block";
    tooltip.style.left = `${Math.min(x + 14, this.w - 180)}px`;
    tooltip.style.top = `${Math.max(8, y - 70)}px`;
  }

  toggle() {
    if (this.time >= this.data.duration) this.time = this.startTime;
    this.playing = !this.playing;
    $("#play-toggle").textContent = this.playing ? "Ⅱ" : "▷";
    $("#play-toggle").setAttribute("aria-label", this.playing ? "暂停" : "播放");
  }

  restart() {
    this.time = this.startTime;
    this.playing = true;
    this.positions.clear();
    $("#play-toggle").textContent = "Ⅱ";
  }
}

function laneY(y) { return y; }

async function generateDynamic() {
  const empty = $("#animation-empty");
  empty.classList.remove("hidden");
  empty.innerHTML = '<span class="loader"></span><p>正在生成请求流…</p>';
  try {
    const data = await postJSON("/api/dynamic", collectSettings("dynamic"));
    if (state.animation) state.animation.observer.disconnect();
    state.animation = new FlowAnimation($("#flow-canvas"), data);
    $("#dynamic-strategy").textContent = STRATEGIES[data.strategy][0];
    empty.classList.add("hidden");
    if (data.config.display_capped) toast("动画已限制显示请求速率，静态实验仍使用完整负载");
  } catch (error) {
    empty.innerHTML = `<p>${error.message}</p>`;
    toast(error.message, true);
  }
}

function bindEvents() {
  $$(".tab").forEach(tab => tab.addEventListener("click", () => {
    $$(".tab").forEach(t => t.classList.toggle("active", t === tab));
    $$(".view").forEach(view => view.classList.toggle("active", view.id === `${tab.dataset.view}-view`));
    if (tab.dataset.view === "dynamic") setTimeout(() => state.animation?.resize(), 50);
  }));
  $$("#scenario-switch button").forEach(btn => btn.addEventListener("click", () => setScenario("static", btn.dataset.scenario)));
  $$("#dynamic-scenario-switch button").forEach(btn => btn.addEventListener("click", () => setScenario("dynamic", btn.dataset.scenario)));
  ["static-gpu", "static-load", "static-input", "static-output", "static-cache", "static-quality"].forEach(id => {
    $(`#${id}`).addEventListener("input", () => { updateStaticLabels(); scheduleStatic(); });
  });
  ["dynamic-gpu", "dynamic-load", "dynamic-input", "dynamic-output", "dynamic-cache"].forEach(id => {
    $(`#${id}`).addEventListener("input", updateDynamicLabels);
  });
  ["static", "dynamic"].forEach(prefix => {
    $(`#${prefix}-task-sliders`).addEventListener("input", () => {
      if (prefix === "static") { updateStaticLabels(); scheduleStatic(); }
      else updateDynamicLabels();
    });
  });
  $("#reset-static").addEventListener("click", resetStatic);
  $("#reset-dynamic").addEventListener("click", resetDynamic);
  $("#generate-dynamic").addEventListener("click", generateDynamic);
  $("#play-toggle").addEventListener("click", () => state.animation?.toggle());
  $("#restart").addEventListener("click", () => state.animation?.restart());
  $("#play-speed").addEventListener("change", event => { if (state.animation) state.animation.speed = Number(event.target.value); });
}

function init() {
  renderTaskSliders("static", "benchmark");
  renderTaskSliders("dynamic", "benchmark");
  updateStaticLabels();
  updateDynamicLabels();
  bindEvents();
  const initialView = new URLSearchParams(window.location.search).get("view");
  if (initialView === "dynamic") $(".tab[data-view='dynamic']").click();
  runStatic();
  generateDynamic();
}

init();

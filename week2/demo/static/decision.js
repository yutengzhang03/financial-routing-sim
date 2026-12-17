const $ = (id) => document.getElementById(id);
const pct = (value) => (value * 100).toFixed(2) + "%";
const sec = (value) => value.toFixed(3) + " s";
const count = (value) => value.toLocaleString("en-US");
const meets = (row, target) => row.p_final + 1e-12 >= target;

// Use the same threshold tolerance as solver.choices. Never switch the simulated
// execution itself when inspecting an alternative.
export function outcome(row, decision) {
  const selected = row.action === decision.action;
  if (selected) return meets(row, decision.target) ? "已选" : "回退选中";
  if (!meets(row, decision.target)) return "未达标";
  if (row.expected_s > decision.expected_s) return "达标 · 较慢";
  return "达标 · 同速";
}

function comparison(row, decision) {
  if (row.action === decision.action) {
    if (!meets(row, decision.target)) return "没有达标方案，优先答对率，同分选最快。";
    if (!decision.previous) return "首轮选择满足质量要求且期望耗时最短的方案。";
    const previous = decision.previous.split("/")[0];
    if (decision.stay_s === null) return `留在 ${previous} 池无法达标，因此切换模型。`;
    if (previous === row.action.split("/")[0]) return "留在原模型池即可达标，且预计用时最短。";
    const gain = decision.stay_s - row.expected_s;
    return `留在 ${previous} 池需 ${sec(decision.stay_s)}，切换预计省 ${sec(gain)}（${pct(gain / decision.stay_s)}）。`;
  }
  if (!meets(row, decision.target)) {
    return `距门槛还差 ${((decision.target - row.p_final) * 100).toFixed(2)} 个百分点。`;
  }
  if (row.expected_s === decision.expected_s) return "预计耗时相同，按答对率和固定顺序择优。";
  return `满足门槛，比选中方案预计多用 ${sec(row.expected_s - decision.expected_s)}。`;
}

function details(row, decision, cfg) {
  const latency = `${sec(row.first_s)} + ${pct(row.trigger)} × ${sec(row.backup_s)}`;
  const dispatch = row.first_s - row.wait_s - row.transfer_s - row.prefill_s - row.decode_s;
  const line = (label, value, expression) =>
    `<div class="calc-line"><div>${label}<b>${value}</b></div><small>${expression}</small></div>`;
  const prompt = row.input - row.cache;
  $("calculation").innerHTML = `
    <div class="calc-name">${row.action}<span>同模型 · 同档位</span></div>
    <div class="calc-meta">命中 ${count(row.cache)} · 预填充 ${count(prompt)} token</div>
    ${line("首答耗时", sec(row.first_s),
      `预计回答 ${row.predicted_visible} + 思考 ${row.predicted_thinking} token<br>路由 ${sec(dispatch)} · 排队 ${sec(row.wait_s)} · 传输 ${sec(row.transfer_s)}<br>预填充 ${sec(row.prefill_s)} · 生成 ${sec(row.decode_s)}`)}
    ${line("用户重新生成", pct(row.trigger), row.trigger ? `按冷缓存估计，额外耗时 ${sec(row.backup_s)}` : "本次回放已关闭重新生成")}
    ${line("期望耗时", sec(row.expected_s), row.trigger ? latency : "仅计首答耗时")}
    ${line("预计首答正确率", pct(row.p_first), cfg.local ? "假定前序输入正确，实际依赖错误仍会传递。" : "本轮上游风险估计 " + pct(d.inherited_risk) + "。")}
    <div class="verdict">${comparison(row, decision)}</div>`;
}

export function showDecision(call, decision, ideal, cfg) {
  const d = decision;
  const feasible = meets(d, d.target);
  $("decision-title").textContent = `第 ${call.turn} 轮 · ${ideal ? "已知难度对照" : "期望耗时路由"}`;
  $("decision-meta").textContent =
    `${cfg.local ? "本步能力" : "含上游风险"} · 首答门槛 ${pct(d.target)} · 重新生成 ${cfg.regenerate}% · 难度后验置信度 ${pct(d.confidence)} · ${d.options} 种方案`;
  $("decision-result").textContent =
    `${feasible ? "达标最快" : "无方案达标，选最高答对率"}  ${d.action}  ·  ${pct(d.p_final)}  ·  ${sec(d.expected_s)}`;
  const objective = document.createElement("span");
  objective.textContent = feasible ? "arg min  E[T]   ·   首答正确率 ≥ " + pct(d.target) : "arg max  P(首答正确)   ·   同分选最快";
  $("decision-result").append(objective);
  const table = $("candidates");
  table.replaceChildren();
  for (const row of d.candidates) {
    const status = outcome(row, d);
    const tr = table.insertRow();
    const chosen = row.action === d.action;
    tr.className = chosen ? "chosen" : meets(row, d.target) ? "eligible" : "below";
    const button = document.createElement("button");
    button.textContent = row.action;
    button.setAttribute("aria-label", `查看 ${row.action} 计算，${status}`);
    button.setAttribute("aria-controls", "calculation");
    tr.insertCell().append(button);
    for (const value of [sec(row.first_s), row.trigger ? sec(row.backup_s) : "—", pct(row.p_first), sec(row.expected_s), status])
      tr.insertCell().textContent = value;
    tr.onclick = () => {
      for (const el of table.querySelectorAll("button")) el.setAttribute("aria-pressed", el === button);
      details(row, d, cfg);
    };
    button.setAttribute("aria-pressed", chosen);
    if (chosen) details(row, d, cfg);
  }
  $("explanation").showModal();
  $("explanation").scrollTop = 0;
}

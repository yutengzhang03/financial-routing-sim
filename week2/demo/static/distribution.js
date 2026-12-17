// Display only. Join simulation outcomes after routing, never before a decision.
const $ = (id) => document.getElementById(id);
const names = { L: "Qwen3.5-4B", M: "Qwen4-35B", H: "DeepSeek-V4-Flash" };
const colors = { L: "#5de2ca", M: "#75baff", H: "#b398ff" };
const levels = ["简单 · 查值", "中等 · 单运算", "困难 · 复合运算"];
const number = (n) => n.toLocaleString("zh-CN");
const percent = (n, total) => !total || !n ? "—" :
  n / total < .0005 ? "<0.1%" : (100 * n / total).toFixed(1) + "%";

export function showQuality(actions) {
  $("quality-rows").innerHTML = actions.map(a =>
    `<tr><th style="color:${colors[a.model]}">${names[a.model]}</th><td>${a.level}</td>` +
    a.success.map(v => `<td>${Math.round(1000 * v) / 10}%</td>`).join("") + "</tr>").join("");
}

export function setupDistribution(actions, cluster) {
  const tabs = [...$("dist-tabs").children];
  function draw(kind) {
    tabs.forEach((t,i) => t.setAttribute("aria-pressed", i === kind));
    const { params, distribution: counts, horizon, means, counts: taskCounts } = cluster.summary();
    const rows = actions.map(a => ({ ...a, n:counts[a.model + "/" + a.level][kind] }));
    const sum = (i, m) => rows.reduce((s, r) => s + (!m || r.model === m ? r.n[i] : 0), 0);
    const totals = levels.map((_, i) => sum(i));
    const policy = [...$("policy").options].find(o => o.value === params.policy).text;
    $("dist-scope").textContent = [params.policy === "predict" ? $("router").selectedOptions[0].text + " · " + policy : policy, params.fixed ? params.users + " 并发" : cluster.summary().rate.toFixed(2) + " 项/秒", horizon + " 秒",
      number(totals.reduce((a,b)=>a+b)) + " 次" + (kind ? "重新生成" : "首答")].join("   ·   ");
    const replay = cluster.summary();
    const dialogues = replay.dialogues?.filter((_, i) => replay.first[i].arrival >= params.warmup);
    const pilot = params.policy === "predict" && params.router.startsWith("pilot-");
    const total = totals.reduce((n,x)=>n+x,0);
    $("distribution").querySelector("p").textContent = pilot
      ? "4 份财报、12 个问题循环回放。表内按每轮实际运算数分组，次数包含重复任务。"
      : dialogues
      ? `${number(dialogues.length)} 段新模拟对话 · 计划平均 ${(dialogues.reduce((n,c)=>n+c.length,0)/Math.max(1,dialogues.length)).toFixed(2)} 轮 · 本表已入队简 / 中 / 难占比 ${totals.map(n=>percent(n,total)).join(" / ")}`
      : `全程（含预热）整题简 / 中 / 难共 ${taskCounts.join(" / ")} 项。表内按步骤难度统计回放期入队调用，各列独立计算。`;
    let grid = '<div class="dist-header">模型与思考档位</div>';
    grid += (dialogues ? ["简单","中等","困难"] : levels).map((name, i) => `<div class="dist-header">${name}<small>${number(totals[i])} 次</small></div>`).join("");
    grid += '<div class="dist-mean">平均可见回答</div>' + means[kind].map(n =>
      `<div class="dist-mean">${n ? n + " token" : "—"}</div>`).join("");
    for (const [model, name] of Object.entries(names)) {
      const color = colors[model];
      grid += `<strong style="color:${color}">${name}</strong>`;
      grid += totals.map((t,i) => `<strong style="color:${color}">${percent(sum(i,model),t)}</strong>`).join("");
      for (const row of rows.filter(r => r.model === model)) {
        grid += `<div class="dist-name">${row.level}</div>`;
        grid += row.n.map((n,i) =>
          `<div class="dist-cell" title="${number(n)} / ${number(totals[i])} 次">
            <span><i style="background:${color};width:${100*n/(totals[i]||1)}%"></i></span>
            <b>${percent(n,totals[i])}</b></div>`).join("");
      }
    }
    $("dist-grid").innerHTML = grid;
  }
  tabs.forEach((tab,i) => tab.onclick = () => draw(i));
  return () => draw(0);
}

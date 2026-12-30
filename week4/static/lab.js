// All input stays on the local console. Live model collection is CLI-only.
export function createLab({ hasArchive, api, heading, esc, icon, fmt, notify, download, getHardware, applyHardware }) {
  let host,
    view = 'router',
    pending = false,
    dataset = null,
    prepared = null,
    archive = null,
    evaluation = null,
    measurement = null,
    raw = null;
  let part = 'validation',
    tau = 0.8,
    fromSample = false,
    archiveTau = 0.8;
  const pct = (v) => (v == null ? '—' : fmt(v * 100, 1) + '%');
  const money = (v) => (v == null ? '—' : '$' + fmt(v, 5));
  const num = (v, k = 2) => (v == null ? '—' : fmt(v, k));
  const button = (id, label, name = '', cls = '') =>
    `<button data-lab="${id}" class="${cls}" ${pending ? 'disabled' : ''}>${name ? icon(name, 15) : ''}${label}</button>`;
  const band = (value, tone = 'var(--main)') =>
    `<div class="meter" style="--tone:${tone};min-width:90px;height:8px"><i><em style="width:${value * 100}%"></em></i></div>`;
  const tile = (label, value) => `<div class="tile"><small>${label}</small><strong>${value}</strong></div>`;
  const section = (title, content, tools = '') =>
    `<section class="panel"><div class="panel-top"><h2>${title}</h2><div class="row wrap">${tools}</div></div>${content}</section>`;
  const table = (labels, rows) =>
    `<div class="tableWrap"><table><thead><tr>${labels.map((k) => '<th>' + k + '</th>').join('')}</tr></thead><tbody>${rows.join('')}</tbody></table></div>`;
  const row = (cells, active = false) =>
    `<tr class="${active ? 'selectedRow' : ''}">${cells.map((v) => '<td>' + v + '</td>').join('')}</tr>`;
  const tabs = () =>
    '<div class="tabs">' +
    [
      ...(hasArchive() ? [['router', 'Router 评测']] : []),
      ['tasks', '自有任务'],
      ['gpu', 'GPU 测试'],
    ]
      .map(([key, name]) => button(key, name, '', view === key ? 'on' : ''))
      .join('') +
    '</div>';
  function controls(saved) {
    const label = saved ? 'archive' : 'dataset';
    return (
      `<div class="row wrap"><label>答对率门槛 <input id="lab-tau" style="width:90px" type="number" min="0" max="100" step="1" value="${Math.round(100 * (saved ? archiveTau : tau))}"> %</label>` +
      (saved
        ? ''
        : `<select id="lab-part" aria-label="评估分区"><option value="validation">验证集</option><option value="test" ${part === 'test' ? 'selected' : ''}>测试集</option></select>`) +
      button(label, '运行评测', 'play', 'primary') +
      '</div>'
    );
  }
  function report(r) {
    const t = r.report;
    const main = t.results.map((x) => {
      const active = x.name === '本地逻辑回归';
      return row(
        [
          esc(x.name),
          x.hits == null ? '期望值' : x.hits + ' / ' + t.n,
          band(x.accuracy, active ? 'var(--teal)' : '#8b9fe3'),
          pct(x.accuracy),
          money(x.cost),
          num(x.tokens, 0),
          num(x.latency, 1),
          pct(x.optimal),
        ],
        active,
      );
    });
    const calibration = t.results.filter((x) => x.brier != null);
    const quadrants = [
      ['全部答对', t.all_correct],
      ...Object.entries(t.only).map(([m, v]) => ['仅 ' + esc(m) + ' 答对', v]),
      ['全部答错', t.all_wrong],
    ];
    const residual = t.n - quadrants.reduce((a, v) => a + v[1], 0);
    if (residual) quadrants.push(['部分答对（至少两款）', residual]);
    return (
      section(
        '同题对照 · ' + (t.part === 'test' ? '测试集' : '验证集'),
        table(['策略', '正确数', '准确率', '', '总费用', '总 Token', '执行均耗时 ms', '最低成本命中'], main) +
          `<p class="caption">共同样本 ${t.n} 轮，排除 ${t.excluded} 轮。门槛 ${pct(t.tau)} · ${esc(t.policy)}。最低成本命中只在至少一款答对的样本上计算。费用按选中作答求和，缺少数据时留空。</p>`,
        button('report', '导出结果', 'download') +
          (r.model ? button('model', '下载模型', 'fileDown') + button('scores', '导出分数', 'download') : ''),
      ) +
      '<div class="pair">' +
      section(
        '错误互补性',
        quadrants.map(([k, v]) => `<div class="line"><span>${k}</span><b>${v} 轮</b></div>`).join(''),
      ) +
      section(
        '概率预测质量',
        calibration.length
          ? table(
              ['Router', 'Brier ↓', 'ECE ↓'],
              calibration.map((x) => row([esc(x.name), fmt(x.brier, 4), fmt(x.ece, 4)])),
            ) +
              `<p class="caption">ECE 采用十个等宽区间，按所有已配对候选汇总。${t.stable != null ? '末尾追加“请简要作答。”后，本地模型的选档一致率为 ' + pct(t.stable) + '。' : ''}${t.inference_ms != null ? '本地模型平均打分 ' + fmt(t.inference_ms, 4) + ' ms，不含特征提取。' : ''}</p>`
          : '<p>导入候选概率后即可评估。</p>',
      ) +
      '</div>' +
      (calibration.length
        ? section(
            '按任务类型拆分',
            table(
              ['Router', '任务类型', '答对 / 已测', '准确率'],
              calibration.flatMap((x) =>
                Object.entries(x.by_task).map(([k, v]) =>
                  row([esc(x.name), esc(k), v.hits + ' / ' + v.n, pct(v.hits / v.n)]),
                ),
              ),
            ),
          )
        : '')
    );
  }
  function renderRouter() {
    return (
      section(
        '双模型作答回放',
        '<div class="triple">' +
          tile('真实配对任务', '240 题') +
          tile('训练集', '180 题') +
          tile('验证集', '60 题') +
          '</div><p class="caption">BizFinBench.v2 历史作答 · Luna 与 Qwen Flash。执行时间含网络等待，单位为毫秒。仅展示训练与验证流程，费用按历史公开价折算。未使用最终测试集。W4 正式仿真仍使用 ConvFinQA。</p><div class="section">' +
          controls(true) +
          '</div>',
        button('pairs', '导出脱敏数据', 'download'),
      ) + (archive ? report(archive) : '')
    );
  }
  function renderTasks() {
    let html = section(
      '导入已脱敏的任务包',
      '<p>每轮一条任务，输入截止于当轮用户问题。参考答案与执行记录分别保存在 references 和 observations。按公司、文档或完整会话分组。</p><p class="caption">支持数值容差、单位换算、答案别名及人工标签。页面只在本机处理数据，不调用模型。导出文件可能包含原文。请勿上传密钥。</p>',
      button('template', '下载模板', 'download') +
        button('try', '试用示例', 'flaskConical') +
        button('upload', '导入 JSON', 'upload', 'primary'),
    );
    if (!prepared) return html;
    const c = prepared.coverage;
    const stats = Object.entries(c.statuses)
      .map(
        ([k, v]) =>
          esc(
            {
              ok: '可用',
              missing: '缺测',
              truncated: '截断',
              timeout: '超时',
              ungraded: '待判分',
              error: '失败',
            }[k],
          ) +
          ' ' +
          v,
      )
      .join('　');
    html += section(
      fromSample ? '人工构造示例 · 非实测' : '样本覆盖情况',
      '<div class="triple">' +
        tile('任务轮数', c.tasks) +
        tile('独立分组', c.groups) +
        tile('候选全部有标签', c.complete) +
        '</div><p class="caption">' +
        stats +
        '</p><div class="row wrap section">' +
        ['train', 'validation', 'test']
          .map((k, i) =>
            button('out-' + k, ['训练', '验证', '测试'][i] + '集 · ' + (c.splits[k] || 0), 'download'),
          )
          .join('') +
        button('queries', '无答案输入', 'fileDown') +
        '</div><div class="section">' +
        controls(false) +
        '</div>',
    );
    return html + (evaluation ? report(evaluation) : '');
  }
  function renderGpu() {
    let html = section(
      '硬件计时与参数转换',
      '<p>在模型所在机器使用离线脚本采集，然后导入 raw.json。前向计时可生成仿真曲线，客户端压测只展示端到端指标。</p><p class="caption">当前集群 · ' +
        esc(getHardware().gpu) +
        ' · ' +
        getHardware().memory +
        ' GB。导入时校验模型、精度、卡型、每副本卡数与参考长度。</p>',
      button('plan', '测试计划', 'download') +
        button('gpuExample', '载入示例', 'flaskConical') +
        button('uploadGpu', '导入计时', 'upload', 'primary'),
    );
    const reference = section(
      '公开测评参考',
      '<div class="triple">' +
        tile('首 Token', '34.88 ms') +
        tile('每步解码', '4.12 ms') +
        tile('单序列生成', '242.6 tok/s') +
        '</div><p class="caption">Qwen3.5-4B · H100 SXM 单卡 · BF16 · vLLM · 输入约 2,048，输出 256。只有一个批量点，首 Token 含其他开销，不能直接替换预填充吞吐。</p>',
      '<a class="link" href="https://oleksgorpynich.com/blog/single-gpu-inference-part-2" target="_blank" rel="noreferrer">查看测评 ↗</a>',
    );
    if (!measurement) return html + reference;
    const x = measurement.table,
      p = x.plan,
      svc = x.kind === 'service';
    const source = {
      simulation: '仿真示例 · 未实测',
      service: '本地服务 · 客户端计时',
      native: '原生 GPU 计时',
      engine: '导入引擎计时',
      'cpu-smoke': 'CPU 流程测试',
    }[x.kind];
    const rows = x.points.map((q) =>
      row(
        [
          q.context,
          q.batch,
          q.ok + ' / ' + p.repeats,
          num(q.ttft_ms),
          num(q.step_ms, 3),
          num(q.prefill_tps, 0),
          num(svc ? q.output_tps : q.decode_tps, 1),
          num(q.sequence_tps, 1),
          q.peak_bytes == null ? '—' : fmt(q.peak_bytes / 2 ** 30, 2),
          q.valid ? '完整' : '不完整',
        ],
        q.context === 2048,
      ),
    );
    html += section(
      esc(p.model) + ' · ' + esc(p.gpu),
      `<div class="row wrap"><span class="tag ${x.kind === 'simulation' ? 'warn' : ''}">${source}</span><small>${esc(p.version)} · ${esc(p.engine)} · ${esc(p.precision)} · ${esc(p.parallel)} · 每序列生成 ${p.tokens} Token</small></div>
    <div class="section">${table(['上下文', svc ? '并发' : '实际批量', '有效重复', '首 Token ms', svc ? 'TPOT ms' : '步耗时 ms', '预填充 tok/s', svc ? '端到端 tok/s' : '解码 tok/s', '单序列 tok/s', '峰值 GiB', '测点'], rows)}</div>
    <p class="caption">仅用 2,048 Token 参考行生成曲线。其他长度的相对误差均值 ${pct(x.other_context_mape)}。${x.kind === 'simulation' ? '样例由同一套仿真公式生成，不代表实机误差。' : ''}</p>` +
        (measurement.reason
          ? '<div class="banner warn">' + esc(measurement.reason) + '</div>'
          : '<div class="section row wrap">' +
            button('hardware', '下载性能文件', 'download') +
            button('apply', '应用到 ' + p.pool + ' 池', 'cpu', 'primary') +
            '</div>'),
      button('gpuSummary', '导出汇总', 'download'),
    );
    return html + reference;
  }
  function paint() {
    if (!host || location.hash !== '#lab') return;
    if (view === 'router' && !hasArchive()) view = 'tasks';
    host.innerHTML =
      heading('测试与评测', '导入离线记录，验证路由选择和硬件性能。', tabs()) +
      '<div class="stack">' +
      (pending
        ? '<div class="loading">正在本地处理…</div>'
        : view === 'gpu'
          ? renderGpu()
          : view === 'tasks'
            ? renderTasks()
            : renderRouter()) +
      '</div>';
  }
  async function request(body) {
    return api('lab', body);
  }
  async function calc(fn) {
    if (pending) return;
    pending = true;
    paint();
    try {
      await fn();
    } catch (e) {
      notify(e.message, true);
    } finally {
      pending = false;
      paint();
    }
  }
  async function prepare(x, sample) {
    const result = await request({ action: 'build', data: x });
    prepared = result;
    dataset = x;
    fromSample = sample;
    evaluation = null;
    part = prepared.coverage.splits.validation ? 'validation' : 'test';
  }
  async function measure(x) {
    const r = await request({ action: 'gpu', data: x, base: getHardware() });
    raw = x;
    measurement = r;
  }
  function choose(gpu) {
    const el = document.createElement('input');
    el.type = 'file';
    el.accept = '.json,application/json';
    el.onchange = () =>
      calc(async () => {
        const f = el.files[0];
        if (!f) return;
        if (f.size > 7500000) throw Error('超过 7.5 MB，请使用命令行');
        const data = JSON.parse(await f.text());
        return gpu ? measure(data) : prepare(data, false);
      });
    el.click();
  }
  function main(event) {
    const key = event.target.closest('[data-lab]')?.dataset.lab;
    if (!key || pending) return;
    if (['router', 'tasks', 'gpu'].includes(key)) {
      view = key;
      paint();
      return;
    }
    if (key === 'archive' || key === 'dataset') {
      let n = document.getElementById('lab-tau').valueAsNumber;
      if (!Number.isFinite(n) || n < 0 || n > 100) return notify('门槛需为 0–100', true);
      if (key === 'archive') {
        archiveTau = n / 100;
        return calc(async () => (archive = await request({ action: 'archive', tau: archiveTau })));
      }
      part = document.getElementById('lab-part').value;
      tau = n / 100;
      return calc(async () => {
        evaluation = null;
        evaluation = await request({ action: 'evaluate', data: dataset, part, tau });
      });
    }
    if (key === 'try') return calc(async () => prepare(await api('lab/tasks'), true));
    if (key === 'gpuExample') return calc(async () => measure(await api('lab/gpu')));
    if (key === 'upload' || key === 'uploadGpu') return choose(key === 'uploadGpu');
    if (key === 'apply')
      return calc(async () => {
        await measure(raw);
        if (measurement.hardware) await applyHardware(measurement.hardware, measurement.table.plan.pool);
      });
    if (['pairs', 'template', 'plan'].includes(key))
      return calc(async () => {
        const name = { pairs: 'paired', template: 'tasks', plan: 'plan' }[key];
        download(name + '.json', await api('lab/' + name));
      });
    if (key.startsWith('out-') || key === 'queries') {
      const rows = key === 'queries' ? prepared.inputs : prepared.files[key.slice(4)];
      return download(key + '.jsonl', rows.map((r) => JSON.stringify(r)).join('\n') + '\n');
    }
    if (key === 'hardware') return download('hardware.json', measurement.hardware);
    if (key === 'gpuSummary') return download('summary.json', measurement.table);
    const r = view === 'router' ? archive : evaluation;
    if (r && ['report', 'model', 'scores'].includes(key))
      download(key + '.json', key === 'scores' ? { 导入模型: r.scores } : r[key]);
  }
  return {
    mount(el) {
      if (host !== el) {
        host = el;
        el.addEventListener('click', main);
      }
      if (!archive && !pending && view === 'router')
        return calc(async () => (archive = await request({ action: 'archive', tau: archiveTau })));
      paint();
    },
  };
}

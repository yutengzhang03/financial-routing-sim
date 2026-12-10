"""Render continuous-batch results without executing models or simulations.

Outputs a standalone HTML report, concise Markdown, SVG/PNG figures and a
separate report manifest. Numeric experiment artifacts are never modified.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
from pathlib import Path

POLICIES = ('all_h', 'all_l', 'random', 'length', 'queue_balanced')
NAMES = {'all_h': 'All H', 'all_l': 'All L', 'random': 'Random + quota',
         'length': 'Length + quota', 'queue_balanced': 'Queue work + quota'}
CN = {'all_h': '全H', 'all_l': '全L（容量参考）', 'random': '随机＋配额',
      'length': '长度规则＋配额', 'queue_balanced': '队列工作量＋配额'}
MIX = {'short': '短任务', 'production': '生产材料混合', 'doc_heavy': '长文档为主'}
COLORS = {'all_h': '#b24451', 'all_l': '#8c8298', 'random': '#df9835',
          'length': '#397eb3', 'queue_balanced': '#178674'}
AXES = {'baseline': '主矩阵', 'max_num_seqs': '每步序列数上限',
        'max_num_batched_tokens': '每步token预算', 'kv_policy': '状态准入方式',
        'overlap': '阶段重叠假设', 'stage_speed': '阶段服务速度', 'legacy': '新旧引擎对照'}


def normalized(row):
    result = dict(row.get('settings', {}))
    result.update({k: v for k, v in row.items() if k != 'settings'})
    return result


def metric(row, name):
    value = row.get('metrics', {}).get(name)
    return value.get('mean') if isinstance(value, dict) else value


def ci(row, name):
    value = row.get('metrics', {}).get(name)
    return value.get('ci95') if isinstance(value, dict) else None


def number(value, digits=1):
    return '—' if value is None else f'{value:,.{digits}f}'


def percent(value):
    return '—' if value is None else f'{100 * value:.1f}%'


def safe_ratio(a, b):
    return None if a is None or b is None or b <= 0 else a / b


def quota_fraction(row):
    return safe_ratio(metric(row, 'quota_forced_decisions'), metric(row, 'n'))


def stable_sort(value):
    try:
        return (0, float(value))
    except (TypeError, ValueError):
        return (1, str(value))


def table(headers, rows):
    head = ''.join('<th>' + html.escape(str(x)) + '</th>' for x in headers)
    body = ''.join('<tr>' + ''.join('<td>' + html.escape(str(x)) + '</td>' for x in row) + '</tr>' for row in rows)
    return '<div class="scroll"><table><thead><tr>' + head + '</tr></thead><tbody>' + body + '</tbody></table></div>'


def selected_production(rows):
    candidates = [r for r in rows if r.get('section') == 'main' and r.get('mix') == 'production']
    if not candidates:
        return []
    rates = sorted({r['rate_rps'] for r in candidates})
    rate = min(rates, key=lambda x: abs(x - 6))
    order = {p: i for i, p in enumerate(POLICIES)}
    return sorted((r for r in candidates if r['rate_rps'] == rate), key=lambda r: order.get(r['policy'], 999))


def matched_comparisons(rows):
    """Compare at matched observed settings, retaining engine/KV distinctions."""
    comparisons = [r for r in rows if r.get('section') == 'comparison']
    if not comparisons:
        return []
    groups = {}
    for r in comparisons:
        key = (r['mix'], r['rate_rps'], r['window_s'], r['policy'])
        groups.setdefault(key, []).append(r)
    for r in rows:
        key = (r.get('mix'), r.get('rate_rps'), r.get('window_s'), r.get('policy'))
        if r.get('section') != 'main' or key not in groups:
            continue
        reference = next((x for x in groups[key] if x.get('engine') == 'continuous'), None)
        if reference and all(r.get(k) == reference.get(k) for k in ('max_num_seqs', 'max_num_batched_tokens', 'overlap')):
            if not any(x.get('engine') == r.get('engine') and x.get('kv_policy') == r.get('kv_policy') for x in groups[key]):
                groups[key].append(r)
    result = []
    for key, group in sorted(groups.items()):
        if any(r.get('engine') == 'legacy' for r in group):
            result.append((key, group))
    return result



def batch_diagnostics(rows):
    """Read the batching/queue tradeoff from results without assuming a threshold."""
    load_rows = sorted((r for r in rows if r.get('section') == 'main'
                        and r.get('mix') == 'production' and r.get('policy') == 'all_h'),
                       key=lambda r: r['rate_rps'])
    load_headers = ['到达率/req·s⁻¹', 'H窗口内decode batch', '期末等待请求', '窗口内完成吞吐/req·s⁻¹']
    load_values = [[number(r['rate_rps']), number(metric(r, 'mean_decode_batch_window_H'), 2),
                    number(metric(r, 'waiting_at_horizon'), 2), number(metric(r, 'throughput_rps'), 2)] for r in load_rows]
    findings = []
    if load_rows:
        rates = ' / '.join(number(r['rate_rps'], 0) for r in load_rows)
        batches = ' / '.join(number(metric(r, 'mean_decode_batch_window_H'), 2) for r in load_rows)
        queues = ' / '.join(number(metric(r, 'waiting_at_horizon'), 2) for r in load_rows)
        outputs = ' / '.join(number(metric(r, 'throughput_rps'), 2) for r in load_rows)
        findings.append(f'直接观察batch与排队：生产混合全H在{rates} req/s时，H窗口内decode batch均值依次为{batches}，期末等待数为{queues}，窗口内完成吞吐为{outputs} req/s。')
        b = [metric(r, 'mean_decode_batch_window_H') for r in load_rows]
        q = [metric(r, 'waiting_at_horizon') for r in load_rows]
        if len(load_rows) > 1 and all(v is not None for v in b + q):
            if all(y >= x for x, y in zip(b, b[1:])) and b[-1] > b[0] and q[-1] > q[0]:
                findings.append('这组结果中，实际batch随设定到达率提高而扩大，同时期末等待也上升。序列/token预算与状态容量会约束继续接纳；batch扩大并不自动消除排队，三个有限窗口测点也不足以认定稳态饱和阈值。')
            else:
                findings.append('这组batch和等待结果并非“负载增加就按比例扩batch”的固定关系；应结合token预算、状态准入和有限窗口解释，不从三个点预设饱和阈值。')
    caps = [r for r in rows if r.get('section') == 'sensitivity'
            and r.get('axis') == 'max_num_seqs' and r.get('mix') == 'production']
    cap_title = '序列上限敏感性'
    if caps:
        rate = max(r['rate_rps'] for r in caps)
        caps = [r for r in caps if r['rate_rps'] == rate]
        policy = next((p for p in ('queue_balanced', 'random') if any(r['policy'] == p for r in caps)), caps[0]['policy'])
        caps = sorted((r for r in caps if r['policy'] == policy), key=lambda r: r['max_num_seqs'])
        cap_title = f'序列上限：生产混合，{number(rate)} req/s，{CN.get(policy, policy)}'
        details = []
        for r in caps:
            details.append(f'{r["max_num_seqs"]}→P95 {number(metric(r, "p95_e2e_s"))}s / H batch {number(metric(r, "mean_decode_batch_window_H"), 2)} / H、L抢占 {number(metric(r, "preemptions_H"))}、{number(metric(r, "preemptions_L"))}次')
        findings.append(cap_title + '，' + '；'.join(details) + '。抢占次数为每次运行的跨seed均值。')
        if len(caps) > 1:
            low = metric(caps[0], 'p95_e2e_s'); high = metric(caps[-1], 'p95_e2e_s')
            if low is not None and high is not None:
                change = '下降' if high < low else '上升' if high > low else '不变'
                valid_caps = [r for r in caps if metric(r, 'p95_e2e_s') is not None]
                best = min(valid_caps, key=lambda r: metric(r, 'p95_e2e_s'))
                findings.append(f'这几档中，最低P95均值出现在序列上限{best["max_num_seqs"]}，为{number(metric(best, "p95_e2e_s"))}s；最大上限{caps[-1]["max_num_seqs"]}时为{number(high)}s。更大上限没有必然收益；3个seed的均值不能当作已确定的生产最优参数。')
            else:
                findings.append('该序列上限对照至少一端的完整P95缺失；不能用已完成子集宣称提高上限改善了尾延迟。')
    cap_headers = ['序列上限', 'P95响应/s', 'H窗口内decode batch', 'H抢占/次', 'L抢占/次']
    cap_values = [[str(r['max_num_seqs']), number(metric(r, 'p95_e2e_s')),
                   number(metric(r, 'mean_decode_batch_window_H'), 2),
                   number(metric(r, 'preemptions_H')), number(metric(r, 'preemptions_L'))] for r in caps]
    return {'load_headers': load_headers, 'load_values': load_values,
            'cap_title': cap_title, 'cap_headers': cap_headers, 'cap_values': cap_values,
            'findings': findings}


def conclusions(rows, raw):
    selected = selected_production(rows)
    by_policy = {r['policy']: r for r in selected}
    findings = []
    if selected:
        first = selected[0]
        findings.append(f'代表切片采用生产材料混合、{number(first["rate_rps"])} req/s、{number(first["window_s"], 0)}s到达窗口；以下秒数均为服务代理下的仿真结果。')
    random_row = by_policy.get('random')
    queue_row = by_policy.get('queue_balanced')
    if random_row and queue_row:
        random_p95 = metric(random_row, 'p95_e2e_s')
        queue_p95 = metric(queue_row, 'p95_e2e_s')
        findings.append(f'队列策略与随机的P95分别为{number(queue_p95)}s和{number(random_p95)}s；队列策略配额干预率为{percent(quota_fraction(queue_row))}。不能把此对照解释为不受约束的动态路由性能。')
    if 'length' in by_policy and random_row:
        left = metric(by_policy['length'], 'p95_e2e_s')
        right = metric(random_row, 'p95_e2e_s')
        relation = '高于' if left is not None and right is not None and left > right else '低于或等于' if left is not None and right is not None else '无法与'
        findings.append(f'长度规则P95为{number(left)}s，{relation}随机的{number(right)}s；输入长短仍只是可见特征，不代表任务难度或质量。')
    if queue_row:
        findings.append(f'队列策略的H/L到达窗口内忙时加权decode batch为{number(metric(queue_row, "mean_decode_batch_window_H"))}/{number(metric(queue_row, "mean_decode_batch_window_L"))}；每步序列上限为{queue_row.get("max_num_seqs", "—")}，实际batch无需始终填满。纯prefill步按decode batch=0计入。')
    findings.extend(batch_diagnostics(rows)['findings'])
    matched = [r for r in rows if r.get('section') == 'comparison' and r.get('mix') == 'production' and r.get('rate_rps') == 10 and r.get('policy') == 'random']
    old = next((r for r in matched if r.get('engine') == 'legacy'), None)
    new = next((r for r in matched if r.get('engine') == 'continuous'), None)
    if old and new:
        findings.append(f'匹配版本对照（生产混合、10req/s、随机分流、两版均reserved）：旧/新P95响应为{number(metric(old, "p95_e2e_s"))}/{number(metric(new, "p95_e2e_s"))}s，P95首token为{number(metric(old, "p95_ttft_s"))}/{number(metric(new, "p95_ttft_s"))}s。请求与窗口相同；该差值仍包含调度和首token语义变化。')
    preempted = [r for r in raw if (metric(r, 'preemptions') or 0) > 0]
    if preempted:
        findings.append(f'{len(preempted)}次运行出现状态抢占，共{sum(metric(r, "preemptions") for r in preempted):.0f}次；重建阶段prefill量与真正重复计算token分别记录，服务代价没有省略。')
    censored = sum(bool(metric(r, 'rejected') or metric(r, 'unfinished')) for r in raw)
    findings.append(f'全部{len(raw)}次策略运行中，{censored}次有拒绝或排空截止仍未完成。完整请求集合的P95保留空值，报告不以成功子集替代。')
    findings.append('新旧版本同时涉及调度、首token时刻及状态准入语义；reserved对照缩小了KV差异，但不是只改变一个参数的性能因果实验。')
    return findings


def figures(rows, output):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 9,
                         'axes.spines.top': False, 'axes.spines.right': False,
                         'axes.titleweight': 'bold', 'axes.grid': True,
                         'grid.alpha': .17, 'svg.fonttype': 'none',
                         'svg.hashsalt': 'financial-routing-continuous-batch',
                         'figure.facecolor': 'white', 'savefig.facecolor': 'white'})
    directory = output / 'figures'
    directory.mkdir(exist_ok=True)
    images = {}

    def save(fig, name):
        fig.savefig(directory / (name + '.svg'), bbox_inches='tight', metadata={'Date': None})
        fig.savefig(directory / (name + '.png'), bbox_inches='tight', dpi=165)
        plt.close(fig)
        path = directory / (name + '.svg')
        svg = '\n'.join(line.rstrip() for line in path.read_text().splitlines()) + '\n'
        path.write_text(svg)
        images[name] = svg[svg.index('<svg'):]

    def series(ax, group, key, *, x='rate_rps', include_ci=True, skip_policy=None):
        for policy in POLICIES:
            if policy == skip_policy:
                continue
            points = sorted((r for r in group if r['policy'] == policy), key=lambda r: stable_sort(r[x]))
            if not points:
                continue
            xs = [float(r[x]) for r in points]
            ys = [metric(r, key) for r in points]
            if all(y is None for y in ys):
                continue
            ax.plot(xs, [float('nan') if y is None else y for y in ys], 'o-',
                    color=COLORS[policy], label=NAMES[policy], markersize=3)
            intervals = [ci(r, key) for r in points]
            if include_ci:
                ax.fill_between(xs, [v[0] if v else float('nan') for v in intervals],
                                [v[1] if v else float('nan') for v in intervals],
                                color=COLORS[policy], alpha=.08)
        ax.set_ylim(bottom=0)

    def legend(fig, axes):
        found = {}
        for ax in axes:
            handles, labels = ax.get_legend_handles_labels()
            found.update(zip(labels, handles))
        if found:
            fig.legend(found.values(), found.keys(), loc='outside lower center', ncol=5, frameon=False)

    main = [r for r in rows if r.get('section') == 'main']
    for key, ylabel, name in (('p95_e2e_s', 'Complete-cohort P95 response (s)', 'latency'),
                              ('throughput_rps', 'Completed / arrival-window second', 'throughput')):
        fig, axes = plt.subplots(1, 3, figsize=(13, 3.7), layout='constrained')
        for ax, mix in zip(axes, MIX):
            group = [r for r in main if r['mix'] == mix]
            series(ax, group, key)
            if name == 'throughput' and group:
                rates = sorted({r['rate_rps'] for r in group})
                ax.plot(rates, rates, '--', color='#657780', alpha=.5, label='Offered rate')
            ax.set_title(mix); ax.set_xlabel('Offered requests / second'); ax.set_ylabel(ylabel)
        fig.suptitle('48 H100 | continuous batching | fixed arrival window', fontsize=12)
        legend(fig, axes); save(fig, name)

    fig, axes = plt.subplots(3, 3, figsize=(13, 8.1), layout='constrained')
    for col, mix in enumerate(MIX):
        group = [r for r in main if r['mix'] == mix]
        for row_index, key, label, excluded in (
            (0, 'mean_decode_batch_window_H', 'H decode batch (window busy mean)', 'all_l'),
            (1, 'mean_decode_batch_window_L', 'L decode batch (window busy mean)', 'all_h'),
            (2, 'mean_wait_s', 'Mean wait until prefill starts (s)', None),
        ):
            ax = axes[row_index][col]
            series(ax, group, key, skip_policy=excluded)
            ax.set_title(mix if row_index == 0 else '')
            ax.set_xlabel('Offered requests / second'); ax.set_ylabel(label)
    fig.suptitle('Arrival-window decode batch and cohort waiting | prefill-only steps contribute batch=0', fontsize=12)
    legend(fig, list(axes.flat)); save(fig, 'batch_wait')

    sensitivity = [r for r in rows if r.get('section') == 'sensitivity']
    fig, axes = plt.subplots(2, 2, figsize=(11, 6.7), layout='constrained')
    for col, axis in enumerate(('max_num_seqs', 'max_num_batched_tokens')):
        group = [r for r in sensitivity if r['axis'] == axis and r['mix'] == 'production']
        if group:
            rate = max(r['rate_rps'] for r in group)
            group = [r for r in group if r['rate_rps'] == rate]
        else:
            rate = None
        for row_index, key, ylabel in ((0, 'p95_e2e_s', 'Complete-cohort P95 (s)'),
                                      (1, 'mean_decode_batch_window_H', 'H decode batch (window busy mean)')):
            ax = axes[row_index][col]
            series(ax, group, key, x='value')
            ax.set_xlabel(axis); ax.set_ylabel(ylabel)
            ax.set_title(f'production, {number(rate)} req/s')
    fig.suptitle('Sequence limit and token budget are different constraints', fontsize=12)
    legend(fig, list(axes.flat)); save(fig, 'scheduler_limits')

    fig, axes = plt.subplots(1, 3, figsize=(13, 4), layout='constrained')
    for ax, axis in zip(axes, ('kv_policy', 'overlap', 'stage_speed')):
        group = [r for r in sensitivity if r['axis'] == axis and r['mix'] == 'production']
        if group:
            rate = max(r['rate_rps'] for r in group)
            group = [r for r in group if r['rate_rps'] == rate]
        else:
            rate = None
        values = sorted({str(r['value']) for r in group}, key=stable_sort)
        for policy in POLICIES:
            lookup = {str(r['value']): metric(r, 'p95_e2e_s') for r in group if r['policy'] == policy}
            if not lookup:
                continue
            ax.plot(range(len(values)), [lookup.get(v) if lookup.get(v) is not None else float('nan') for v in values],
                    'o-', label=NAMES[policy], color=COLORS[policy], markersize=3)
        ax.set_xticks(range(len(values)), values, rotation=25, ha='right')
        ax.set_title(axis + f' | {number(rate)} req/s'); ax.set_ylabel('Complete-cohort P95 (s)'); ax.set_ylim(bottom=0)
    fig.suptitle('State allocation and service-model assumptions | production', fontsize=12)
    legend(fig, axes); save(fig, 'state_service')

    comparisons = matched_comparisons(rows)
    if comparisons:
        preferred = [item for item in comparisons if item[0][0] == 'production'] or comparisons
        top_rate = max(item[0][1] for item in preferred)
        chosen = [item for item in preferred if item[0][1] == top_rate]
        chosen.sort(key=lambda item: POLICIES.index(item[0][3]))
        combinations = sorted({(r.get('engine'), r.get('kv_policy')) for _, group in chosen for r in group})
        fig, ax = plt.subplots(figsize=(11, 4), layout='constrained')
        width = .75 / max(1, len(combinations))
        for j, combination in enumerate(combinations):
            ys = []
            for _, group in chosen:
                found = next((r for r in group if (r.get('engine'), r.get('kv_policy')) == combination), None)
                value = metric(found, 'p95_e2e_s') if found else None
                ys.append(float('nan') if value is None else value)
            positions = [i - .375 + width / 2 + j * width for i in range(len(chosen))]
            ax.bar(positions, ys, width=width, label=' / '.join(str(x) for x in combination))
        ax.set_xticks(range(len(chosen)), [NAMES[k[3]] for k, _ in chosen])
        ax.set_ylabel('Complete-cohort P95 response (s)'); ax.set_ylim(bottom=0)
        ax.set_title(f'Matched {chosen[0][0][0]}, {number(top_rate)} req/s, {number(chosen[0][0][2], 0)}s window')
        fig.legend(loc='outside lower center', ncol=3, frameon=False)
        save(fig, 'comparison')
    return images


def build_report(root):
    read = lambda name: json.loads((root / name).read_text())
    summary = read('summary.json'); config = read('config_snapshot.json')
    raw = [normalized(r) for r in read('runs.json')]
    rows = [normalized(r) for r in summary['rows']]
    if config.get('quick') or summary.get('quick'):
        raise ValueError('Quick results are a smoke check, not final-report evidence.')
    images = figures(rows, root)
    selected = selected_production(rows)
    notes = conclusions(rows, raw)
    diagnostics = batch_diagnostics(rows)
    n = sum(metric(r, 'n') or 0 for r in raw)
    counts = {section: sum(r.get('section') == section for r in raw) for section in ('main', 'sensitivity', 'comparison')}
    representative = selected[0] if selected else {}
    headers = ['策略', 'P95响应/s', 'P95首token/s', '窗口内吞吐/req·s⁻¹', '等待/s', '窗口内H/L decode batch', '实际H比例', '配额干预率']
    values = [[CN.get(r['policy'], r['policy']), number(metric(r, 'p95_e2e_s')),
               number(metric(r, 'p95_ttft_s')), number(metric(r, 'throughput_rps'), 2),
               number(metric(r, 'mean_wait_s')), number(metric(r, 'mean_decode_batch_window_H')) + '/' + number(metric(r, 'mean_decode_batch_window_L')),
               percent(metric(r, 'strong_fraction')), percent(quota_fraction(r))] for r in selected]
    result_table = table(headers, values)
    timing = table(['层级', '本版行为', '需要区分'], [
        ['48卡集群', '路由到模型，再选择该模型的副本；默认H8×4卡＋L16×1卡', '没有48卡共享的全局batch；TP4是同一个副本'],
        ['每副本调度', '每步优先安排decode，每条推进1 token；剩余预算安排prefill块', 'max_num_seqs限制序列数，max_num_batched_tokens限制本步token数'],
        ['batch变化', '请求结束释放位置，符合准入条件的新请求参与后续步骤', '实际batch是运行结果，不恒等于配置上限'],
        ['状态内存', '对照完整输出预算预留与按当前上下文增长；统计抢占和重算', '压缩注意力/循环状态仍采用每rank容量代理'],
        ['每步耗时', 'Tp＋Td−overlap×min(Tp,Td)，一次step只占用一份副本时间', '默认无重叠；其他overlap是情景假设，非混合kernel实测'],
    ])
    boundaries = [
        '本版模拟vLLM式调度规则，没有执行真实模型或vLLM GPU kernel；绝对秒数仍依赖未充分校准的H100服务代理。',
        'H/L沿用上一版checkpoint、占卡与状态预算；L需要主机PLE内存，主机传输/混合attention的真实代价尚未校准。',
        '首token在最终prefill步骤结束时产生，后续普通decode每步生成一个token；没有32-token decode量子或投机解码。',
        '到达窗口固定并从空系统开始，随后排空；延迟包含排空期间完成的请求，窗口吞吐仅统计窗口内完成。这里不宣称稳态容量。',
        'H/L使用相同请求输出需求，任务比例与长度离散程度沿用假设；没有模型正确率或质量分类器。全L只作容量参考。',
        '混合路由仍有H份额约束。报告展示实际份额与配额干预，不能把模型选择、池配置和调度带来的收益全部归为路由算法。',
        '有拒绝或未完成时完整P95保持空值，不用完成子集替代；legacy缺少的新batch指标同样显示空值。',
        '置信区间反映给定服务模型下的seed波动，不能覆盖性能估算误差。GPU忙碌秒不是电费、API价格或实际GPU利用率。',
    ]
    chart = lambda key, caption: ('<figure>' + images[key] + '<figcaption>' + html.escape(caption) + '</figcaption></figure>') if key in images else ''
    page = '''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>连续Batch · 48 H100金融路由仿真</title><style>
:root{color-scheme:light;--ink:#183039;--muted:#60717a;--line:#dbe5e6;--accent:#147c70}*{box-sizing:border-box}body{margin:0;background:#f3f6f6;color:var(--ink);font:16px/1.65 -apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif}main{max-width:1200px;margin:auto;padding:42px 26px 64px}h1{font-size:35px;line-height:1.3;margin:10px 0 17px}h2{font-size:23px;margin:0 0 14px}p{margin:10px 0}a{color:#176e8c}.eyebrow{font-size:12px;letter-spacing:2px;color:var(--accent);font-weight:750}.intro{max-width:950px;color:var(--muted)}nav{display:flex;gap:20px;flex-wrap:wrap;margin:22px 0}.cards{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}.card{background:white;border:1px solid var(--line);border-radius:12px;padding:19px}.card b{display:block;font-size:27px}.card span{font-size:13px;color:var(--muted)}section{background:white;border:1px solid var(--line);border-radius:13px;margin:22px 0;padding:26px}.note{background:#eef6f3;border-left:4px solid var(--accent);padding:13px 17px}.warning{background:#fff6e8;border-left-color:#c19039}table{width:100%;border-collapse:collapse;font-size:13px;margin:14px 0}th,td{border-bottom:1px solid var(--line);text-align:left;vertical-align:top;padding:10px 8px}th{background:#f2f6f6;white-space:nowrap}.scroll{overflow-x:auto}figure{margin:18px 0}figure svg{width:100%;height:auto}figcaption,.muted,footer{font-size:13px;color:var(--muted)}li{margin:8px 0}.controls{display:flex;gap:15px;flex-wrap:wrap}select,button{font:inherit;padding:7px 10px;border-radius:6px;border:1px solid #bcced0;background:white;color:var(--ink)}button{background:var(--accent);color:white;border:0;cursor:pointer}code{background:#edf3f4;padding:2px 4px;border-radius:3px}@media(max-width:760px){.cards{grid-template-columns:repeat(2,1fr)}main{padding:24px 13px}section{padding:17px}h1{font-size:28px}}@media print{body{background:white}main{padding:0}section{border:0;break-inside:avoid}nav,.controls{display:none}}
</style><main>'''
    page += '<div class="eyebrow">FINANCIAL ROUTING SIMULATION · CONTINUOUS BATCH</div><h1>请求一起生成，什么时候仍然需要排队？</h1><p class="intro">48张H100分成多个模型副本；每个副本逐步组成batch，联合检查序列数、token预算与状态内存。延续单轮、固定负载研究，重点观察仿真中参与计算的batch如何变化。</p>'
    page += '<nav><a href="#results">代表结果</a><a href="#mechanism">调度机制</a><a href="#curves">并发与排队</a><a href="#sensitivity">设定敏感性</a><a href="#explorer">全部实验</a></nav>'
    page += f'<div class="cards"><div class="card"><b>48 H100</b><span>SXM80GB · H8×4＋L16×1</span></div><div class="card"><b>{len(raw):,}</b><span>{counts["main"]}主矩阵＋{counts["sensitivity"]}敏感性＋{counts["comparison"]}对照</span></div><div class="card"><b>{n:,.0f}</b><span>模拟请求执行 · 跨策略配对</span></div><div class="card"><b>$0</b><span>模型API与GPU租用费用</span></div></div>'
    page += '<p class="note warning">调度规则可解释，服务速度仍是估算。本报告不代表生产性能，不包含目标模型正确率。batch数增加并不意味着吞吐按相同比例增加。</p>'
    page += f'<section id="results"><h2>代表结果：生产材料混合</h2><p>到达率{number(representative.get("rate_rps"))} req/s；到达窗口{number(representative.get("window_s"),0)}s；状态模式 <code>{html.escape(str(representative.get("kv_policy", "—")))}</code>；序列上限{representative.get("max_num_seqs", "—")}，每步token预算{representative.get("max_num_batched_tokens", "—")}。</p>{result_table}<p class="muted">实际decode batch只在到达窗口内按副本忙时加权，不包含后续排空；纯prefill步骤记0；H/L未部署或legacy未记录的指标显示“—”。配额干预率按跨seed累计干预数/累计到达数计算。</p><ul>' + ''.join('<li>' + html.escape(x) + '</li>' for x in notes[1:]) + '</ul></section>'
    page += '<section id="mechanism"><h2>本次改动位于副本内部</h2>' + timing + '<p>默认混合布局仍为H8/L16，所有正式对照都保持48张卡；不同模型不混进同一个batch。实际batch随请求进入与结束变化，配置中的上限只限定最大规模。</p><p class="muted"><a href="../evidence/service.md">调度与服务代理说明</a> · <a href="../../week1/evidence/models.md">原部署与显存证据</a> · <a href="../../week1/evidence/workloads.md">任务长度来源</a></p></section>'
    page += '<section id="curves"><h2>负载、实际batch与等待</h2><p>直接观察生产混合的全H部署：batch变化与期末等待需要一起读取。</p>'
    page += table(diagnostics['load_headers'], diagnostics['load_values'])
    page += chart('latency', 'P95先逐seed计算再汇总；阴影为均值的95% t区间，含删失的组不以成功子集填补。')
    page += chart('throughput', '虚线是外生到达率；实线仅计算固定到达窗口内完成的请求。初始空系统和有限窗口会影响数值。')
    page += chart('batch_wait', 'batch均值仅在到达窗口内按副本忙时加权，不含排空；prefill-only步骤记decode batch=0。开始prefill前的等待可反映准入和调度压力，不等于单请求生成时间。') + '</section>'
    page += '<section id="sensitivity"><h2>哪些限制真正约束了batch？</h2>'
    if diagnostics['cap_values']:
        page += '<p>' + html.escape(diagnostics['cap_title']) + '</p>' + table(diagnostics['cap_headers'], diagnostics['cap_values'])
    page += chart('scheduler_limits', '分别改变序列上限与token预算；提高上限不保证batch填满，也不保证尾延迟下降。')
    page += chart('state_service', '增量状态、完整预算预留以及阶段重叠是不同机制。重叠系数是服务情景假设，非真实kernel效率或严格上下界。')
    page += chart('comparison', '新旧对照使用匹配请求设置。reserved组控制状态准入差异；首token时刻和调度机制仍同时变化，不能将差值全部归因于一个参数。') + '</section>'
    page += '<section id="explorer"><h2>浏览全部实验</h2><div class="controls"><label>实验 <select id="axis"></select></label><label>画像 <select id="mix"><option value="*">全部</option></select></label><label>QPS <select id="rate"><option value="*">全部</option></select></label><button id="download">下载当前CSV</button></div><p id="counter" class="muted"></p><div class="scroll"><table><thead><tr><th>设定</th><th>画像</th><th>QPS</th><th>策略</th><th>引擎/状态</th><th>P95/s</th><th>吞吐</th><th>等待/s</th><th>窗口H/L batch</th><th>H比例</th><th>配额干预</th><th>期末等待/运行</th><th>拒绝/未完成</th></tr></thead><tbody id="rows"></tbody></table></div><p class="muted">“—”代表未定义或未记录，不代表0。原始JSON保留各seed、KV峰值、抢占/重算和每步token数。</p></section>'
    page += '<section><h2>适用边界与复现</h2><ul>' + ''.join('<li>' + html.escape(x) + '</li>' for x in boundaries) + '</ul><p><code>python3 -m week1_batch.experiments --workers 2</code><br><code>uv run --no-project --with matplotlib==3.10.8 python -m week1_batch.report</code></p><p><a href="summary.json">聚合JSON</a> · <a href="runs.json">逐次运行</a> · <a href="config_snapshot.json">配置快照</a> · <a href="report_manifest.json">报告校验清单</a> · <a href="REPORT.md">简要报告</a></p></section><footer>SVG与PNG图表保存在figures/，可用于PPT；本HTML内嵌图表与筛选数据，无外部CDN依赖。</footer></main>'
    fields = ['p95_e2e_s', 'throughput_rps', 'mean_wait_s', 'mean_decode_batch_window_H', 'mean_decode_batch_window_L',
              'strong_fraction', 'quota_forced_decisions', 'n', 'waiting_at_horizon', 'running_at_horizon', 'rejected', 'unfinished']
    payload = {'rows': [{**{k: r.get(k) for k in ('section', 'axis', 'value', 'mix', 'rate_rps', 'policy', 'engine', 'kv_policy', 'replicates')},
                        'metrics': {k: metric(r, k) for k in fields}} for r in rows], 'names': CN, 'mixes': MIX, 'axes': AXES}
    page += '<script id="data" type="application/json">' + json.dumps(payload, ensure_ascii=False, allow_nan=False).replace('<', '\\u003c') + '</script>'
    page += '''<script>
const D=JSON.parse(document.getElementById('data').textContent),A=document.getElementById('axis'),M=document.getElementById('mix'),R=document.getElementById('rate');
for(const key of [...new Set(D.rows.map(r=>r.section+'|'+r.axis))]){const [section,axis]=key.split('|');A.add(new Option((D.axes[axis]||axis)+' / '+section,key));}
if([...A.options].some(o=>o.value==='main|baseline'))A.value='main|baseline';
for(const [key,value] of Object.entries(D.mixes))M.add(new Option(value,key));
for(const value of [...new Set(D.rows.map(r=>r.rate_rps))].sort((a,b)=>a-b))R.add(new Option(value,value));
const fmt=(x,n=1)=>x===null||x===undefined?'—':x.toFixed(n),pc=x=>x===null||x===undefined?'—':fmt(100*x)+'%',count=x=>fmt(x,1);
function cells(r){const m=r.metrics;return[r.value,D.mixes[r.mix]||r.mix,r.rate_rps,D.names[r.policy]||r.policy,r.engine+'/'+r.kv_policy,fmt(m.p95_e2e_s),fmt(m.throughput_rps,2),fmt(m.mean_wait_s),fmt(m.mean_decode_batch_window_H)+'/'+fmt(m.mean_decode_batch_window_L),pc(m.strong_fraction),pc(m.n>0?m.quota_forced_decisions/m.n:null),count(m.waiting_at_horizon)+'/'+count(m.running_at_horizon),count(m.rejected)+'/'+count(m.unfinished)];}
let selected=[];
function update(){selected=D.rows.filter(r=>r.section+'|'+r.axis===A.value&&(M.value==='*'||r.mix===M.value)&&(R.value==='*'||r.rate_rps===Number(R.value)));const body=document.getElementById('rows');body.replaceChildren();for(const r of selected){const tr=document.createElement('tr');for(const value of cells(r)){const td=document.createElement('td');td.textContent=value;tr.append(td)}body.append(tr)}document.getElementById('counter').textContent=selected.length+'组聚合结果；各组seed数记录在原始JSON。';}
for(const el of [A,M,R])el.addEventListener('change',update);update();
document.getElementById('download').addEventListener('click',()=>{const lines=[['设定','画像','QPS','策略','引擎/状态','P95秒','吞吐','等待秒','窗口H/L batch','H比例%','配额干预%','期末等待/运行','拒绝/未完成'],...selected.map(cells)];const csv='\\ufeff'+lines.map(r=>r.map(x=>'"'+String(x).replaceAll('"','""')+'"').join(',')).join('\\n');const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download='continuous-batch-filtered.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)});
</script></html>'''
    (root / 'report.html').write_text(page)
    markdown = ['# 连续batch仿真结果', '', f'48×H100 SXM80GB；{len(raw)}次策略运行，模拟请求执行{n:,.0f}次。模型API与GPU租用费用为0。', '',
                '**先看[交互报告](report.html)**：负载、实际batch、等待、状态与调度敏感性、新旧对照。', '',
                '## 代表切片', '', notes[0] if notes else '', '',
                '|策略|P95响应/s|P95首token/s|吞吐/req·s⁻¹|等待/s|窗口H/L decode batch|H比例|配额干预|',
                '|---|---:|---:|---:|---:|---:|---:|---:|']
    markdown += ['|' + '|'.join(row) + '|' for row in values]
    markdown += ['', '## Batch与排队的直接证据', '', '第一表为生产混合、全H布局（12副本×4卡）、120秒到达窗口。', '']
    for headers, data in ((diagnostics['load_headers'], diagnostics['load_values']), (diagnostics['cap_headers'], diagnostics['cap_values'])):
        if data:
            markdown += ['|' + '|'.join(headers) + '|', '|' + '|'.join(['---'] * len(headers)) + '|']
            markdown += ['|' + '|'.join(row) + '|' for row in data]
            markdown += ['']
    markdown += [diagnostics['cap_title'], '', '## 本轮观察', ''] + ['- ' + x for x in notes[1:]]
    markdown += ['', '## 解释边界', ''] + ['- ' + x for x in boundaries]
    markdown += ['', '## 文件', '', '- [配置](config_snapshot.json)、[全部运行](runs.json)、[聚合](summary.json)、[报告校验清单](report_manifest.json)。',
                 '- `figures/`提供PNG/SVG；服务来源见[service.md](../evidence/service.md)。']
    (root / 'REPORT.md').write_text('\n'.join(markdown) + '\n')
    artifact_paths = [root / 'report.html', root / 'REPORT.md', *sorted((root / 'figures').glob('*'))]
    manifest = {'report_source_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                'numeric_results_modified': False,
                'input_sha256': {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in ('summary.json', 'runs.json', 'config_snapshot.json')},
                'artifact_sha256': {str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest() for path in artifact_paths}}
    (root / 'report_manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')
    return len(images)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--results', type=Path, default=Path(__file__).parent / 'results')
    args = parser.parse_args()
    count = build_report(args.results)
    print(f'Report: {args.results / "report.html"}; {count} SVG/PNG charts')


if __name__ == '__main__':
    main()

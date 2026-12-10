"""Build a self-contained Chinese HTML report and exportable figures from results.

Run with matplotlib installed; this module never executes models or simulations.
"""
from __future__ import annotations
import argparse
import hashlib
import html
import json
from pathlib import Path
import statistics
from .experiments import confidence_interval

NAMES={'all_h':'All H','all_l':'All L','random':'Random + quota','length':'Length + quota','queue_balanced':'Queue work + quota'}
CN={'all_h':'全H','all_l':'全L（容量参考）','random':'随机＋份额约束','length':'长度规则＋份额约束','queue_balanced':'存量工作量均衡＋份额约束'}
MIX={'short':'短任务','production':'生产材料混合','doc_heavy':'长文档为主'}
COLORS={'all_h':'#ac3b45','all_l':'#908597','random':'#e39a35','length':'#3b79b7','queue_balanced':'#19826a'}

def f(v,n=1):
    return '—' if v is None else f'{v:,.{n}f}'

def pct(v):
    return '—' if v is None else f'{v*100:.1f}%'

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--results',type=Path,default=Path(__file__).parent/'results')
    args=parser.parse_args();root=args.results
    summary=json.loads((root/'summary.json').read_text());config=json.loads((root/'config_snapshot.json').read_text())
    runs=json.loads((root/'runs.json').read_text());memory=json.loads((root/'memory_fit.json').read_text())
    if summary['quick']:raise SystemExit('Quick output is a smoke check; generate the final report from a full run.')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,'axes.spines.right':False,'axes.titleweight':'bold','svg.fonttype':'none','axes.grid':True,'grid.alpha':.17,'figure.facecolor':'white','savefig.facecolor':'white'})
    figures=root/'figures';figures.mkdir(exist_ok=True)
    main_rows=summary['main_rows'];sens=summary['sensitivity_rows']
    images={}
    def save(fig,key):
        fig.savefig(figures/f'{key}.svg',bbox_inches='tight')
        fig.savefig(figures/f'{key}.png',bbox_inches='tight',dpi=170)
        plt.close(fig)
        svg=(figures/f'{key}.svg').read_text();images[key]=svg[svg.index('<svg'):]
    for metric,title,ylabel,key in [('p95_e2e_s','Complete-cohort P95 response','seconds','latency'),('p95_ttft_s','Complete-cohort P95 time to first token','seconds','ttft'),('deadline_miss_rate','Missed assumed 120s deadline','fraction of all arrivals','deadline'),('backlog_at_horizon','Unfinished at last arrival','requests','backlog'),('throughput_rps','Completions during the arrival window','completed requests / arrival-window second','throughput')]:
        fig,axes=plt.subplots(1,3,figsize=(14,3.8),layout='constrained')
        for ax,mix in zip(axes,MIX):
            for policy in NAMES:
                rows=sorted((r for r in main_rows if r['mix']==mix and r['policy']==policy),key=lambda r:r['load'])
                xs=[r['load'] for r in rows];ys=[r.get(metric+'_mean') for r in rows]
                ys=[float('nan') if v is None else v for v in ys]
                ax.plot(xs,ys,'o-',label=NAMES[policy],color=COLORS[policy],markersize=3)
                cis=[r.get(metric+'_ci95') for r in rows]
                ax.fill_between(xs,[c[0] if c else float('nan') for c in cis],[c[1] if c else float('nan') for c in cis],alpha=.09,color=COLORS[policy])
            ax.set_title(mix);ax.set_xlabel('Arrival rate / fixed modeled C_ref');ax.set_ylabel(ylabel);ax.set_ylim(bottom=0)
        fig.suptitle(title+' | 48 H100, 800 arrivals, 5 seeds',fontsize=12)
        handles,labels=axes[0].get_legend_handles_labels();fig.legend(handles,labels,loc='outside lower center',ncol=5,frameon=False)
        save(fig,key)
    # Finite-cohort effect: same arrival rate, more arrivals and a longer window.
    fig,axes=plt.subplots(1,2,figsize=(11,4),layout='constrained')
    for ax,load in zip(axes,(1.2,1.5)):
        for policy in NAMES:
            rows=sorted((r for r in sens if r['axis']=='cohort_n' and r['load']==load and r['policy']==policy),key=lambda r:r['value'])
            ax.plot([r['value'] for r in rows],[r['p95_e2e_s_mean'] if r['p95_e2e_s_mean'] is not None else float('nan') for r in rows],'o-',label=NAMES[policy],color=COLORS[policy])
        ax.set_title(f'production, arrival rate = {load} x C_ref');ax.set_xlabel('Number of arrivals');ax.set_ylabel('Complete-cohort P95 response (s)');ax.set_ylim(bottom=0)
    fig.suptitle('Longer arrival windows test sustained load | 3 seeds',fontsize=12)
    handles,labels=axes[0].get_legend_handles_labels();fig.legend(handles,labels,loc='outside lower center',ncol=3,frameon=False)
    save(fig,'cohort')
    fig,axes=plt.subplots(1,3,figsize=(14,4),layout='constrained')
    for ax,axis in zip(axes,('allocation','concurrency','profile_uncertainty')):
        rows=[r for r in sens if r['axis']==axis and r['load']==1.4]
        values=list(dict.fromkeys(str(r['value']) for r in rows))
        for p in ('random','length','queue_balanced'):
            data={str(r['value']):r['p95_e2e_s_mean'] for r in rows if r['policy']==p}
            ax.plot(range(len(values)),[data.get(v) if data.get(v) is not None else float('nan') for v in values],'o-',label=NAMES[p],color=COLORS[p])
        ax.set_xticks(range(len(values)),values,rotation=30,ha='right');ax.set_title(axis);ax.set_ylabel('P95 response (s)');ax.set_ylim(bottom=0)
    fig.suptitle('Sensitivity at 1.4 x fixed C_ref | production, 400 arrivals, 3 seeds',fontsize=12)
    handles,labels=axes[0].get_legend_handles_labels();fig.legend(handles,labels,loc='outside lower center',ncol=3,frameon=False)
    save(fig,'sensitivity')
    # Full arrival-denominator outcomes and request distribution remain in the report table.
    selected=[r for r in main_rows if r['mix']=='production' and r['load']==1.2]
    def result_table(rows):
        body=[]
        for r in rows:
            body.append('<tr>'+''.join('<td>'+html.escape(str(v))+'</td>' for v in [CN[r['policy']],f(r['p95_e2e_s_mean']),f(r['p95_ttft_s_mean']),pct(r['deadline_miss_rate_mean']),f(r['backlog_at_horizon_mean']),pct(r['strong_fraction_mean']),f(r['gpu_busy_seconds_per_request_mean'])])+'</tr>')
        return '<table><thead><tr>'+''.join('<th>'+h+'</th>' for h in ['策略','P95响应/s','P95首token/s','120s超限','末次到达时积压','实际H比例','忙碌GPU·s/请求'])+'</tr></thead><tbody>'+''.join(body)+'</tbody></table>'
    memrows=''.join('<tr>'+''.join('<td>'+html.escape(str(v))+'</td>' for v in [m,config['profiles'][m]['name'],config['profiles'][m]['gpus'],f(config['profiles'][m]['weight_bytes_per_rank']/1e9,2),f(config['profiles'][m]['runtime_bytes_per_rank']/1e9,2),f(config['profiles'][m]['kv_budget_bytes']/1e9,2),f(memory['profiles'][m]['per_rank_used_bytes']/1e9,2)])+'</tr>' for m in ('H','L'))
    count=len(runs);refs=summary['reference_capacity'];cref=refs['full_H_rps']
    unique={}
    for r in runs:unique.setdefault((r['scenario'],r['seed']),r)
    request_count=sum(r['n'] for r in unique.values());executions=sum(r['n'] for r in runs)
    censored=sum(bool(r['rejected'] or r['unfinished']) for r in runs)
    selected_h=next(r for r in selected if r['policy']=='all_h');selected_q=next(r for r in selected if r['policy']=='queue_balanced')
    reduction=1-selected_q['p95_e2e_s_mean']/selected_h['p95_e2e_s_mean'] if selected_q['p95_e2e_s_mean'] and selected_h['p95_e2e_s_mean'] else None
    selected_l=next(r for r in selected if r['policy']=='length')
    selected_random=next(r for r in selected if r['policy']=='random')
    pair={p:{r['seed']:r['p95_e2e_s'] for r in runs if r['section']=='main' and r['mix']=='production' and r['load']==1.2 and r['policy']==p} for p in ('random','queue_balanced')}
    differences=[pair['queue_balanced'][seed]-pair['random'][seed] for seed in pair['random']]
    interval=confidence_interval(differences)
    cohort={r['value']:r for r in sens if r['axis']=='cohort_n' and r['load']==1.5 and r['policy']=='all_h'}
    findings=[
        f'长度规则没有成为可靠的系统优化：此切片P95为{f(selected_l["p95_e2e_s_mean"])}s，随机为{f(selected_random["p95_e2e_s_mean"])}s。当前H服务曲线对长上下文并发敏感，长度规则把这类请求集中到H池；不能据此推断真实模型一定如此。',
        f'队列策略相对随机的配对P95差为{f(statistics.mean(differences),2)}s，95% t区间[{f(interval[0],2)}, {f(interval[1],2)}]s，跨过0。目前证据不足以宣称它稳定优于随机；该区间只反映5个seed，并非真实系统误差。',
        f'持续请求量会改变判断：在同样1.5×C_ref下，全H的800/3200次到达P95为{f(cohort[800]["p95_e2e_s_mean"])}s/{f(cohort[3200]["p95_e2e_s_mean"])}s；120s超限从{pct(cohort[800]["deadline_miss_rate_mean"])}到{pct(cohort[3200]["deadline_miss_rate_mean"])}。短cohort不能证明长期稳定。',
        '服务与scheduler假设会改变策略排序。调度块/量子扫描检验的是近似时间分配机制，不能直接作为真实vLLM参数调优建议。全L的容量优势尚未经过金融质量条件筛选。'
    ]
    findings_html='<h3>首轮真正发现的边界</h3><ul>'+''.join('<li>'+html.escape(x)+'</li>' for x in findings)+'</ul>'
    workload_rows=[]
    for mix in MIX:
        r=next(r for r in main_rows if r['mix']==mix and r['load']==.6 and r['policy']=='all_h')
        s=r['request_stats'];workload_rows.append([MIX[mix],f(s['input_mean_tokens']['mean'],0),f(s['input_p95_tokens']['mean'],0),f(s['output_mean_tokens']['mean'],0),f(s['output_p95_tokens']['mean'],0),pct(s['output_cap_rate']['mean'])])
    worktable='<table><thead><tr>'+''.join('<th>'+x+'</th>' for x in ['流量画像','输入均值','输入P95','输出均值','输出P95','输出裁剪率'])+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+v+'</td>' for v in r)+'</tr>' for r in workload_rows)+'</tbody></table>'
    core_notes=[
        '这是有公开证据约束的系统仿真，不是H100实测，也不代表公司的真实业务流量。',
        '48卡是“40余卡”的代表设定。H每副本4卡、L每副本1卡；默认混合布局H8/L16，即32卡H＋16卡L。全H为12副本，全L为48副本。',
        'H/L是部署代号，没有给目标模型捏造正确率。全L仅作容量参考；即使速度最好，也不能据此推荐全部交给L。',
        '三种混合路由默认约50%请求走H，在线累计配额误差约±2个已接收请求；显存不适配的例外单独记录。比较的是同硬件、近似同H比例下的服务结果，不是同准确率结论。',
        '长度规则把输入较长的请求优先给H；它不是问题难度分类器。存量工作量策略估计现有队列与活跃请求的工作量，不读取未来输出，也不计算新请求的完整预期完成时间。',
        '每副本prefill和decode共用时间轴，prefill按chunk与decode量子交替；max_active包含已准入、尚在prefill的请求，不等于始终有16个请求同时decode。',
        'C_ref来自三个饱和有限队列的H服务代理中段完成速率×12；所有场景使用同一个基准。负载倍率大于1不自动表示该场景已经过载，更不是实测的稳定性或SLA界线。',
        '默认800次到达后继续排空1800s；高请求率意味着同样数量的请求在更短时间内到达。800/3200对照用于识别短窗口掩盖的积压，不称无限稳态结果。',
        '120s是演示用响应期限；超限请求继续服务，没有取消或重试。所有到达保留在分母；有拒绝或排空后未完成时，全体P95标为空，另存已完成子集P95。',
        '预留input＋可见output_budget所需状态；容量不是用未来实际输出倒算。没有跨请求prefix缓存、MTP或投机加速；路由CPU耗时、网络、检索、工具和权重重载不纳入此版。',
        '两模型共享同一份输出长度需求；输出代理来自其他模型的旧pilot，长材料输出为假设。裁剪率可见，不把8,192输出许可冒充自然完成长度。',
        'Student-t区间反映给定假设下随机seed波动，不能覆盖服务模型误差；速度、KV、长度与调度敏感性另外展示。GPU忙碌秒是占用代理，不是能耗、账单或实际GPU利用率。'
    ]
    notes='<ol>'+''.join('<li>'+html.escape(x)+'</li>' for x in core_notes)+'</ol>'
    chart=lambda key,caption:f'<figure>{images[key]}<figcaption>{caption}</figcaption></figure>'
    evidence='<table><thead><tr><th>证据层级</th><th>采用内容</th><th>仍存在的缺口</th></tr></thead><tbody><tr><td>公开来源</td><td>H100显存/带宽；模型checkpoint/权重索引；H四卡与L单卡+主机offload路径；BizFinBench.v2六类输入均值</td><td>并非公司配置或生产材料统计；论文tokenizer未注明</td></tr><tr><td>来源约束的代理</td><td>H的TPOT形状；混合注意力状态容量；历史模型输出长度</td><td>H测评定制引擎、prefix命中未知；不能称冷prefill实测或独立校准</td></tr><tr><td>明确估算</td><td>L在H100的有效带宽/状态读取；H/L prefill；运行时余量</td><td>L缺匹配H100性能曲线；主机PLE、kernel和长上下文计算可能改变结论</td></tr><tr><td>业务情景假设</td><td>48卡、到达率、三类任务混合、长尾、输出许可、120s期限、路由份额</td><td>不是公司生产比例；Qoder使用情况不能推导这些值</td></tr></tbody></table>'
    payload=json.dumps({'rows':main_rows+sens,'names':CN,'mixes':MIX},ensure_ascii=False,allow_nan=False).replace('<','\\u003c')
    doc='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Week 1 · H100 金融路由仿真</title><style>
:root{color-scheme:light;--ink:#172d38;--muted:#576873;--line:#dce5e8;--accent:#14766a}*{box-sizing:border-box}body{margin:0;background:#f3f6f6;color:var(--ink);font:16px/1.65 -apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif}main{max-width:1180px;margin:auto;padding:44px 26px 70px}h1{font-size:36px;line-height:1.3;margin:8px 0 18px}h2{font-size:24px;margin:0 0 18px}h3{font-size:18px}p{margin:10px 0}.eyebrow{font-size:12px;letter-spacing:2px;color:var(--accent);font-weight:750}.intro{max-width:900px;color:var(--muted)}section{background:white;border:1px solid var(--line);border-radius:14px;padding:28px;margin:22px 0}.cards{display:grid;grid-template-columns:repeat(4,1fr);gap:14px}.card{background:white;border:1px solid var(--line);padding:20px;border-radius:12px}.card b{display:block;font-size:27px}.card span{color:var(--muted);font-size:13px}.note{background:#edf5f3;border-left:4px solid var(--accent);padding:14px 18px}.warning{background:#fff7e9;border-left-color:#c48d36}table{border-collapse:collapse;width:100%;font-size:13px;margin:16px 0}th,td{padding:10px 9px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}th{background:#f2f6f6;white-space:nowrap}figure{margin:18px 0}figure svg{width:100%;height:auto}figcaption,.muted,footer{font-size:13px;color:var(--muted)}select,input{font:inherit;padding:6px 10px;border:1px solid #b7c8cc;border-radius:6px;background:white;color:var(--ink)}.controls{display:flex;gap:16px;flex-wrap:wrap}.scroll{overflow-x:auto}li{margin:8px 0}a{color:#166b87}code{background:#eef3f4;padding:2px 4px;border-radius:3px}nav{display:flex;gap:20px;margin:24px 0;flex-wrap:wrap}button{border:0;background:var(--accent);color:white;border-radius:6px;padding:9px 16px;cursor:pointer}@media(max-width:760px){.cards{grid-template-columns:repeat(2,1fr)}section{padding:18px}main{padding:24px 14px}h1{font-size:28px}}@media print{body{background:white}main{max-width:none;padding:0}section{break-inside:avoid;border:0}nav,.controls,button{display:none}}
</style><main>'''
    doc+=f'<div class="eyebrow">FINANCIAL ROUTING SIMULATION · WEEK 01 · w1-sim</div><h1>48张H100下，金融请求如何分流？</h1><p class="intro">单轮、固定部署、共享prefill/decode的离散事件仿真。先回答容量与排队问题，再逐步加入质量约束、多轮和模型切换。</p><nav><a href="#findings">代表结果</a><a href="#basis">参数依据</a><a href="#curves">负载曲线</a><a href="#explore">实验浏览</a><a href="#limits">适用边界</a></nav>'
    doc+=f'<div class="cards"><div class="card"><b>48 H100</b><span>SXM 80GB · 固定总资源</span></div><div class="card"><b>{count:,}</b><span>策略运行 · {summary["main_policy_runs"]}主矩阵＋{summary["sensitivity_policy_runs"]}敏感性</span></div><div class="card"><b>{executions:,}</b><span>模拟请求执行 · 共同轨迹作配对比较</span></div><div class="card"><b>$0</b><span>模型API与GPU租用支出</span></div></div>'
    doc+='<p class="note warning">本报告所有时延、吞吐和积压都是仿真结果。没有目标模型正确率数据；Qwen的H100速度仍是估算，不构成生产部署承诺。</p>'
    doc+=f'<section id="findings"><h2>一个可核对的比较切片</h2><p>生产材料混合，λ＝{f(1.2*cref,2)} req/s（1.2×C_ref），800次到达，5个seed。混合策略使用H8/L16布局、约50% H份额。</p><div class="scroll">{result_table(selected)}</div><p>此切片下，存量工作量策略相对全H的P95响应变化为 <b>{pct(reduction)}降低</b>；这包含模型池和分流的共同作用。路由方法本身应在三种混合策略之间比较，不能把此差值全部归因于路由算法。</p><p class="muted">忙碌GPU·s按每副本活动时间乘占卡数累加；与固定购置成本、付费API价格是不同指标。</p>{findings_html}</section>'
    doc+=f'<section id="basis"><h2>部署、请求与来源</h2>{evidence}<h3>每副本显存预算</h3><div class="scroll"><table><thead><tr><th>代号</th><th>模型</th><th>卡/副本</th><th>权重GB/卡</th><th>运行时GB/卡</th><th>状态池GB/卡</th><th>合计GB/卡</th></tr></thead><tbody>{memrows}</tbody></table></div><p>按80GB的90%即72GB/卡作包络。H使用节点内TP4；L另需20.5GB/副本主机PLE内存。可放在6个8卡NVLink节点：默认4个节点各2个H副本，2个节点各8个L副本；每个纯L节点仅PLE就需164GB主机内存，另留运行时余量。主机数据传输性能尚未校准。</p><h3>这次生成的请求长度</h3>{worktable}<p class="muted">表中均值/分位数来自5个seed的合成请求；输入均值的锚点是论文六类任务统计，混合比例和离散程度为假设。输出来自旧模型pilot代理或情景假设。两模型接收相同生成需求。<a href="../evidence/models.md">模型证据</a> · <a href="../evidence/workloads.md">工作负载证据</a></p></section>'
    doc+=f'<section id="curves"><h2>负载增加之后</h2><p>固定参考C_ref＝<b>{f(cref,3)} req/s</b>，由本代理服务模型导出；横轴0.3–1.5对应λ={f(.3*cref,2)}–{f(1.5*cref,2)} req/s。不同流量画像的真实容量并不相同。</p>'+chart('latency','阴影为跨seed均值的95% t区间；P95先按每个seed计算再平均。有删失或拒绝的整组P95不绘制。')+chart('ttft','首token时间包括排队和prefill；长输出也会占用服务时间并影响后续请求。')+chart('deadline','120s是演示阈值，不是公司SLA；未完成/拒绝同样计入未达标。')+chart('backlog','末次到达时未完成数包含正在服务和等待的请求；不等于纯等待队列长度。')+chart('throughput','只统计到达窗口内完成的请求；有限窗口和初始空系统会影响该值，不作为稳态吞吐。')+'</section>'
    doc+='<section><h2>结论对哪些设定敏感？</h2>'+chart('cohort','到达率不变，将请求数800扩至3200，同时延长持续到达时间；该图仍是有限窗口实验。')+chart('sensitivity','每个点3个seed；改变服务速度或状态估计时仍使用固定C_ref。更多输出长度、KV、份额、输入长尾和调度粒度见下方浏览器。')+'</section>'
    doc+='<section id="explore"><h2>浏览全部实验</h2><div class="controls"><label>场景 <select id="axis"></select></label><label>请求画像 <select id="mix"><option value="*">全部</option></select></label><label>负载倍数 <select id="load"><option value="*">全部</option></select></label><button id="download">下载当前表格CSV</button></div><p id="counter" class="muted"></p><div class="scroll"><table><thead><tr><th>参数</th><th>画像</th><th>λ/C_ref</th><th>策略</th><th>n</th><th>P95/s</th><th>95% CI</th><th>超限%</th><th>实际H%</th><th>积压</th><th>拒绝%</th><th>未完成%</th></tr></thead><tbody id="rows"></tbody></table></div><p class="muted">空P95显示“—”，没有用已完成子集替换。CSV/JSON保留全部种子、实际份额、配额干预、长度裁剪与KV峰值。</p></section>'
    doc+=f'<section id="limits"><h2>读取结果前的边界</h2>{notes}<p>共{censored}次策略运行含拒绝或排空后未完成；共{request_count:,}个“场景×seed”请求，跨策略重复执行{executions:,}次。增加实验次数不能替代缺失的服务性能证据。</p><h3>下一步只增加一个机制</h3><p>优先用可比的H100服务测点收窄L速度、H冷prefill和长输出的不确定性；随后给真实API分支的逐题结果接上质量约束，比较“满足质量条件下的P95”，再加入负载随时间变化与多轮历史。尚未训练分类器，也没有人为设置分类器胜率。</p></section>'
    doc+='<footer>复现：<code>python3 -m week1.experiments --workers 2</code>；渲染：<code>uv run --no-project --with matplotlib==3.10.8 python -m week1.report</code>。<br>结果：<a href="summary.csv">summary.csv</a> · <a href="config_snapshot.json">配置快照</a> · <a href="manifest.json">校验清单</a> · <a href="runs.json">逐次运行</a>。图表同时输出SVG与PNG，便于PPT引用。</footer></main>'
    doc+='<script id="data" type="application/json">'+payload+'</script>'
    doc+='''<script>
const D=JSON.parse(document.getElementById('data').textContent),A=document.getElementById('axis'),M=document.getElementById('mix'),L=document.getElementById('load');
const labels={baseline:'主矩阵',allocation:'模型池分配',concurrency:'最大活跃请求',output_scale:'输出长度倍率',profile_uncertainty:'速度/KV估计',strong_share:'H请求份额',input_sigma:'输入长尾',prefill_chunk:'Prefill块大小',decode_quantum:'Decode量子',cohort_n:'持续请求数量'};
for(const axis of [...new Set(D.rows.map(r=>r.axis))]) A.add(new Option(labels[axis]||axis,axis));
for(const [k,v] of Object.entries(D.mixes)) M.add(new Option(v,k));
for(const x of [...new Set(D.rows.map(r=>r.load))].sort((a,b)=>a-b))L.add(new Option(x,x));
let current=[];const fmt=(x,n=1)=>x===null||x===undefined?'—':x.toFixed(n);const pc=x=>fmt(x===null?null:x*100);
function values(r){return [r.value,D.mixes[r.mix],r.load,D.names[r.policy],fmt(r.n_mean,0),fmt(r.p95_e2e_s_mean),r.p95_e2e_s_ci95?r.p95_e2e_s_ci95.map(x=>fmt(x)).join(' – '):'—',pc(r.deadline_miss_rate_mean),pc(r.strong_fraction_mean),fmt(r.backlog_at_horizon_mean),pc(r.rejected_rate_mean),pc(r.unfinished_rate_mean)];}
function update(){current=D.rows.filter(r=>r.axis===A.value&&(M.value==='*'||r.mix===M.value)&&(L.value==='*'||r.load===Number(L.value)));const body=document.getElementById('rows');body.replaceChildren();for(const r of current){const tr=document.createElement('tr');for(const v of values(r)){const td=document.createElement('td');td.textContent=v;tr.append(td)}body.append(tr)}document.getElementById('counter').textContent=current.length+'组聚合结果；每组由3或5个seed构成。'}
for(const el of [A,M,L])el.addEventListener('change',update);update();
document.getElementById('download').addEventListener('click',()=>{const lines=[['参数','画像','负载倍数','策略','请求数','P95秒','95%CI','超限%','H比例%','积压','拒绝%','未完成%'],...current.map(values)];const csv='\\ufeff'+lines.map(r=>r.map(x=>'"'+String(x).replaceAll('"','""')+'"').join(',')).join('\\n');const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download='week1-filtered.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)});
</script></html>'''
    (root/'report.html').write_text(doc)
    md=['# 第一周仿真结果','',f'48×H100 SXM80GB；单轮；{count:,}次策略运行（{summary["main_policy_runs"]}主矩阵＋{summary["sensitivity_policy_runs"]}敏感性）。模型API和GPU租用费用为0。','', '**先看[交互报告](report.html)**，包含全部曲线、实验筛选及CSV导出。','', '## 代表切片','',f'生产材料混合，{1.2*cref:.2f} req/s，800个请求、5个seed；混合布局H8/L16，H份额约50%。','', '|策略|P95响应/s|P95首token/s|120s超限|末次到达积压|H比例|','|---|---:|---:|---:|---:|---:|']
    for r in selected:md.append('|'+ '|'.join([CN[r['policy']],f(r['p95_e2e_s_mean']),f(r['p95_ttft_s_mean']),pct(r['deadline_miss_rate_mean']),f(r['backlog_at_horizon_mean']),pct(r['strong_fraction_mean'])])+'|')
    md+=['','## 首轮发现','']+['- '+x for x in findings]+['','## 必须一起呈现','']+['- '+x for x in core_notes[:5]]+['',f'- 固定C_ref={cref:.4f} req/s为服务代理导出值；不是实测容量、稳定性或SLA边界。',f'- 全部{count}次运行中，{censored}次有拒绝/未完成；这类完整P95保持空值，未从样本分母剔除。','- 主矩阵5个seed，敏感性3个seed；输入输出、调度、容量的来源和限制见evidence目录。','- 公开模型卡不能填补匹配H100服务性能的缺口；Qwen性能尤其仍依赖估算。','', '## 文件','', '- [完整配置](config_snapshot.json)、[全部运行](runs.json)、[聚合CSV](summary.csv)、[代码/数据哈希](manifest.json)。','- `figures/`包含可直接放进PPT的PNG/SVG；`traces/`保留代表场景逐请求状态。']
    (root/'REPORT.md').write_text('\n'.join(md)+'\n')
    manifest=json.loads((root/'manifest.json').read_text())
    report_hash=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    manifest['code_sha256'][Path(__file__).name]=report_hash
    manifest['report_generation']={'code_sha256':report_hash,'numeric_results_modified':False,
        'artifact_sha256':{str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest()
                           for p in [root/'report.html',root/'REPORT.md',*sorted(figures.glob('*'))]}}
    (root/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,sort_keys=True,indent=2)+'\n')
    print(f'Report: {root / "report.html"}; {len(images)} charts in SVG+PNG')

if __name__=='__main__':main()

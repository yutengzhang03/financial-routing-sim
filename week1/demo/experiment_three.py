"""Run paired 48-H100 simulations. python3 -m week1.demo.experiment_three"""
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path
import csv
import hashlib
import json

from .server import make_requests, validate
from .three_tier import profiles
from .replay_engine import simulate


def scenario(args):
    rate, seed, middle_cards, speed = args
    config = validate(dict(rate=rate, seed=seed, window=120, hcards=24, mcards=middle_cards))
    jobs = make_requests(config)
    deployments = profiles()
    deployments['L']['speed_scale'] = speed
    layout = dict(H=6, M=middle_cards, L=24-middle_cards)
    rows = []
    for policy in ('difficulty','random_free'):
        m = simulate(jobs, deployments, layout, policy, observation_s=120, drain_s=0,
                     censor_at_horizon=True, kv_policy='incremental', seed=seed+10000)['metrics']
        assert m['allocated_gpus']==48 and m['unfinished']==m['running_at_horizon']+m['waiting_at_horizon']
        assert sum(m['routed_'+k] for k in layout)+m['rejected']==len(jobs)
        rows.append(dict(rate=rate,seed=seed,h_cards=24,m_cards=middle_cards,l_cards=24-middle_cards,
                         speed_4b=speed,policy=policy,window_s=120,
                         trace_sha256=hashlib.sha256(json.dumps(jobs,sort_keys=True).encode()).hexdigest(),
                         **{k:m[k] for k in ('n','routed_H','routed_M','routed_L','completed','unfinished',
                         'rejected','waiting_at_horizon','running_at_horizon','throughput_rps','completed_p95_e2e_s')}))
    return rows


if __name__=='__main__':
    grid=list(product((2,6,12),(42,43,44),(16,24),(1.,)))
    grid+=list(product((12,),(42,43,44),(16,),(.5,2.)))
    dest=Path(__file__).resolve().parents[2]/'docs'/'three_tier_runs.csv'
    with ProcessPoolExecutor(max_workers=3) as workers:
        rows=[row for pair in workers.map(scenario,grid) for row in pair]
    with dest.open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=rows[0],lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    print(f'{len(rows)} runs → {dest}')

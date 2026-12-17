"""Local CPU-only simulation API. Run from repo root: python3 -m week1.demo.server."""
import argparse
from collections import OrderedDict
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
import json
import math
import random
from pathlib import Path
import threading
from urllib.parse import urlparse
from week1.workload import generate, TASKS, MIXES, OUTPUT_MEANS
from .three_tier import profiles as deployment_profiles
from .replay_engine import simulate

ROOT=Path(__file__).parent/'static'
CACHE=OrderedDict();LOCK=threading.Lock()
LABELS={'difficulty':'难度优先 · 空闲补位','random':'随机路由'}
def validate(c):
    defaults=dict(hcards=32,mcards=12,rate=6,window=120,hard_share=.35,preset='balanced',input_tokens=5000,output_tokens=1000,seqs=16,tokens=2048,kv='incremental',policy='difficulty',seed=42)
    if not isinstance(c,dict) or set(c)-set(defaults):raise ValueError('Unknown configuration')
    supplied=set(c)
    defaults.update(c);c=defaults
    for key,lo,hi in [('hcards',0,48),('rate',1,12),('window',10,600),('input_tokens',500,30000),('output_tokens',100,6000),('seed',0,99999),('hard_share',0,1)]:
        v=c[key]
        if type(v) not in (int,float) or not math.isfinite(v) or not lo<=v<=hi:raise ValueError('Invalid '+key)
    if 'mcards' not in supplied:
        c['mcards']=min(c['mcards'],48-c['hcards'])
    if type(c['mcards']) is not int or not 0<=c['mcards']<=48-c['hcards']:raise ValueError('Invalid middle-pool allocation')
    if c['hcards']%4 or type(c['hcards']) is not int:raise ValueError('H cards must be multiples of4')
    if c['preset'] not in ('balanced','light','busy','docs') or c['kv'] not in ('reserved','incremental') or c['policy'] not in LABELS:raise ValueError('Invalid option')
    if c['seqs'] not in (8,16,32) or c['tokens'] not in (512,2048,8192) or type(c['seed']) is not int:raise ValueError('Invalid limit')
    if type(c['input_tokens']) is not int or c['input_tokens']%500 or type(c['output_tokens']) is not int or c['output_tokens']%100:raise ValueError('Token controls must use rounded increments')
    return c

def make_requests(c):
    n=math.ceil(c['rate']*c['window']*2+200)
    while True:
        mix={'light':'short','busy':'production','docs':'doc_heavy','balanced':'production'}[c['preset']]
        jobs=generate(mix,c['seed'],c['rate'],n=n,output_budget=32768,deadline_s=120)
        if jobs[-1]['arrival']>c['window']:break
        n*=2
    jobs=[j for j in jobs if j['arrival']<=c['window']]
    if not jobs:raise ValueError('该窗口没有到达请求，请换种子或延长窗口')
    raw_in=sum(TASKS[k]*w for k,w in MIXES[mix].items())
    raw_out=sum(OUTPUT_MEANS[k]*w for k,w in MIXES[mix].items())
    difficulty_rng=random.Random(c['seed']+7919)
    task_rng=random.Random(c['seed']+127)
    for j in jobs:
        j['input_tokens']=max(100,min(262100,round(j['input_tokens']/raw_in*c['input_tokens']/100)*100))
        j['output_tokens']=max(100,min(32700,round(j['output_tokens']/raw_out*c['output_tokens']/100)*100))
        j['difficulty']='hard' if difficulty_rng.random()<c['hard_share'] else 'easy'
        j['work_type']='internal_qa' if task_rng.random()<.5 else 'analysis'
        if j['work_type']=='internal_qa':
            j['task']='内部知识问答'

    return jobs

def run(config):
    c=validate(config);key=json.dumps(c,sort_keys=True)
    with LOCK:
        if key in CACHE:return CACHE[key]
        profiles=deployment_profiles();layout={'H':c['hcards']//4,'M':c['mcards'],'L':48-c['hcards']-c['mcards']}
        jobs=make_requests(c)
        results=[]
        for policy in LABELS:
            effective='random_free' if policy=='random' else 'difficulty'
            result=simulate(jobs,profiles,layout,effective,max_num_seqs=c['seqs'],max_num_batched_tokens=c['tokens'],kv_policy=c['kv'],observation_s=c['window'],drain_s=0,censor_at_horizon=True,seed=c['seed']+10000,trace=policy==c['policy'])
            results.append(dict(policy=policy,effective=effective,label=LABELS[policy],**result))
        response=dict(config=c,layout=layout,runs=results,jobs=jobs,means=dict(input=sum(j['input_tokens'] for j in jobs)/len(jobs),output=sum(j['output_tokens'] for j in jobs)/len(jobs)),end=c['window'],flow_mode='continuous_observation',difficulty_counts={k:sum(j['difficulty']==k for j in jobs) for k in ('hard','easy')},source='CPU离线仿真 · 沿用w1-batch服务代理',kv_budgets={m:p['kv_budget_bytes'] for m,p in profiles.items()})
        CACHE[key]=response
        if len(CACHE)>3:CACHE.popitem(last=False)
        return response

class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*a,**kw):super().__init__(*a,directory=str(ROOT),**kw)
    def end_headers(self):
        self.send_header('Cache-Control','no-store')
        super().end_headers()
    def do_POST(self):
        if self.path!='/api/simulate':self.send_error(404);return
        origin=self.headers.get('Origin')
        if origin and urlparse(origin).netloc!=self.headers.get('Host'):self.send_error(403);return
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<4096:raise ValueError('Invalid body size')
            response=run(json.loads(self.rfile.read(size)))
            body=json.dumps(response,ensure_ascii=False,allow_nan=False).encode()
            self.send_response(200)
        except (ValueError,TypeError) as e:
            body=json.dumps({'error':str(e)}).encode();self.send_response(400)
        except Exception as e:
            body=json.dumps({'error':type(e).__name__+': '+str(e)}).encode();self.send_response(500)
        self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)

def main():
    p=argparse.ArgumentParser();p.add_argument('--port',type=int,default=8949);args=p.parse_args()
    server=ThreadingHTTPServer(('127.0.0.1',args.port),Handler)
    print(f'Finroute Studio: http://127.0.0.1:{server.server_address[1]}',flush=True)
    server.serve_forever()
if __name__=='__main__':main()

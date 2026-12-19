"""Three paired arms on the same audited engine, two new blocks. Run with restored input directory and output path."""
import gzip
import hashlib
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import NormalDist

import reply_search as rs
from snapshot64 import FILES
from self_play import make_agent, policy_id
from evolution_statistics import paired_interval

BASES=(3600000000,3700000000)
ARMS=('planner','reference','candidate')

def init(*paths):
    global planner
    rs.init(*paths)
    planner=rs.common.read(paths[2])['planner_reference']
    if policy_id(planner)!='59095dd79d6ece1d' or len(rs.common.decks)!=42:
        raise ValueError('Baseline mismatch')

def original(line):
    return make_agent(line,planner)

def run(task):
    i,j,s,r=task
    def plan():
        start=time.process_time()
        result=rs.common.run(i,j,s,r,1,original)[0][0]
        return result,time.process_time()-start
    if (i+j+r)%2:
        old=plan()
        row=rs.evaluate(task)
    else:
        row=rs.evaluate(task)
        old=plan()
    row['planner'],row['planner_cpu']=old
    return row

def report(rows):
    n=len(rows)
    arms={k:dict(wins=sum(r[k]=='left' for r in rows),cpu=sum(r[k+'_cpu'] for r in rows)) for k in ARMS}
    out=dict(n=n,arms=arms)
    for a,b in [('candidate','reference'),('candidate','planner'),('reference','planner')]:
        d=[int(r[a]=='left')-int(r[b]=='left') for r in rows]
        u,v=d.count(1),d.count(-1)
        out[a+'_vs_'+b]=dict(up=u,down=v,pp=100*(u-v)/n,
            ci=[100*x for x in paired_interval(u,v,n,comparisons=3)])
    return out

def main(folder,output):
    inputs=[str(Path(folder)/n) for n in FILES.values()]
    root=Path(__file__).resolve().parent
    spec=rs.preflight(root,inputs)
    tasks=[(i,j,base+s-rs.BASE,r) for base in BASES for i,j,s,r in rs.tasks()]
    if len({s+r for i,j,s,r in tasks})!=3280:
        raise ValueError('Unexpected design')
    with ProcessPoolExecutor(7,initializer=init,initargs=inputs) as pool:
        rows=[]
        for row in pool.map(run,tasks,chunksize=8):
            rows.append(row)
            if len(rows)%410==0:
                print(len(rows),flush=True)
    if rs.preflight(root,inputs)!=spec:
        raise ValueError('Manifest changed')
    out=dict(manifest=spec,script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
             bases=BASES,overall=report(rows),blocks=[report(rows[:1640]),report(rows[1640:])],
             by_deck=[report([r for r in rows if r['deck']==i]) for i in range(42)],
             glaceon=report([r for r in rows if r['deck'] in (7,26,41)]),rows=rows)
    with open(output,'xb') as f:
        f.write(gzip.compress(json.dumps(out,allow_nan=False).encode(),mtime=0))
    print(out['overall'],out['glaceon'])

if __name__=='__main__':
    main(*sys.argv[1:])

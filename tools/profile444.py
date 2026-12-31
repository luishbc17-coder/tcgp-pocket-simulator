"""Read-only profiling of the frozen engine's ordinary replay path.

Capture real legal checkpoints without intervening, then redo exact ordinary
rollouts. Time the prefix, world sampling, and continuation separately.
This workload is a diagnostic sample, not policy-quality evidence.
"""
import cProfile,pstats,json,sys
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
from tools import experiment434,teacher350
from tools.analysis434 import jobs,START
from tools.rolling399 import event
from tools.ismcts355 import TreeController,run_game
from tools.teacher350 import SearchController,KINDS,MAX_OPTIONS,safe

SEEDS=(765000059,765000130,765000090,765000053,765000031,765000063,765000082,765000083,765000016,765000017)
WORLDS=tuple(range(6))

class Scout(SearchController):
    def __init__(self,args):
        super().__init__(args[5],(args[6]//2)%2,args[-1]);self.rng_seed=args[5];self.checkpoints=[]
    def choose(self,b,kind,action,opts,selected,subtype):
        self.ordinal+=1
        if kind in KINDS and selected in opts and 2<=len(opts)<=MAX_OPTIONS and safe(b):
            if b.current!=self.seat or b.finished or not b._in_turn:raise ValueError('Checkpoint')
            self.checkpoints.append(dict(event=event(b,kind,action,opts,selected,subtype,self.ordinal),state=self.snapshot(b)))
        return selected

def checkpoints(records):
    if not records:return []
    indices=sorted({0,len(records)//2,len(records)-1})
    return [records[i] for i in indices]

def timed_rollout(args,rec,action,world):
    ev=rec['event'];seed=args[5];side=(args[6]//2)%2;marks=[]
    original=teacher350.world_state
    def observed(b,s,o,w):
        before=perf_counter();original(b,s,o,w);after=perf_counter();marks.append((before,after))
    ctl=TreeController(seed,side,args[-1],[dict(rec,choice=action)],world,None,ev['legal'].index(action),True)
    with patch.object(teacher350,'world_state',observed):
        t0=perf_counter();result=run_game(args,ctl);t1=perf_counter()
    if len(marks)!=1:raise ValueError('Missing or repeated world boundary')
    before,after=marks[0];timing=dict(prefix=before-t0,world=after-before,suffix=t1-after,total=t1-t0)
    return result,timing

def profile_case(args):
    scout=Scout(args);baseline=run_game(args,scout);records=checkpoints(scout.checkpoints)
    rows=[];prof=cProfile.Profile()
    for pos,rec in enumerate(records):
        ev=rec['event'];ref=ev['selected'];alternative=next(a for a in ev['legal'] if a!=ref)
        for ai,action in enumerate((ref,alternative)):
            for w in WORLDS:
                value,t=timed_rollout(args,rec,action,w)
                rows.append(dict(checkpoint=pos,turn=ev['turn'],ordinal=ev['ordinal'],kind=ev['kind'],legal=len(ev['legal']),action=ai,world_id=w,
                    outcome=value['outcome'],terminal_turn=value['turn'],**t))
                if ai==0 and w==0:
                    replay,_=prof.runcall(timed_rollout,args,rec,action,w)
                    if value!=replay:raise ValueError('Profiler changed outcome')
    ps=pstats.Stats(prof).stats if records else {}
    details=[dict(file=Path(fn).name,line=line,function=name,calls=nc,self_seconds=tt,cumulative_seconds=ct) for (fn,line,name),(cc,nc,tt,ct,_) in ps.items()]
    # Include all function statistics for aggregation; no private checkpoint
    # state or card data is emitted. Each case profiles up to three rollouts.
    return dict(seed=args[5],baseline=baseline,eligible=len(scout.checkpoints),rows=rows,profile=details,
        profiled_rollouts=len(records),timed_rollouts=len(rows))

def run(path,index):
    seed=SEEDS[index];w=(seed-START)//2;tasks=[t for t in jobs(w) if t[4]==seed]
    if len(tasks)!=1:raise ValueError('Profile schedule')
    with patch.object(experiment434,'jobs',lambda i: iter(tasks) if i==w else iter(())),patch.object(experiment434,'compare',profile_case):
        experiment434.run(path,str(w))
    src=Path(f'hybrid434-{w}.json');d=json.loads(src.read_text())
    if len(d['rows'])!=1 or d['rows'][0]['schedule']!=list(tasks[0]):raise ValueError('Profile seed')
    src.rename(f'profile444-{index}.json')
if __name__=='__main__':run(sys.argv[1],int(sys.argv[2]))

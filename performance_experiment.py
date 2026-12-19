"""Paired cycle-3 speed regression using private frozen policies/catalog.

Example: python performance_experiment.py --memory memory.json.gz
  --gameplay cards.json --artifact development.json --games 128 --workers 4
Only aggregate results (no memory, cards, weights or logs) go to stdout.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from hashlib import sha256
import json
from time import process_time,monotonic
from unittest.mock import patch
import batch_runner
from battle_audit import AuditedBattle
from deck_pilot import factories,versus
import development_experiment as experiment
from state_clone import clone_player
from self_play import policy_id

# Dedicated holdout seeds and diverse decks, including 3 Glaceon variants.
MATCHUPS=((7,1),(7,24),(26,17),(41,1),(41,24),(15,12),(15,3),
          (4,2),(20,17),(38,24),(40,12),(29,3))


def run_arm(i,j,n,seed,arm):
    hashes=[]
    class CaptureBattle(AuditedBattle):
        latest=None
        def __init__(self,*args,**kwargs):
            super().__init__(*args,**kwargs)
            CaptureBattle.latest=self

    def capture(seed,index,outcome,_):
        b=CaptureBattle.latest
        # repr stays local and is hashed, including complete zones and RNG.
        payload=repr((seed,index,outcome,b.log,b.players,b.stadium,b.current,
                      b.first,b.turn,b.finished,b.winner,b.rng.getstate()))
        hashes.append(sha256(payload.encode()).hexdigest())

    policy=experiment.policies[0 if arm=='fast' else -1]
    clone=deepcopy if arm=='old' else clone_player
    rival=experiment.rival
    start=process_time();wall=monotonic()
    with patch('batch_runner.AuditedBattle',CaptureBattle),patch('turn_combo.clone_player',clone),patch('monte_carlo.clone_player',clone):
        out=batch_runner.run_technical_batch(
            experiment.decks[i],experiment.decks[j],experiment.zones[i],experiment.zones[j],
            line_map=experiment.line,seed=seed,games=n,agent_mode='strategic',
            agent_factories=factories(versus(policy,rival)),keep_replay=False,
            collect_details=True,collect_outcomes=True,diagnose=True,
            experience_sink=capture,policy_ids=(policy_id(policy),policy_id(rival) if rival else 'strategic'))
    cpu=process_time()-start;elapsed=monotonic()-wall
    if out['failed'] or out['completed']!=n or len(hashes)!=n:
        raise RuntimeError(f'Incomplete series {i}/{j}/{arm}: {out["errors"][:1]}')
    out.pop('elapsed_seconds')
    return out,hashes,cpu,elapsed


def task(args):
    index,i,j,n,seed=args
    order=('old','new','fast') if index%2==0 else ('new','old','fast')
    results={arm:run_arm(i,j,n,seed,arm) for arm in order}
    old,new,fast=(results[k] for k in ('old','new','fast'))
    if old[:2]!=new[:2]:
        raise RuntimeError(f'Behavior changed {i}/{j}: '+
                           str([k for k in old[0] if old[0][k]!=new[0][k]])+
                           f' logs={old[1]!=new[1]}')
    a,b=fast[0]['round_outcomes'],new[0]['round_outcomes']
    return dict(deck=i,rival=j,seed=seed,pairs=n,identical=n,
                wins={k:v[0]['outcomes']['left'] for k,v in results.items()},
                cpu={k:round(v[2],5) for k,v in results.items()},
                wall={k:round(v[3],5) for k,v in results.items()},
                improved=sum(x!='left' and y=='left' for x,y in zip(a,b)),
                regressed=sum(x=='left' and y!='left' for x,y in zip(a,b)),
                pilot_counts=new[0]['pilot_counts']['left'])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('memory','gameplay','artifact'):p.add_argument('--'+k,required=True)
    p.add_argument('--games',type=int,default=128)
    p.add_argument('--workers',type=int,default=4)
    p.add_argument('--seed',type=int,default=1935000000)
    p.add_argument('--limit',type=int,default=len(MATCHUPS))
    p.add_argument('--rival-policy',choices=['strategic','opening'],default='strategic')
    a=p.parse_args()
    if not 4<=a.games<=512 or a.games%4 or not 1<=a.workers<=8 or not 1<=a.limit<=len(MATCHUPS):
        p.error('games must be a multiple of four, workers 1..8, valid limit')
    tasks=[(k,i,j,a.games,a.seed+k*1000) for k,(i,j) in enumerate(MATCHUPS[:a.limit])]
    with ProcessPoolExecutor(max_workers=a.workers,initializer=experiment.init,
            initargs=(a.memory,a.gameplay,a.artifact,'test',a.rival_policy)) as pool:
        for row in pool.map(task,tasks):print(json.dumps(row),flush=True)

if __name__=='__main__':main()

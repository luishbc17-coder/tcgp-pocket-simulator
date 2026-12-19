"""Reproducible cycle-4 training/holdout CLI. Private inputs stay local."""
import argparse,json
from concurrent.futures import ProcessPoolExecutor
import development_experiment as de
from development_model import integrated_policy
from coordinated_pilot import collect_case,fit,coordinated_policy,KINDS
from self_play import policy_id
from deck_pilot import factories,versus
from batch_runner import run_technical_batch

def init(memory,gameplay,artifact,mode):
    global base,candidate
    de.init(memory,gameplay,artifact,'test')
    base=integrated_policy(de.planner,de.opening,de.development)
    a=de.read(artifact)
    candidate=coordinated_policy(base,a['coordinated']) if mode=='test' else None

def evaluate(task):
    i,j,k,n,seed=task
    if k in KINDS:
        rows=[];runs=0
        for h in range(n):
            r,c=collect_case(de.decks[i],de.decks[j],de.zones[i],de.zones[j],de.line,base,seed+h,h,k)
            runs+=c
            if r:rows.append(r)
        return dict(deck=i,rival=j,kind=k,games=runs,sources=n,rows=rows)
    p=base if k=='base' else candidate
    out=run_technical_batch(de.decks[i],de.decks[j],de.zones[i],de.zones[j],line_map=de.line,seed=seed,games=n,agent_mode='strategic',agent_factories=factories(versus(p,None)),keep_replay=False,collect_details=False,collect_outcomes=True)
    if out['failed'] or out['completed']!=n:raise ValueError(out['errors'][:2])
    return dict(deck=i,rival=j,kind=k,games=n,results=out['round_outcomes'],counts=out['pilot_counts']['left'],elapsed=out['elapsed_seconds'])

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode',choices=['collect','fit','test']);p.add_argument('--artifact',required=True);p.add_argument('--memory');p.add_argument('--gameplay');p.add_argument('--decks');p.add_argument('--rivals');p.add_argument('--training')
    p.add_argument('--games',type=int,default=24);p.add_argument('--workers',type=int,default=6);p.add_argument('--seed',type=int,default=1951000000)
    a=p.parse_args()
    if a.mode=='fit':
        art=de.read(a.artifact);dev=art.get('development');dev=dev if dev and dev.get('cutoff') is not None else None
        ref=integrated_policy(art['planner_reference'],art['opening'],dev)
        if a.training.endswith('.json.gz'):
            runs=de.read(a.training)['train']  # holdout is never fitted
        else:
            with open(a.training) as f:runs=[json.loads(line) for line in f]
        rows=[r for run in runs for r in run['rows']]
        out={k:art[k] for k in ('schema','planner_reference','opening','development') if k in art}
        out['coordinated']=fit(rows,policy_id(ref));print(json.dumps(out));return
    ids=list(map(int,a.decks.split(',')));rivals=list(map(int,a.rivals.split(',')))
    if len(set(ids))!=len(ids) or len(set(rivals))!=len(rivals) or not 1<=a.games<=256:raise ValueError('Plano inválido')
    ks=KINDS if a.mode=='collect' else ('base','coordinated')
    tasks=[(i,j,k,a.games,a.seed+10000*x+1000*y+(500*z if a.mode=='collect' else 0)) for x,i in enumerate(ids) for y,j in enumerate(rivals) if i!=j for z,k in enumerate(ks)]
    with ProcessPoolExecutor(max_workers=a.workers,initializer=init,initargs=(a.memory,a.gameplay,a.artifact,a.mode)) as ex:
        for r in ex.map(evaluate,tasks):print(json.dumps(r),flush=True)
if __name__=='__main__':main()

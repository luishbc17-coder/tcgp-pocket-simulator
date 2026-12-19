"""Private cycle-5 training and independent paired comparison."""
import argparse,json
from concurrent.futures import ProcessPoolExecutor
from time import process_time
import development_experiment as de
from strategic_sequence import collect_case,fit,strategic_policy
from development_model import integrated_policy
from self_play import policy_id
from deck_pilot import factories,versus
from batch_runner import run_technical_batch
from position_value import evaluate
from monte_carlo import rollout_policy

def init(memory,gameplay,artifact,mode):
    global base,policies,sample_pool
    de.init(memory,gameplay,artifact,'test')
    a=de.read(artifact)
    base=integrated_policy(de.planner,de.opening,de.development)
    policies={'base':base}
    sample_pool=None
    if mode=='collect_sampled':
        from monte_carlo import _decode
        r=a['belief'];sample_pool=_decode(json.dumps(dict(cards=r['cards'],pool=r['pool']),sort_keys=True,separators=(',',':')))
    if mode=='test':
        for k in ('search','learned','guided'):
            if k!='guided' or 'search_floor' in a['sequence_gate']:policies[k]=strategic_policy(base,a['sequence_gate'],a['belief'],k)

def task(args):
    i,j,k,n,seed=args
    if k in ('collect','collect_sampled'):
        rows=[];games=0
        for ix in range(n):
            r,c=collect_case(de.decks[i],de.decks[j],de.zones[i],de.zones[j],de.line,base,seed+ix,ix,sample_pool)
            games+=c
            if r:rows.append(r)
        return dict(deck=i,rival=j,kind=k,sources=n,games=games,rows=rows)
    start=process_time()
    out=run_technical_batch(de.decks[i],de.decks[j],de.zones[i],de.zones[j],line_map=de.line,seed=seed,games=n,agent_mode='strategic',agent_factories=factories(versus(policies[k],None)),keep_replay=False,collect_details=False,collect_outcomes=True)
    if out['failed'] or out['completed']!=n:raise ValueError(out['errors'][:2])
    return dict(deck=i,rival=j,kind=k,games=n,results=out['round_outcomes'],counts=out['pilot_counts']['left'],cpu=process_time()-start)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode',choices=['collect','collect_sampled','fit','test'])
    for k in ('artifact','memory','gameplay'):p.add_argument('--'+k,required=True)
    p.add_argument('--training');p.add_argument('--decks');p.add_argument('--rivals');p.add_argument('--games',type=int,default=48);p.add_argument('--workers',type=int,default=8);p.add_argument('--seed',type=int,default=1980000000);p.add_argument('--arms',default='base,search,learned')
    a=p.parse_args()
    if a.mode=='fit':
        art=de.read(a.artifact);m=de.read(a.memory);g=de.read(a.gameplay)
        d=art.get('development');d=d if d and d.get('cutoff') is not None else None
        ref=integrated_policy(art['planner_reference'],art['opening'],d)
        if a.training.endswith('.json.gz'):runs=de.read(a.training)['train']
        else:
            with open(a.training) as f:runs=[json.loads(x) for x in f]
        model=fit([r for run in runs for r in run['rows']],policy_id(ref))
        value=evaluate(m['situations']);belief=rollout_policy(art['planner_reference'],m,g,value)['rollout']
        print(json.dumps(dict(schema=1,planner_reference=art['planner_reference'],opening=art['opening'],development=art.get('development'),sequence_gate=model,belief=belief,value_diagnostics={k:value[k] for k in ('brier','baseline','games','positions')})));return
    ids=list(map(int,a.decks.split(',')));rivals=list(map(int,a.rivals.split(',')))
    if len(set(ids))!=len(ids) or len(set(rivals))!=len(rivals) or not 4<=a.games<=512 or a.games%4:raise ValueError('Plano inválido')
    ks=[a.mode] if a.mode.startswith('collect') else a.arms.split(',')
    tasks=[(i,j,k,a.games,a.seed+10000*x+1000*y) for x,i in enumerate(ids) for y,j in enumerate(rivals) if i!=j for k in ks]
    with ProcessPoolExecutor(max_workers=a.workers,initializer=init,initargs=(a.memory,a.gameplay,a.artifact,a.mode)) as ex:
        for r in ex.map(task,tasks):print(json.dumps(r),flush=True)
if __name__=='__main__':main()

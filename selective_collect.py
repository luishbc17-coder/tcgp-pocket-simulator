"""Run a bounded offline collection with reference replay verification."""
import argparse,gzip,json
from concurrent.futures import ProcessPoolExecutor
from deck_pilot import from_memory,planner_from_adaptive
from self_play import policy_id
from training_agent import Profile
from gameplay_catalog import evolution_line_map
from matchup_compatibility import load_compiled_deck
from battle_engine import validate_deck
from selective_search import collect_case,fit_gate

_CTX=None
def _init(ctx):
    global _CTX
    _CTX=ctx
def _task(t):
    i,j,count,seed=t
    ds,zones,line,policy=_CTX
    rows=[];games=0
    for k in range(count):
        r,n=collect_case(ds[i],ds[j],zones[i],zones[j],line,Profile(**policy['profile']),policy['model'],seed+k,k)
        games+=n
        if r:r.update(deck=i,rival=j);rows.append(r)
    return dict(deck=i,rival=j,games=games,rows=rows)

def collect(decks,rivals,gameplay,policy,seed,cases,workers):
    from action_execution import resources
    if not 1<=len(decks)<=10 or not 1<=len(rivals)<=10 or not 1<=cases<=1000 or not 1<=workers<=resources()['worker_cap'] or not 0<=seed<=1_999_900_000:
        raise ValueError('Configuração fora do orçamento')
    if len(decks)*len(rivals)*cases*3>100_000:raise ValueError('Orçamento acima de 100 mil partidas')
    roster=decks+rivals;compiled=[load_compiled_deck(d,gameplay) for d in roster];zones=[tuple(d['energy_types']) for d in roster]
    for d,z in zip(compiled,zones):validate_deck(d,z)
    tasks=[(i,len(decks)+j,cases,seed+10000*i+1000*j) for i in range(len(decks)) for j in range(len(rivals))]
    ctx=(compiled,zones,evolution_line_map(gameplay),policy)
    with ProcessPoolExecutor(max_workers=workers,initializer=_init,initargs=(ctx,)) as ex:
        reports=list(ex.map(_task,tasks))
    return dict(schema=1,reference_id=policy_id(policy),seed=seed,cases_per_matchup=cases,
                source_games=sum(x['games'] for x in reports),rows=[r for x in reports for r in x['rows']])

def _load(path):
    with (gzip.open(path,'rt') if path.endswith('.gz') else open(path)) as f:return json.load(f)
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--memory',required=True);p.add_argument('--gameplay',required=True);p.add_argument('--roster',required=True)
    p.add_argument('--seed',type=int,required=True);p.add_argument('--cases',type=int,default=256);p.add_argument('--workers',type=int,default=2);p.add_argument('--output',required=True)
    a=p.parse_args();m=_load(a.memory);g=_load(a.gameplay);r=_load(a.roster)
    policy=planner_from_adaptive(from_memory(m))
    blocks=[(a.seed+10000*i+1000*j,a.seed+10000*i+1000*j+a.cases-1) for i in range(len(r['decks'])) for j in range(len(r['rivals']))]
    used=m.get('used_seed_blocks',[]);labels={x.get('seed') for x in m.get('action_labels',[])}
    if any(any(lo<=b and hi>=c for c,b in used) or any(k in labels for k in range(lo,hi+1)) for lo,hi in blocks):raise ValueError('Sementes sobrepostas à memória')
    report=collect(r['decks'],r['rivals'],g,policy,a.seed,a.cases,a.workers)
    report['gate']=fit_gate(report['rows'],report['reference_id'])
    with open(a.output,'w') as f:json.dump(report,f,ensure_ascii=False)
if __name__=='__main__':main()

"""Repeatable local throughput comparison using real deck lists and fixed seeds.
No learning or memory modifications; compare identical 64-game chunks at 1 vs N workers.
"""
import argparse,json
from pathlib import Path
from action_execution import Store,Execution,worker_context,BENCH_CHUNK,resources
from action_lab import read_memory,_compile
from training_center import signature,identity
from training_agent import Profile
from gameplay_catalog import evolution_line_map
from training_memory import read_json
from action_explore import fit_active


def measure(context,a,b,profile,model,*,games=256,seed=210000041,workers=2):
    if games<128 or games%64:raise ValueError('Use múltiplos de 64 (mínimo 128).')
    tasks=[dict(a=a,b=b,policy='learned',profile=profile,rival_profile=profile,model=model,seed=seed,offset=i,games=BENCH_CHUNK) for i in range(0,games,BENCH_CHUNK)]
    out=[];reference=None
    for n in (1,workers):
        store=Store();run=Execution(store,workers=n)
        try:
            rows=list(run.run('holdout',context,tasks));result=[x for r in rows for x in r['round_outcomes']]
            if any(r['failed'] or r['not_attempted'] for r in rows):raise RuntimeError('Benchmark incompleto; não comparar velocidade de execuções inválidas.')
            stats=run.stats();out.append(stats)
            if reference is None:reference=result
            elif reference!=result:raise AssertionError('Resultados divergentes entre processos')
        finally:run.close();store.delete()
    return dict(games_per_test=games,resources=resources(),identical_outcomes=True,runs=out,speedup=out[0]['slice_seconds']/max(.001,out[1]['slice_seconds']),note='Benchmark local de confirmação; inclui overhead de processos e gravação dos lotes, não inclui importação de memória nem ajuste do modelo.')

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--memory',required=True);ap.add_argument('--gameplay',required=True);ap.add_argument('--workers',type=int,default=2);ap.add_argument('--games',type=int,default=256);ap.add_argument('--left',type=int,default=0);ap.add_argument('--right',type=int,default=1);args=ap.parse_args()
    m=read_memory(read_json(Path(args.memory).read_bytes()));g=read_json(Path(args.gameplay).read_bytes());ds=[identity(m['decks'][i]) for i in (args.left,args.right)];a,b=map(signature,ds)
    if a==b:raise ValueError('Selecione decks distintos.')
    model=m.get('action_model') or fit_active([]);p=Profile(**m.get('action_model_profile',m['profile'])).export();c=worker_context(_compile(ds,g),evolution_line_map(g),dict(zip((a,b),ds)))
    print(json.dumps(measure(c,a,b,p,model,games=args.games,workers=args.workers),ensure_ascii=False,indent=2))
if __name__=='__main__':main()

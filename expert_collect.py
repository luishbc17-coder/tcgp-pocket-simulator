"""Collect verified counterfactuals on a fixed deck roster with independent seed blocks."""
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from itertools import repeat
from random import Random
from collections import Counter
from action_explore import collect_active,preference
from action_lab import compatible_buckets
from training_center import signature
from training_agent import Profile
from matchup_compatibility import load_compiled_deck
from battle_engine import validate_deck
from gameplay_catalog import evolution_line_map
from self_play import policy_id

_CTX=None
def _init(ctx):
    global _CTX
    _CTX=ctx

def _collect(row):
    a,b,start,i,kind=row
    compiled,zones,line,policy,profile=_CTX
    r=collect_active(compiled[a],compiled[b],zones[a],zones[b],line,start,i,profile,
                     kind_filter=kind,max_alternatives=2,repetitions=4,
                     pilot_entry=policy,review=False,resample=True)
    if r['status']=='error':
        return r['runs_attempted'],r['status'],[],r['error']
    out=[]
    for x in r['branches']:
        x.update(deck=a,rival=b,seed=start+i,profile=profile.export(),source='archetype_exploration')
        x['id']=sha256(repr((a,b,start+i,kind,x['ordinal'],x['alternative_index'],policy_id(policy),4)).encode()).hexdigest()
        if preference(x):out.append(x)
    return r['runs_attempted'],r['status'],out,None

def collect(memory,decks,rivals,gameplay,policy,*,seed,cases=192,workers=2,progress=None):
    if type(cases) is not int or cases<12 or cases>1024 or cases%4:
        raise ValueError('Casos por deck: múltiplo de quatro entre 12 e 1024')
    if not 1<=len(decks)<=10 or not 1<=len(rivals)<=10:
        raise ValueError('Escolha até dez decks e dez adversários')
    if type(seed) is not int or not 0<=seed<=2_000_000_000:raise ValueError('Semente inválida')
    from action_execution import resources
    if type(workers) is not int or not 1<=workers<=resources()['worker_cap']:
        raise ValueError('Processos acima do limite disponível')
    if len(decks)*cases*12>100_000:raise ValueError('Orçamento acima de 100 mil partidas')
    if len({signature(d) for d in decks})!=len(decks):raise ValueError('Listas repetidas no treino')
    if policy.get('planner') or policy.get('position') or policy.get('specialist'):
        raise ValueError('A coleta exige a Adaptativa congelada, sem planejamento adicional')
    ds={signature(d):d for d in decks+rivals}
    compiled={k:load_compiled_deck(d,gameplay) for k,d in ds.items()}
    zones={k:tuple(d['energy_types']) for k,d in ds.items()}
    for k in ds:validate_deck(compiled[k],zones[k])
    used=memory['used_seed_blocks'];blocks=[];tasks=[]
    existing_seeds={x.get('seed') for x in memory.get('action_labels',[])}
    for index,d in enumerate(decks):
        a=signature(d);start=seed+index*2000;last=start+cases-1
        if any(start<=hi and lo<=last for lo,hi in used+blocks) or any(i in existing_seeds for i in range(start,last+1)):
            raise ValueError('Sementes sobrepostas à memória')
        blocks.append([start,last])
        options=[signature(r) for r in rivals if signature(r)!=a]
        if not options:raise ValueError('Escolha pelo menos um adversário diferente')
        buckets=compatible_buckets(compiled[a])
        schedule=['energy','retreat']*3+[k for k in dict.fromkeys(buckets) if k not in ('energy','retreat')]
        order=[schedule[i%len(schedule)] for i in range(cases)]
        Random(start).shuffle(order)
        for i,kind in enumerate(order):tasks.append((a,options[(i//4)%len(options)],start,i,kind))
    ctx=(compiled,zones,evolution_line_map(gameplay),policy,Profile(**policy['profile']))
    labels=[];counts=Counter();runs=0;errors=[]
    def consume(results):
        nonlocal runs
        for i,(n,status,rows,error) in enumerate(results):
            runs+=n;counts[status]+=1;labels.extend(rows)
            if error and len(errors)<10:errors.append(error)
            if progress and (i%16==0 or i+1==len(tasks)):progress(i+1,len(tasks),runs,len(labels))
    if workers==1:
        _init(ctx);consume(map(_collect,tasks))
    else:
        with ProcessPoolExecutor(max_workers=workers,initializer=_init,initargs=(ctx,)) as ex:
            consume(ex.map(_collect,tasks,chunksize=4))
    return dict(labels=labels,blocks=blocks,decks=list(ds.values()),runs=runs,status=dict(counts),errors=errors)


def merge_collected(memory,report):
    """Append verified evidence and reserve its seeds, never change input."""
    from action_lab import MAX_LABELS,read_memory
    used=[list(b) for b in memory['used_seed_blocks']]
    for start,end in report['blocks']:
        if any(start<=hi and lo<=end for lo,hi in used):
            raise ValueError('Blocos da coleta sobrepõem a memória')
        used.append([start,end])
    labels={r['id']:r for r in memory.get('action_labels',[])}
    for r in report['labels']:
        if not preference(r) or not any(lo<=r['seed']<=hi for lo,hi in report['blocks']):
            raise ValueError('Evidência inválida na coleta')
        labels[r['id']]=r
    decks={signature(d):d for d in memory['decks']+report['decks']}
    return read_memory(dict(memory,used_seed_blocks=sorted(used),decks=list(decks.values()),
                            action_labels=list(labels.values())[-MAX_LABELS:]))


def main():
    import argparse,json
    from pathlib import Path
    from action_lab import read_memory
    from action_execution import resources
    from training_memory import read_json,compressed
    from deck_pilot import from_memory
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--memory',required=True)
    ap.add_argument('--gameplay',required=True)
    ap.add_argument('--roster',required=True,help='JSON com decks e rivals')
    ap.add_argument('--seed',required=True,type=int)
    ap.add_argument('--cases',type=int,default=192)
    ap.add_argument('--workers',type=int,default=min(2,resources()['worker_cap']))
    ap.add_argument('--output',required=True)
    args=ap.parse_args()
    if Path(args.output).exists():ap.error('Escolha um novo arquivo de saída.')
    mem=read_memory(read_json(Path(args.memory).read_bytes()))
    g=read_json(Path(args.gameplay).read_bytes())
    r=json.loads(Path(args.roster).read_text())
    report=collect(mem,r['decks'],r['rivals'],g,from_memory(mem),seed=args.seed,cases=args.cases,workers=args.workers,
                   progress=lambda done,total,runs,n:print(done,total,runs,n,flush=True))
    out=merge_collected(mem,report)
    path=Path(args.output)
    tmp=path.with_name(path.name+'.partial')
    tmp.write_bytes(compressed(out))
    tmp.replace(path)
    print(json.dumps({k:v for k,v in report.items() if k not in ('labels','decks')},ensure_ascii=False))

if __name__=='__main__':main()

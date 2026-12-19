"""Equal-budget ablation of package search and optional historical seeds.
Pass a local portfolio and catalog; no data is uploaded by this script.
"""
import argparse
import gzip
import json
from concurrent.futures import ProcessPoolExecutor
from deck_evolution import optimize_deck
from deck_lab import _indexes, _compiler, _compatible_reference, _screen
from gameplay_catalog import evolution_line_map
from evolution_statistics import compare
from deck_memory import read


def init(portfolio, catalog, archive):
    global decks, gameplay, history
    opener=gzip.open if portfolio.endswith('.gz') else open
    with opener(portfolio,'rt',encoding='utf-8') as f:decks=json.load(f)['decks']
    with open(catalog,encoding='utf-8') as f:gameplay=json.load(f)
    history=None
    if archive:
        with open(archive,'rb') as f:history=read(f.read())


def search(task):
    i,focus,arm,rivals,budget,seed=task
    d=decks[i];opt=dict(d,diagnosis={'focus_ids':[focus]})
    report=optimize_deck([opt],{focus:d['cards'][focus]},gameplay,gameplay,
        opponents=[decks[j] for j in rivals],priority=decks[rivals[0]]['name'],
        objective='competitive',budget=budget,seed=seed,package_search=arm in ('package','combined'),
        memory=history if arm in ('history','combined') else None)
    # Pick on internal validation only; external rivals/seeds are unobserved.
    picked=max((r for r in report['finalists'] if r['eligible']),key=lambda r:r['score'])
    return dict(deck=i,arm=arm,picked=picked['cards'],report=report)


def validate(task):
    i,focus,picks,rivals,games,seed=task
    catalog,raw=_indexes(gameplay,gameplay);get=_compiler(catalog,raw)
    line=evolution_line_map(list(raw.values()))
    opponents=[(decks[j]['name'],_compatible_reference(decks[j],get),tuple(decks[j]['energy_types'])) for j in rivals]
    if not all(r[1] for r in opponents):raise ValueError('Rival incompatível')
    zone=tuple(decks[i]['energy_types'])
    screens={k:_screen(c,zone,opponents,line,get,seed,games_per_rival=games,focus_ids=(focus,),paired=True)
             for k,c in [('reference',decks[i]['cards'])]+picks}
    if any(s is None for s in screens.values()):raise ValueError('Confirmação incompleta')
    return dict(deck=i,screens=screens,comparisons={k:compare(s,screens['control'],comparisons=max(1,len(picks))) for k,s in screens.items() if k!='control'})


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('portfolio','catalog','focus','train-rivals','test-rivals'):p.add_argument('--'+k,required=True)
    p.add_argument('--archive');p.add_argument('--budget',type=int,default=5000);p.add_argument('--games',type=int,default=256)
    p.add_argument('--seed',type=int,default=2300000000);p.add_argument('--workers',type=int,default=4)
    a=p.parse_args();focus=[(int(i),c) for i,c in (x.split(':',1) for x in a.focus.split(','))]
    train=list(map(int,a.train_rivals.split(',')));test=list(map(int,a.test_rivals.split(',')))
    if not 1<=len(train)<=3 or not 1<=len(test)<=3 or len(set(train+test))!=len(train+test) or set(i for i,_ in focus)&set(train+test) or len(set(i for i,_ in focus))!=len(focus) or not 2<=a.games<=1000 or a.games%2:
        raise ValueError('Listas, rivais distintos e partidas pares necessários')
    arms=['control','package']+(['history','combined'] if a.archive else [])
    by={}
    with ProcessPoolExecutor(max_workers=a.workers,initializer=init,initargs=(a.portfolio,a.catalog,a.archive)) as ex:
        tasks=[(i,c,arm,train,a.budget,a.seed+i*1000000) for x,(i,c) in enumerate(focus) for arm in arms]
        for r in ex.map(search,tasks):
            by[r['deck'],r['arm']]=r['picked'];print(json.dumps(dict(type='search',**r)),flush=True)
        tasks=[(i,c,[(arm,by[i,arm]) for arm in arms],test,a.games,a.seed+100000000+i*1000000) for x,(i,c) in enumerate(focus)]
        for r in ex.map(validate,tasks):print(json.dumps(dict(type='external',**r)),flush=True)
if __name__=='__main__':main()

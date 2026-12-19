"""Private target selection and paired full-game regression-veto experiments.

No benchmark results, deck memory or weights are embedded in this script.
Training intentionally enriches regressions and recovered wins; calibration
and holdout use fresh unselected seeds and balanced seats.
"""
import argparse,gzip,json
from random import Random
from concurrent.futures import ProcessPoolExecutor
from development_model import IntegratedPilot,integrated_policy
from regression_guard import KINDS,FEATURES,RegressionGuardPilot,guard_policy
from pilot_ablation import _state
from training_agent import Profile
from batch_runner import run_technical_batch
from action_learning import index_of,legal
from gameplay_catalog import evolution_line_map
from matchup_compatibility import load_compiled_deck
from self_play import policy_id
from evolution_statistics import paired_interval
import numpy as np


def read(p):
    with (gzip.open(p,'rt') if p.endswith('.gz') else open(p,encoding='utf8')) as f:return json.load(f)


def init(memory,catalog,artifact,model=None):
    global decks,zones,line,base,guard
    m=read(memory);g=read(catalog);a=read(artifact)
    decks=[load_compiled_deck(d,g) for d in m['decks']]
    zones=[tuple(d['energy_types']) for d in m['decks']]
    line=evolution_line_map(g)
    base=integrated_policy(a['planner_reference'],a['opening'],a.get('development') if (a.get('development') or {}).get('cutoff') is not None else None)
    guard=read(model)['guard'] if model else None
    if guard is not None:guard_policy(base,guard)


def run(i,j,seed,offset,n,factory):
    report=run_technical_batch(decks[i],decks[j],zones[i],zones[j],line_map=line,
        seed=seed,round_offset=offset,games=n,agent_mode='strategic',
        agent_factories=(factory,None),keep_replay=False,collect_details=False,
        collect_outcomes=True)
    if report['failed'] or report['completed']!=n:raise ValueError(report['errors'][:2])
    return report['round_outcomes'],report['pilot_counts']['left']


def collect(t):
    i,j,seed,offset,expected,stratum=t
    info={}
    def play(veto):
        class Probe(IntegratedPilot):
            def __init__(self,lin):
                super().__init__(lin,Profile(**base['profile']),base['model'],base['opening'],base.get('development'))
                self.seen=False
            def visit(self,kind,features,score,prefix):
                if self.seen:return True
                self.seen=True
                candidate=dict(kind=kind,features=[*features,score],prefix=prefix)
                if veto:
                    if candidate!=info:raise ValueError('Prefixo da intervenção divergiu')
                    verified.append(True)
                    return False
                info.update(candidate)
                return True
            def _allow_opening_change(self,hand,roster,zone,first,prior,alt,score,features):
                if self.seen:return True
                return self.visit('opening',features,score,(tuple(hand),tuple(roster),tuple(zone),first,prior,alt))
            def _allow_development_change(self,b,p,prior,alt,score,features):
                if self.seen:return True
                if not legal(b,p,'energy',prior) or not legal(b,p,'energy',alt):raise ValueError('Energia ilegal na intervenção')
                return self.visit('development',features,score,(_state(b),index_of(p,prior),index_of(p,alt)))
        return run(i,j,seed,offset,1,Probe)[0][0]
    verified=[]
    baseline=play(False)
    if expected is not None and baseline!=expected:
        raise ValueError(f'Replay da Integrada divergiu em {i}/{j}/{seed+offset}: {baseline} vs {expected}')
    row=dict(deck=i,rival=j,seed=seed,offset=offset,stratum=stratum,reference=baseline,games=1)
    if info:
        result=play(True)
        if not verified:raise ValueError('Intervenção não alcançada')
        row.update(kind=info['kind'],features=info['features'],alternative=result,games=2,verified=True)
    return row


def make_training(benchmark):
    raw=read(benchmark)['raw'];by={}
    for r in raw:
        if r['policy'] in ('old','strict'):by.setdefault((r['deck'],r['rival'],r['seed']),{})[r['policy']]=r['results']
    groups={k:[] for k in ('regression','recovered','stable_win','stable_nonwin')}
    for (i,j,seed),r in sorted(by.items()):
        for ix,(a,b) in enumerate(zip(r['old'],r['strict'])):
            k='regression' if a=='left' and b!='left' else 'recovered' if a!='left' and b=='left' else 'stable_win' if a=='left' else 'stable_nonwin'
            groups[k].append((i,j,seed,ix,b,k))
    # Keep all regressions. Equal-sized control samples preserve exposure to
    # both types of non-regressions; these are not population estimates.
    rng=Random(101010);n=len(groups['regression'])
    return [t for k,v in groups.items() for t in (v if k=='regression' else rng.sample(v,min(n,len(v))))]


def fresh(seed,n):
    return [(i,j,seed+10000*i+1000*j,ix,None,'fresh') for i in range(42) for j in range(5) if i!=j for ix in range(n)]


def fit(train,cal,reference_id):
    heads={}
    for k in KINDS:
        t=[r for r in train if r.get('kind')==k and r.get('verified')]
        c=[r for r in cal if r.get('kind')==k and r.get('verified')]
        delta=lambda r:int(r['alternative']=='left')-int(r['reference']=='left')
        w=np.zeros(len(FEATURES[k]))
        table=[];screen=None;approved=None
        if len(t)>=30 and sum(delta(r)!=0 for r in t)>=8:
            x=np.asarray([r['features'] for r in t]);y=np.asarray([delta(r) for r in t])
            w=np.linalg.solve(x.T@x+np.eye(len(FEATURES[k]))*24,x.T@y)
            cuts=sorted({.001,*[max(.001,float(q)) for q in np.quantile(x@w,[.5,.65,.8,.9,.95])]})
            for cutoff in cuts:
                chosen=[r for r in c if np.dot(w,r['features'])>=cutoff]
                up=sum(delta(r)>0 for r in chosen);down=sum(delta(r)<0 for r in chosen)
                lo,hi=paired_interval(up,down,len(cal),comparisons=12)
                table.append(dict(cutoff=cutoff,n=len(chosen),up=up,down=down,lower=lo,upper=hi))
            promising=[r for r in table if r['n']>=20 and r['up']>r['down'] and r['up']+r['down']>=8]
            screen=max(promising,key=lambda r:(r['up']-r['down'],r['lower'])) if promising else None
            approved=max((r for r in promising if r['lower']>0),key=lambda r:r['lower'],default=None)
        heads[k]=dict(weights=w.tolist(),cutoff=approved['cutoff'] if approved else None,exploratory_cutoff=screen['cutoff'] if screen else None,
                     train=len(t),calibration=len(c),table=table)
    return dict(schema=1,reference_id=reference_id,features={k:list(v) for k,v in FEATURES.items()},heads=heads)


def evaluate(t):
    i,j,seed,n=t
    def ref(lin):return IntegratedPilot(lin,Profile(**base['profile']),base['model'],base['opening'],base.get('development'))
    def cand(lin):return RegressionGuardPilot(lin,base,guard)
    a,_=run(i,j,seed,0,n,ref);b,c=run(i,j,seed,0,n,cand)
    return dict(deck=i,rival=j,seed=seed,games=2*n,reference=a,candidate=b,counts=c)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('mode',choices=['train','calibrate','fit','test'])
    for k in ('memory','catalog','artifact','benchmark','train','calibration','model'):p.add_argument('--'+k)
    p.add_argument('--seed',type=int,default=None);p.add_argument('--n',type=int,default=8);p.add_argument('--workers',type=int,default=6)
    a=p.parse_args()
    if a.seed is None:a.seed=2800000000 if a.mode=='test' else 2700000000
    if not 1<=a.n<=1000 or not 1<=a.workers<=16 or a.seed<0: p.error('n deve estar entre 1 e 1000; workers entre 1 e 16; seed não negativa')
    if a.mode=='fit':
        init(a.memory,a.catalog,a.artifact)
        t=[json.loads(x) for x in open(a.train)];c=[json.loads(x) for x in open(a.calibration)]
        ts={r['seed']+r['offset'] for r in t};cs={r['seed']+r['offset'] for r in c}
        if len(ts)!=len(t) or len(cs)!=len(c) or ts&cs:raise ValueError('Sementes repetidas entre ou dentro dos conjuntos')
        print(json.dumps(dict(guard=fit(t,c,policy_id(base)))))
        return
    if a.mode=='train':tasks=make_training(a.benchmark)
    elif a.mode=='calibrate':tasks=fresh(a.seed,a.n)
    else:tasks=[(i,j,a.seed+10000*i+1000*j,a.n) for i in range(42) for j in range(5) if i!=j]
    with ProcessPoolExecutor(max_workers=a.workers,initializer=init,initargs=(a.memory,a.catalog,a.artifact,a.model)) as ex:
        for r in ex.map(evaluate if a.mode=='test' else collect,tasks,chunksize=1):print(json.dumps(r,ensure_ascii=False),flush=True)
if __name__=='__main__':main()

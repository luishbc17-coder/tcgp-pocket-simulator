"""Counterfactual single-action recovery, with a two-own-turn auxiliary target.
Training uses enriched historic cases. Calibration and evaluation use fresh
unselected seeds; no calibration or evaluation observations enter fitting.
"""
import argparse,json
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import regression_experiment as common
from development_model import IntegratedPilot
from strategic_recovery import FEATURES,proposals,StrategicRecoveryPilot,recovery_policy
from training_agent import Profile
from pilot_ablation import _state
from turn_combo import _apply
from monte_carlo import _value
from position_value import FEATURES as VALUE_FEATURES
from evolution_statistics import paired_interval
from self_play import policy_id


def init(memory,catalog,artifact,value_artifact,model=None):
    global weights,model_data
    common.init(memory,catalog,artifact)
    weights=common.read(value_artifact)['belief']['weights']
    if len(weights)!=len(VALUE_FEATURES) or not np.isfinite(weights).all():raise ValueError('Diagnóstico de posição incompatível')
    model_data=common.read(model)['recovery'] if model else None
    if model_data is not None:recovery_policy(common.base,model_data)


def collect(t):
    i,j,seed,offset,expected,stratum=t
    info={}
    def play(branch=None):
        check=[];position=[]
        class Probe(IntegratedPilot):
            def __init__(self,lin):
                b=common.base
                super().__init__(lin,Profile(**b['profile']),b['model'],b['opening'],b.get('development'))
                self.seen=False
            def _after_setup(self,b):
                if not self.seen:
                    opts=proposals(self,b)
                    if opts:
                        self.seen=True
                        state=_state(b)
                        if branch is None:
                            info.update(opts=opts,state=state,turn=b.turn,side=b.current)
                        else:
                            if state!=info['state'] or opts!=info['opts']:raise ValueError('Prefixo de recuperação divergiu')
                            check.append(True)
                            _apply(b,(opts[branch].action,))
                            if b.finished:
                                if b._in_turn:b.end_turn()
                                return
                return super()._after_setup(b)
            def play_turn(self,b):
                result=super().play_turn(b)
                # At the end of the second own turn, or at terminal state.
                # Position uses visible/own information only; full actual future
                # is a training label, never an inference feature.
                if self.seen and not position and (b.finished or b.turn>=info['turn']+3):
                    position.append(_value(b,info['side'],weights))
                return result
        result=common.run(i,j,seed,offset,1,Probe)[0][0]
        if branch is not None and not check:raise ValueError('Intervenção não alcançada')
        v=position[0] if position else (1. if result=='left' else .5 if result=='draw' else 0.)
        return result,v
    ref,v=play()
    if expected is not None and ref!=expected:raise ValueError(f'Replay histórico divergiu: {i}/{j}/{seed+offset} {ref}/{expected}')
    row=dict(deck=i,rival=j,seed=seed,offset=offset,stratum=stratum,reference=ref,games=1)
    if info:
        row.update(turn=info['turn'],value=v,alternatives=[])
        for ix,opt in enumerate(info['opts']):
            alt,z=play(ix)
            row['alternatives'].append(dict(intent=opt.intent,action=list(opt.action),features=list(opt.features),outcome=alt,value=z,delta=int(alt=='left')-int(ref=='left'),value_delta=z-v))
            row['games']+=1
        row['verified']=True
    return row


def fit(train,cal,ref_id):
    t=[r for r in train if r.get('verified')];c=[r for r in cal if r.get('verified')]
    xs=[];ys=[];qs=[]
    for r in t:
        for a in r['alternatives']:
            xs.append(a['features']);ys.append(.8*a['delta']+.2*a['value_delta']);qs.append(1/len(r['alternatives']))
    w=np.zeros(len(FEATURES))
    if len(t)>=100:
        x=np.asarray(xs);y=np.asarray(ys);q=np.asarray(qs)
        w=np.linalg.solve(x.T@(x*q[:,None])+np.eye(len(FEATURES))*24,x.T@(q*y))
    def best(row):
        a=max(row['alternatives'],key=lambda r:np.dot(w,r['features']))
        return float(np.dot(w,a['features'])),a['delta']
    train_scores=[best(r)[0] for r in t];pairs=[best(r) for r in c]
    cuts=sorted({.001,*[max(.001,float(x)) for x in np.quantile(train_scores,[.4,.55,.7,.8,.9,.95])]}) if train_scores else [.001]
    table=[]
    for cut in cuts:
        use=[d for s,d in pairs if s>=cut];up=use.count(1);down=use.count(-1);lo,hi=paired_interval(up,down,len(cal),comparisons=len(cuts))
        table.append(dict(cutoff=cut,n=len(use),up=up,down=down,lower=lo,upper=hi))
    feasible=[r for r in table if r['n']>=30 and r['up']+r['down']>=10 and r['up']>r['down']]
    screen=max(feasible,key=lambda r:(r['up']-r['down'],r['lower']),default=None)
    approved=max((r for r in feasible if r['lower']>0),key=lambda r:r['lower'],default=None)
    return dict(schema=1,reference_id=ref_id,features=list(FEATURES),weights=w.tolist(),cutoff=approved['cutoff'] if approved else None,
                exploratory_cutoff=screen['cutoff'] if screen else None,train=len(t),calibration=len(c),table=table)


def evaluate(t):
    i,j,seed,n=t;b=common.base
    def ref(lin):return IntegratedPilot(lin,Profile(**b['profile']),b['model'],b['opening'],b.get('development'))
    def cand(lin):return StrategicRecoveryPilot(lin,b,model_data)
    a,_=common.run(i,j,seed,0,n,ref);z,c=common.run(i,j,seed,0,n,cand)
    return dict(deck=i,rival=j,seed=seed,games=2*n,reference=a,candidate=z,counts=c)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('mode',choices=['train','calibrate','fit','test'])
    for k in ('memory','catalog','artifact','value-artifact','benchmark','train','calibration','model'):p.add_argument('--'+k)
    p.add_argument('--seed',type=int);p.add_argument('--n',type=int,default=8);p.add_argument('--workers',type=int,default=8)
    a=p.parse_args()
    if a.seed is None:a.seed=3000000000 if a.mode=='test' else 2900000000
    if not 1<=a.n<=1000 or not 1<=a.workers<=16 or a.seed<0:p.error('n/workers/seed inválido')
    args=(a.memory,a.catalog,a.artifact,a.value_artifact,a.model)
    if a.mode=='fit':
        init(*args);t=[json.loads(x) for x in open(a.train)];c=[json.loads(x) for x in open(a.calibration)]
        ts={r['seed']+r['offset'] for r in t};cs={r['seed']+r['offset'] for r in c}
        if len(ts)!=len(t) or len(cs)!=len(c) or ts&cs:raise ValueError('Sementes repetidas')
        print(json.dumps(dict(recovery=fit(t,c,policy_id(common.base)))));return
    if a.mode=='train':tasks=common.make_training(a.benchmark)
    elif a.mode=='calibrate':tasks=common.fresh(a.seed,a.n)
    else:tasks=[(i,j,a.seed+10000*i+1000*j,a.n) for i in range(42) for j in range(5) if i!=j]
    with ProcessPoolExecutor(max_workers=a.workers,initializer=init,initargs=args) as ex:
        for row in ex.map(evaluate if a.mode=='test' else collect,tasks,chunksize=1):print(json.dumps(row,ensure_ascii=False),flush=True)

if __name__=='__main__':main()

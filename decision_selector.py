"""Experimental one-change selector. Fit on cycle 4 and evaluate on fresh seeds."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import board_features as board_obs
import decision_events as events

KINDS = ('retreat','evolution','candy','attack')
BASE = 3300000000
ROUNDS = 8
REFERENCE = 'a89c42491355416c'

def features(e):
    own, foe = e['own'], e['opponent']
    focus = own[e['before']] if e['kind'] != 'attack' else own[0]
    def stats(m):
        return [m[0]/100, board_obs.energy_scale(m[1]), m[2]/2]
    return [int(e['kind']==k) for k in KINDS] + [
        board_obs.turn_scale(e['turn']), *e['points'],len(own),len(foe),int(e['before']==0),
        *stats(own[0]), *stats(foe[0]), *stats(focus),
        sum(m[1] for m in own[1:])/4, sum(m[1] for m in foe[1:])/4]

def fit(data):
    if data['reference_id'] != REFERENCE:
        raise ValueError('Wrong baseline')
    seen=set()
    x,y=[],[]
    for row in data['rows']:
        seed=row['seed']+row['offset']
        if seed in seen or seed>=BASE:
            raise ValueError('Duplicate or overlapping seed')
        seen.add(seed)
        for a in row['branches']:
            delta=int(a['outcome']=='left')-int(row['reference']=='left')
            if not a['verified'] or delta!=a['delta'] or a['kind'] not in KINDS:
                raise ValueError('Unverified training observation')
            x.append(features(a))
            y.append(delta)
    # Regularized multinomial logistic regression with unchanged as base class.
    x=np.asarray(x,float)
    mu=x.mean(0)
    scale=np.maximum(x.std(0),.1)
    z=np.column_stack([np.ones(len(x)),(x-mu)/scale])
    target=np.column_stack([np.array(y)==1,np.array(y)==-1]).astype(float)
    w=np.zeros((2,z.shape[1]))
    reg=np.diag([0.0]+[10.]*(z.shape[1]-1))
    for _ in range(60):
        logits=np.column_stack([z@w.T,np.zeros(len(x))])
        exp=np.exp(logits-logits.max(1,keepdims=True))
        p=(exp/exp.sum(1,keepdims=True))[:,:2]
        grad=(p-target).T@z+w@reg
        h=np.block([[z.T@((p[:,i]*((i==j)-p[:,j]))[:,None]*z)
                     +(reg if i==j else 0) for j in range(2)] for i in range(2)])
        step=np.linalg.solve(h,grad.ravel()).reshape(w.shape)
        w-=step
        if abs(step).max()<1e-8:
            break
    else:
        raise ValueError('Fit did not converge')
    return dict(mean=mu.tolist(),scale=scale.tolist(),weights=w.tolist(),
                samples=len(x),cases=len(seen),reference=REFERENCE,seed=BASE,rounds=ROUNDS,
                rule='first event with gain logit above loss logit')

def select(e):
    return float(coef@features(e)+intercept)>0

def setup(memory,catalog,artifact,model):
    global coef,intercept
    events.init(memory,catalog,artifact)
    gain,loss=np.array(model['weights'])
    coef=(gain-loss)[1:]/model['scale']
    intercept=gain[0]-loss[0]-coef@model['mean']

def evaluate(task):
    return events.collect(task,select)

def tasks():
    return [(i,j,BASE+10000*i+1000*j,r) for i in range(42)
            for j in range(5) if i!=j for r in range(ROUNDS)]

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for k in ['training','memory','catalog','artifact','output']:
        parser.add_argument('--'+k,required=True)
    parser.add_argument('--workers',type=int,default=4)
    a=parser.parse_args()
    raw=Path(a.training).read_bytes()
    model=fit(json.loads(gzip.decompress(raw)))
    model['training_sha256']=hashlib.sha256(raw).hexdigest()
    frozen=json.dumps(model,sort_keys=True,allow_nan=False).encode()
    digest=hashlib.sha256(frozen).hexdigest()
    print('Frozen',digest,model['samples'],flush=True)
    with ProcessPoolExecutor(a.workers,initializer=setup,
         initargs=(a.memory,a.catalog,a.artifact,json.loads(frozen))) as pool:
        rows=list(pool.map(evaluate,tasks(),chunksize=4))
    if any(len(r['changes'])>1 or (not r['changes'] and r['candidate']!=r['reference']) for r in rows):
        raise ValueError('Parity or intervention count failed')
    result=dict(model=model,model_sha256=digest,rows=rows)
    Path(a.output).write_bytes(gzip.compress(json.dumps(result,allow_nan=False).encode(),mtime=0))

if __name__=='__main__':
    main()

"""Diagnostic position estimator. No hidden cards, card IDs, or action labels."""
from collections import Counter
import numpy as np

FEATURES = ('bias','turn','own_points','opponent_points','hand','energy_available',
            'supporter_available','retreat_available') + tuple(
    side+'_'+key for side in ('own','opponent')
    for key in ('hp','energy','status','stakes','bench','bench_hp','bench_energy'))


def features(s):
    row=[1,s['turn']/10,s['own_points']/3,s['opponent_points']/3,len(s['hand'])/5,
         not s['energy_used'],not s['supporter_used'],not s['retreated']]
    for side in ('own','opponent'):
        active,*bench=s[side]
        row.extend([active['hp']/150,len(active['energy'])/3,bool(active['status']),
                    active['points']/3,len(bench)/3,sum(b['hp'] for b in bench)/400,
                    sum(len(b['energy']) for b in bench)/5])
    return row


def predict(x,w):
    return 1/(1+np.exp(-np.clip(np.einsum('ij,j->i',x,w),-30,30)))


def fit(x,y,q):
    w=np.zeros(x.shape[1])
    q=q/q.sum()
    for _ in range(100):
        grad=np.einsum('ij,i->j',x,q*(y-predict(x,w)))
        grad[1:]-=.003*w[1:]
        w+=1.5*grad
    return w


def evaluate(records):
    rows=[];games=[];targets=[];names={}
    for r in records:
        try:
            key=r['deck'],r['rival'],r['seed']
            if not all(isinstance(v,str) and v for v in key[:2]) or type(key[2]) is not int:
                continue
            if r['outcome'] not in ('left','right','draw'):continue
            row=features(r['state'])
            if not all(-10<=v<=10 for v in row):continue
        except (KeyError,TypeError,ValueError,OverflowError):
            continue
        rows.append(row);games.append(key);targets.append(float(r['outcome']=='left'))
        for d in key[:2]:names.setdefault(d,len(names))
    freq=Counter(games)
    if len(freq)<60:raise ValueError('São necessárias pelo menos 60 partidas com posições válidas.')
    x=np.asarray(rows,float);y=np.asarray(targets)
    q=np.array([1/freq[k] for k in games])
    a,b=np.array([(names[u],names[v]) for u,v,_ in games]).T
    seeds=np.array([k[2] for k in games])
    folds=[];loss=base=total=0.
    for deck in sorted({k[0] for k in games}):
        test=a==names[deck]
        train=(~test)&(b!=names[deck])&~np.isin(seeds,seeds[test])
        if q[train].sum()<30 or q[test].sum()<5:continue
        w=fit(x[train],y[train],q[train])
        p=predict(x[test],w)
        constant=np.average(y[train],weights=q[train])
        n=q[test].sum()
        l=np.sum(q[test]*(p-y[test])**2)
        c=np.sum(q[test]*(constant-y[test])**2)
        folds.append(dict(deck=deck,games=round(n),brier=l/n,baseline=c/n))
        loss+=l;base+=c;total+=n
    if not folds:raise ValueError('Faltam confrontos independentes para validar por deck.')
    return dict(schema=1,features=list(FEATURES),weights=fit(x,y,q).tolist(),
                positions=len(rows),excluded=len(records)-len(rows),games=len(freq),
                evaluated_games=round(total),brier=float(loss/total),baseline=float(base/total),
                folds=folds,target='left_win',diagnostic_only=True)

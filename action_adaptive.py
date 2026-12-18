"""Cross-deck model selection and score calibration for verified action pairs.
No outcome, card ID, seed or hidden information is a prediction feature.
Odd feature map: reversing a pair reverses its score. Experimental; OOF
selection/calibration is not independent proof of strength in full games.
"""
import math
from collections import defaultdict
import numpy as np
from action_learning import N,FEATURES,MIN_LABELS,validate_model

# Small, fixed interaction map. No data-dependent feature hunting.
PAIRS=((0,1),(0,4),(0,8),(1,8),(2,11),(3,8),(4,8),(4,9),(5,8),(7,8),(9,10),(10,11),(12,18),(15,19),(16,20),(17,21),(20,22),(21,23))
VARIANTS=('linear_equal','linear_delta','linear_reliability','nonlinear_equal','nonlinear_reliability')

def basis(x,nonlinear):
    x=np.asarray(x,dtype=float)
    if not nonlinear:return x
    return np.concatenate([x,x*np.abs(x),np.stack([x[...,i]*np.abs(x[...,j]) for i,j in PAIRS],axis=-1)],axis=-1)

def score(head,delta):
    # Fast scalar inference: no NumPy allocation per game decision.
    a=head['adaptive'];w=a['weights'];z=sum(x*y for x,y in zip(w,delta))
    if a['variant'].startswith('nonlinear'):
        z+=sum(w[N+i]*x*abs(x) for i,x in enumerate(delta))
        z+=sum(w[2*N+k]*delta[i]*abs(delta[j]) for k,(i,j) in enumerate(PAIRS))
    return z

def _rows(labels,kind):
    from action_explore import preference
    groups=defaultdict(list);seen=set()
    for x in labels:
        if x.get('decision')!=kind:continue
        p=preference(x)
        if not p:continue
        key=(x.get('deck'),x.get('rival'),x.get('seed'))
        sub=(key,tuple(x['feature_difference']),str(x.get('alternative_index')))
        if sub in seen:continue
        seen.add(sub);v,d=p;n=len(x.get('continuations',[None]))
        groups[key].append((v,d,n))
    return groups

def _fit(groups,variant):
    non=variant.startswith('nonlinear');size=N*2+len(PAIRS) if non else N
    if not groups:return np.zeros(size)
    data=[];weight=[]
    for g in groups.values():
        for v,d,n in g:
            c=1. if variant.endswith('equal') else d*n/(n+2) if variant.endswith('reliability') else d
            data.append(v);weight.append(c/len(g))
    X=basis(data,non);q=np.asarray(weight);q=q/max(q.sum(),1e-12)
    w=np.zeros(size);reg=np.full(size,.12);reg[N:]=.32
    # Fixed learning schedule, L2 shrinkage, normalized total weights.
    for _ in range(100):
        s=np.einsum('ij,j->i',X,w);err=q/(1+np.exp(np.clip(s,-40,40)))
        grad=np.einsum('ij,i->j',X,err)-reg*w
        w=np.clip(w+.5*grad,-10,10)
    return w

def _lower(k,n):
    if not n:return 0.
    p=k/n;z=1.96;d=1+z*z/n
    return (p+z*z/(2*n)-z*math.sqrt(p*(1-p)/n+z*z/(4*n*n)))/d

def _calibrate(scores):
    # One strongest prediction per source game, to avoid counting correlated
    # alternatives as independent votes. Threshold selection remains exploratory.
    if not scores:return [],None
    ss=np.asarray(scores);absolute=np.abs(ss)
    cuts=sorted({float(x) for x in np.quantile(absolute,[.25,.5,.65,.75,.85,.9,.95]) if x>1e-8})
    table=[]
    for c in cuts:
        a=ss[absolute>=c];n=len(a);k=int((a>0).sum());lo=_lower(k,n)
        table.append(dict(cutoff=c,games=n,accuracy=k/n if n else None,lower=lo))
    ok=[r for r in table if r['games']>=25 and r['accuracy']>=.65 and r['lower']>.50]
    return table,max(ok,key=lambda r:(r['games']*(2*r['lower']-1),r['lower'])) if ok else None

def fit_adaptive(labels,*,directed=True):
    from action_explore import KINDS,TRAINER_FEATURES
    from action_tactics import TACTIC_FEATURES
    heads={}
    for k in KINDS if directed else KINDS[:3]:
        from learning_cycle import partition
        all_games=_rows(labels,k)
        gs,reserve=partition(all_games)
        candidates=[]
        for variant in VARIANTS:
            preds=[];folds=[];non=variant.startswith('nonlinear')
            for d in sorted({key[0] for key in gs},key=str):
                train={key:g for key,g in gs.items() if d not in key[:2]};test={key:g for key,g in gs.items() if key[0]==d}
                if len(train)<MIN_LABELS or not test:continue
                fw=_fit(train,variant);ss=[];all_s=[]
                for g in test.values():
                    scores=np.einsum('ij,j->i',basis([v for v,_,_ in g],non),fw).tolist()
                    all_s.extend(scores);ss.append(max(scores,key=abs))
                preds.extend(ss);folds.append(dict(deck=d,train_games=len(train),test_games=len(test),pairs=len(all_s),accuracy=sum(x>0 for x in all_s)/len(all_s)))
            table,accepted=_calibrate(preds)
            candidates.append(dict(variant=variant,calibration=table,selected=accepted,deck_cv=folds,cv_games=len(preds),cv_accuracy=sum(x>0 for x in preds)/len(preds) if preds else None))
        eligible=[x for x in candidates if x['selected']]
        best=max(eligible,key=lambda x:(x['selected']['games']*(2*x['selected']['lower']-1),x['selected']['lower'])) if eligible else candidates[0]
        w=_fit(gs,best['variant']);rows=[v for g in gs.values() for v,_,_ in g]
        scores=np.einsum('ij,j->i',basis(rows,best['variant'].startswith('nonlinear')),w) if rows else []
        # Freeze the selected weights before estimating an intervention cutoff.
        independent=[]
        for g in reserve.values():
            values=basis([v for v,_,_ in g],best['variant'].startswith('nonlinear')) @ w
            independent.append(float(max(values,key=abs)))
        calibration,chosen=_calibrate(independent)
        if not eligible:
            chosen=None
        heads[k]=dict(n=len(gs),pairs=len(rows),reserved_games=len(reserve),weights=w[:N].tolist(),threshold=.65 if chosen else .85,training_preference_accuracy=float(np.mean(np.asarray(scores)>0)) if rows else None,deck_cv=best['deck_cv'],calibration_supported=bool(chosen),calibration=calibration,adaptive=dict(variant=best['variant'],weights=w.tolist(),cutoff=chosen['cutoff'] if chosen else None,selected=chosen,candidates=candidates))
    return validate_model(dict(schema=1,features=list(FEATURES),trainer_features=list(TRAINER_FEATURES),heads=heads,threshold=.65,minimum_labels=MIN_LABELS,active_exploration=True,adaptive_schema=1,**({'tactic_features':list(TACTIC_FEATURES)} if directed else {})))

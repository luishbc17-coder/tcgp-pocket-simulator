"""Targeted discovery of general energy decisions, using a frozen prior model.

Selection is made before outcomes. Exploration uses safe alternatives and
weights promising decisions more heavily, while retaining diversity. Context
interactions model the value of a decision under pressure. Holdout decks and
seeds are disjoint from both earlier experiments and targeted training.
"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import gzip
from hashlib import sha256
import json
from math import isfinite
import multiprocessing as mp
from pathlib import Path

import numpy as np

from action_learning import legal
from batch_runner import run_technical_batch
from champion_decisions import audit_match, _context
import champion_energy as previous
import champion_runtime as champion
from evolution_statistics import paired_interval

TRAIN = ((0, 3, 5, 7, 9, 14, 22, 28, 12, 20, 30, 38), (1, 2, 16), 7380000000)
HOLDOUT = ((6, 10, 17, 23, 29, 37), (8, 19, 34), 7390000000)
BASE_FEATURES = previous.FEATURES
INTERACTIONS = (('active','pressure'), ('hp_fraction','pressure'),
                ('target_attached_energy','pressure'), ('next_value','pressure'),
                ('active','early'), ('target_stage','early'),
                ('target_attack_cost','early'), ('next_value','early'),
                ('energy','behind'), ('hp_fraction','behind'),
                ('active','behind'), ('damage','behind'))
FEATURES = BASE_FEATURES + tuple(f'{a}:{b}' for a,b in INTERACTIONS)
CUTOFF = previous.CUTOFF
RIDGE = 12.0
PRIOR = None
MODEL = None


def score(prior, other, model):
    return float(np.dot(model['weights'], previous.difference(prior, other)))


def exploration(kind, index, features, rng, model):
    """Weighted, outcome-blind exploration; never discard the guard."""
    if kind != 'energy':
        return None
    prior = features[index]
    candidates = [(i,score(prior,x,model)) for i,x in enumerate(features)
                  if i!=index and previous.guard(prior,x)]
    if not candidates:
        return None
    # Keep one quarter of proposals broad to avoid learning only the old
    # model's preferences. The rest concentrate on the best safe alternative.
    if rng.random()<.25:
        i,value=rng.choice(candidates)
    else:
        i,value=max(candidates,key=lambda item:(item[1],-item[0]))
    # Weighted reservoir across turns: promising, uncertain allocations get
    # more replays, while every guarded alternative retains nonzero support.
    weight=1.0+7.0*max(0.,min(1.,(value+.02)/.10))
    return i,weight


def design(prior, alternative, context):
    d=previous.difference(prior,alternative)
    active=context['own_active']
    pressure=1.-max(0.,min(1.,active['hp_fraction']))
    early=max(0.,1.-min(1.,context['turn']/12))
    behind=float(context['own_points']<context['rival_points'])
    c=dict(pressure=pressure,early=early,behind=behind)
    ix={name:i for i,name in enumerate(BASE_FEATURES)}
    x=np.concatenate((d,[d[ix[a]]*c[b] for a,b in INTERACTIONS]))
    if not np.all(np.isfinite(x)):
        raise ValueError('Nonfinite contextual features')
    return x


def fit(rows, allowed, prior):
    """Shrink the contextual model toward the earlier, verified training fit."""
    previous.validate(prior)
    seen=set()
    x,y=[],[]
    for r in rows:
        k=r['seed']+r['offset']
        if k in seen or k not in allowed or r['policy_id']!=champion.ID or len(r['branches'])>1:
            raise ValueError('Unexpected training observation')
        seen.add(k)
        for b in r['branches']:
            if (b['kind']!='energy' or not b['verified'] or
                b['delta']!=int(b['outcome']=='left')-int(r['reference']=='left')):
                raise ValueError('Invalid training label')
            if previous.guard(b['prior'],b['alternative']):
                x.append(design(b['prior'],b['alternative'],b['context']))
                y.append(b['delta'])
    if seen!=allowed or len(y)<100:
        raise ValueError('Incomplete training data')
    x,y=np.asarray(x),np.asarray(y)
    center=np.asarray(prior['weights']+[0.]*len(INTERACTIONS))
    w=np.linalg.solve(x.T@x+RIDGE*np.eye(len(FEATURES)),x.T@y+RIDGE*center)
    model=dict(schema=1,policy_id=champion.ID,features=list(FEATURES),
               cutoff=CUTOFF,ridge=RIDGE,weights=w.tolist(),samples=len(y),labels=dict(Counter(map(int,y))))
    validate(model)
    return model


def validate(model):
    if (model.get('schema')!=1 or model.get('policy_id')!=champion.ID or
        model.get('features')!=list(FEATURES) or model.get('cutoff')!=CUTOFF or model.get('ridge')!=RIDGE or
        not isinstance(model.get('weights'),list) or len(model['weights'])!=len(FEATURES) or
        any(type(w) not in (int,float) or not isfinite(w) or abs(w)>5 for w in model['weights'])):
        raise ValueError('Incompatible targeted model')


def select(prior, alternatives, context, model):
    ranked=[(float(np.dot(model['weights'],design(prior,x,context))),i)
            for i,x in enumerate(alternatives) if previous.guard(prior,x)]
    best=max(ranked,key=lambda z:(z[0],-z[1]),default=None)
    return best[1] if best and best[0]>=model['cutoff'] else None


def factory(model,events):
    validate(model)
    def create(line):
        base=type(champion.factory(line))
        class Candidate(base):
            changed=False
            def _coordinate_action(self,b,kind,proposed):
                prior=super()._coordinate_action(b,kind,proposed)
                if kind!='energy' or prior is None or self.changed or b.finished:
                    return prior
                p=b.players[b.current]
                options=[m for m in p.all_in_play() if legal(b,p,'energy',m)]
                if not any(m is prior for m in options) or len(options)<2 or not b.players[1-b.current].active:
                    return prior
                alternatives=[m for m in options if m is not prior]
                v=previous.features(self,b,p,[prior,*alternatives])
                context=_context(b)
                j=select(v[0],v[1:],context,model)
                if j is not None:
                    self.changed=True
                    events.append(dict(context=context,prior=v[0],alternative=v[j+1]))
                    return alternatives[j]
                return prior
        return Candidate(line)
    return create


def collect(task):
    import reply_search as rs
    i,j,seed,offset=task
    row=audit_match(rs.common.decks[i],rs.common.decks[j],rs.common.zones[i],rs.common.zones[j],
                    rs.common.line,seed,offset,families=('energy',),
                    energy_features=previous.features,
                    selector=lambda kind,index,features,rng: exploration(kind,index,features,rng,PRIOR))
    return dict(row,player=i,rival=j)


def evaluate(task):
    import reply_search as rs
    i,j,seed,offset=task
    old_events,new_events=[],[]
    def run(f,pid):
        r=run_technical_batch(rs.common.decks[i],rs.common.decks[j],rs.common.zones[i],rs.common.zones[j],
                              line_map=rs.common.line,games=1,seed=seed,round_offset=offset,
                              keep_replay=False,collect_details=False,collect_outcomes=True,
                              agent_modes=('strategic','strategic'),agent_factories=(f,None),policy_ids=(pid,'strategic'))
        if r['completed']!=1 or r['failed'] or r['not_attempted']:
            raise ValueError('Incomplete validation case')
        return (r['round_outcomes'][0],r['checked_actions'],r['total_half_turns'])
    ref=run(champion.factory,champion.ID)
    old=run(previous.candidate_factory(PRIOR,old_events),'energy-v1:'+champion.ID)
    new=run(factory(MODEL,new_events),'energy-v2:'+champion.ID)
    for arm,events in ((old,old_events),(new,new_events)):
        if len(events)>1 or (not events and arm!=ref):
            raise ValueError('Unexpected divergence without intervention')
    return dict(player=i,rival=j,seed=seed,offset=offset,reference=ref[0],
                previous=old[0],candidate=new[0],previous_events=old_events,events=new_events)


def comparison(rows,candidate,reference,*,comparisons=2):
    n=len(rows)
    up=sum(r[candidate]=='left' and r[reference]!='left' for r in rows)
    down=sum(r[candidate]!='left' and r[reference]=='left' for r in rows)
    lo,hi=paired_interval(up,down,n,comparisons)
    return dict(games=n,reference_wins=sum(r[reference]=='left' for r in rows),
                candidate_wins=sum(r[candidate]=='left' for r in rows),improved=up,worsened=down,
                delta=(up-down)/n,lower=lo,upper=hi)


def keyset(tasks):
    keys={s+o for _,_,s,o in tasks}
    if len(keys)!=len(tasks):
        raise ValueError('Overlapping seeds')
    return keys


def deck_ids(panel):
    return set(panel[0])|set(panel[1])


def digest(model):
    return sha256(json.dumps(model,sort_keys=True).encode()).hexdigest()


def main():
    global PRIOR,MODEL
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--bundle',required=True)
    cli.add_argument('--previous',required=True)
    cli.add_argument('--output',required=True)
    cli.add_argument('--train-rounds',type=int,default=64)
    cli.add_argument('--holdout-rounds',type=int,default=128)
    cli.add_argument('--workers',type=int,default=8)
    args=cli.parse_args()
    raw=Path(args.previous).read_bytes()
    prior_report=json.loads(gzip.decompress(raw))
    if (prior_report.get('reference')!=champion.ID or prior_report['purpose']!='experimental_only' or
        prior_report['sources']['champion_energy.py']!=sha256(Path(previous.__file__).read_bytes()).hexdigest()):
        raise ValueError('Unexpected previous experiment')
    prior_rows=prior_report['training'] # Never learn from prior_report['validation'].
    previous_keys=keyset(previous.tasks(previous.TRAIN,prior_report['train_rounds']))
    older_hold=keyset(previous.tasks(previous.HOLDOUT,prior_report['holdout_rounds']))
    PRIOR=prior_report['model']
    if digest(PRIOR)!=prior_report['model_sha256'] or digest(previous.fit(prior_rows,previous_keys))!=digest(PRIOR):
        raise ValueError('Previous model does not reproduce from training only')
    train=previous.tasks(TRAIN,args.train_rounds)
    holdout=previous.tasks(HOLDOUT,args.holdout_rounds)
    new_keys,hold_keys=keyset(train),keyset(holdout)
    if (new_keys&(previous_keys|older_hold|hold_keys) or hold_keys&(previous_keys|older_hold) or
        deck_ids(HOLDOUT)&(deck_ids(TRAIN)|deck_ids(previous.TRAIN)|deck_ids(previous.HOLDOUT))):
        raise ValueError('Holdout overlap')
    champion.activate(Path(args.bundle).read_bytes())
    ctx=mp.get_context('fork')
    with ProcessPoolExecutor(max_workers=args.workers,mp_context=ctx) as pool:
        rows=list(pool.map(collect,train,chunksize=8))
    MODEL=fit(prior_rows+rows,previous_keys|new_keys,PRIOR)
    pinned=digest(MODEL)
    labels=Counter(b['delta'] for r in rows for b in r['branches'])
    print('Targeted labels:',dict(labels),'new games:',len(rows),'total training labels:',MODEL['samples'],flush=True)
    print('Model frozen:',pinned,flush=True)
    with ProcessPoolExecutor(max_workers=args.workers,mp_context=ctx) as pool:
        results=list(pool.map(evaluate,holdout,chunksize=12))
    if digest(MODEL)!=pinned:
        raise ValueError('Model changed during validation')
    summary=dict(new_vs_champion=comparison(results,'candidate','reference'),
                 new_vs_previous=comparison(results,'candidate','previous'),
                 previous_vs_champion=comparison(results,'previous','reference',comparisons=1),
                 new_interventions=sum(bool(r['events']) for r in results),
                 previous_interventions=sum(bool(r['previous_events']) for r in results))
    report=dict(schema=1,purpose='experimental_only',reference=champion.ID,
                previous_report_sha256=sha256(raw).hexdigest(),previous_model_sha256=digest(PRIOR),
                train_panel=TRAIN,holdout_panel=HOLDOUT,train_rounds=args.train_rounds,holdout_rounds=args.holdout_rounds,
                training_executions=sum(r['executions'] for r in rows),validation_executions=3*len(results),
                new_labels=dict(labels),model=MODEL,model_sha256=pinned,summary=summary,
                by_player={i:comparison([r for r in results if r['player']==i],'candidate','reference',comparisons=6) for i in HOLDOUT[0]},
                sources={p.name:sha256(p.read_bytes()).hexdigest() for p in
                         (Path(__file__),Path(previous.__file__),Path(__file__).with_name('champion_decisions.py'))},
                training=rows,validation=results)
    Path(args.output).write_bytes(gzip.compress(json.dumps(report,allow_nan=False).encode(),mtime=0))
    print(json.dumps(summary,indent=2),flush=True)


if __name__=='__main__':
    main()

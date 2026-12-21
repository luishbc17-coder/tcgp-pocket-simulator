"""Fit a conservative, calibrated abstention gate for energy decisions.

Two separate binary heads estimate a beneficial and a harmful counterfactual.
The previous contextual model remains the proposal generator. A rejected first
proposal is final for that game, preserving the original pilot trajectory.
Earlier validation data is now calibration data; final evaluation uses entirely
new deck IDs and new seeds. A positive calibration point is NOT promotion proof.
"""
import argparse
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
from champion_decisions import _context
import champion_runtime as champion
import champion_energy as earlier
import champion_energy_targeted as targeted

HOLDOUT = ((13, 21, 25, 32, 35, 41), (24, 33, 36), 7400000000)
RIDGE = 16.
MIN_ACCEPTED = 40
RULES = tuple((margin,cap) for margin in (-.02,0.,.015,.03) for cap in (.06,.10,.15))
CONTEXT_FEATURES = ('turn','own_points','rival_points','own_bench',
                    'own_active_hp','own_active_energy','rival_active_hp','rival_active_energy')
FEATURES = (*targeted.FEATURES, *('prior:'+f for f in earlier.FEATURES), *CONTEXT_FEATURES)
PROPOSAL = None
GATE = None
RULE = None


def features(event):
    p,a,c=event['prior'],event['alternative'],event['context']
    x=np.concatenate((targeted.design(p,a,c),p,[
        min(c['turn'],30)/12,c['own_points']/3,c['rival_points']/3,c['own_bench']/3,
        c['own_active']['hp_fraction'],min(c['own_active']['energy'],8)/4,
        c['rival_active']['hp_fraction'],min(c['rival_active']['energy'],8)/4]))
    if len(x)!=len(FEATURES) or not np.all(np.isfinite(x)):
        raise ValueError('Invalid public gate features')
    return x


def sigmoid(x):
    return 1/(1+np.exp(-np.clip(x,-30,30)))


def fit_head(x,y):
    """Ridge-regularized logistic fit; intercept not materially penalized."""
    w=np.zeros(x.shape[1])
    w[0]=np.log((y.sum()+.5)/(len(y)-y.sum()+.5))
    penalty=np.full(len(w),RIDGE)
    penalty[0]=.01
    def loss(w):
        z=x@w
        return np.sum(np.logaddexp(0,z)-y*z)+.5*np.dot(penalty,w*w)
    for _ in range(40):
        p=sigmoid(x@w)
        g=x.T@(p-y)+penalty*w
        h=(x.T*(p*(1-p)))@x+np.diag(penalty)
        step=np.linalg.solve(h,g)
        before=loss(w)
        scale=1.
        while scale>1e-6 and loss(w-scale*step)>before:
            scale*=.5
        w-=scale*step
        if np.max(np.abs(scale*step))<1e-7:
            break
    return w.tolist()


def fit(rows, allowed):
    x,y=[],[]
    seen=set()
    for r in rows:
        k=r['seed']+r['offset']
        if k in seen or k not in allowed or r['policy_id']!=champion.ID or len(r['branches'])>1:
            raise ValueError('Unexpected gate training observation')
        seen.add(k)
        for e in r['branches']:
            if (e['kind']!='energy' or not e['verified'] or
                e['delta']!=int(e['outcome']=='left')-int(r['reference']=='left')):
                raise ValueError('Unverified gate label')
            if earlier.guard(e['prior'],e['alternative']):
                x.append(features(e))
                y.append(e['delta'])
    if seen!=allowed or min(y.count(1),y.count(-1))<30:
        raise ValueError('Insufficient independent labels')
    x,y=np.asarray(x),np.asarray(y)
    mu=x.mean(axis=0)
    sd=np.maximum(x.std(axis=0),.15)
    z=np.column_stack((np.ones(len(x)),np.clip((x-mu)/sd,-5,5)))
    model=dict(schema=1,policy_id=champion.ID,features=list(FEATURES),ridge=RIDGE,
               mean=mu.tolist(),scale=sd.tolist(),
               benefit=fit_head(z,(y==1).astype(float)),
               harm=fit_head(z,(y==-1).astype(float)),samples=len(y))
    validate(model)
    return model


def validate(model):
    if (model.get('schema')!=1 or model.get('policy_id')!=champion.ID or
        model.get('features')!=list(FEATURES) or model.get('ridge')!=RIDGE):
        raise ValueError('Unknown confidence model')
    for k,n in (('mean',len(FEATURES)),('scale',len(FEATURES)),
                ('benefit',len(FEATURES)+1),('harm',len(FEATURES)+1)):
        a=model.get(k)
        if (not isinstance(a,list) or len(a)!=n or
            any(type(v) not in (int,float) or not isfinite(v) or abs(v)>100 for v in a)):
            raise ValueError('Invalid confidence model vector')
    if any(v<=0 for v in model['scale']):
        raise ValueError('Invalid feature scale')


def predict(event,model):
    x=np.r_[1.,np.clip((features(event)-model['mean'])/model['scale'],-5,5)]
    return float(sigmoid(x@model['benefit'])),float(sigmoid(x@model['harm']))


def accepts(probabilities,rule):
    if rule is None:
        return False
    gain,harm=probabilities
    margin,cap=rule
    return gain-harm>=margin and harm<=cap


def calibrate(rows,model,allowed):
    """Discarding the sole first intervention restores the reference match.

    This deterministic counterfactual is valid only with the exact proposal
    policy and a gate that never considers subsequent proposals after rejection.
    All choices are compared on the entire calibration panel, not just accepts.
    """
    seen=set()
    tagged=[]
    for r in rows:
        k=r['seed']+r['offset']
        if k not in allowed or k in seen or len(r['events'])>1 or (not r['events'] and r['candidate']!=r['reference']):
            raise ValueError('Invalid calibration observation')
        seen.add(k)
        event=r['events'][0] if r['events'] else None
        if event is not None and not earlier.guard(event['prior'],event['alternative']):
            raise ValueError('Invalid calibration proposal')
        tagged.append((r,predict(event,model) if event is not None else None))
    if seen!=allowed:
        raise ValueError('Incomplete calibration panel')
    results=[]
    for rule in RULES:
        projected=[]
        n=0
        for row,p in tagged:
            accept=p is not None and accepts(p,rule)
            n+=int(accept)
            projected.append(dict(reference=row['reference'],candidate=row['candidate'] if accept else row['reference']))
        s=targeted.comparison(projected,'candidate','reference',comparisons=len(RULES))
        results.append(dict(rule=rule,accepted=n,**s))
    eligible=[r for r in results if r['accepted']>=MIN_ACCEPTED and r['improved']>=5 and r['delta']>0]
    best=max(eligible,key=lambda r:(r['lower'],r['delta'],-r['accepted']),default=None)
    return best['rule'] if best else None,results


def factory(proposal,model,rule,events):
    targeted.validate(proposal)
    validate(model)
    if rule is not None and tuple(rule) not in RULES:
        raise ValueError('Unknown calibrated rule')
    def create(line):
        base=type(champion.factory(line))
        class Candidate(base):
            considered=False
            def _coordinate_action(self,b,kind,proposed):
                prior=super()._coordinate_action(b,kind,proposed)
                if kind!='energy' or prior is None or self.considered or b.finished:
                    return prior
                p=b.players[b.current]
                options=[m for m in p.all_in_play() if legal(b,p,'energy',m)]
                if not any(m is prior for m in options) or len(options)<2 or not b.players[1-b.current].active:
                    return prior
                alternatives=[m for m in options if m is not prior]
                v=earlier.features(self,b,p,[prior,*alternatives])
                c=_context(b)
                j=targeted.select(v[0],v[1:],c,proposal)
                if j is None:
                    return prior
                self.considered=True
                event=dict(context=c,prior=v[0],alternative=v[j+1])
                probs=predict(event,model)
                accept=accepts(probs,rule)
                events.append(dict(proposal=event,probabilities=probs,accepted=accept))
                return alternatives[j] if accept else prior
        return Candidate(line)
    return create


def evaluate(task):
    import reply_search as rs
    i,j,seed,offset=task
    events,gate_events=[],[]
    def run(f,pid):
        r=run_technical_batch(rs.common.decks[i],rs.common.decks[j],rs.common.zones[i],rs.common.zones[j],
                              line_map=rs.common.line,games=1,seed=seed,round_offset=offset,keep_replay=False,
                              collect_details=False,collect_outcomes=True,agent_modes=('strategic','strategic'),
                              agent_factories=(f,None),policy_ids=(pid,'strategic'))
        if r['completed']!=1 or r['failed'] or r['not_attempted']:
            raise ValueError('Incomplete confidence validation')
        return (r['round_outcomes'][0],r['checked_actions'],r['total_half_turns'])
    ref=run(champion.factory,champion.ID)
    ungated=run(targeted.factory(PROPOSAL,events),'energy-contextual:'+champion.ID)
    gated=run(factory(PROPOSAL,GATE,RULE,gate_events),'energy-confidence:'+champion.ID)
    if len(events)>1 or len(gate_events)!=len(events):
        raise ValueError('Proposal count changed')
    accept=bool(gate_events and gate_events[0]['accepted'])
    if (events and gate_events[0]['proposal']!=events[0]) or gated!=(ungated if accept else ref):
        raise ValueError('Gate altered trajectory independently of the first proposal')
    return dict(player=i,rival=j,seed=seed,offset=offset,reference=ref[0],
                ungated=ungated[0],candidate=gated[0],proposals=gate_events)


def main():
    global PROPOSAL,GATE,RULE
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--bundle',required=True)
    cli.add_argument('--earlier',required=True)
    cli.add_argument('--targeted',required=True)
    cli.add_argument('--output',required=True)
    cli.add_argument('--rounds',type=int,default=128)
    cli.add_argument('--workers',type=int,default=8)
    args=cli.parse_args()
    old_raw=Path(args.earlier).read_bytes()
    new_raw=Path(args.targeted).read_bytes()
    old,new=(json.loads(gzip.decompress(raw)) for raw in (old_raw,new_raw))
    if (old['reference']!=champion.ID or new['reference']!=champion.ID or
        new['previous_report_sha256']!=sha256(old_raw).hexdigest() or
        new['sources']['champion_energy_targeted.py']!=sha256(Path(targeted.__file__).read_bytes()).hexdigest()):
        raise ValueError('Unexpected private experiment reports')
    old_keys=targeted.keyset(earlier.tasks(earlier.TRAIN,old['train_rounds']))
    new_keys=targeted.keyset(earlier.tasks(targeted.TRAIN,new['train_rounds']))
    calibrate_keys=targeted.keyset(earlier.tasks(targeted.HOLDOUT,new['holdout_rounds']))
    older_hold=targeted.keyset(earlier.tasks(earlier.HOLDOUT,old['holdout_rounds']))
    holdout=earlier.tasks(HOLDOUT,args.rounds)
    hold_keys=targeted.keyset(holdout)
    groups=[old_keys,new_keys,calibrate_keys,older_hold,hold_keys]
    if any(a&b for i,a in enumerate(groups) for b in groups[i+1:]) or (
        targeted.deck_ids(HOLDOUT)&set.union(*(targeted.deck_ids(p) for p in
                         (earlier.TRAIN,earlier.HOLDOUT,targeted.TRAIN,targeted.HOLDOUT)))):
        raise ValueError('Train, calibration or validation overlap')
    training=old['training']+new['training']
    base=earlier.fit(old['training'],old_keys)
    if targeted.digest(base)!=old['model_sha256']:
        raise ValueError('Unreproducible earlier proposal')
    PROPOSAL=targeted.fit(training,old_keys|new_keys,base)
    if targeted.digest(PROPOSAL)!=new['model_sha256']:
        raise ValueError('Unreproducible contextual proposal')
    GATE=fit(training,old_keys|new_keys)
    # The last iteration's holdout is now explicitly consumed for calibration,
    # never reused for final validation. No calibration labels fit either head.
    RULE,calibration=calibrate(new['validation'],GATE,calibrate_keys)
    pinned=targeted.digest(dict(proposal=PROPOSAL,gate=GATE,rule=RULE))
    print('Training cases:',GATE['samples'],'calibration games:',len(calibrate_keys),'rule:',RULE,flush=True)
    chosen=next((x for x in calibration if x['rule']==RULE),None)
    print('Calibration selected:',chosen,flush=True)
    summary=None
    results=[]
    if RULE is not None:
        champion.activate(Path(args.bundle).read_bytes())
        ctx=mp.get_context('fork')
        with ProcessPoolExecutor(max_workers=args.workers,mp_context=ctx) as pool:
            results=list(pool.map(evaluate,holdout,chunksize=12))
        if targeted.digest(dict(proposal=PROPOSAL,gate=GATE,rule=RULE))!=pinned:
            raise ValueError('Gate changed during holdout')
        summary=dict(gate_vs_champion=targeted.comparison(results,'candidate','reference'),
                     gate_vs_ungated=targeted.comparison(results,'candidate','ungated'),
                     ungated_vs_champion=targeted.comparison(results,'ungated','reference',comparisons=1),
                     proposed=sum(bool(r['proposals']) for r in results),
                     accepted=sum(bool(r['proposals'] and r['proposals'][0]['accepted']) for r in results))
    report=dict(schema=1,purpose='experimental_only',reference=champion.ID,
                prior_sha256=sha256(old_raw).hexdigest(),targeted_sha256=sha256(new_raw).hexdigest(),
                training_samples=GATE['samples'],calibration_panel=targeted.HOLDOUT,
                calibration_cases=len(calibrate_keys),calibration=calibration,selected_rule=RULE,
                holdout_panel=HOLDOUT,holdout_rounds=args.rounds,model=GATE,proposal_sha256=targeted.digest(PROPOSAL),
                frozen_sha256=pinned,validation_executions=3*len(results),summary=summary,validation=results,
                status='validated_experiment' if results else 'no_positive_calibration_rule',
                sources={p.name:sha256(p.read_bytes()).hexdigest() for p in
                         (Path(__file__),Path(targeted.__file__),Path(earlier.__file__))})
    Path(args.output).write_bytes(gzip.compress(json.dumps(report,allow_nan=False).encode(),mtime=0))
    print(json.dumps(summary,indent=2),flush=True)


if __name__=='__main__':
    main()

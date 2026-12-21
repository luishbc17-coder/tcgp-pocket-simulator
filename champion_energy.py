"""Offline learning experiment on ordinary energy allocation, v0.10.2.

Learn pairwise expected changes in win probability from verified interventions,
including unchanged outcomes. No deck identifiers or opponent hidden state in
the model. A candidate can override at most one champion decision per game.
Private artifacts are not production policies. Test panel and cutoff fixed
before training. Draws are non-wins, and failed games abort the experiment.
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

from action_learning import FEATURES as ROUTE_FEATURES, legal, vector
from batch_runner import run_technical_batch
import champion_runtime as champion
from champion_decisions import audit_match
from evolution_statistics import paired_interval

FEATURES = (*ROUTE_FEATURES, 'target_stage', 'target_attack_cost',
            'target_attached_energy', 'target_remaining_hp')
TRAIN = ((0, 3, 5, 7, 9, 14, 22, 28), (1, 2, 16), 7360000000)
HOLDOUT = ((4, 11, 18, 26, 31, 39), (15, 27, 40), 7370000000)
RIDGE = 8.0
CUTOFF = 0.035
MODEL = None


def features(pilot, battle, player, targets):
    if not targets or not battle.players[1-battle.current].active:
        return []
    result = []
    for target in targets:
        values = vector(pilot, battle, player, 'energy', target)
        values += [target.card.stage/2, min(5, min((len(a.cost) for a in target.card.attacks), default=5))/5,
                   min(8, len(target.energy))/4, max(0, target.max_hp-target.damage)/180]
        result.append([float(v) for v in values])
    return result


def difference(prior, alternative):
    if len(prior) != len(FEATURES) or len(alternative) != len(FEATURES):
        raise ValueError('Incompatible energy features')
    ans = np.asarray(alternative, dtype=float)-np.asarray(prior, dtype=float)
    if not np.all(np.isfinite(ans)):
        raise ValueError('Nonfinite energy feature')
    return ans


def guard(prior, alternative):
    """Preserve a projected KO, payable attack and avoid added immediate danger."""
    ix = {name:i for i,name in enumerate(FEATURES)}
    return (not prior[ix['finish']] and
            alternative[ix['ko']] >= prior[ix['ko']] and
            alternative[ix['ready']] >= prior[ix['ready']] and
            alternative[ix['danger']] <= prior[ix['danger']])


def fit(rows, allowed_seeds):
    xs, ys = [], []
    seen = set()
    for row in rows:
        key = row['seed']+row['offset']
        if key in seen or key not in allowed_seeds or row['policy_id'] != champion.ID:
            raise ValueError('Duplicate, held-out or incompatible training observation')
        seen.add(key)
        for event in row['branches']:
            if (event['kind'] != 'energy' or not event['verified'] or
                event['delta'] != int(event['outcome']=='left')-int(row['reference']=='left')):
                raise ValueError('Invalid training label')
            if guard(event['prior'], event['alternative']):
                xs.append(difference(event['prior'], event['alternative']))
                ys.append(event['delta'])
    if seen != allowed_seeds or len(xs) < 80:
        raise ValueError('Insufficient verified training coverage')
    x, y = np.asarray(xs), np.asarray(ys)
    # Regularized least squares of the actual paired delta, including zeros.
    # No outcome, deck identity, seed or target identifier is a feature.
    weights = np.linalg.solve(x.T@x+RIDGE*np.eye(x.shape[1]), x.T@y)
    model = dict(schema=1, policy_id=champion.ID, features=list(FEATURES),
                 weights=weights.tolist(), cutoff=CUTOFF, ridge=RIDGE,
                 samples=len(ys), labels=dict(Counter(ys)))
    validate(model)
    return model


def validate(model):
    if (model.get('schema') != 1 or model.get('policy_id') != champion.ID or
        model.get('features') != list(FEATURES) or model.get('cutoff') != CUTOFF or
        model.get('ridge') != RIDGE or not isinstance(model.get('weights'), list) or
        len(model['weights']) != len(FEATURES) or
        any(type(w) not in (int,float) or not isfinite(w) or abs(w)>5 for w in model['weights'])):
        raise ValueError('Incompatible learned energy model')


def select(prior, alternatives, model):
    """Alternatives are already legal; return index or None."""
    scored = [(float(np.dot(model['weights'], difference(prior, other))), i)
              for i, other in enumerate(alternatives) if guard(prior, other)]
    best = max(scored, key=lambda item: (item[0], -item[1]), default=None)
    return best[1] if best and best[0] >= model['cutoff'] else None


def candidate_factory(model, events):
    validate(model)
    def factory(line):
        base = type(champion.factory(line))
        class Candidate(base):
            changed = False
            def _coordinate_action(self, b, kind, proposed):
                prior = super()._coordinate_action(b, kind, proposed)
                if kind != 'energy' or self.changed or prior is None or b.finished:
                    return prior
                p = b.players[b.current]
                options = [m for m in p.all_in_play() if legal(b,p,'energy',m)]
                if not any(m is prior for m in options) or len(options)<2 or not b.players[1-b.current].active:
                    return prior
                alternatives = [m for m in options if m is not prior]
                v = features(self,b,p,[prior,*alternatives])
                j = select(v[0],v[1:],model)
                if j is not None:
                    self.changed = True
                    events.append(dict(turn=b.turn, prior=v[0], alternative=v[j+1]))
                    return alternatives[j]
                return prior
        return Candidate(line)
    return factory


def tasks(panel, rounds):
    players, rivals, seed = panel
    if not 4<=rounds<=1000 or rounds%4:
        raise ValueError('Use balanced rounds')
    return [(i,j,seed+10000*(pi*len(rivals)+ri),o)
            for pi,i in enumerate(players) for ri,j in enumerate(rivals) for o in range(rounds)]


def collect(task):
    import reply_search as rs
    i,j,seed,offset = task
    row = audit_match(rs.common.decks[i],rs.common.decks[j],rs.common.zones[i],rs.common.zones[j],
                      rs.common.line,seed,offset,families=('energy',),
                      energy_features=features)
    return dict(row, player=i, rival=j)


def evaluate(task):
    import reply_search as rs
    i,j,seed,offset = task
    events = []
    def run(factory, pid):
        r = run_technical_batch(rs.common.decks[i],rs.common.decks[j],
                                rs.common.zones[i],rs.common.zones[j], line_map=rs.common.line,
                                games=1, seed=seed, round_offset=offset, keep_replay=False,
                                collect_details=False, collect_outcomes=True,
                                agent_modes=('strategic','strategic'),
                                agent_factories=(factory,None), policy_ids=(pid,'strategic'))
        if r['completed'] != 1 or r['failed'] or r['not_attempted']:
            raise ValueError('Incomplete validation case')
        return r
    ref = run(champion.factory, champion.ID)
    arm = run(candidate_factory(MODEL,events), 'experimental-energy:'+champion.ID)
    a,b = ref['round_outcomes'][0],arm['round_outcomes'][0]
    if len(events)>1 or (not events and (a!=b or ref['checked_actions']!=arm['checked_actions'] or
                                       ref['total_half_turns']!=arm['total_half_turns'])):
        raise ValueError('Unexpected divergence')
    return dict(player=i,rival=j,seed=seed,offset=offset,reference=a,candidate=b,events=events)


def stats(rows):
    n = len(rows)
    up = sum(r['candidate']=='left' and r['reference']!='left' for r in rows)
    down = sum(r['candidate']!='left' and r['reference']=='left' for r in rows)
    lo,hi = paired_interval(up,down,n)
    return dict(games=n, reference_wins=sum(r['reference']=='left' for r in rows),
                candidate_wins=sum(r['candidate']=='left' for r in rows),
                interventions=sum(bool(r['events']) for r in rows), improved=up,worsened=down,
                delta=(up-down)/n,lower=lo,upper=hi)


def main():
    global MODEL
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--bundle',required=True)
    cli.add_argument('--output',required=True)
    cli.add_argument('--train-rounds',type=int,default=64)
    cli.add_argument('--holdout-rounds',type=int,default=128)
    cli.add_argument('--workers',type=int,default=8)
    args=cli.parse_args()
    train, holdout=tasks(TRAIN,args.train_rounds),tasks(HOLDOUT,args.holdout_rounds)
    train_seeds={s+o for _,_,s,o in train}
    hold_seeds={s+o for _,_,s,o in holdout}
    if (train_seeds & hold_seeds or len(train_seeds)!=len(train) or len(hold_seeds)!=len(holdout)
        or (set(TRAIN[0])|set(TRAIN[1])) & (set(HOLDOUT[0])|set(HOLDOUT[1]))):
        raise ValueError('Non-disjoint experiment')
    champion.activate(Path(args.bundle).read_bytes())
    context=mp.get_context('fork')
    with ProcessPoolExecutor(max_workers=args.workers,mp_context=context) as pool:
        rows=list(pool.map(collect,train,chunksize=8))
    MODEL=fit(rows,train_seeds)
    digest=sha256(json.dumps(MODEL,sort_keys=True).encode()).hexdigest()
    print('Training:',len(rows),'reference games;',MODEL['samples'],'eligible labels;',MODEL['labels'],flush=True)
    print('Model frozen before validation:',digest,flush=True)
    with ProcessPoolExecutor(max_workers=args.workers,mp_context=context) as pool:
        results=list(pool.map(evaluate,holdout,chunksize=16))
    assert sha256(json.dumps(MODEL,sort_keys=True).encode()).hexdigest()==digest
    summary=stats(results)
    report=dict(schema=1,purpose='experimental_only',reference=champion.ID,
                train_panel=TRAIN,holdout_panel=HOLDOUT,train_rounds=args.train_rounds,
                holdout_rounds=args.holdout_rounds,training_executions=sum(r['executions'] for r in rows),
                validation_executions=2*len(results),model=MODEL,model_sha256=digest,
                sources={p.name:sha256(p.read_bytes()).hexdigest() for p in
                         (Path(__file__),Path(__file__).with_name('champion_decisions.py'))},
                summary=summary,by_player={i:stats([r for r in results if r['player']==i]) for i in HOLDOUT[0]},
                training=rows,validation=results)
    Path(args.output).write_bytes(gzip.compress(json.dumps(report,allow_nan=False).encode(),mtime=0))
    print(json.dumps(summary,indent=2),flush=True)


if __name__=='__main__':
    main()

"""Frozen, opt-in retreat veto. Outcomes are always from the original left deck."""
import hashlib
import json
import sys
from pathlib import Path
from time import perf_counter
from itertools import combinations
import numpy as np
from position_value import FEATURES, features, fit, predict
from training_agent import public_state
from batch_runner import MODE_AGENTS, run_technical_batch
from gameplay_catalog import compile_deck, evolution_line_map
from tools.prospective68 import fork_position, eligible_decks, audit_registered_decks


def dataset(samples):
    x, y, weights = [], [], []
    for outcome, states in samples.values():
        for state in states:
            x.append(state)
            y.append(int(outcome == "left"))
            weights.append(1/len(states))
    if not x or not np.isfinite(x).all() or len(set(y)) < 2:
        raise ValueError("Insufficient or invalid labels")
    return np.asarray(x, float), np.asarray(y), np.asarray(weights)


def split(catalog):
    pool = {}
    decks = eligible_decks()
    for name, info in audit_registered_decks(catalog, 12, diverse=True)["decks"].items():
        if info["eligible"]:
            pool.setdefault(info["signature"], decks[name])
    keys = sorted(pool, key=lambda s: hashlib.sha256(s.encode()).digest())
    if len(keys) < 32:
        raise ValueError("Need 32 distinct validated lists")
    return [[pool[k] for k in keys[i:j]] for i,j in ((0,16),(16,22),(22,32))]


def policy(reference, weights=None):
    class ValueAgent(reference):
        def __init__(self, lines):
            super().__init__(lines)
            self.training_records = []

        def _coordinate_action(self, battle, kind, proposed):
            action = super()._coordinate_action(battle, kind, proposed)
            if kind != "retreat":
                return action
            if weights is None:
                view = battle
                if action is not None:
                    view = after_retreat(battle, action)
                self.training_records.append(features(public_state(view)))
                return action
            if action is None:
                return action
            view = after_retreat(battle, action)
            scores = predict(np.asarray([features(public_state(b)) for b in (battle,view)],float), weights)
            veto = bool(scores[0] > scores[1] + .05)
            self.training_records.append(veto)
            return None if veto else action
    return ValueAgent


def after_retreat(battle, action):
    j = next(i for i,m in enumerate(battle.players[battle.current].bench) if m is action)
    view = fork_position(battle)
    view.retreat(view.players[view.current].bench[j])
    if view.rng.getstate() != battle.rng.getstate():
        raise ValueError("Unexpected random retreat")
    return view


def run(path, mode):
    raw = Path(path).read_bytes()
    catalog = json.loads(raw)
    lines = evolution_line_map(catalog)
    train, calibration, test = split(catalog)
    reference = MODE_AGENTS[mode]

    def play(a,b,seed,n,agent):
        left, ea = compile_deck(a["cards"],catalog)
        right, eb = compile_deck(b["cards"],catalog)
        if ea or eb:
            raise ValueError("Invalid lists")
        samples = {}
        start = perf_counter()
        result = run_technical_batch(left,right,energy_left=tuple(a["energy_types"]),
            energy_right=tuple(b["energy_types"]),left_payload=a,right_payload=b,
            games=n,seed=seed,line_map=lines,keep_replay=False,collect_details=False,
            agent_modes=(mode,mode),agent_factories=(agent,reference),
            policy_ids=(agent.__name__,mode),
            experience_sink=lambda s,i,o,r: samples.update({s:(o,r)}))
        elapsed = perf_counter()-start
        if result["failed"] or result["completed"]!=n or set(samples)!=set(range(seed,seed+n)):
            raise RuntimeError(result["errors"][:2])
        return samples,elapsed

    def collect(decks,offset):
        samples = {}
        for i,a in enumerate(decks):
            b = decks[(i+1)%len(decks)]
            samples.update(play(a,b,offset+i*1000,100,policy(reference))[0])
        return samples

    training = collect(train,119000000)
    x,y,q = dataset(training)
    weights = fit(x,y,q)
    if not np.isfinite(weights).all():
        raise ValueError("Invalid fit")
    weights.setflags(write=False)
    validation = collect(calibration,120000000)
    vx,vy,vq = dataset(validation)
    summary = dict(mode=mode, train_games=len(training), states=len(x),
        calibration_games=len(validation), calibration_states=len(vx),
        brier=float(np.average((predict(vx,weights)-vy)**2,weights=vq)),
        constant=float(np.average((np.average(y,weights=q)-vy)**2,weights=vq)),
        promoted=False, snapshot=hashlib.sha256(raw).hexdigest())
    print("FIT123",json.dumps(summary),flush=True)
    candidate = policy(reference,weights)
    rows = []
    for i,(a,b) in enumerate(combinations(test,2)):
        for side in (0,1):
            l,r = (a,b) if not side else (b,a)
            seed = 123000000 + 1000*i + side*200
            arms = [reference,candidate]
            if (i+side)%2:
                arms.reverse()
            runs = {agent:play(l,r,seed,100,agent) for agent in arms}
            base,t0 = runs[reference]
            trial,t1 = runs[candidate]
            net = {k:int(trial[k][0]=="left")-int(base[k][0]=="left") for k in base}
            rows.append(dict(left=l["slug"],right=r["slug"],seed=seed,
                gained=[k for k,v in net.items() if v>0], lost=[k for k,v in net.items() if v<0],
                delta=sum(net.values()),base=sum(o=="left" for o,_ in base.values()),
                vetoes=sum(sum(notes) for _,notes in trial.values()),t0=t0,t1=t1))
    summary.update(per_arm=len(rows)*100,base=sum(r["base"] for r in rows),
        gained=sum(len(r["gained"]) for r in rows),lost=sum(len(r["lost"]) for r in rows),
        vetoes=sum(r["vetoes"] for r in rows),
        regressions=sum(rows[i]["delta"]+rows[i+1]["delta"]<0 for i in range(0,len(rows),2)),
        time_ratio=sum(r["t1"] for r in rows)/sum(r["t0"] for r in rows))
    print("VALUE123",json.dumps(summary))
    Path("value123.json").write_text(json.dumps(dict(summary=summary,rows=rows,
        features=FEATURES,weights=weights.tolist(),splits=[[d["signature"] for d in group]
        for group in (train,calibration,test)])))


if __name__ == "__main__":
    run(*sys.argv[1:])

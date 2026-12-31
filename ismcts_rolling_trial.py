"""Manual opt-in adapter for the frozen four-root policy validated in 404."""
from statistics import mean

from ismcts_trial import ROLLOUTS_PER_ACTION
from tools.teacher350 import MAX_OPTIONS,SCORE
from tools.guarded379 import guard
from tools.rolling399 import CAP,CONFIRM,run_rolling

MAX_ROLLING_ROLLOUTS=1+CAP*MAX_OPTIONS*ROLLOUTS_PER_ACTION

def run_rolling_trial(args):
    raw=run_rolling(args,cap=CAP,audit=False)
    anchors=raw["anchors"]
    if len(anchors)>CAP or [a["turn"] for a in anchors]!=sorted(set(a["turn"] for a in anchors)):
        raise ValueError("Rolling root cap")
    decisions=[]
    for a in anchors:
        if a["confirmation"] or a["simulations"]!=len(a["legal"])*ROLLOUTS_PER_ACTION:
            raise ValueError("Unexpected evaluation rollouts")
        if guard(a["plan_selection"],a["flat"])!=(a["root"],a["bounds"]):
            raise ValueError("Selection mismatch")
        decisions.append({**{k:v for k,v in a.items() if k!="confirmation"},
            "plan_means":[mean(SCORE[x] for x in v) for v in a["plan_selection"]]})
    if raw["simulations"]!=1+sum(a["simulations"] for a in decisions) or raw["simulations"]>MAX_ROLLING_ROLLOUTS:
        raise ValueError("Rolling trial budget")
    return dict(seed=args[5],result=raw["result"],decisions=decisions,
        simulations=raw["simulations"],elapsed_seconds=raw["seconds"],
        policy="rolling399",experimental=True,max_roots=CAP)

def rolling_trial_match(left,right,energy_left,energy_right,lines,*,seed,opponent="strategic",offset=0):
    from battle_audit import AuditedBattle
    from batch_runner import MODE_AGENTS
    from pilot_ablation import _state
    from neural195 import Neural195Direct,parameters
    if opponent not in ("strategic","planning"):raise ValueError("Opponent not validated")
    if type(seed) is not int or not 0<=seed<=2_000_000_000 or type(offset) is not int or not 0<=offset<=3:
        raise ValueError("Invalid seed or starting position")
    parameters()
    from checkpoint_trial_backend import run_checkpoint_trial
    return run_checkpoint_trial((Neural195Direct,MODE_AGENTS[opponent],(left,right),
        (tuple(energy_left),tuple(energy_right)),lines,seed,offset,AuditedBattle,_state))

def assert_rolling_parity(trial,offline):
    """Match every observable selection field against the validated 404 trace.

    Accept either JSON-loaded or in-memory traces. No audit samples enter selection.
    """
    import json
    from tools.analysis404 import validate
    validate(offline)
    if trial["seed"]!=offline["seed"] or trial["result"]!=offline["rolling"]:
        raise ValueError("Rolling terminal parity")
    a=trial["decisions"];b=offline["anchors"]
    if len(a)!=len(b):raise ValueError("Rolling root coverage parity")
    canon=lambda v:json.dumps(v,sort_keys=True)
    for x,y in zip(a,b):
        expected={k:v for k,v in y.items() if k not in ("confirmation","equal_control")}
        expected["simulations"]-=3*CONFIRM
        expected["plan_means"]=[mean(SCORE[z] for z in v) for v in y["plan_selection"]]
        if canon(x)!=canon(expected):raise ValueError("Rolling decision or suffix parity")
    if trial["simulations"]!=offline["simulations"]-3*CONFIRM*len(a):
        raise ValueError("Rolling rollout parity")

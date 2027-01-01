"""Unrouted candidate adapter, preserving the published four-root result schema."""
from statistics import mean
from copy import deepcopy
from ismcts_trial import ROLLOUTS_PER_ACTION
from ismcts_rolling_trial import MAX_ROLLING_ROLLOUTS
from tools.teacher350 import SCORE
from tools.guarded379 import guard
from tools.rolling399 import CAP
from tools.checkpoint469 import run_checkpoint_rolling

def run_checkpoint_trial(args,*,copier=deepcopy,branch_observer=None):
    raw=run_checkpoint_rolling(args,cap=CAP,audit=False,copier=copier,branch_observer=branch_observer)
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

def checkpoint_trial_match(left,right,energy_left,energy_right,lines,*,seed,opponent="strategic",offset=0,structural=False):
    from battle_audit import AuditedBattle
    from batch_runner import MODE_AGENTS
    from pilot_ablation import _state
    from neural195 import Neural195Direct,parameters
    if opponent not in ("strategic","planning"):raise ValueError("Opponent not validated")
    if type(seed) is not int or not 0<=seed<=2_000_000_000 or type(offset) is not int or not 0<=offset<=3:
        raise ValueError("Invalid seed or starting position")
    parameters()
    args=(Neural195Direct,MODE_AGENTS[opponent],(left,right),
        (tuple(energy_left),tuple(energy_right)),lines,seed,offset,AuditedBattle,_state)
    if structural:return select_structural_trial(args)
    return run_checkpoint_trial(args)


def run_structural_trial(args,*,branch_observer=None,stats=None):
    """Explicit per-match candidate, without mutation of global classes."""
    from functools import partial
    from pilot_ablation import _state
    from structural_copy import StructuralCopier
    if args[-1] is not _state:
        raise ValueError('Expected reference snapshot')
    copier=StructuralCopier(args[2])
    adapted=(copier.agent_class(args[0]),copier.agent_class(args[1]),*args[2:-1],
             partial(_state,copier=copier))
    result=run_checkpoint_trial(adapted,copier=copier,branch_observer=branch_observer)
    if stats is not None:stats.update(copier.stats)
    return result

def structural_unavailable_reason():
    """Preflight only; do not retry a match after an execution/invariant error."""
    import platform,sys
    if platform.python_implementation()!='CPython' or sys.version_info[:2] not in ((3,11),(3,12)):
        return 'Runtime ainda não validado para cópia estrutural.'
    try:
        from structural_copy import StructuralCopier
    except ModuleNotFoundError as exc:
        if exc.name!='structural_copy':raise
        return 'Módulo de cópia estrutural indisponível.'
    return None


def select_structural_trial(args,*,branch_observer=None,stats=None):
    reason=structural_unavailable_reason()
    if reason:
        result=run_checkpoint_trial(args,branch_observer=branch_observer)
        return dict(result,backend=dict(requested='structural',used='checkpoint',fallback_reason=reason))
    result=run_structural_trial(args,branch_observer=branch_observer,stats=stats)
    return dict(result,backend=dict(requested='structural',used='structural',fallback_reason=None))

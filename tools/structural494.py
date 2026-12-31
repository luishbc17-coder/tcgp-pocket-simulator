"""Experimental exact copying; isolated CLI only, never imported in production."""
from contextlib import contextmanager
from copy import _deepcopy_dispatch, deepcopy
from random import Random
from unittest.mock import patch
from tools import immutable489 as harness
import sys

TASKS=harness.schedule(797_000_000,499731)

def copy_rng(rng,memo):
    # Exact Random only (dispatch uses type, not isinstance). No seed/draw.
    state=rng.getstate()
    if type(state[2]) not in (float,type(None)):
        raise ValueError('Unexpected gaussian cache')
    clone=Random.__new__(Random)
    clone.setstate(state)
    memo[id(rng)]=clone
    return clone

def clone_projection(mon,original,kind):
    if type(mon) is not kind:
        return original(mon)
    new=object.__new__(kind)
    new.__dict__.update(vars(mon))
    new.energy=list(mon.energy)
    return new

@contextmanager
def candidate():
    from battle_engine import InPlay,Card,Attack
    from planning_agent import PlanningAgentV098
    original=PlanningAgentV098._clone
    if '__copy__' in vars(InPlay) or '__deepcopy__' in vars(Random) or Random in _deepcopy_dispatch:
        raise ValueError('Unexpected copy protocol')
    stats=dict(rng_copies=0,projection_copies=0)
    def rng_copy(value,memo):
        stats['rng_copies']+=1
        return copy_rng(value,memo)
    def projection(value):
        if type(value) is InPlay: stats['projection_copies']+=1
        return clone_projection(value,original,InPlay)
    # Retain #159's tested sharing as a component, not a production promotion.
    with harness.share_metadata(Card,Attack) as metadata, patch.dict(_deepcopy_dispatch,{Random:rng_copy}), patch.object(PlanningAgentV098,'_clone',staticmethod(projection)):
        yield stats
    stats.update(metadata)

def compare(args):
    return harness.compare(args,candidate,profile=args[5] in (TASKS[0][4],TASKS[4][4]))

def run(path,i): harness.run(path,i,TASKS,compare,'structural499')
def report(): harness.report(TASKS,'structural499','metadata_rng_projection',expected_profiles=2)

if __name__=='__main__':
    if sys.argv[1]=='report': report()
    else: run(sys.argv[1],int(sys.argv[2]))

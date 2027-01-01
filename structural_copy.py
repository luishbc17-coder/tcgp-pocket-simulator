"""Opt-in structural copying: no global hooks and no mutation of rule classes."""
from copy import deepcopy
from dataclasses import fields
from random import Random

from battle_engine import Attack, Battle, Card, InPlay
from planning_agent import PlanningAgentV098


class StructuralCopier:
    """Per-match memo of verified deck metadata; mutable data always deep-copied.

    New/generated metadata and unsupported objects use normal deepcopy. Memo
    entries are strong references scoped to the match; no cross-match cache.
    """
    def __init__(self, decks):
        self.metadata = {}
        self.stats = dict(graph_copies=0,rng_copies=0,projection_copies=0,immutable_objects=0)
        classes = (Card, Attack)
        declared = {cls: {f.name for f in fields(cls)} for cls in classes}
        active = set()
        def immutable(value):
            kind = type(value)
            if kind in (str,int,bool,type(None)):
                return True
            if kind is tuple:
                return all(immutable(v) for v in value)
            if kind not in classes or not kind.__dataclass_params__.frozen:
                return False
            key=id(value)
            if key in self.metadata:
                return True
            if key in active or set(vars(value))!=declared[kind]:
                return False
            active.add(key)
            ok=all(immutable(v) for v in vars(value).values())
            active.remove(key)
            if ok:
                self.metadata[key]=value
            return ok
        for deck in decks:
            for card in deck:
                immutable(card)
        self.stats['immutable_objects']=len(self.metadata)

    def __call__(self, graph):
        memo=dict(self.metadata)
        # The checkpoint graph's battle is at index 0. Snapshot dictionaries
        # explicitly exclude RNG. Unknown graphs fall back to normal deepcopy.
        if type(graph) is tuple and len(graph)==2 and isinstance(graph[0],Battle):
            rng=graph[0].rng
            if type(rng) is Random and type(rng.gauss_next) in (float,type(None)):
                clone=Random.__new__(Random)
                clone.setstate(rng.getstate())
                memo[id(rng)]=clone
                self.stats['rng_copies']+=1
        self.stats['graph_copies']+=1
        return deepcopy(graph,memo)

    def agent_class(self, base):
        # Only replace the inherited standard projection helper. Any custom
        # override or non-planning policy stays untouched.
        original=getattr(base,'_clone',None)
        if original is not PlanningAgentV098._clone:
            return base
        stats=self.stats
        class Projected(base):
            __slots__=()
            @staticmethod
            def _clone(mon):
                if type(mon) is not InPlay:
                    return original(mon)
                new=object.__new__(InPlay)
                new.__dict__.update(vars(mon))
                new.energy=list(mon.energy)
                stats['projection_copies']+=1
                return new
        return Projected

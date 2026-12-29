"""Frozen decision-boundary gate: opt-in to narrowly scoped 260 alternatives.

Rules are based only on training-deck diagnostics #117; no holdout tuning.
The 215 model remains the default everywhere outside the allowed transitions.
"""
from collections import Counter
from tools.boundary280 import ensure_legal, slot, BOUNDARY

MODES=("prior","full260","energy_gate","retreat_gate","both_gate")
ENABLED={"energy_gate":("attach",),"retreat_gate":("retreat",),
         "both_gate":("attach","retreat")}


def allow(kind,old_slot,new_slot,mode):
    return (kind in ENABLED.get(mode,()) and old_slot is None and
            isinstance(new_slot,int) and
            (new_slot>=0 if kind=="attach" else new_slot>0))


def policy(old,new,mode):
    if mode not in ENABLED:
        raise ValueError("Unknown gate mode")

    class Gated(old):
        def __init__(self,lines):
            super().__init__(lines)
            self.capture=None
            self.seen=[]
            self.pending=None
            self.counts=Counter()

        def pick(self,p,foe,opts,default,kind):
            selected=old.pick(self,p,foe,opts,default,kind)
            if self.capture==kind and kind in ENABLED[mode]:
                candidate=selected
                if selected[kind] is None:
                    candidate=new.pick(self,p,foe,opts,default,kind)
                    if not any(candidate is o for o in opts) and candidate is not default:
                        raise ValueError("Candidate outside public alternatives")
                self.seen.append((selected[kind],candidate[kind]))
            return selected

        def selector(self,kind,fn,*args):
            self.capture=kind
            self.seen=[]
            try:
                result=fn(*args)
                self.pending=(kind,self.seen[:])
                return result
            finally:
                self.capture=None

        def select_energy_target(self,p):
            return self.selector("attach",super().select_energy_target,p)

        def _retreat_option(self,b):
            return self.selector("retreat",super()._retreat_option,b)

        def _coordinate_action(self,b,kind,proposed):
            chosen=super()._coordinate_action(b,kind,proposed)
            p=b.players[b.current]
            kind=BOUNDARY.get(kind)
            pending,self.pending=self.pending,None
            if not pending or pending[0]!=kind or len(pending[1])!=1:
                return chosen
            a,c=pending[1][0]
            if slot(p,chosen)!=a or not allow(kind,a,c,mode):
                return chosen
            ensure_legal(b,kind,c)
            self.counts[kind]+=1
            return p.all_in_play()[c]

        def final_training_record(self,battle,seat):
            return dict(self.counts)

    Gated.__name__=mode
    return Gated

"""Extend frozen root search to earlier and later eligible hooks, not new rules.

One general root and one root per tactical kind per own turn. Cap the total
work explicitly; record missed opportunities on each actual trajectory.
"""
from collections import Counter
from time import perf_counter
from tools.teacher350 import KINDS,MAX_OPTIONS,safe
from tools.ismcts355 import run_game
from tools.rolling399 import Rolling,CAP,event
from tools.rolling404 import MatchedRolling

EXPANDED_CAP=16
TACTICAL=("retreat","attack")

def eligibility(b,kind,opts,selected):
    if kind not in KINDS or len(opts)<2:return None
    if selected not in opts:return "no_reference"
    if len(opts)>MAX_OPTIONS:return "option_limit"
    if not safe(b):return "unsafe"
    return "eligible"

def record_hook(ctl,status,kind,b,opts,before,visited):
    if status is None:return
    if status=="eligible":
        if len(ctl.anchors)>before:status="root"
        elif ctl.delegate and len(ctl.delegate.visited)>visited:status="suffix"
        elif len(ctl.anchors)>=ctl.cap:status="cap"
        else:status="delegate"
    ctl.hooks.append(dict(kind=kind,turn=b.turn,ordinal=ctl.ordinal,options=len(opts),status=status))

class ObservedFour(Rolling):
    """Frozen validated comparator with read-only opportunity accounting."""
    def __init__(self,args):
        super().__init__(args,CAP,False);self.hooks=[]
    def choose(self,b,kind,action,opts,selected,subtype):
        status=eligibility(b,kind,opts,selected)
        before=len(self.anchors);visited=len(self.delegate.visited) if self.delegate else 0
        ans=super().choose(b,kind,action,opts,selected,subtype)
        record_hook(self,status,kind,b,opts,before,visited)
        return ans

class Expanded(MatchedRolling):
    """Same evaluator, worlds, training, guard and confirmation as 404.
    Only which checkpoints receive a new root is changed.
    """
    def __init__(self,args,cap=EXPANDED_CAP):
        if type(cap) is not int or not 1<=cap<=EXPANDED_CAP:raise ValueError("Root cap")
        super().__init__(args);self.cap=cap;self.hooks=[]
    def choose(self,b,kind,action,opts,selected,subtype):
        status=eligibility(b,kind,opts,selected)
        before=len(self.anchors);visited=len(self.delegate.visited) if self.delegate else 0
        prior_kinds=[a["kind"] for a in self.anchors if a["turn"]==b.turn]
        category=lambda k:k if k in TACTICAL else "general"
        root_now=status=="eligible" and before<self.cap and category(kind) not in {category(k) for k in prior_kinds}
        if root_now:
            if b.current!=self.seat or b.finished or not b._in_turn:raise ValueError("Invalid new root")
            self.ordinal+=1
            rec=dict(event=event(b,kind,action,opts,selected,subtype,self.ordinal),state=self.snapshot(b))
            choice=self.evaluate(rec)
            self.anchors[-1]["same_turn"]=bool(prior_kinds)
            self.prefix.append(dict(rec,choice=choice))
            if kind!="support":self.expect(kind,action,b.turn,opts[choice])
        elif self.delegate is None:
            self.ordinal+=1;choice=selected
        else:
            d=self.delegate;d.ordinal=self.ordinal;changes=d.suffix_changes
            rec=dict(event=event(b,kind,action,opts,selected,subtype,self.ordinal+1),state=self.snapshot(b)) if status=="eligible" else None
            choice=d.choose(b,kind,action,opts,selected,subtype);self.ordinal=d.ordinal
            if len(d.visited)>visited:
                if rec is None:raise ValueError("Missing suffix checkpoint")
                self.prefix.append(dict(rec,choice=choice))
                self.anchors[-1]["suffix_nodes"]+=1
                self.anchors[-1]["suffix_changes"]+=d.suffix_changes-changes
        record_hook(self,status,kind,b,opts,before,visited)
        return choice

def compare(args):
    start=perf_counter()
    ctl=Expanded(args);out=run_game(args,ctl)
    ref=ObservedFour(args);old=run_game(args,ref)
    return dict(seed=args[5],expanded=out,four=old,anchors=ctl.anchors,four_anchors=ref.anchors,
        hooks=ctl.hooks,four_hooks=ref.hooks,simulations=ctl.rollouts,
        control_rollouts=ctl.control_rollouts,four_rollouts=ref.rollouts,seconds=perf_counter()-start)

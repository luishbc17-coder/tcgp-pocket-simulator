"""Multi-world evaluation of existing audited tactical decision boundaries.

No new game rules. Exact prefixes and existing legal-action enumerators are
used with matched future randomness, one altered action, and two horizons.
"""
from random import Random
from tools.oracle295 import Controller,probe_factory,observed_battle
from tools.teach300 import compact,context
from tools.resource325 import measure
from tools.turn310 import (options as support_options,find_goal,probabilities,heuristic,
    order_safe,perturb,DELEGATE,WORLDS)

KINDS=("attach","retreat","attack")
MAX_OPTIONS=8


def frozen_support(prior,lines):
    class Support(prior):
        def _targeted_search_supporter_when_useful(self,b):
            opts=support_options(b)
            goal=find_goal(b,lines) if len(opts)>1 and order_safe(b) else None
            if goal is not None:
                a=heuristic(probabilities(b,goal,opts))
                if a!=DELEGATE:
                    b.play_trainer(opts[a])
                    if not b.players[b.current].supporter_used:raise ValueError("Frozen support not used")
            return super()._targeted_search_supporter_when_useful(b)
    return Support


def attack_descriptor(a):
    # Fixed numeric descriptor; no future random outcome or hidden cards.
    if a is None:return [1.]+[0.]*18
    return [0.,float(a.damage)/200,len(a.cost)/5,*[0.]*16]


def feature(b,kind,selected,alternate,opts):
    if kind!="attack":return compact(b,kind,selected,alternate)
    a,c=attack_descriptor(opts[selected]),attack_descriptor(opts[alternate])
    return [context(b),[y-x for x,y in zip(a,c)]]


class Tactical(Controller):
    def __init__(self,seed,side,snapshot,record=None,alternate=None,world=None):
        super().__init__(seed,side,snapshot,record,alternate)
        self.world=world;self.capped={k:0 for k in KINDS};self.target_reached=False;self.start_points=None

    def choose(self,b,kind,action,opts,selected,subtype):
        self.ordinal+=1
        if kind not in KINDS or selected not in opts or len(opts)<2 or not order_safe(b):
            return selected
        if len(opts)>MAX_OPTIONS:
            self.capped[kind]+=1;return selected
        if b.current!=self.seat or b.finished or not b._in_turn:raise ValueError("Invalid decision boundary")
        event=dict(kind=kind,action=action,turn=b.turn,ordinal=self.ordinal,selected=selected,legal=list(opts),subtype=subtype)
        if self.record is not None:
            if self.ordinal!=self.record["event"]["ordinal"]:return selected
            if event!=self.record["event"] or self.snapshot(b)!=self.record["state"] or self.alternate not in opts:
                raise ValueError("Exact tactical prefix not reproduced")
            xs=[feature(b,kind,selected,k,opts) for k in opts]
            if xs!=self.record["features"]:raise ValueError("Tactical public feature mismatch")
            self.target_reached=True
            p,foe=b.players[self.seat],b.players[1-self.seat];self.start_points=p.points-foe.points
            self.expect(kind,action,b.turn,opts[self.alternate])
            perturb(b,self.seed_for_world,self.world)
            return self.alternate
        self.seen[kind]+=1
        if self.rng.randrange(self.seen[kind])!=0:return selected
        prev=self.active.get(kind)
        if prev and not prev["done"]:raise ValueError("Prior sampled action not executed")
        self.records[kind]=dict(event=event,state=self.snapshot(b),
            features=[feature(b,kind,selected,k,opts) for k in opts],alternatives=list(opts))
        self.expect(kind,action,b.turn,opts[selected])
        return selected


def play(prior,opponent,decks,zones,lines,seed,offset,base_battle,snapshot,record=None,alternate=None,world=None,plain=False):
    side=(offset//2)%2;first=side if offset%2==0 else 1-side
    decks=decks[::-1] if side else decks;zones=zones[::-1] if side else zones
    ctl=Tactical(seed,side,snapshot,record,alternate,world);ctl.seed_for_world=seed
    Support=frozen_support(prior,lines)
    agents=[opponent(lines),opponent(lines)]
    agents[side]=(Support if plain else probe_factory(Support,ctl))(lines)
    for a,roster in zip(agents,decks):
        if hasattr(a,"configure_own_deck"):a.configure_own_deck(roster)
    opening=tuple(getattr(a,"select_opening",None) for a in agents)
    extra=dict(opening_selectors=opening) if any(opening) else {}
    b=(base_battle if plain else observed_battle(base_battle,ctl))(*decks,*zones,seed=seed,force_first=first,
                                                                    collect_trace=False,**extra)
    own=None;reply=None
    while not b.finished:
        current=b.current;agents[current].play_turn(b)
        if ctl.target_reached:
            if current==side and own is None:own=measure(b,side,ctl.start_points)
            elif current!=side and own is not None and reply is None:reply=measure(b,side,ctl.start_points)
    ctl.finish()
    outcome="draw" if b.winner is None else "left" if b.winner==side else "right"
    if record is None:return ctl,outcome,snapshot(b) if offset==0 else None
    if not ctl.target_reached or own is None:raise ValueError("Missing tactical turn boundary")
    if reply is None:reply=own
    return dict(outcome=outcome,own=own,reply=reply)


def evaluate(prior,opponent,decks,zones,lines,seed,offset,battle,snapshot,record):
    args=(prior,opponent,decks,zones,lines,seed,offset,battle,snapshot)
    ev=record["event"]
    return dict(seed=seed,event=ev,features=record["features"],worlds=[
        dict(world=w,results=[play(*args,record,a,w) for a in ev["legal"]]) for w in range(WORLDS)])

"""Bounded, live search across consecutive existing decision boundaries.

This is a known-roster, approximate information-set pilot, not an exhaustive
turn planner. No new game rules. Exact private replay is used only to restore
a prefix; hidden partitions are canonicalized before any simulated action.
"""
from collections import Counter
from random import Random
from tools.oracle295 import Controller, observed_battle, attack_options
from tools.teach300 import teacher_probe
from tools.turn310 import options, find_goal, probabilities, heuristic, DELEGATE, order_safe

KINDS=("attach","retreat","attack","evolution","support")
DISCOVERY=24
CONFIRM=32
MAX_DECISIONS=2
MAX_OPTIONS=8
SCORE={"left":1.,"right":0.,"draw":.5}
MIN_GAP=2/DISCOVERY

def safe(b):
    # Conservative screen for known-order / hand-reveal effects. The known
    # opponent decklist and uniform unseen-card posterior are assumptions.
    return order_safe(b) and not any(any(s in str(e).casefold() for s in
        ("reveal","reveals","revealed","look at","looked at","opponent's hand",
         "opponents hand","view hand","shown hand")) for e in b.log)

def world_state(b,seed,ordinal,world):
    """Same synthetic information set for every alternative, no real order.
    The combined opponent hidden multiset is assumed inferable from a known
    roster less public cards. Actual hidden partition is deliberately erased.
    """
    rng=Random((seed<<32)^(ordinal<<20)^world^0x350118)
    p,foe=b.players[b.current],b.players[1-b.current]
    n=len(foe.hand)
    before=Counter(c.id for c in foe.hand+foe.deck)
    own=sorted(p.deck,key=lambda c:c.id);rng.shuffle(own);p.deck[:]=own
    hidden=sorted(foe.hand+foe.deck,key=lambda c:c.id);rng.shuffle(hidden)
    foe.hand[:]=hidden[:n];foe.deck[:]=hidden[n:]
    if Counter(c.id for c in foe.hand+foe.deck)!=before:raise ValueError("Hidden population changed")
    # Initial opposing preview has not yet been logged if it has never taken
    # a turn. Subsequent previews are recorded by the engine as visible data.
    if getattr(foe,"turns_taken",1)==0 and getattr(foe,"zone_next",None) is not None:
        foe.zone_next=rng.choice(foe.energy_types)
    b.rng.seed((seed<<24)^(ordinal<<14)^world^0x350b11)

def choose_best(values,ref):
    means=[sum(SCORE[x["outcome"]] for x in v)/len(v) for v in values]
    best=max(range(len(means)),key=lambda i:(means[i],i==ref,-i))
    return best if means[best]-means[ref]>=MIN_GAP-1e-12 else ref

def terminal(b,side):
    p,foe=b.players[side],b.players[1-side]
    return dict(outcome="draw" if b.winner is None else "left" if b.winner==side else "right",
        points=p.points-foe.points,energy=sum(len(m.energy) for m in p.all_in_play()),turn=b.turn)

class SearchController(Controller):
    def __init__(self,seed,seat,snapshot,script=(),target_world=None,pick=None,first_kind=None):
        super().__init__(seed,seat,snapshot)
        self.script=list(script);self.pos=0;self.target_world=target_world
        self.pick=pick;self.first_kind=first_kind;self.path=[];self.reports=[];self.capped=0

    def choose(self,b,kind,action,opts,selected,subtype):
        self.ordinal+=1
        if selected not in opts or len(opts)<2:return selected
        event=dict(kind=kind,action=action,turn=b.turn,ordinal=self.ordinal,
                   selected=selected,legal=list(opts),subtype=subtype)
        if self.pos<len(self.script) and self.ordinal==self.script[self.pos]["event"]["ordinal"]:
            item=self.script[self.pos]
            if event!=item["event"] or self.snapshot(b)!=item["state"] or item["choice"] not in opts:
                raise ValueError("Exact live-search prefix mismatch")
            self.pos+=1
            if self.pos==len(self.script) and self.target_world is not None:
                world_state(b,self.rng_seed,self.ordinal,self.target_world)
            choice=item["choice"]
        elif self.pick is not None and len(self.path)<MAX_DECISIONS and kind in KINDS and safe(b):
            if len(opts)>MAX_OPTIONS:
                self.capped+=1;return selected
            if not self.path and kind!=self.first_kind and b.turn<8:return selected
            if self.path and kind==self.path[-1]["event"]["kind"]:return selected
            if b.current!=self.seat or b.finished or not b._in_turn:raise ValueError("Illegal decision boundary")
            record=dict(event=event,state=self.snapshot(b))
            choice,report=self.pick(self.path,record)
            if choice not in opts:raise ValueError("Teacher chose illegal action")
            self.path.append(dict(record,choice=choice));self.reports.append(report)
        else:return selected
        if kind!="support":self.expect(kind,action,b.turn,opts[choice])
        return choice

    def finish(self):
        if self.pos!=len(self.script) or any(not e["done"] for e in self.active.values()):
            raise ValueError("Prefix or action execution not verified")

def search_probe(prior,ctl,lines):
    # Reuse audited hooks; preserve normal attack enumeration while adding
    # planned evolution boundaries from the previous audited probe.
    class Agent(teacher_probe(prior,ctl)):
        def _execute_selected(self,b,selected):
            opts=attack_options(b)
            idx=next((i for i,a in opts.items() if a is not None and a==selected),None)
            if idx is None:return prior._execute_selected(self,b,selected)
            choice=ctl.choose(b,"attack","attack",opts,idx,
                "multiple_attacks" if len(opts)>2 else "attack_or_pass")
            if choice is None:
                if not self._broken_bellow_before_pass(b):b.end_turn()
                return
            return prior._execute_selected(self,b,opts[choice])
        def _targeted_search_supporter_when_useful(self,b):
            opts=options(b)
            g=find_goal(b,lines) if len(opts)>1 and order_safe(b) else None
            ref=heuristic(probabilities(b,g,opts)) if g is not None else DELEGATE
            chosen=ctl.choose(b,"support","support",opts,ref,"early_draw")
            if chosen!=DELEGATE:
                b.play_trainer(opts[chosen])
                if not b.players[b.current].supporter_used:raise ValueError("Supporter not consumed")
            return prior._targeted_search_supporter_when_useful(self,b)
    return Agent

def play(prior,rival,decks,zones,lines,seed,offset,battle,snapshot,script=(),world=None,search=False,
         discovery=DISCOVERY,confirm=CONFIRM):
    side=(offset//2)%2;first=side if offset%2==0 else 1-side
    if search and (script or world is not None):raise ValueError("Nested live teacher")
    def evaluate(prefix,record):
        ev=record["event"];legal=ev["legal"];base=legal.index(ev["selected"])
        def branch(action,w):
            return play(prior,rival,decks,zones,lines,seed,offset,battle,snapshot,
                        [*prefix,dict(record,choice=action)],w)[0]
        vals=[[branch(a,w) for w in range(discovery)] for a in legal]
        # Discovery only. Independent confirmation results cannot select the action.
        best=choose_best(vals,base)
        rb=[branch(legal[base],10000+w) for w in range(confirm)]
        rc=rb if base==best else [branch(legal[best],10000+w) for w in range(confirm)]
        return legal[best],dict(kind=ev["kind"],turn=ev["turn"],ordinal=ev["ordinal"],
            legal=legal,baseline=base,chosen=best,discovery=vals,confirmation=[rb,rc],
            simulations=len(legal)*discovery+confirm*(1+(base!=best)))
    ctl=SearchController(seed,side,snapshot,script,world,evaluate if search else None,
                         KINDS[seed%len(KINDS)])
    ctl.rng_seed=seed
    ds=decks[::-1] if side else decks;zs=zones[::-1] if side else zones
    agents=[rival(lines),rival(lines)];agents[side]=search_probe(prior,ctl,lines)(lines)
    for a,d in zip(agents,ds):
        if hasattr(a,"configure_own_deck"):a.configure_own_deck(d)
    opening=tuple(getattr(a,"select_opening",None) for a in agents)
    extra=dict(opening_selectors=opening) if any(opening) else {}
    b=observed_battle(battle,ctl)(*ds,*zs,seed=seed,force_first=first,collect_trace=False,**extra)
    while not b.finished:agents[b.current].play_turn(b)
    ctl.finish()
    return terminal(b,side),ctl.reports,ctl.capped

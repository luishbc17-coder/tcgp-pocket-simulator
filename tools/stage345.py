"""Study intermediate progression using the existing card and engine APIs.

The previously validated stage-2 overlay remains unchanged; this study
samples only new goals where no stage-2 target is active. Replay changes
one choice, then resumes the frozen reference for the remainder.
"""
from random import Random
from tools.turn310 import (options,find_goal,probabilities,heuristic,public_context,
    order_safe,perturb,DELEGATE,WORLDS)


def intermediate(b):
    p=b.players[b.current];candidates=[]
    for i,mon in enumerate(p.all_in_play()):
        if mon.card.stage!=0:continue
        def serves(c):
            return c.kind=="pokemon" and c.stage==1 and c.evolves_from.casefold()==mon.hand_parent()
        if any(serves(c) for c in p.hand):continue
        targets=sorted({c.id for c in p.deck if serves(c)})
        if not targets:continue
        ready=p.turns_taken>1 and mon.entered_at!=b.turn and mon.evolved_at!=b.turn
        candidates.append((not ready,i,dict(slot=i,base_stage=0,target_stage=1,candy=False,
                                            ready=ready,targets=targets)))
    return min(candidates,key=lambda x:(x[0],x[1]))[2] if candidates else None


def measure(b,side,goal,mon,start):
    p,foe=b.players[side],b.players[1-side]
    evolved=any(x is mon and x.card.stage>=goal["target_stage"] for x in p.all_in_play())
    acquired=any(c.id in goal["targets"] for c in p.hand)
    return dict(goal_complete=int(evolved or acquired),evolved=int(evolved),point_diff=p.points-foe.points-start,
        energy=sum(len(x.energy) for x in p.all_in_play()),own_stage2=sum(x.card.stage==2 for x in p.all_in_play()))


def play(prior,opponent,decks,zones,lines,seed,offset,battle,snapshot,record=None,action=None,world=None,plain=False):
    side=(offset//2)%2;first=side if offset%2==0 else 1-side
    decks=decks[::-1] if side else decks;zones=zones[::-1] if side else zones
    rng=Random(seed^0x345)
    ordinal=eligible=0;chosen=None;capture=None;result=None;reached=False;used_turn=None
    class Agent(prior):
        def _targeted_search_supporter_when_useful(self,b):
            nonlocal ordinal,eligible,chosen,capture,reached,used_turn
            ordinal+=1
            opts=options(b);stage2=find_goal(b,lines) if len(opts)>1 and order_safe(b) and used_turn!=b.turn else None
            choice=DELEGATE
            if stage2 is not None:choice=heuristic(probabilities(b,stage2,opts))
            elif len(opts)>1 and order_safe(b) and used_turn!=b.turn and not plain:
                goal=intermediate(b)
                if goal is not None:
                    ctx=public_context(b,goal,opts,probabilities(b,goal,opts))
                    if record is not None and ordinal==record["ordinal"]:
                        if ctx!=record["context"] or snapshot(b)!=record["state"] or action not in opts:
                            raise ValueError("Exact intermediate decision prefix not reproduced")
                        reached=True;choice=action
                        p,foe=b.players[side],b.players[1-side]
                        capture=(goal,p.all_in_play()[goal["slot"]],p.points-foe.points)
                        perturb(b,seed,world)
                    elif record is None:
                        eligible+=1
                        if rng.randrange(eligible)==0:chosen=dict(ordinal=ordinal,state=snapshot(b),context=ctx)
            if choice!=DELEGATE:
                b.play_trainer(opts[choice]);used_turn=b.turn
                if not b.players[side].supporter_used:raise ValueError("Supporter not consumed")
            return super()._targeted_search_supporter_when_useful(b)
    agents=[opponent(lines),opponent(lines)];agents[side]=Agent(lines)
    for a,deck in zip(agents,decks):
        if hasattr(a,"configure_own_deck"):a.configure_own_deck(deck)
    opening=tuple(getattr(a,"select_opening",None) for a in agents)
    extra=dict(opening_selectors=opening) if any(opening) else {}
    b=battle(*decks,*zones,seed=seed,force_first=first,collect_trace=False,**extra)
    while not b.finished:
        current=b.current;agents[current].play_turn(b)
        if current==side and reached and result is None:result=measure(b,side,*capture)
    outcome="draw" if b.winner is None else "left" if b.winner==side else "right"
    if record is None:
        p,foe=b.players[side],b.players[1-side]
        return chosen,outcome,eligible,[p.points,foe.points,b.turn,sum(len(m.energy) for m in p.all_in_play())]
    if not reached or result is None:raise ValueError("Intermediate replay did not reach target")
    return dict(outcome=outcome,**result)


def evaluate(prior,opponent,decks,zones,lines,seed,offset,battle,snapshot,record):
    args=(prior,opponent,decks,zones,lines,seed,offset,battle,snapshot)
    ctx=record["context"]
    return dict(seed=seed,context=ctx,worlds=[dict(world=w,
        results={a:play(*args,record,a,w) for a in ctx["options"]}) for w in range(WORLDS)])

"""Audit unhandled resource decisions using the user's existing simulator.

Maintain the frozen repeated decision policy on both sides of an exact replay
boundary; vary only one legal early resource option. No fitting on holdout.
"""
from collections import Counter
from random import Random
from tools.turn310 import (options,find_goal,probabilities,heuristic,order_safe,
    DELEGATE,perturb,WORLDS)


def board(p):
    return [[m.card.stage,m.max_hp-m.damage,len(m.energy),m.card.points] for m in p.all_in_play()]


def public(b,opts,goal,probs):
    p,foe=b.players[b.current],b.players[1-b.current]
    return dict(turn=b.turn,points=[p.points,foe.points],hand_sizes=[len(p.hand),len(foe.hand)],
        deck_sizes=[len(p.deck),len(foe.deck)],own_board=board(p),foe_board=board(foe),
        hand_kinds=dict(Counter(c.kind for c in p.hand)),deck_kinds=dict(Counter(c.kind for c in p.deck)),
        hand_effects=dict(Counter(c.effect for c in p.hand if c.effect)),
        options=list(opts),goal=goal,completion_probability=probs,heuristic=DELEGATE,
        subtype="no_stage2_goal" if goal is None else "low_completion")


def measure(b,side,start_points):
    p,foe=b.players[side],b.players[1-side]
    own,other=board(p),board(foe)
    return dict(point_diff=p.points-foe.points-start_points,energy=sum(m[2] for m in own),
        own_stage2=sum(m[0]==2 for m in own),board_count=len(own),
        own_hp=sum(m[1] for m in own),foe_hp=sum(m[1] for m in other),
        hand_size=len(p.hand),hand_pokemon=sum(c.kind=="pokemon" for c in p.hand),
        hand_supporters=sum(c.kind=="supporter" for c in p.hand),remaining_deck=len(p.deck))


def play(prior,opponent,decks,zones,lines,seed,offset,battle,snapshot,record=None,action=None,world=None):
    side=(offset//2)%2;first=side if offset%2==0 else 1-side
    decks=decks[::-1] if side else decks;zones=zones[::-1] if side else zones
    rng=Random(seed^0x325)
    ordinal=eligible=0;selected=None;reached=False;start=None;turn_result=None;overrode_turn=None
    class Agent(prior):
        def _targeted_search_supporter_when_useful(self,b):
            nonlocal ordinal,eligible,selected,reached,start,overrode_turn
            ordinal+=1
            opts=options(b)
            if len(opts)>1 and order_safe(b) and overrode_turn!=b.turn:
                goal=find_goal(b,lines);probs=probabilities(b,goal,opts) if goal is not None else {}
                choice=heuristic(probs)
                if choice==DELEGATE:
                    ctx=public(b,opts,goal,probs)
                    if record is not None and ordinal==record["ordinal"]:
                        if ctx!=record["context"] or snapshot(b)!=record["state"] or action not in opts:
                            raise ValueError("Exact resource decision prefix not reproduced")
                        reached=True
                        p,foe=b.players[side],b.players[1-side];start=p.points-foe.points
                        perturb(b,seed,world);choice=action
                    elif record is None:
                        eligible+=1
                        if rng.randrange(eligible)==0:selected=dict(ordinal=ordinal,context=ctx,state=snapshot(b))
                if choice!=DELEGATE:
                    b.play_trainer(opts[choice]);overrode_turn=b.turn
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
        if current==side and reached and turn_result is None:turn_result=measure(b,side,start)
    outcome="draw" if b.winner is None else "left" if b.winner==side else "right"
    if record is None:return selected,outcome,eligible
    if not reached or turn_result is None:raise ValueError("Resource replay did not reach target")
    return dict(outcome=outcome,**turn_result)


def evaluate(prior,opponent,decks,zones,lines,seed,offset,battle,snapshot,record):
    ctx=record["context"];args=(prior,opponent,decks,zones,lines,seed,offset,battle,snapshot)
    return dict(seed=seed,context=ctx,worlds=[dict(world=w,results={
        a:play(*args,record,a,w) for a in ctx["options"]}) for w in range(WORLDS)])

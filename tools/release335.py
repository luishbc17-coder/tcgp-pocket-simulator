"""Compare existing selectable policies with a frozen experimental candidate.

All match starts are paired; only the candidate/reference intervention uses
an identical mid-turn replay. Terminal comparisons are not same-state labels.
"""
from tools.repeat320 import simulate
from tools.analysis335 import MODES


def plain(agent,opponent,decks,zones,lines,seed,offset,battle,snapshot):
    side=(offset//2)%2;first=side if offset%2==0 else 1-side
    decks=decks[::-1] if side else decks;zones=zones[::-1] if side else zones
    agents=[opponent(lines),opponent(lines)];agents[side]=agent(lines)
    for a,roster in zip(agents,decks):
        if hasattr(a,"configure_own_deck"):a.configure_own_deck(roster)
    opening=tuple(getattr(a,"select_opening",None) for a in agents)
    extra=dict(opening_selectors=opening) if any(opening) else {}
    b=battle(*decks,*zones,seed=seed,force_first=first,collect_trace=False,**extra)
    while not b.finished:agents[b.current].play_turn(b)
    p,foe=b.players[side],b.players[1-side]
    result="draw" if b.winner is None else "left" if b.winner==side else "right"
    return result,[p.points,foe.points,b.turn,sum(len(m.energy) for m in p.all_in_play())]


def compare(production,prior,opponent,decks,zones,lines,seed,offset,battle,snapshot):
    args=(opponent,decks,zones,lines,seed,offset,battle,snapshot)
    outputs={k:plain(production[k],*args) for k in MODES[:3]}
    old,ro,qo,eo,no=simulate(prior,*args,"reference")
    new,rn,qn,en,nn=simulate(prior,*args,"repeat")
    if ro!=rn[:1] or no!=0 or nn!=len(rn):raise ValueError("First paired intervention mismatch")
    if not ro and (old!=new or eo!=en):raise ValueError("No-intervention policy diverged")
    outputs["prior215"]=(old,eo);outputs["candidate320"]=(new,en)
    return dict(seed=seed,results={k:dict(outcome=v[0],end=v[1]) for k,v in outputs.items()},
        actions=[r["context"]["heuristic"] for r in rn],quality=[qo[0],qn[0]] if ro else None)

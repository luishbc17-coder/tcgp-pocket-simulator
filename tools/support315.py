"""Frozen 310 rule, at most one early-supporter intervention per game.

Compare an identical prefix, not candidate-versus-reference states that
already diverged. All other decisions and both hidden decks stay untouched
in the ordinary full-game benchmark.
"""
from tools.turn310 import options,find_goal,probabilities,public_context,order_safe,DELEGATE,turn_measure


def pair(prior,opponent,decks,zones,lines,seed,offset,battle,snapshot):
    side=(offset//2)%2
    first=side if offset%2==0 else 1-side
    decks=decks[::-1] if side else decks
    zones=zones[::-1] if side else zones

    def simulate(experimental,expected=None):
        selected=None;capture=None;ordinal=0;measure=None
        class Agent(prior):
            def _targeted_search_supporter_when_useful(self,b):
                nonlocal selected,capture,ordinal
                ordinal+=1
                if selected is None:
                    opts=options(b)
                    goal=find_goal(b,lines) if len(opts)>1 and order_safe(b) else None
                    if goal is not None:
                        ctx=public_context(b,goal,opts,probabilities(b,goal,opts))
                        action=ctx["heuristic"]
                        if action!=DELEGATE:
                            selected=dict(ordinal=ordinal,context=ctx,state=snapshot(b))
                            p,foe=b.players[side],b.players[1-side]
                            capture=(goal,p.all_in_play()[goal["slot"]],p.points-foe.points)
                            if experimental:
                                if expected is None or selected!=expected:
                                    raise ValueError("Identical decision state/RNG not reproduced")
                                b.play_trainer(opts[action])
                                if not p.supporter_used:raise ValueError("Supporter wasn't consumed")
                return super()._targeted_search_supporter_when_useful(b)
        agents=[opponent(lines),opponent(lines)]
        agents[side]=Agent(lines)
        for a,roster in zip(agents,decks):
            if hasattr(a,"configure_own_deck"):a.configure_own_deck(roster)
        opening=tuple(getattr(a,"select_opening",None) for a in agents)
        extra=dict(opening_selectors=opening) if any(opening) else {}
        b=battle(*decks,*zones,seed=seed,force_first=first,collect_trace=False,**extra)
        while not b.finished:
            current=b.current
            agents[current].play_turn(b)
            if current==side and capture is not None and measure is None:
                measure=turn_measure(b,side,*capture)
        p,foe=b.players[side],b.players[1-side]
        result="draw" if b.winner is None else "left" if b.winner==side else "right"
        end=[p.points,foe.points,b.turn,sum(len(m.energy) for m in p.all_in_play())]
        return result,selected,measure,end

    old,record,before,end0=simulate(False)
    new,other,after,end1=simulate(True,record)
    if record!=other:raise ValueError("Missing or divergent intervention")
    if record is None:
        if old!=new or end0!=end1 or before is not None or after is not None:
            raise ValueError("No-change game diverged")
        return dict(seed=seed,old=old,new=new,action=None,quality=None),None
    if before is None or after is None:raise ValueError("Missing same-turn measurement")
    return dict(seed=seed,old=old,new=new,action=record["context"]["heuristic"],
                quality=[before,after],ready=record["context"]["goal"]["ready"],
                candy=record["context"]["goal"]["candy"]),record

"""Evaluate repeated use of a frozen decision rule without learning on holdout.

Later alternatives share the exact full-policy prefix and the same future
worlds. They diverge at only the audited hook, then resume the common policy.
"""
from tools.turn310 import (options,find_goal,probabilities,public_context,order_safe,
    DELEGATE,turn_measure,perturb,WORLDS)


def simulate(prior,opponent,decks,zones,lines,seed,offset,battle,snapshot,mode,
             target=None,action=None,world=None):
    if mode not in ("reference","first","repeat"):raise ValueError("Unknown policy")
    side=(offset//2)%2
    first=side if offset%2==0 else 1-side
    decks=decks[::-1] if side else decks
    zones=zones[::-1] if side else zones
    ordinal=0;records=[];pending=None;quality=[];overrides=0;reached=False
    class Agent(prior):
        def _targeted_search_supporter_when_useful(self,b):
            nonlocal ordinal,pending,overrides,reached
            ordinal+=1
            if pending is not None or (mode!="repeat" and records):
                return super()._targeted_search_supporter_when_useful(b)
            opts=options(b)
            goal=find_goal(b,lines) if len(opts)>1 and order_safe(b) else None
            if goal is not None:
                ctx=public_context(b,goal,opts,probabilities(b,goal,opts))
                choice=ctx["heuristic"]
                if choice!=DELEGATE:
                    rec=dict(ordinal=ordinal,context=ctx,state=snapshot(b))
                    records.append(rec)
                    p,foe=b.players[side],b.players[1-side]
                    pending=(goal,p.all_in_play()[goal["slot"]],p.points-foe.points)
                    if target is not None and ordinal==target["ordinal"]:
                        if rec!=target or action not in opts:
                            raise ValueError("Exact repeated-policy prefix not reproduced")
                        reached=True;choice=action;perturb(b,seed,world)
                    if mode!="reference" and choice!=DELEGATE:
                        b.play_trainer(opts[choice])
                        if not p.supporter_used:raise ValueError("Supporter not used")
                        overrides+=1
            return super()._targeted_search_supporter_when_useful(b)
    agents=[opponent(lines),opponent(lines)];agents[side]=Agent(lines)
    for a,deck in zip(agents,decks):
        if hasattr(a,"configure_own_deck"):a.configure_own_deck(deck)
    opening=tuple(getattr(a,"select_opening",None) for a in agents)
    extra=dict(opening_selectors=opening) if any(opening) else {}
    b=battle(*decks,*zones,seed=seed,force_first=first,collect_trace=False,**extra)
    while not b.finished:
        current=b.current;agents[current].play_turn(b)
        if current==side and pending is not None:
            quality.append(turn_measure(b,side,*pending));pending=None
    p,foe=b.players[side],b.players[1-side]
    outcome="draw" if b.winner is None else "left" if b.winner==side else "right"
    end=[p.points,foe.points,b.turn,sum(len(m.energy) for m in p.all_in_play())]
    if len(records)!=len(quality):raise ValueError("Missing turn measure")
    if target is not None:
        if not reached:raise ValueError("Target hook not reached")
        i=next(i for i,r in enumerate(records) if r["ordinal"]==target["ordinal"])
        return dict(outcome=outcome,**quality[i])
    return outcome,records,quality,end,overrides


def triple(prior,opponent,decks,zones,lines,seed,offset,battle,snapshot):
    args=(prior,opponent,decks,zones,lines,seed,offset,battle,snapshot)
    base,first,repeat=(simulate(*args,mode) for mode in ("reference","first","repeat"))
    old,r0,q0,e0,n0=base;one,r1,q1,e1,n1=first;all_,rr,qr,er,nr=repeat
    if r0!=r1 or r1!=rr[:1] or n0!=0 or n1!=len(r1) or nr!=len(rr):
        raise ValueError("First intervention differs")
    if q1!=qr[:1]:raise ValueError("First turn quality differs")
    if not r0 and (old!=one or e0!=e1):raise ValueError("No-change reference diverged")
    if nr<=1 and (one!=all_ or e1!=er):raise ValueError("No additional intervention; policy diverged")
    row=dict(seed=seed,old=old,new=one,repeat=all_,action=r0[0]["context"]["heuristic"] if r0 else None,
             quality=[q0[0],q1[0]] if r0 else None,actions=[r["context"]["heuristic"] for r in rr],
             turns=[r["context"]["turn"] for r in rr],end=[e0,e1,er])
    if r0:row.update(ready=r0[0]["context"]["goal"]["ready"],candy=r0[0]["context"]["goal"]["candy"])
    return row,rr[1:]


def audit_later(prior,opponent,decks,zones,lines,seed,offset,battle,snapshot,rec):
    ctx=rec["context"];args=(prior,opponent,decks,zones,lines,seed,offset,battle,snapshot)
    return dict(seed=seed,ordinal=rec["ordinal"],context=ctx,
        worlds=[dict(world=w,results={a:simulate(*args,"repeat",target=rec,action=a,world=w)
                for a in ctx["options"]}) for w in range(WORLDS)])

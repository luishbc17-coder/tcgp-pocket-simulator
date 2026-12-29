"""Multi-world early draw-supporter comparisons at an actual pre-evolution boundary.

One sampled decision state per game, same full-state replay prefix. Worlds
randomize only remaining deck order and future RNG; hands/board/multisets
stay fixed. This is a controlled sensitivity study, NOT a full hidden-info
posterior or global optimum. Candidate ranks from own known composition only.
"""
from collections import Counter
from itertools import combinations
from math import comb
from random import Random

EFFECTS=("research","copycat","serena_mega_search","serenas_choice")
DELEGATE="delegate"
ACTIONS=(DELEGATE,*EFFECTS)
DISCOVERY=12
CONFIRM=12
WORLDS=DISCOVERY+CONFIRM
MAX_STATES=24
MIN_PROB=.40
ORDER_MARKERS=("top card","top-deck","top cards","reorders","keeps order",
               "to bottom","bottom of","pokédex","pokedex","rotom dex","hiker","morty")


def hit(n,k,d):
    if not 0<=k<=n or not 0<=d<=n:raise ValueError("Invalid draw population")
    return 1-(comb(n-k,d)/comb(n,d) if n-k>=d else 0)


def joint(n,a,b,d):
    if a+b>n:raise ValueError("Overlapping target groups")
    miss=lambda k:comb(n-k,d)/comb(n,d) if n-k>=d else 0
    # Inclusion-exclusion can produce -1e-16 when the exact result is 0.
    return min(1.,max(0.,1-miss(a)-miss(b)+miss(a+b)))


def options(b):
    p=b.players[b.current]
    if b.finished or not b._in_turn or p.supporter_used or p.trainer_locked or not p.deck:
        return {}
    result={DELEGATE:None}
    for effect in EFFECTS:
        card=next((c for c in p.playable_hand() if c.kind=="supporter" and c.effect==effect),None)
        if card and (effect!="serena_mega_search" or any(c.is_mega_ex for c in p.deck)):
            result[effect]=card
    return result


def find_goal(b,lines):
    p=b.players[b.current]
    candy=sum(c.effect=="rare_candy" for c in p.hand)
    candidates=[]
    for i,mon in enumerate(p.all_in_play()):
        stage=mon.card.stage
        if stage not in (0,1) or (stage==0 and (not candy or p.item_locked)):continue
        def serves(c):
            if c.kind!="pokemon" or c.stage!=2:return False
            parent=c.evolves_from.casefold()
            return parent==mon.hand_parent() if stage==1 else lines.get(parent,"").casefold()==mon.card.name.casefold()
        if any(serves(c) for c in p.hand):continue
        targets=sorted({c.id for c in p.deck if serves(c)})
        if not targets:continue
        ready=p.turns_taken>1 and mon.entered_at!=b.turn and mon.evolved_at!=b.turn
        candidates.append((not ready,i,dict(slot=i,base_stage=stage,candy=stage==0,
                           ready=ready,targets=targets)))
    return min(candidates,key=lambda x:(x[0],x[1]))[2] if candidates else None


def probabilities(b,goal,opts):
    p,foe=b.players[b.current],b.players[1-b.current]
    deck=list(p.deck) # unordered composition own player can track, not draw order
    target=lambda c:c.id in goal["targets"]
    n=len(deck);k=sum(target(c) for c in deck)
    out={}
    for action,card in opts.items():
        if action==DELEGATE:continue
        if action=="research":
            out[action]=hit(n,k,min(n,2,max(0,11-len(p.hand))))
        elif action=="copycat":
            hand=list(p.hand);hand.remove(card)
            cards=deck+hand
            d=min(10,len(foe.hand),len(cards))
            a=sum(target(c) for c in cards)
            candy=sum(c.effect=="rare_candy" for c in cards)
            out[action]=joint(len(cards),a,candy,d) if goal["candy"] else hit(len(cards),a,d)
        elif action=="serena_mega_search":
            pool=[c for c in deck if c.is_mega_ex]
            out[action]=sum(target(c) for c in pool)/len(pool)
        elif action=="serenas_choice":
            # Existing resolver selects highest kind/stage/HP among 3 revealed
            # cards, breaking ties by revealed order. Enumerate unordered sets
            # with uniform tie order, rather than looking at actual top cards.
            def rank(c):return ({"pokemon":4,"item":3,"supporter":2,"tool":1}.get(c.kind,0),c.stage,c.hp)
            total=0.;count=0
            for choice in combinations(deck,min(3,n)):
                best=max(map(rank,choice))
                tied=[c for c in choice if rank(c)==best]
                total+=sum(target(c) for c in tied)/len(tied)
                count+=1
            out[action]=total/count
    return out


def heuristic(probs):
    if not probs:return DELEGATE
    choice=max(probs,key=lambda k:(probs[k],-ACTIONS.index(k)))
    return choice if probs[choice]>=MIN_PROB else DELEGATE


def public_context(b,goal,opts,probs):
    p,foe=b.players[b.current],b.players[1-b.current]
    return dict(turn=b.turn,points=[p.points,foe.points],hand_sizes=[len(p.hand),len(foe.hand)],
                remaining_deck=len(p.deck),candy_count=sum(c.effect=="rare_candy" for c in p.hand),
                target_count=sum(c.id in goal["targets"] for c in p.deck),
                own_board=[[m.card.stage,m.max_hp-m.damage,len(m.energy),m.card.points] for m in p.all_in_play()],
                foe_board=[[m.card.stage,m.max_hp-m.damage,len(m.energy),m.card.points] for m in foe.all_in_play()],
                goal=goal,options=list(opts),completion_probability=probs,heuristic=heuristic(probs))


def order_safe(b):
    # Conservative screening: don't perturb trajectories with tracked prior
    # inspection/reorder effects. Not a comprehensive belief-state model.
    return not any(mark in str(event).casefold() for event in b.log for mark in ORDER_MARKERS)


def perturb(b,seed,world):
    # Identical perturbation across alternatives of a single world. No future
    # world information is made available to the heuristic.
    orders=Random((seed<<16)^world^0x310f00d)
    for p in b.players:
        before=Counter(c.id for c in p.deck)
        orders.shuffle(p.deck)
        if Counter(c.id for c in p.deck)!=before:raise ValueError("Deck composition changed")
    b.rng.seed((seed<<20)^world^0x51a0b0)


def turn_measure(b,side,goal,mon,start_points):
    p,foe=b.players[side],b.players[1-side]
    evolved=any(x is mon and x.card.stage==2 for x in p.all_in_play())
    combo=any(c.id in goal["targets"] for c in p.hand) and (not goal["candy"] or any(c.effect=="rare_candy" for c in p.hand))
    return dict(goal_complete=int(evolved or combo),evolved=int(evolved),
        point_diff=(p.points-foe.points)-start_points,energy=sum(len(x.energy) for x in p.all_in_play()),
        own_stage2=sum(x.card.stage==2 for x in p.all_in_play()))


def play(prior,opponent,decks,zones,lines,seed,offset,base_battle,snapshot,record=None,action=None,world=None):
    side=(offset//2)%2
    first=side if offset%2==0 else 1-side
    decks=decks[::-1] if side else decks
    zones=zones[::-1] if side else zones
    rng=Random(seed^0x310)
    selected=None
    ordinal=0
    eligible=0
    reached=False
    capture=None
    turn_stats=None
    class Probe(prior):
        def _targeted_search_supporter_when_useful(self,b):
            nonlocal selected,ordinal,eligible,reached,capture
            ordinal+=1
            if reached:
                return super()._targeted_search_supporter_when_useful(b)
            opts=options(b)
            goal=find_goal(b,lines) if len(opts)>1 and order_safe(b) else None
            if record is not None and ordinal==record["ordinal"]:
                if goal is None or snapshot(b)!=record["state"]:
                    raise ValueError("Exact pre-supporter state/RNG not reproduced")
                context=public_context(b,goal,opts,probabilities(b,goal,opts))
                if context!=record["context"] or action not in opts:
                    raise ValueError("Replayed legal choices or public goal differ")
                p,foe=b.players[side],b.players[1-side]
                capture=(goal,p.all_in_play()[goal["slot"]],p.points-foe.points)
                reached=True
                perturb(b,seed,world)
                if action!=DELEGATE:
                    b.play_trainer(opts[action])
                    if not p.supporter_used:raise ValueError("Supporter was not consumed")
                return super()._targeted_search_supporter_when_useful(b)
            if record is None and goal is not None:
                eligible+=1
                if rng.randrange(eligible)==0:
                    ctx=public_context(b,goal,opts,probabilities(b,goal,opts))
                    selected=dict(ordinal=ordinal,state=snapshot(b),context=ctx)
            return super()._targeted_search_supporter_when_useful(b)
    agents=[opponent(lines),opponent(lines)]
    agents[side]=Probe(lines)
    for a,roster in zip(agents,decks):
        if hasattr(a,"configure_own_deck"):a.configure_own_deck(roster)
    opening=tuple(getattr(a,"select_opening",None) for a in agents)
    extra=dict(opening_selectors=opening) if any(opening) else {}
    b=base_battle(*decks,*zones,seed=seed,force_first=first,collect_trace=False,**extra)
    while not b.finished:
        current=b.current
        agents[current].play_turn(b)
        if current==side and reached and turn_stats is None:
            turn_stats=turn_measure(b,side,*capture)
    result="draw" if b.winner is None else "left" if b.winner==side else "right"
    if record is None:return selected,result,eligible
    if not reached or turn_stats is None:raise ValueError("Intervention boundary not reached")
    return dict(outcome=result,**turn_stats)


def evaluate(prior,opponent,decks,zones,lines,seed,offset,battle,snapshot,record):
    ctx=record["context"]
    worlds=[]
    for w in range(WORLDS):
        outcomes={action:play(prior,opponent,decks,zones,lines,seed,offset,battle,snapshot,record,action,w)
                  for action in ctx["options"]}
        worlds.append(dict(world=w,results=outcomes))
    return dict(seed=seed,context=ctx,worlds=worlds)

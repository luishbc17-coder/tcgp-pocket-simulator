"""Experimental recombination of measured one-copy neighbors.
Only search-phase observations are used; the package must be simulated afresh.
"""
from collections import Counter
from itertools import combinations


def single_change(base, child):
    a, b = Counter(base), Counter(child)
    drops, adds = list((a-b).elements()), list((b-a).elements())
    if len(drops)==len(adds)==1:
        return drops[0], adds[0]
    return None


def combined(base, first, second):
    """Combine two distinct, non-cancelling changes without borrowing copies."""
    a, b = single_change(base, first), single_change(base, second)
    if not a or not b or a == b or {a[0], b[0]} & {a[1], b[1]}:
        return None
    cards = Counter(base)
    for old, new in (a,b):
        cards[old] -= 1
        cards[new] += 1
    if min(cards.values()) < 0:
        return None
    return dict(+cards)


def paired_changes(parent, child):
    """Search-only recovered losses and lost wins on matching simulation blocks."""
    before, after = parent['screen']['rivals'], child['screen']['rivals']
    recovered, regressed = set(), set()
    if not before or len(before) != len(after):
        return recovered, regressed
    for index, (a,b) in enumerate(zip(before, after)):
        x,y=a.get('round_outcomes'),b.get('round_outcomes')
        if (a['name']!=b['name'] or a.get('round_seed') is None
                or a.get('round_seed')!=b.get('round_seed')
                or a.get('round_offset',0)!=b.get('round_offset',0)
                or not x or not y or len(x)!=len(y)
                or any(v not in ('left','right','draw') for v in list(x)+list(y))):
            return set(), set()
        recovered.update((index,i) for i,(p,q) in enumerate(zip(x,y)) if p!='left' and q=='left')
        regressed.update((index,i) for i,(p,q) in enumerate(zip(x,y)) if p=='left' and q!='left')
    return recovered, regressed


def recovery_set(parent, child):
    return paired_changes(parent, child)[0]


def propose_packages(parent, neighbors, valid, seen, limit=4):
    """Rank complementary packages by observed merit and distinct recoveries.

    This ranking is a search heuristic, not a predicted win rate. Keep a bounded
    neighborhood, with diversity by both incoming and outgoing cards.
    """
    base=parent['cards']
    unique={tuple(sorted(r['cards'].items())):r for r in neighbors if single_change(base,r['cards'])}
    order=sorted(unique.values(),key=lambda r:(r['score'],tuple(sorted(r['cards'].items()))),reverse=True)[:16]
    effects={id(r):paired_changes(parent,r) for r in order}
    ranked=[]
    for a,b in combinations(order,2):
        cards=combined(base,a['cards'],b['cards'])
        if cards is None: continue
        sig=tuple(sorted(cards.items()))
        if seen(sig) or not valid(cards):continue
        ra, la = effects[id(a)]
        rb, lb = effects[id(b)]
        # Prefer distinct recoveries, but penalize repeatedly harming the very
        # same wins. Individual merit already accounts for total win changes.
        denominator=max(1,parent['screen']['games'])
        distinct=len(ra ^ rb)/denominator
        repeated_harm=len(la & lb)/denominator
        score=a['score']+b['score']-2*parent['score']+.25*distinct-.25*repeated_harm
        ranked.append((score,sig,cards,a,b))
    ranked.sort(key=lambda r:(-r[0],r[1]))
    result=[]; used=set()
    for _,sig,cards,a,b in ranked:
        if sig in used:continue
        used.add(sig);result.append((cards,a,b))
        if len(result)>=limit:break
    return result

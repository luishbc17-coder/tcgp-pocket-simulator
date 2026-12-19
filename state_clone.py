"""Clone mutable engine state while sharing only proven immutable card data.

A frozen dataclass alone is not enough: callers can still supply a list in a
tuple-annotated field. Unexpected payloads or subclasses use ordinary deepcopy.
No hidden state is added; callers choose the public/sampled Player first.
"""
from copy import deepcopy
from battle_engine import Attack, Card


def _immutable(value):
    kind=type(value)
    if kind in (str,int,bool,float,type(None)):
        return True
    if kind is tuple:
        return all(_immutable(x) for x in value)
    if kind is Attack:
        return all(_immutable(x) for x in vars(value).values())
    return False


def clone_player(player):
    """Keep every mutable field isolated, including future/unknown fields."""
    memo={}
    seen=set()
    def card(c):
        identity=id(c)
        if identity in seen:return
        seen.add(identity)
        if type(c) is Card and all(_immutable(v) for v in vars(c).values()):
            memo[identity]=c

    for zone in (player.deck,player.hand,player.starting_roster,
                 player.discarded_pokemon,player.discarded_bench_cards,
                 player.discarded_items,player.discarded_tools):
        for c in zone:card(c)
    for mon in player.all_in_play():
        card(mon.card)
        card(mon.tool)
        for c in mon.pre_evolutions:card(c)
    return deepcopy(player,memo)

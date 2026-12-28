"""Enumerate immediate legal mobility choices at an in-turn checkpoint.

Only direct retreat is represented; item/supporter-assisted lines are
intentionally not inferred as legal until the full action sequencer exists.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class LegalMobilityAction:
    action_id: str
    kind: str
    bench_index: int | None
    energy_cost: int


def enumerate_direct_mobility(battle):
    if battle.finished or not battle._in_turn:
        raise ValueError("Requires an unfinished active turn")
    p = battle.players[battle.current]
    actions = [LegalMobilityAction("stay", "stay", None, 0)]
    active = p.active
    if active is None or p.retreated or not active.can_retreat:
        return actions
    cost = battle.retreat_cost(active, p.bench, p.retreat_discount, battle.stadium)
    if len(active.energy) < cost:
        return actions
    for index, _ in enumerate(p.bench):
        actions.append(LegalMobilityAction(f"retreat:{index}", "retreat", index, cost))
    return actions


def apply_direct_mobility(battle, action):
    legal = {a.action_id: a for a in enumerate_direct_mobility(battle)}
    if action.action_id not in legal or action != legal[action.action_id]:
        raise ValueError("Illegal or stale mobility action")
    if action.kind == "retreat":
        battle.retreat(battle.players[battle.current].bench[action.bench_index])

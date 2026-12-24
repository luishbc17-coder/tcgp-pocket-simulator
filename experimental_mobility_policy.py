"""Build experimental mobility candidates from public, legal battle state.

Conservative one-turn estimates: no hidden hand, deck, or RNG inspection.
The experimental policy is deliberately opt-in and never mutates the battle
while scoring candidates.
"""
from legal_mobility_actions import enumerate_direct_mobility, apply_direct_mobility
from tactical_mobility_experiment import MobilityCandidate, rank_legal_candidates
from battle_engine import RuleAgent


def _attack_readiness(battle, attacker, defender, board):
    if attacker is None or defender is None or not attacker.can_attack:
        return 0.0
    legal = [attack for attack in battle.available_attacks(attacker, board)
             if battle.can_pay_energy(attacker, attack, defender)]
    if not legal:
        return 0.0
    hp = max(1, defender.max_hp - defender.damage)
    best = max(RuleAgent.attack_utility(attacker, defender, board[1:], attack)
               for attack in legal)
    return min(1.0, max(0.0, best / hp))


def _ko_risk(battle, defender, enemy):
    if defender is None or enemy is None or not enemy.can_attack:
        return 0.0
    attacks = [attack for attack in battle.available_attacks(
        enemy, battle.players[1 - battle.current].all_in_play())
        if battle.can_pay_energy(enemy, attack, defender)]
    if not attacks:
        return 0.0
    hp = max(1, defender.max_hp - defender.damage)
    # This is a conservative *immediate* threat estimate, not a probability.
    maximum = max(RuleAgent.attack_utility(
        enemy, defender, battle.players[1 - battle.current].bench, attack)
        for attack in attacks)
    return min(1.0, max(0.0, maximum / hp))


def mobility_candidates(battle):
    """Return candidates matching the engine's currently legal direct actions."""
    actions = enumerate_direct_mobility(battle)
    p = battle.players[battle.current]
    enemy = battle.players[1 - battle.current].active
    candidates = []
    for action in actions:
        incoming = p.active if action.kind == "stay" else p.bench[action.bench_index]
        board = [incoming] + [m for m in p.all_in_play() if m is not incoming]
        risk = _ko_risk(battle, incoming, enemy)
        readiness = _attack_readiness(battle, incoming, enemy, board)
        cost = min(1.0, action.energy_cost / max(1, len(p.active.energy)))
        candidates.append(MobilityCandidate(action.action_id, True, risk, readiness, cost))
    return candidates


def choose_experimental_mobility(battle):
    """Pure decision; the caller chooses whether to apply the legal action."""
    return rank_legal_candidates(mobility_candidates(battle))[0]


def apply_experimental_mobility(battle):
    """Opt-in application, with legality checked again immediately before use."""
    choice = choose_experimental_mobility(battle)
    action = next(a for a in enumerate_direct_mobility(battle)
                  if a.action_id == choice.action_id)
    apply_direct_mobility(battle, action)
    return choice.action_id

"""Aggregate the owner's starting cards without reading identities or game state."""
from battle_engine import ALL_BENCH_HIT, METEOR_PROFILES

FEATURES = (
    'basic', 'setup', 'control', 'bench_damage', 'energy_cost',
    'energy_acceleration', 'hp', 'damage',
)
_CONTROL = {
    'coin_paralyze', 'confuse_active', 'sleep_active', 'poison_and_sleep',
    'lock_retreat', 'item_lock_next_turn', 'trainer_lock_next_turn',
    'discard_opponent_supporter', 'push_down',
}
_BENCH = set(ALL_BENCH_HIT) | set(METEOR_PROFILES) | {
    'spread_40', 'dragon_darts', 'snipe_10_bench', 'snipe_20_bench',
    'water_snipe_130_discard', 'bench_only_30', 'bench_only_50',
}


def profile(cards):
    """Per-copy means. Setup measures evolution depth. Energy cost is the
    cheapest printed attack. Scale limits are stage 2, 4 energy, 200 HP
    and 150 printed damage. Effect coverage is limited to known handlers.
    """
    totals = [0.0] * len(FEATURES)
    count = 0
    for count, card in enumerate(cards, 1):
        attacks = card.attacks
        effects = {card.effect, card.ability, *(a.effect for a in attacks)}
        values = (
            card.kind == 'pokemon' and card.stage == 0,
            card.stage / 2,
            bool(effects & _CONTROL),
            bool(effects & _BENCH),
            min((len(a.cost) for a in attacks), default=0) / 4,
            any(effect.startswith('zone_') for effect in effects),
            card.hp / 200,
            max((a.damage for a in attacks), default=0) / 150,
        )
        for i, value in enumerate(values):
            totals[i] += min(1.0, max(0.0, value))
    return [total / count for total in totals] if count else totals

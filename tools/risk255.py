"""Public reply exposure and follow-up pressure for two existing proposals."""


def risk(p, foe, a, b, kind):
    """Return [loss_a, follow_up_a, loss_b, follow_up_b, reserve_energy].

    Loss is the fraction of remaining points conceded on a visible KO.
    Follow-up estimates how much of the remaining HP a repeat hit would
    cover if the attacker survives. It is not a guaranteed second attack.
    """
    if kind not in ("attach", "retreat"):
        raise ValueError("Unknown decision kind")
    board = p.all_in_play()
    hp = max(1, foe.active.max_hp - foe.active.damage)

    def features(plan):
        if plan["immediate_ko"] and (not foe.bench or p.points + foe.active.card.points >= 3):
            return [0.0, 0.0]
        if not plan["survives_worst_visible_reply"]:
            exposed = board[plan["retreat"] or 0]
            loss = exposed.card.points / max(1, 3 - foe.points) if p.bench else 1.0
            return [min(1.0, loss), 0.0]
        if plan["immediate_ko"]:
            return [0.0, 0.0]  # The next defender is unknown.
        damage = max(0.0, plan["current_damage"])
        return [0.0, min(1.0, damage / max(1, hp - damage))]

    # Energy concentration on the strongest charged reserve, capped at four.
    reserve = max((len(mon.energy) for mon in foe.bench), default=0)
    return features(a) + features(b) + [min(1.0, reserve / 4)]

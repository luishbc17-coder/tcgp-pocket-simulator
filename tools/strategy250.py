"""Classify the public tactical context shared by two legal plans."""


def strategy(p, foe, a, b, kind):
    """Return a symmetric label, without selecting a plan or reading hands."""
    if kind not in ("attach", "retreat"):
        raise ValueError("Unknown decision kind")
    if a["immediate_ko"] or b["immediate_ko"]:
        if p.points + foe.active.card.points >= 3 or not foe.bench:
            return "finish"
        return "attack"

    # An attachment plan can include a retreat, changing the exposed prize.
    board = p.all_in_play()
    for plan in (a, b):
        if not plan["survives_worst_visible_reply"]:
            exposed = board[plan["retreat"] or 0]
            if not p.bench or foe.points + exposed.card.points >= 3:
                return "defense"
    if a["survives_worst_visible_reply"] != b["survives_worst_visible_reply"]:
        return "defense"

    damage = a["current_damage"], b["current_damage"]
    if damage[0] != damage[1]:
        return "attack"
    if kind == "attach" and (not damage[0] or a["setup_bonus"] != b["setup_bonus"]):
        return "setup"
    # Equal pressure leaves positioning and resource conservation to decide.
    return "control"

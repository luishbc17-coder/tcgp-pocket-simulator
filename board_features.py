"""Shared board observations. Model-specific scaling stays in each adapter."""


def turn_scale(turn):
    return turn / 10


def score_scale(points):
    return points / 3


def stakes_scale(card_points):
    return card_points / 3


def bench_scale(bench):
    return len(bench) / 3


def energy_scale(count):
    return count / 3


def status_flag(status):
    return bool(status)


def position_side(board):
    active, *bench = board
    return [active['hp']/150, energy_scale(len(active['energy'])),
            status_flag(active['status']), stakes_scale(active['points']),
            bench_scale(bench), sum(m['hp'] for m in bench)/400,
            sum(len(m['energy']) for m in bench)/5]


def remaining_hp(mon):
    return mon.max_hp - mon.damage


def energy_count(mon):
    return len(mon.energy)

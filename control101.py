"""Experimental public-board supporter decisions on top of cycle 6.6."""
from dataclasses import dataclass, replace

from action_explore import supporter_options
from action_learning import legal
from action_tactics import execute_tactic, tactic_options
from development_model import _proof_feasible
from reply_search import Search
from turn_combo import _public_preview
from winning_turn import find_win


class EarlySabrina(Search):
    """Live version of the first eligible trainer intervention from cycle 10."""
    def __init__(self, line, log=None):
        super().__init__(line)
        self.seen_trainer = False
        self.control_log = [] if log is None else log

    def choose(self, b, p, k, chosen):
        prior = super().choose(b, p, k, chosen)
        if self.seen_trainer or b is None or k not in ('supporter', 'tactic'):
            return prior
        if k == 'supporter':
            self.seen_trainer = any(c is not None for c in supporter_options(b, p))
            return prior
        options = tactic_options(b, p)
        if options:
            self.seen_trainer = True
            if prior is None and p.hand[options[0][0]].effect == 'sabrina':
                self.control_log.append(dict(turn=b.turn, effect='sabrina'))
                return options[0]
        return prior


@dataclass(frozen=True)
class Position:
    ko: bool
    points: int
    remaining: int
    damage: float
    threat: float
    retreat_gap: int
    energy: int


def reply_damage(agent, b, defender, foe):
    """Allow one zone attachment for either retreat or attacking, never both."""
    active = foe.active
    gap = b.retreat_cost(active, foe.bench, 0, b.stadium) - len(active.energy)
    damage = 0
    for mon in foe.all_in_play():
        switch = mon is not active
        if switch and (gap > 1 or not active.can_retreat):
            continue
        bench = [m for m in foe.all_in_play() if m is not mon]
        additions = (None,) if switch and gap == 1 else (None, *foe.energy_types)
        for energy in additions:
            projected = replace(mon, energy=[*mon.energy, energy] if energy else list(mon.energy))
            if projected.status in ('asleep', 'paralyzed'):
                projected.status = ''
            response = agent._forecast(b, projected, defender, bench,
                                       promoted=switch, future=True)
            damage = max(damage, response['damage'])
    return damage


def position(agent, view):
    p, foe = view.players[view.current], view.players[1-view.current]
    a, target = p.active, foe.active
    # This is a projection, not a commitment to attach before the regular pilot.
    if legal(view, p, 'energy', a):
        a = replace(a, energy=[*a.energy, p.selected_energy])
    hit = agent._forecast(view, a, target, p.bench, owner=p)
    gap = view.retreat_cost(target, foe.bench, 0, view.stadium) - len(target.energy)
    return Position(hit['ko'], target.card.points, target.max_hp-target.damage,
                    hit['damage'], reply_damage(agent, view, a, foe), gap, len(target.energy))


def advantage(before, after, turn):
    """Rank explicit reasons to spend the turn's Supporter, else defer."""
    if before.ko:
        return None
    if after.ko:
        return (4, after.points, -after.threat), 'knockout'
    reduction = before.threat - after.threat
    if reduction >= 30 or (reduction > 0 and after.threat == 0):
        return (3, reduction, after.retreat_gap), 'delay'
    if reduction < 0:
        return None
    if (after.damage > 0 and after.remaining <= 2*after.damage
            and before.remaining > 2*before.damage):
        return (2, after.points, after.damage), 'expose'
    # Require a real cost to return to the old Active. Avoid helping a ready
    # attacker or spending a late Supporter on an otherwise neutral switch.
    if (after.retreat_gap > 0 and after.energy <= before.energy
            and after.damage >= before.damage and (turn <= 2 or before.energy > after.energy)):
        return (1, after.retreat_gap, before.energy-after.energy), 'tempo'
    return None


def select_control(agent, b):
    p = b.players[b.current]
    options = [o for o in tactic_options(b, p) if p.hand[o[0]].effect in ('sabrina', 'cyrus')]
    if not options:
        return None
    root = _public_preview(b)
    before = position(agent, root)
    if before.ko or (_proof_feasible(root) and find_win(root) is not None):
        return None
    best = None
    for choice in options:
        # Use the engine's own replacement for Sabrina. Only Cyrus directs a target.
        view = _public_preview(root)
        own, enemy = view.players[view.current], view.players[1-view.current]
        original_board = tuple(enemy.all_in_play())
        execute_tactic(view, own, choice)
        slot = next(i for i, mon in enumerate(original_board) if mon is enemy.active)
        if not slot or (choice[1] != -1 and choice[1] != slot):
            raise ValueError('Unexpected replacement slot')
        after = position(agent, view)
        result = advantage(before, after, b.turn)
        if result is None:
            continue
        rank, reason = result
        effect = p.hand[choice[0]].effect
        key = (rank, effect == 'sabrina', -slot)
        if best is None or key > best[0]:
            event = dict(turn=b.turn, effect=effect, slot=slot, reason=reason,
                         threat=[before.threat, after.threat], gap=after.retreat_gap)
            best = key, choice, event
    return best[1:] if best else None


class ControlPilot(Search):
    """At most one early override per game. Other decisions stay with Search."""
    def __init__(self, line, log=None):
        super().__init__(line)
        self.control_log = [] if log is None else log

    def choose(self, b, p, k, chosen):
        prior = super().choose(b, p, k, chosen)
        if (b is None or k != 'tactic' or prior is not None or self.control_log
                or p.supporter_used or p.trainer_locked or b.finished
                or not b.players[1-b.current].bench
                or not any(c.effect in ('sabrina', 'cyrus') for c in p.hand)):
            return prior
        result = select_control(self, b)
        if result is None:
            return prior
        choice, event = result
        self.control_log.append(event)
        return choice

"""Offline one-decision replays. Run with python loss_learning_c2.py cards.json."""
from collections import Counter, defaultdict
from dataclasses import replace
import json
from pathlib import Path
import sys

from batch_runner import run_technical_batch
from c2_training import TRAIN, CHECK
from gameplay_catalog import evolution_line_map
from matchup_compatibility import load_compiled_deck
from meta_decks import C2_SLUGS, get_preset
from pilot_ablation import _state
from strategic_agent import StrategicAgentV097

TRAIN_SEED = 73120000
CHECK_SEED = 73190000


def alternative(agent, battle, kind, proposed):
    p, foe = battle.players[battle.current], battle.players[1 - battle.current]
    if proposed is None or not foe.active or not p.bench:
        return None
    if kind == 'retreat':
        return 'stay', None
    if kind != 'energy' or not p.selected_energy:
        return None

    def gain(mon):
        def best(user):
            return max((agent.predicted_damage(user, foe.active, move, len(p.bench),
                                                 stadium=battle.stadium)
                        for move in user.available_attacks
                        if battle.can_pay_energy(user, move, foe.active)), default=0)
        return best(replace(mon, energy=[*mon.energy, p.selected_energy])) - best(mon)

    if proposed is not p.active:
        if p.active.can_attack and gain(p.active) > 0:
            return 'activate_now', p.active
        return None
    target = max(p.bench, key=gain)
    if gain(target) <= 0:
        return None
    return ('charge_reserve' if gain(p.active) > 0 else 'finish_reserve'), target


def fit(cases):
    # Count wins lost as well as gains. A draw is not a win.
    selected = []
    for name, counts in cases.items():
        gains = counts['right/left'] + counts['draw/left']
        losses = counts['left/right'] + counts['left/draw']
        if gains >= 5 and gains - losses >= 3:
            selected.append(name)
    return sorted(selected)


def play(args, seed, offset, mode, saved=None, allowed=()):
    events = {}
    class Probe(StrategicAgentV097):
        def _coordinate_action(self, battle, kind, proposed):
            if mode != 'collect' and events:
                return proposed
            option = alternative(self, battle, kind, proposed)
            if option is None:
                return proposed
            name, target = option
            if mode == 'collect':
                if name not in events:
                    events[name] = (battle.turn, _state(battle))
                return proposed
            if name not in allowed:
                return proposed
            if mode == 'replay' and saved != (battle.turn, _state(battle)):
                raise ValueError('State or RNG mismatch')
            events[name] = battle.turn
            return target

    result = run_technical_batch(*args, games=1, seed=seed, round_offset=offset,
        keep_replay=False, collect_details=False, collect_outcomes=True,
        agent_modes=('strategic', 'strategic'),
        agent_factories=(None if mode == 'control' else Probe, None),
        policy_ids=(mode, 'strategic'))
    if result['completed'] != 1 or (mode == 'replay' and len(events) != 1):
        raise RuntimeError((seed, offset, result['errors']))
    return result['round_outcomes'][0], events


def schedule(focus, rivals, base, games):
    for i, left in enumerate(focus):
        for j, right in enumerate(rivals):
            if left != right:
                for offset in range(games):
                    yield left, right, base + (i * len(rivals) + j) * games, offset


def evaluate(cards, *, runner=play, train_seed=TRAIN_SEED, check_seed=CHECK_SEED):
    line = evolution_line_map(cards)
    decks = {s: get_preset(s) for s in C2_SLUGS}
    compiled = {s: load_compiled_deck(d, cards) for s, d in decks.items()}

    def matchup(a, b):
        return compiled[a], compiled[b], tuple(decks[a]['energy_types']), tuple(decks[b]['energy_types']), line

    cases = defaultdict(Counter)
    examples = {}
    baseline = Counter()
    pool = [s for s in C2_SLUGS if s not in CHECK]
    for a, b, seed, offset in schedule(TRAIN, pool, train_seed, 4):
        args = matchup(a, b)
        original, events = runner(args, seed, offset, 'collect')
        baseline[original] += 1
        for name, saved in events.items():
            other, _ = runner(args, seed, offset, 'replay', saved, (name,))
            cases[name][original + '/' + other] += 1
            if original == 'right' and other == 'left':
                examples.setdefault(name, dict(deck=a, rival=b, seed=seed, offset=offset, turn=saved[0]))
    selected = fit(cases)
    yield dict(stage='training', seed=train_seed, baseline=baseline, cases=cases,
               recovered_examples=examples, selected=selected)
    if not selected:
        return
    paired, changes = Counter(), Counter()
    for a, b, seed, offset in schedule(CHECK, C2_SLUGS, check_seed, 8):
        args = matchup(a, b)
        control, _ = runner(args, seed, offset, 'control')
        candidate, events = runner(args, seed, offset, 'candidate', allowed=selected)
        paired[control + '/' + candidate] += 1
        changes.update(events.keys())
    yield dict(stage='check', seed=check_seed, selected=selected, results=paired, changes=changes)


if __name__ == '__main__':
    for row in evaluate(json.loads(Path(sys.argv[1]).read_text(encoding='utf8'))):
        print(json.dumps(row), flush=True)


class ActiveTempo(StrategicAgentV097):
    """Frozen experimental selection, first qualifying turn per game."""
    policy_name = 'active_tempo_c2'

    def __init__(self, line_map=None):
        super().__init__(line_map)
        self.changed = False

    def _coordinate_action(self, battle, kind, proposed):
        if not self.changed and kind == 'energy':
            option = alternative(self, battle, kind, proposed)
            if option and option[0] == 'activate_now':
                self.changed = True
                return option[1]
        return proposed

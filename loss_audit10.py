"""Offline loss diagnostics. One independent replay per eligible decision family."""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
import gzip
import hashlib
import json
from pathlib import Path
import sys

from action_explore import supporter_options
from action_tactics import tactic_options
from attack_search7 import options_for
from battle_engine import default_opening
from opening_model import basics
from pilot_ablation import _state
import reply_search as rs
from snapshot64 import FILES

BASES = (4500000000, 4600000000)
FAMILIES = ('opening', 'evolution', 'energy', 'retreat', 'attack', 'trainer')
OUTCOMES = ('left', 'right', 'draw')


def location(index):
    if index is None:
        return 'skip'
    return 'active' if index == 0 else 'bench'


def energy_alternative(agent, b, p, prior):
    """Highest projected route with a different manual attachment."""
    board = p.all_in_play()
    foe = b.players[1-b.current]
    candidates = []
    for slot, mon in enumerate(board):
        if mon is prior or not rs.legal(b, p, 'energy', mon):
            continue
        projected = list(board)
        projected[slot] = replace(mon, energy=[*mon.energy, p.selected_energy])
        route = agent._best_route(agent._routes(b, p, foe, projected, cards=False))
        candidates.append((route['score'], -slot))
    return board[-max(candidates)[1]] if candidates else prior


def retreat_alternative(agent, b, p, prior):
    if prior is not None:
        return None
    if not p.item_locked and any(c.effect == 'x_speed' for c in p.playable_hand()):
        return prior
    if not p.bench or not rs.legal(b, p, 'retreat', p.bench[0]):
        return prior
    routes = agent._routes(b, p, b.players[1-b.current], cards=False)
    choices = [r for r in routes if r['index'] > 0]
    if not choices:
        return prior
    best = max(choices, key=lambda r: r['score'])
    return rs.resolve_target(p, tuple(p.all_in_play()), best['index'])


class Trial:
    """Discovery captures checkpoints. A replay may switch only at its target."""
    def __init__(self, target=None, expected=None):
        self.target = target
        self.expected = expected
        self.found = {}
        self.switched = False

    def wants(self, family):
        if self.target is None:
            return family not in self.found
        return family == self.target and not self.switched

    def visit(self, family, state, event):
        if not self.wants(family):
            return False
        if self.target is None:
            self.found[family] = (state, event)
            return False
        if self.expected != (state, event):
            raise ValueError('Divergent replay prefix: ' + family)
        self.switched = True
        return True

    def decision(self, family, b, **details):
        p, foe = b.players[b.current], b.players[1-b.current]
        event = dict(turn=b.turn, points=[p.points, foe.points],
                     hp=[m.max_hp-m.damage for m in (p.active, foe.active)],
                     energy=[len(m.energy) for m in (p.active, foe.active)], **details)
        return self.visit(family, _state(b), event)


class Probe(rs.Search):
    def __init__(self, line, trial):
        super().__init__(line)
        self.trial = trial

    def select_opening(self, hand, roster, zone, first):
        prior = super().select_opening(hand, roster, zone, first)
        if self.trial.wants('opening'):
            others = [c for c in basics(hand) if c.id != prior.id]
            if others:
                alt = default_opening(others)
                event = dict(turn=0, first=first, before=prior.id, after=alt.id,
                             subtype='first' if first else 'second')
                if self.trial.visit('opening', (hand, roster, zone, first), event):
                    return alt
        return prior

    def _allow_default_evolution(self, battle, kind, mon):
        allowed = super()._allow_default_evolution(battle, kind, mon)
        if allowed and self.trial.wants('evolution'):
            index = rs.index_of(battle.players[battle.current], mon)
            if self.trial.decision('evolution', battle, subtype=kind, before=index, after=None):
                return False
        return allowed

    def _coordinate_action(self, b, kind, proposed):
        prior = super()._coordinate_action(b, kind, proposed)
        if kind not in ('energy', 'retreat') or not self.trial.wants(kind) or b.finished:
            return prior
        p = b.players[b.current]
        if not rs.legal(b, p, kind, prior):
            return prior
        alternative = energy_alternative if kind == 'energy' else retreat_alternative
        alt = alternative(self, b, p, prior)
        if alt is prior:
            return prior
        if not rs.legal(b, p, kind, alt):
            raise ValueError('Illegal alternative')
        old, new = rs.index_of(p, prior), rs.index_of(p, alt)
        label = location(old) + '_to_' + location(new)
        if self.trial.decision(kind, b, subtype=label, before=old, after=new):
            return alt
        return prior

    def _execute_selected(self, b, selected):
        if self.trial.wants('attack'):
            options = options_for(b)
            alt = next((a for a in options if a != selected), None)
            if selected in options and alt is not None:
                if self.trial.decision('attack', b, subtype='other_attack',
                                       before=options.index(selected), after=options.index(alt),
                                       effects=[selected.effect, alt.effect]):
                    selected = alt
        return super()._execute_selected(b, selected)

    def choose(self, b, p, k, chosen):
        prior = super().choose(b, p, k, chosen)
        if k not in ('supporter', 'tactic') or not self.trial.wants('trainer') or b is None:
            return prior
        if k == 'tactic':
            options = tactic_options(b, p)
            effect = lambda choice: p.hand[choice[0]].effect
        else:
            options = [c for c in supporter_options(b, p) if c is not None]
            effect = lambda choice: choice.effect
        if not options:
            return prior
        alt = options[0] if prior is None else None
        before = effect(prior) if prior is not None else 'defer'
        after = effect(alt) if alt is not None else 'defer'
        target = prior if prior is not None else alt
        if self.trial.decision('trainer', b, subtype=k, before=before, after=after,
                               slot=target[1] if k == 'tactic' else None):
            return alt
        return prior


def evaluate(task):
    i, j, seed, offset = task

    def play(factory):
        outcome = rs.common.run(i, j, seed, offset, 1, factory)[0][0]
        if outcome not in OUTCOMES:
            raise ValueError('Invalid outcome')
        return outcome

    reference = play(rs.Search)
    discovery = Trial()
    if play(lambda line: Probe(line, discovery)) != reference:
        raise ValueError('Instrumentation changed outcome')
    branches = {}
    for family, checkpoint in discovery.found.items():
        replay = Trial(family, checkpoint)
        outcome = play(lambda line: Probe(line, replay))
        if not replay.switched:
            raise ValueError('Unreached intervention: ' + family)
        branches[family] = dict(checkpoint[1], outcome=outcome, verified=True)
    return dict(deck=i, rival=j, seed=seed, offset=offset,
                reference=reference, branches=branches)


def outcomes(pairs):
    counts = Counter(pairs)
    return dict(tested=sum(counts.values()),
                losses=sum(counts['right', k] for k in OUTCOMES),
                wins=sum(counts['left', k] for k in OUTCOMES),
                recovered=counts['right', 'left'], lost=counts['left', 'right'],
                loss_to_draw=counts['right', 'draw'], win_to_draw=counts['left', 'draw'],
                draw_to_win=counts['draw', 'left'], draw_to_loss=counts['draw', 'right'])


def summarize(rows):
    seeds = set()
    by_family = {k: [] for k in FAMILIES}
    subgroups = {}
    recovered = Counter()
    for row in rows:
        seed = row['seed'] + row['offset']
        ref = row['reference']
        if seed in seeds or ref not in OUTCOMES or not row['branches'].keys() <= set(FAMILIES):
            raise ValueError('Invalid audit record or duplicate seed')
        seeds.add(seed)
        n = 0
        for family, event in row['branches'].items():
            if event['verified'] is not True or event['outcome'] not in OUTCOMES:
                raise ValueError('Unverified branch or invalid outcome')
            pair = (ref, event['outcome'])
            by_family[family].append(pair)
            key = family + '/' + event['subtype']
            subgroups.setdefault(key, []).append(pair)
            n += event['outcome'] == 'left'
        if ref == 'right':
            recovered[n] += 1
    trials = sum(map(len, by_family.values()))
    return dict(cases=len(rows), executions=2*len(rows)+trials, interventions=trials,
                reference=dict(Counter(r['reference'] for r in rows)),
                unique_recovered=sum(recovered.values())-recovered[0],
                multiple=sum(count for n, count in recovered.items() if n > 1),
                untested_losses=sum(r['reference']=='right' and not r['branches'] for r in rows),
                families={k: outcomes(v) for k, v in by_family.items()},
                subgroups={k: outcomes(v) for k, v in subgroups.items()})


def main(folder, output):
    root = Path(__file__).resolve().parent
    inputs = [str(Path(folder)/n) for n in FILES.values()]

    def fingerprints():
        return {name: hashlib.sha256((root/name).read_bytes()).hexdigest()
                for name in (Path(__file__).name, 'attack_search7.py', 'snapshot64.py')}

    spec, hashes = rs.preflight(root, inputs), fingerprints()
    tasks = [(i, j, base+s-rs.BASE, r) for base in BASES for i, j, s, r in rs.tasks()]
    if len(tasks) != 3280 or len({s+r for i, j, s, r in tasks}) != len(tasks):
        raise ValueError('Unexpected design')
    rows = []
    with ProcessPoolExecutor(7, initializer=rs.init, initargs=inputs) as pool:
        for row in pool.map(evaluate, tasks, chunksize=4):
            rows.append(row)
            if len(rows) % 410 == 0:
                print(len(rows), flush=True)
    if rs.preflight(root, inputs) != spec or fingerprints() != hashes:
        raise ValueError('Benchmark changed')
    result = dict(schema=1, reference='reply_search.Search', manifest=spec,
                  sha256=hashes, bases=BASES, overall=summarize(rows),
                  blocks=[summarize(rows[:1640]), summarize(rows[1640:])],
                  by_deck=[summarize([r for r in rows if r['deck']==i]) for i in range(42)],
                  glaceon=summarize([r for r in rows if r['deck'] in (7, 26, 41)]), rows=rows)
    with open(output, 'xb') as f:
        f.write(gzip.compress(json.dumps(result, allow_nan=False).encode(), mtime=0))
    print({k: v for k, v in result['overall'].items() if k != 'subgroups'})


if __name__ == '__main__':
    main(*sys.argv[1:])

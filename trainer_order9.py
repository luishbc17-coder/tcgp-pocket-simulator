"""Cycle 9. Test supporter priority against retreat search on fresh paired seeds."""
from concurrent.futures import ProcessPoolExecutor
import gzip
import hashlib
import json
from pathlib import Path
import sys
import time

import reply_search as rs
from development_model import _proof_feasible
from snapshot64 import FILES
from winning_turn import find_win

BASES = (4300000000, 4400000000)
DRAW = {'research', 'copycat'}
HEAL = {'irida', 'center_lady'}
SUPPORTED = DRAW | HEAL | {'cyrus', 'mars'}


def conflict(p, foe):
    if p.supporter_used or p.trainer_locked or not p.deck or not p.active or not foe.active:
        return {}
    cards = {c.effect: c for c in p.playable_hand() if c.kind == 'supporter'}
    if cards.keys() - SUPPORTED or not cards.keys() - DRAW:
        return {}
    if (('research' in cards and len(p.hand) <= 5) or
            ('copycat' in cards and len(foe.hand) >= len(p.hand) + 2)):
        return cards
    return {}


def priority(agent, b, cards):
    p, foe = b.players[b.current], b.players[1-b.current]
    active = p.active
    hit = agent._forecast(b, active, foe.active, p.bench, owner=p)
    if hit['ko']:
        return None
    if 'cyrus' in cards:
        candidates = [(m.card.points, len(m.energy), -i, m)
                      for i, m in enumerate(foe.bench) if m.damage > 0
                      and agent._forecast(b, active, m, p.bench, owner=p)['ko']]
        if candidates:
            _, _, neg_index, target = max(candidates)
            return 'cyrus', target, 1-neg_index
    if active.damage and HEAL.intersection(cards):
        hp = active.max_hp - active.damage
        threat = agent._threat(b, active, foe)
        if hp <= threat:
            if ('irida' in cards and 'water' in active.energy
                    and threat + 10*active.poisoned + 20*active.burned < hp + min(active.damage, 40)):
                return 'irida', None, 0
            if 'center_lady' in cards and threat < hp + min(active.damage, 30):
                return 'center_lady', active, 0
    if 'mars' in cards and foe.points >= 1 and len(foe.hand) - (3-foe.points) >= 3:
        return 'mars', None, None
    return None


class TrainerOrder(rs.Search):
    def __init__(self, line, log):
        super().__init__(line)
        self.events = log

    def _after_setup(self, b):
        if not b.finished and not self.events:
            p, foe = b.players[b.current], b.players[1-b.current]
            cards = conflict(p, foe)
            action = priority(self, b, cards) if cards else None
            if action and not (_proof_feasible(b) and find_win(b) is not None):
                effect, target, slot = action
                b.play_trainer(cards[effect], target=target)
                self.events.append(dict(turn=b.turn, effect=effect, slot=slot,
                                        held=sorted(DRAW.intersection(cards))))
        return super()._after_setup(b)


def evaluate(task):
    i, j, seed, offset = task
    events = []
    row = dict(deck=i, rival=j, seed=seed, offset=offset, events=events)
    arms = [('integrated', rs.Reference), ('reference', rs.Search),
            ('candidate', lambda line: TrainerOrder(line, events))]
    shift = (i+j+offset) % 3
    for label, factory in arms[shift:] + arms[:shift]:
        start = time.process_time()
        row[label] = rs.common.run(i, j, seed, offset, 1, factory)[0][0]
        row[label+'_cpu'] = time.process_time() - start
    if len(events) > 1 or (not events and row['candidate'] != row['reference']):
        raise ValueError('Invalid supporter intervention')
    return row


def report(rows):
    out = rs.paired_summary(rows)
    out['ci_pp'] = [100*x for x in rs.paired_interval(out['up'], out['down'], len(rows))]
    out['arms'] = {k: dict(wins=sum(r[k]=='left' for r in rows),
                           cpu=sum(r[k+'_cpu'] for r in rows))
                   for k in ('integrated', 'reference', 'candidate')}
    out['priority'] = sum(bool(r['events']) for r in rows)
    return out


def main(folder, output):
    inputs = [str(Path(folder)/n) for n in FILES.values()]
    root = Path(__file__).resolve().parent
    spec = rs.preflight(root, inputs)
    tasks = [(i,j,base+s-rs.BASE,r) for base in BASES for i,j,s,r in rs.tasks()]
    if len(tasks) != 3280 or len({s+r for i,j,s,r in tasks}) != len(tasks):
        raise ValueError('Unexpected design')
    rows = []
    with ProcessPoolExecutor(7, initializer=rs.init, initargs=inputs) as pool:
        for row in pool.map(evaluate, tasks, chunksize=8):
            rows.append(row)
            if len(rows) % 410 == 0:
                print(len(rows), flush=True)
    if rs.preflight(root, inputs) != spec:
        raise ValueError('Manifest changed')
    rs.paired_summary(rows)
    out = dict(manifest=spec, script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
               bases=BASES, overall=report(rows), blocks=[report(rows[:1640]), report(rows[1640:])],
               by_deck=[report([r for r in rows if r['deck']==i]) for i in range(42)],
               glaceon=report([r for r in rows if r['deck'] in (7,26,41)]), rows=rows)
    out["by_effect"] = {e: report(group) for e in sorted(SUPPORTED - DRAW)
                        if (group := [r for r in rows if r["events"] and r["events"][0]["effect"] == e])}
    with open(output, 'xb') as f:
        f.write(gzip.compress(json.dumps(out, allow_nan=False).encode(), mtime=0))
    print(out['overall'], out['glaceon'])


if __name__ == '__main__':
    main(*sys.argv[1:])

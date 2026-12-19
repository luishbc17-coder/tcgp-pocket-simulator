"""Cycle 8. Test energy allocation under pressure against the cycle 6.6 retreat pilot."""
import gzip
import hashlib
import json
from pathlib import Path
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import monte_carlo as mc
import reply_search as rs
from snapshot64 import FILES

from action_learning import FEATURES, vector
from attack_search7 import report

BASES = (4000000000, 4100000000)
TRIGGERS = {'nightmare_aura', 'flame_aura', 'soothing_wind', 'flower_shield'}


def challenger(routes, prior):
    """Preserve an immediate KO, attack availability and projected damage."""
    current = routes[prior]
    if current['finish'] or current['ko']:
        return None
    viable = [k for k, route in routes.items()
              if k != prior and route['damage'] >= current['damage']
              and route['ready'] >= current['ready']
              and route['danger'] <= current['danger']]
    return max(viable, default=None, key=lambda k: (
        routes[k]['finish'], routes[k]['ko'], -routes[k]['danger'],
        routes[k]['damage'], routes[k]['next_value'], -k))


class EnergySearch(rs.Search):
    bench_only = False

    def __init__(self, line, audit):
        super().__init__(line)
        self.audit = audit

    def _coordinate_action(self, b, kind, proposed):
        prior = super()._coordinate_action(b, kind, proposed)
        if kind != 'energy' or prior is None or self.audit['search'] or b.finished:
            return prior
        side = b.current
        p = b.players[side]
        if self.bench_only and (prior is p.active or len(p.bench) < 2):
            return prior
        if (not p.bench or not rs.legal(b, p, kind, prior) or
                not p.active.energy or not p.active.damage or
                any(m.ability in TRIGGERS for m in p.all_in_play())):
            return prior
        board = p.all_in_play()
        old = rs.index_of(p, prior)
        routes = {k: dict(zip(FEATURES, vector(self, b, p, kind, target), strict=True))
                  for k, target in enumerate(board)
                  if (k or not self.bench_only) and rs.legal(b, p, kind, target)}
        other = challenger(routes, old)
        if other is None:
            return prior
        context, belief = mc._hypotheses(b, side, rs.pool)
        if not belief:
            self.audit['fallback'] += 1
            return prior
        seed = mc._seed(b, side) ^ 0x801
        values = {old: [], other: []}
        for n in range(rs.SAMPLES):
            for k in values:
                sim = mc.sampled_battle(b, side, context, belief, seed + n*104729)
                values[k].append(mc.continuation(sim, side, kind, k, self.line_map, rs.weights, 2))
        new = rs.choose(values, old)
        self.audit['search'].append(dict(turn=b.turn, prior=old, chosen=new,
                                         values=values, danger=routes[old]['danger']))
        return board[new]


def evaluate(task):
    i, j, seed, offset = task
    row = dict(deck=i, rival=j, seed=seed, offset=offset, search=[], fallback=0)
    arms = [('integrated', rs.Reference), ('reference', rs.Search),
            ('candidate', lambda line: EnergySearch(line, row))]
    shift = (i+j+offset) % 3
    for label, factory in arms[shift:] + arms[:shift]:
        start = time.process_time()
        row[label] = rs.common.run(i, j, seed, offset, 1, factory)[0][0]
        row[label+'_cpu'] = time.process_time() - start
    if len(row['search']) > 1:
        raise ValueError('Energy budget exceeded')
    if all(s['prior'] == s['chosen'] for s in row['search']) and row['reference'] != row['candidate']:
        raise ValueError('Divergence without energy change')
    return row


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
               report_sha256=hashlib.sha256((root/'attack_search7.py').read_bytes()).hexdigest(),
               bases=BASES, overall=report(rows), blocks=[report(rows[:1640]), report(rows[1640:])],
               by_deck=[report([r for r in rows if r['deck']==i]) for i in range(42)],
               glaceon=report([r for r in rows if r['deck'] in (7,26,41)]), rows=rows)
    with open(output, 'xb') as f:
        f.write(gzip.compress(json.dumps(out, allow_nan=False).encode(), mtime=0))
    print(out['overall'], out['glaceon'])


if __name__ == '__main__':
    main(*sys.argv[1:])

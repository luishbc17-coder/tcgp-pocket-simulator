"""Experimental attack lookahead on top of cycle 6 retreat search."""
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

BASES = (3800000000, 3900000000)


def options_for(b):
    p, foe = b.players[b.current], b.players[1-b.current]
    return [a for a in b.available_attacks(p.active, p.all_in_play())
            if b.can_pay_energy(p.active, a, foe.active, attack_supporter=p.active_damage_supporter)
            and b.has_attack_resources(p, a)
            and (a.effect != 'hexing_flight' or p.active.entered_active_at == b.turn)]


def score(sim, side, attack, line):
    agents = [mc.StrategicAgentV097(line) for _ in range(2)]
    agents[side]._execute_selected(sim, attack)
    mc.assert_state(sim, 'Ataque simulado')
    won = sim.finished and sim.winner == side
    for _ in range(2):
        if sim.finished:
            break
        agents[sim.current].play_turn(sim)
        mc.assert_state(sim, 'Resposta ao ataque')
    return mc._value(sim, side, rs.weights), won


class AttackSearch(rs.Search):
    def __init__(self, line, audit):
        super().__init__(line)
        self.audit = audit

    def _execute_selected(self, b, selected):
        if not self.audit['search'] and not b.finished:
            options = options_for(b)
            if selected in options and any(a != selected for a in options):
                selected = self.compare(b, options, options.index(selected))
        return super()._execute_selected(b, selected)

    def compare(self, b, options, prior):
        side = b.current
        context, belief = mc._hypotheses(b, side, rs.pool)
        if not belief:
            self.audit['fallback'] += 1
            return options[prior]
        seed = mc._seed(b, side) ^ 0x701
        values = {k: [] for k in range(len(options))}
        protected = False
        for n in range(rs.SAMPLES):
            for k, attack in enumerate(options):
                sim = mc.sampled_battle(b, side, context, belief, seed + n*104729)
                value, won = score(sim, side, attack, self.line_map)
                values[k].append(value)
                if k == prior and won:
                    protected = True
        chosen = prior if protected else rs.choose(values, prior)
        self.audit['search'].append(dict(turn=b.turn, prior=prior, chosen=chosen,
                                         values=values, protected=protected,
                                         effects=[a.effect for a in options]))
        return options[chosen]


def evaluate(task):
    i, j, seed, offset = task
    row = dict(deck=i, rival=j, seed=seed, offset=offset, search=[], fallback=0)
    arms = [('integrated', rs.Reference), ('reference', rs.Search),
            ('candidate', lambda line: AttackSearch(line, row))]
    shift = (i+j+offset) % 3
    for label, factory in arms[shift:] + arms[:shift]:
        start = time.process_time()
        row[label] = rs.common.run(i, j, seed, offset, 1, factory)[0][0]
        row[label+'_cpu'] = time.process_time() - start
    if len(row['search']) > 1:
        raise ValueError('Attack budget exceeded')
    if all(s['prior'] == s['chosen'] for s in row['search']) and row['reference'] != row['candidate']:
        raise ValueError('Divergence without attack change')
    return row


def report(rows):
    stats = rs.summary(rows)
    stats['fallback'] = sum(r['fallback'] for r in rows)
    stats['arms']['integrated'] = dict(wins=sum(r['integrated']=='left' for r in rows),
                                       cpu=sum(r['integrated_cpu'] for r in rows))
    return stats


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
    with open(output, 'xb') as f:
        f.write(gzip.compress(json.dumps(out, allow_nan=False).encode(), mtime=0))
    print(out['overall'], out['glaceon'])


if __name__ == '__main__':
    main(*sys.argv[1:])

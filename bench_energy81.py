"""Cycle 8.1. Paired validation of bench-only energy decisions."""
from concurrent.futures import ProcessPoolExecutor
import gzip
import hashlib
import json
from pathlib import Path
import sys
import time

import energy_search8 as energy
import reply_search as rs
from snapshot64 import FILES

BASES = (4200000000, 4250000000)


class BenchSearch(energy.EnergySearch):
    bench_only = True


def evaluate(task):
    i, j, seed, offset = task
    row = dict(deck=i, rival=j, seed=seed, offset=offset, search=[], fallback=0)
    full = row['cycle8_audit'] = dict(search=[], fallback=0)
    arms = [('integrated', rs.Reference), ('reference', rs.Search),
            ('cycle8', lambda line: energy.EnergySearch(line, full)),
            ('candidate', lambda line: BenchSearch(line, row))]
    shift = (i+j+offset) % len(arms)
    for label, factory in arms[shift:] + arms[:shift]:
        start = time.process_time()
        row[label] = rs.common.run(i, j, seed, offset, 1, factory)[0][0]
        row[label+'_cpu'] = time.process_time() - start
    for audit, label in ((full, 'cycle8'), (row, 'candidate')):
        logs = audit['search']
        if len(logs) > 1:
            raise ValueError('Energy budget exceeded')
        if not any(s['prior'] != s['chosen'] for s in logs) and row[label] != row['reference']:
            raise ValueError('Divergence without intervention')
    if any(0 in s['values'] for s in row['search']):
        raise ValueError('Active slot in bench comparison')
    return row


def report(rows):
    out = energy.report(rows)
    out['arms']['cycle8'] = dict(wins=sum(r['cycle8']=='left' for r in rows),
                                 cpu=sum(r['cycle8_cpu'] for r in rows))
    out['cycle8_searches'] = sum(len(r['cycle8_audit']['search']) for r in rows)
    delta = rs.paired_summary([dict(r, reference=r['cycle8']) for r in rows])
    delta['ci_pp'] = [100*x for x in rs.paired_interval(delta['up'], delta['down'], len(rows))]
    out['vs_cycle8'] = delta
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
               report_sha256=hashlib.sha256((root/'attack_search7.py').read_bytes()).hexdigest(),
               energy_sha256=hashlib.sha256((root/'energy_search8.py').read_bytes()).hexdigest(),
               bases=BASES, overall=report(rows), blocks=[report(rows[:1640]), report(rows[1640:])],
               by_deck=[report([r for r in rows if r['deck']==i]) for i in range(42)],
               glaceon=report([r for r in rows if r['deck'] in (7,26,41)]), rows=rows)
    with open(output, 'xb') as f:
        f.write(gzip.compress(json.dumps(out, allow_nan=False).encode(), mtime=0))
    print(out['overall'], out['glaceon'])


if __name__ == '__main__':
    main(*sys.argv[1:])

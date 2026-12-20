"""Cycle 10.1. Five live policies, fresh seeds, balanced seats, one audited engine."""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import gzip
import json
from pathlib import Path
import sys
import time

from benchmark_integrity import source_manifest
import benchmark66 as baseline
from control101 import ControlPilot, EarlySabrina
import reply_search as rs
from snapshot64 import FILES

BASES = (4900000000, 5000000000, 5100000000, 5200000000)
ARMS = ('planner', 'integrated', 'reference', 'early', 'candidate')
COMPARISONS = (('candidate', 'reference'), ('candidate', 'early'), ('early', 'reference'),
               ('candidate', 'planner'), ('reference', 'planner'))


def tasks():
    result = [(i, j, base+s-rs.BASE, r)
              for base in BASES for i, j, s, r in rs.tasks()]
    if len(result) != 6560 or len({s+r for i, j, s, r in result}) != len(result):
        raise ValueError('Unexpected benchmark design')
    return result


def evaluate(task):
    i, j, seed, offset = task
    logs = dict(early=[], candidate=[])
    row = dict(deck=i, rival=j, seed=seed, offset=offset, logs=logs)
    factories = dict(planner=baseline.original, integrated=rs.Reference, reference=rs.Search,
                     early=lambda line: EarlySabrina(line, logs['early']),
                     candidate=lambda line: ControlPilot(line, logs['candidate']))
    shift = (i+j+offset+seed//100000000) % len(ARMS)
    for label in ARMS[shift:] + ARMS[:shift]:
        start = time.process_time()
        row[label] = rs.common.run(i, j, seed, offset, 1, factories[label])[0][0]
        row[label+'_cpu'] = time.process_time() - start
    validate(row)
    return row


def validate(row):
    for label in ARMS:
        if row[label] not in ('left', 'right', 'draw'):
            raise ValueError('Unknown outcome')
    for label in ('early', 'candidate'):
        log = row['logs'][label]
        if len(log) > 1 or (not log and row[label] != row['reference']):
            raise ValueError('Inconsistent intervention: ' + label)


def comparison(rows, new, old):
    result = rs.paired_summary([dict(seed=r['seed'], offset=r['offset'],
                                     reference=r[old], candidate=r[new]) for r in rows])
    interval = rs.paired_interval(result['up'], result['down'], len(rows), len(COMPARISONS))
    result['ci_pp'] = [100*x for x in interval]
    return result


def report(rows):
    arms = {k: dict(wins=sum(r[k]=='left' for r in rows),
                    draws=sum(r[k]=='draw' for r in rows),
                    cpu=sum(r[k+'_cpu'] for r in rows)) for k in ARMS}
    effects = {k: dict(Counter(e['effect'] for r in rows for e in r['logs'][k]))
               for k in ('early', 'candidate')}
    reasons = Counter(e['reason'] for r in rows for e in r['logs']['candidate'])
    return dict(pairs=len(rows), arms=arms, effects=effects, reasons=dict(reasons),
                comparisons={a+'_vs_'+b: comparison(rows, a, b) for a, b in COMPARISONS})


def main(folder, output):
    root = Path(__file__).resolve().parent
    paths = [str(Path(folder)/f) for f in FILES.values()]

    def provenance():
        files = (Path(__file__).name, 'control101.py', 'benchmark66.py', 'snapshot64.py')
        return dict(manifest=rs.preflight(root, paths), sha256=source_manifest(root, files))

    spec = provenance()
    cases = tasks()
    rows = []
    with ProcessPoolExecutor(7, initializer=baseline.init, initargs=paths) as pool:
        for row in pool.map(evaluate, cases, chunksize=4):
            rows.append(row)
            if len(rows) % 410 == 0:
                print(len(rows), flush=True)
    if provenance() != spec:
        raise ValueError('Benchmark inputs changed')
    block = len(cases)//len(BASES)
    data = dict(**spec, schema=1, bases=BASES, executions=len(rows)*len(ARMS), rows=rows,
                overall=report(rows), blocks=[report(rows[k:k+block]) for k in range(0,len(rows),block)],
                by_deck=[report([r for r in rows if r['deck']==i]) for i in range(42)],
                glaceon=report([r for r in rows if r['deck'] in (7,26,41)]))
    with open(output, 'xb') as f:
        f.write(gzip.compress(json.dumps(data, allow_nan=False).encode(), mtime=0))
    print(data['overall'])


if __name__ == '__main__':
    main(*sys.argv[1:])

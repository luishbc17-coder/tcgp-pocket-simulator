"""Independent replication of the early Sabrina subgroup from cycle 10."""
from concurrent.futures import ProcessPoolExecutor
import gzip
import hashlib
import json
from pathlib import Path
import sys

import loss_audit10 as audit
import reply_search as rs
from snapshot64 import FILES

BASES = (4700000000, 4800000000)


class TrainerTrial(audit.Trial):
    def wants(self, family):
        return family == 'trainer' and super().wants(family)


def eligible(event):
    return (event['subtype'] == 'tactic' and event['before'] == 'defer'
            and event['after'] == 'sabrina')


def evaluate(task):
    i, j, seed, offset = task

    def play(factory):
        return rs.common.run(i, j, seed, offset, 1, factory)[0][0]

    reference = play(rs.Search)
    observation = TrainerTrial()
    if play(lambda line: audit.Probe(line, observation)) != reference:
        raise ValueError('Instrumentation changed outcome')
    row = dict(deck=i, rival=j, seed=seed, offset=offset,
               reference=reference, candidate=reference, event=None)
    checkpoint = observation.found.get('trainer')
    # Freeze the subgroup exactly: do not try a later card if the first
    # choice at either trainer hook did not qualify.
    if checkpoint and eligible(checkpoint[1]):
        replay = TrainerTrial('trainer', checkpoint)
        row['candidate'] = play(lambda line: audit.Probe(line, replay))
        if not replay.switched:
            raise ValueError('Sabrina not reached')
        row['event'] = dict(checkpoint[1], verified=True)
    return row


def report(rows):
    summary = rs.paired_summary(rows)
    pairs = []
    for row in rows:
        event = row['event']
        if event is None:
            if row['reference'] != row['candidate']:
                raise ValueError('Changed outcome without intervention')
        elif event['verified'] is not True or not eligible(event):
            raise ValueError('Unverified intervention')
        else:
            pairs.append((row['reference'], row['candidate']))
    summary['eligible'] = audit.outcomes(pairs)
    summary['executions'] = 2*len(rows) + len(pairs)
    summary['ci_pp'] = [100*x for x in rs.paired_interval(summary['up'], summary['down'], len(rows))]
    return summary


def main(folder, output):
    root = Path(__file__).resolve().parent
    inputs = [str(Path(folder)/n) for n in FILES.values()]

    def provenance():
        scripts = ['loss_audit10.py', 'attack_search7.py', 'snapshot64.py', Path(__file__).name]
        return dict(manifest=rs.preflight(root, inputs),
                    sha256={s: hashlib.sha256((root/s).read_bytes()).hexdigest() for s in scripts})

    spec = provenance()
    tasks = [(i, j, base+s-rs.BASE, r) for base in BASES for i, j, s, r in rs.tasks()]
    discovery = {base+s-rs.BASE+r for base in audit.BASES for i, j, s, r in rs.tasks()}
    seeds = {s+r for i, j, s, r in tasks}
    if len(tasks) != 3280 or len(seeds) != len(tasks) or seeds & discovery:
        raise ValueError('Invalid replication seeds')
    with ProcessPoolExecutor(7, initializer=rs.init, initargs=inputs) as pool:
        rows = list(pool.map(evaluate, tasks, chunksize=4))
    if provenance() != spec:
        raise ValueError('Benchmark changed')
    data = dict(**spec, schema=1, reference='reply_search.Search', bases=BASES, rows=rows,
                overall=report(rows), blocks=[report(rows[:1640]), report(rows[1640:])])
    with open(output, 'xb') as f:
        f.write(gzip.compress(json.dumps(data, allow_nan=False).encode(), mtime=0))
    print(data['overall'], data['blocks'])


if __name__ == '__main__':
    main(*sys.argv[1:])

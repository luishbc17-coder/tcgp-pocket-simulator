"""Independent follow-up of the five negative deck deltas in cycle 10.1."""
from concurrent.futures import ProcessPoolExecutor
import gzip
import json
from pathlib import Path
import sys

from benchmark_integrity import source_manifest
from control101 import ControlPilot
import reply_search as rs
from snapshot64 import FILES

FOCUS = (6, 27, 38, 0, 26)
BASE = 5300000000
CHECK = 5400000000
ROUNDS = 128


def defer(event):
    return (event['effect'] == 'sabrina' and event['reason'] == 'tempo'
            and event['turn'] <= 2 and event['threat'][0] == event['threat'][1])


class PatientPilot(ControlPilot):
    """Decline a neutral early override. Later tactical decisions remain eligible."""
    def __init__(self, line, log, skipped):
        super().__init__(line, log)
        self.skipped = skipped

    def choose(self, b, p, k, chosen):
        previous = len(self.control_log)
        result = super().choose(b, p, k, chosen)
        # ControlPilot only records an override when the underlying choice is None.
        if len(self.control_log) > previous and defer(self.control_log[-1]):
            self.skipped.append(self.control_log.pop())
            return None
        return result


def tasks():
    focus = [(i, j, BASE+10000*i+1000*j, r) for i in FOCUS for j in range(5)
             if i != j for r in range(ROUNDS)]
    check = [(i, j, CHECK+s-rs.BASE, r) for i, j, s, r in rs.tasks()]
    cases = focus + check
    if (len(focus), len(check), len({s+r for _, _, s, r in cases})) != (3072, 1640, 4712):
        raise ValueError('Duplicate or missing cases')
    return cases


def evaluate(task):
    i, j, seed, offset = task
    row = dict(deck=i, rival=j, seed=seed, offset=offset, control=[], patient=[], skipped=[])
    factories = [('reference', rs.Search),
                 ('original', lambda line: ControlPilot(line, row['control'])),
                 ('alternative', lambda line: PatientPilot(line, row['patient'], row['skipped']))]
    for label, factory in factories:
        row[label] = rs.common.run(i, j, seed, offset, 1, factory)[0][0]
    validate(row)
    return row


def validate(row):
    for log, outcome in [('control', 'original'), ('patient', 'alternative')]:
        if len(row[log]) > 1 or (not row[log] and row[outcome] != row['reference']):
            raise ValueError('Invalid intervention count or unexplained difference')
    if row['skipped']:
        if row['control'] != row['skipped'][:1] or not all(map(defer, row['skipped'])):
            raise ValueError('Inconsistent skipped intervention')
    elif row['control'] != row['patient'] or row['original'] != row['alternative']:
        raise ValueError('Policies diverged before any deferral')


def compare(rows, new, old, comparisons):
    result = rs.paired_summary([dict(seed=r['seed'], offset=r['offset'],
                                     reference=r[old], candidate=r[new]) for r in rows])
    result['ci_pp'] = [100*x for x in rs.paired_interval(
        result['up'], result['down'], len(rows), comparisons)]
    return result


def report(rows, comparisons=2):
    return dict(control_vs_reference=compare(rows, 'original', 'reference', comparisons),
                patient_vs_control=compare(rows, 'alternative', 'original', comparisons),
                deferred_games=sum(bool(r['skipped']) for r in rows))


def main(folder, output):
    root = Path(__file__).resolve().parent
    inputs = [str(Path(folder)/name) for name in FILES.values()]

    def provenance():
        files = [Path(__file__).name, 'control101.py', 'snapshot64.py']
        return dict(manifest=rs.preflight(root, inputs), sha256=source_manifest(root, files))

    spec = provenance()
    cases = tasks()
    rows = []
    with ProcessPoolExecutor(7, initializer=rs.init, initargs=inputs) as pool:
        for row in pool.map(evaluate, cases, chunksize=4):
            rows.append(row)
            if len(rows) % 768 == 0:
                print(len(rows), flush=True)
    if provenance() != spec:
        raise ValueError('Inputs changed')
    focus = [r for r in rows if r['seed'] < CHECK]
    general = [r for r in rows if r['seed'] >= CHECK]
    result = dict(**spec, schema=1, bases=[BASE, CHECK], executions=3*len(rows),
                  focus=report(focus), general=report(general),
                  by_deck={str(i): report([r for r in focus if r['deck']==i], 2*len(FOCUS))
                           for i in FOCUS}, rows=rows)
    with open(output, 'xb') as f:
        f.write(gzip.compress(json.dumps(result, allow_nan=False).encode(), mtime=0))
    print(result['focus'], result['general'])


if __name__ == '__main__':
    main(*sys.argv[1:])

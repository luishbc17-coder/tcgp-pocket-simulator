"""Replay the cycle 10 confirmation with the live early-Sabrina policy."""
from concurrent.futures import ProcessPoolExecutor
import gzip
import json
from pathlib import Path
import sys

from benchmark101 import tasks
from control101 import EarlySabrina
import reply_search as rs
from snapshot64 import FILES


def verify(row):
    log = []
    args = (row['deck'], row['rival'], row['seed'], row['offset'])
    result = rs.common.run(*args, 1, lambda line: EarlySabrina(line, log))[0][0]
    event = row['event']
    expected = [] if not event else [dict(turn=event['turn'], effect=event['after'])]
    if log != expected or result != row['candidate']:
        raise ValueError(f'Mismatch at {args}')
    return len(log)


def main(folder, previous):
    inputs = [str(Path(folder)/name) for name in FILES.values()]
    root = Path(__file__).resolve().parent
    spec = rs.preflight(root, inputs)
    data = json.loads(gzip.decompress(Path(previous).read_bytes()))
    rows = data['rows']
    if data['manifest'] != spec or len(rows) != 3280 or data['reference'] != 'reply_search.Search':
        raise ValueError('Incompatible confirmation')
    rs.paired_summary(rows)
    if {r['seed']+r['offset'] for r in rows} & {s+r for _, _, s, r in tasks()}:
        raise ValueError('Overlapping evaluation')
    with ProcessPoolExecutor(2, initializer=rs.init, initargs=inputs) as pool:
        changes = sum(pool.map(verify, rows, chunksize=8))
    if rs.preflight(root, inputs) != spec:
        raise ValueError('Inputs changed')
    print('Matched outcomes:', len(rows), 'Matched interventions:', changes)


if __name__ == '__main__':
    main(*sys.argv[1:])

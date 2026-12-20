"""Out-of-panel opponents. Same five frozen policies as cycle 10.1."""
from concurrent.futures import ProcessPoolExecutor
import gzip
import json
from pathlib import Path
import sys

import benchmark101 as prior
from benchmark_integrity import source_manifest

RIVALS = (5, 9, 13, 17, 21, 25, 29, 33, 37, 41)
BASE = 5500000000


def tasks():
    cases = [(i, j, BASE + 100000*i + 1000*j, r)
             for j in RIVALS for i in range(42) if i != j for r in range(8)]
    if len(cases) != 3280 or len({s+r for _, _, s, r in cases}) != len(cases):
        raise ValueError('Invalid design')
    return cases


def main(folder, output):
    root = Path(__file__).resolve().parent
    inputs = [str(Path(folder)/name) for name in prior.FILES.values()]

    def provenance():
        scripts = ('control101.py', 'benchmark66.py', 'benchmark101.py',
                   'snapshot64.py', Path(__file__).name)
        return dict(manifest=prior.rs.preflight(root, inputs),
                    sha256=source_manifest(root, scripts))

    spec = provenance()
    rows = []
    with ProcessPoolExecutor(7, initializer=prior.baseline.init, initargs=inputs) as pool:
        for row in pool.map(prior.evaluate, tasks(), chunksize=4):
            rows.append(row)
            if len(rows) % 328 == 0:
                print(len(rows), flush=True)
    if spec != provenance():
        raise ValueError('Inputs changed')
    data = dict(**spec, schema=1, base=BASE, rivals=RIVALS, rows=rows,
                executions=len(rows)*len(prior.ARMS), overall=prior.report(rows),
                by_rival={j: prior.report([r for r in rows if r['rival']==j]) for j in RIVALS},
                glaceon=prior.report([r for r in rows if r['deck'] in (7,26,41)]))
    with open(output, 'xb') as f:
        f.write(gzip.compress(json.dumps(data, allow_nan=False).encode(), mtime=0))
    print(data['overall'])


if __name__ == '__main__':
    main(*sys.argv[1:])

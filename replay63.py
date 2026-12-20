"""Check all corrected cycle 6.1 pairs against their frozen outcome/decision digest."""
import argparse
import hashlib
import json
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
import reply_search as rs


def fingerprint(rows):
    stable = [{k:v for k,v in row.items() if not k.endswith('_cpu')} for row in rows]
    raw = json.dumps(stable, sort_keys=True, allow_nan=False, separators=(',',':'))
    return hashlib.sha256(raw.encode()).hexdigest()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('memory','catalog','artifact','value'):
        parser.add_argument('--'+name, required=True)
    parser.add_argument('--workers',type=int,default=4)
    args=parser.parse_args()
    inputs=(args.memory,args.catalog,args.artifact,args.value)
    root=Path(__file__).resolve().parent
    spec=rs.preflight(root,inputs)
    expected=EXPECTED
    with ProcessPoolExecutor(args.workers,initializer=rs.init,initargs=inputs) as pool:
        for base,digest in expected.items():
            tasks=[(i,j,base+s-rs.BASE,r) for i,j,s,r in rs.tasks()]
            rows=list(pool.map(rs.evaluate,tasks,chunksize=4))
            normalized=json.loads(json.dumps(rows,allow_nan=False))
            if fingerprint(normalized)!=digest:
                raise ValueError(f'Unexpected outcomes or search logs for {base}')
            print(base,rs.summary(rows),flush=True)
    if rs.preflight(root,inputs)!=spec:
        raise ValueError('Sources changed during replay')


EXPECTED = {3400000000: '47b79bf65eeab7980b42f1bf5c0f4f51765fb57076380a385eae67c310561bd7', 3500000000: 'f2509cf570a87b173e2bd45df6513588b55d741236f1b7203266a144a7797be7'}
if __name__=='__main__':
    main()

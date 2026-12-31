"""Recover only the cancelled 434 worker rows, without altering a seed, policy, or gate."""
import json,sys
from pathlib import Path
from unittest.mock import patch
from tools import experiment434,analysis434
MISSING=(8,41)
ORIGINAL_RUN=52856059782

def expected(w,p):
    if w not in MISSING or p not in (0,1):raise ValueError('Unexpected recovery task')
    return list(analysis434.jobs(w))[p]

def run_part(path,w,p):
    task=expected(w,p)
    # Restrict only the frozen harness scheduler, leaving the engine, policy,
    # worlds, provenance checks, parameters and actual seed unchanged.
    with patch.object(experiment434,'jobs',lambda i: iter([task]) if i==w else iter(())):
        experiment434.run(path,str(w))
    source=Path(f'hybrid434-{w}.json');d=json.loads(source.read_text())
    check_part(d,w,p);source.rename(f'recovered434-{w}-{p}.json')

def check_part(d,w,p):
    rows=d['rows'];task=expected(w,p)
    if len(rows)!=1 or rows[0]['schedule']!=list(task) or rows[0]['seed']!=task[4]:raise ValueError('Recovery schedule')
    analysis434.validate(rows[0])

def pack(w,parts):
    if len(parts)!=2:raise ValueError('Recovery parts')
    for p,d in enumerate(parts):check_part(d,w,p)
    meta=lambda d:{k:v for k,v in d.items() if k!='rows'}
    if meta(parts[0])!=meta(parts[1]):raise ValueError('Recovery provenance')
    return dict(**meta(parts[0]),rows=[d['rows'][0] for d in parts])

def combine(archived='archived',parts='parts'):
    # The 78 source records are reused byte-for-byte; reject any duplicates,
    # extras or missing records, then run the unchanged complete 434 report.
    old=sorted(Path(archived).rglob('hybrid434-*.json'));seen=set()
    for file in old:
        w=int(file.stem.split('-')[1])
        if w in seen or w in MISSING or not 0<=w<analysis434.WORKERS:raise ValueError('Archive worker')
        seen.add(w);Path(file.name).write_bytes(file.read_bytes())
    if seen!=set(range(analysis434.WORKERS))-set(MISSING):raise ValueError('Incomplete original artifacts')
    files=list(Path(parts).rglob('recovered434-*.json'))
    if len(files)!=4 or {f.name for f in files}!={f'recovered434-{w}-{p}.json' for w in MISSING for p in (0,1)}:raise ValueError('Recovery artifacts')
    indexed={f.name:f for f in files}
    for w in MISSING:
        records=[json.loads(indexed[f'recovered434-{w}-{p}.json'].read_text()) for p in (0,1)]
        Path(f'hybrid434-{w}.json').write_text(json.dumps(pack(w,records),allow_nan=False))
    analysis434.report()

if __name__=='__main__':
    if sys.argv[1]=='part':run_part(sys.argv[2],int(sys.argv[3]),int(sys.argv[4]))
    elif sys.argv[1]=='report':combine()
    else:raise ValueError('Command')

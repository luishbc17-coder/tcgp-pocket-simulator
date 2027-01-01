"""Synthetic differential benchmark, including Python packing and process IPC.

Not a match-speed measurement. No change to production energy rules.
"""
import json,struct,subprocess,sys
from pathlib import Path
from random import Random
from statistics import median
from time import perf_counter
from battle_engine import Attack,Battle,Card,InPlay,BARRY_ATTACKERS

KINDS=('grass','fire','water','lightning','psychic','fighting','darkness','metal','colorless')
IDS={name:i for i,name in enumerate(KINDS)}

def cases(n,seed=509):
    rng=Random(seed)
    ordinary=Card('fixture','fixture','pokemon',hp=100)
    discount=Card('discount',sorted(BARRY_ATTACKERS)[0],'pokemon',hp=100)
    sticky=InPlay(Card('sticky','fixture','pokemon',hp=100,ability='sticky_membrane'))
    rows=[]
    for i in range(n):
        mon=InPlay(discount if i%5==0 else ordinary,energy=rng.choices(KINDS,k=rng.randrange(16)),stompy_jammed=bool(i%3==0))
        attack=Attack('fixture',tuple(rng.choices(KINDS,k=rng.randrange(7))),10)
        defender=sticky if i%7==0 else None
        supporter='barry' if i%4==0 else ''
        rows.append((mon,attack,defender,supporter))
    return rows

def python_eval(rows):
    return bytes(Battle.can_pay_energy(m,a,d,attack_supporter=s) for m,a,d,s in rows)

def pack(rows):
    payload=bytearray()
    for m,a,d,s in rows:
        total=len(a.cost)+int(bool(d and d.ability=='sticky_membrane'))+int(m.stompy_jammed)
        total-=Battle.barry_discount(m,a,d,s)
        payload.extend(struct.pack('<BBh',len(m.energy),len(a.cost),total))
        payload.extend(IDS[e] for e in m.energy)
        payload.extend(IDS[e] for e in a.cost)
    return payload

def native_eval(rows,exe):
    p=subprocess.run([exe],input=pack(rows),capture_output=True,check=True,timeout=60)
    ns=int(p.stderr.decode().strip().removeprefix('KERNEL_NS '))
    return p.stdout,ns/1e9

def run(exe,n=100000):
    rows=cases(n);times={'python':[],'rust_e2e':[],'rust_kernel':[]}
    for i in range(3):
        outputs={}
        for mode in (('python','rust') if i%2==0 else ('rust','python')):
            t=perf_counter()
            if mode=='python':
                outputs[mode]=python_eval(rows);times['python'].append(perf_counter()-t)
            else:
                outputs[mode],kernel=native_eval(rows,exe)
                times['rust_e2e'].append(perf_counter()-t);times['rust_kernel'].append(kernel)
        if outputs['python']!=outputs['rust'] or len(outputs['rust'])!=n:
            raise ValueError('Native parity failed')
    p,r,k=(median(times[key]) for key in ('python','rust_e2e','rust_kernel'))
    out=dict(exact_cases=n,repeats=3,python_seconds=p,rust_e2e_seconds=r,rust_kernel_seconds=k,
             e2e_speedup=p/r,kernel_only_speedup=p/k,samples=times,
             verdict='INVESTIGATE_BATCHED_NATIVE_KERNEL' if p/r>=1.15 else 'NO_GO_FOR_THIS_INTERFACE',
             limitations=['Synthetic energy-count check only, not full game or strategic benchmark.',
                          'Python computes total surcharge/discount and encodes all data; e2e includes IPC and process startup.',
                          'Native implementation not imported by application; no production change.'])
    Path('rust509.json').write_text(json.dumps(out,allow_nan=False))
    print('RESULT_RUST509',json.dumps(out,allow_nan=False))

if __name__=='__main__':run(sys.argv[1])

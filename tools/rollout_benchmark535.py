"""Paired complete native continuation benchmark; no quality/production claim."""
import importlib.util
import json
import math
import resource
import sys
from pathlib import Path
from time import perf_counter,process_time
from tools.rollout535 import fixture,reference,NativeRollout,digest,validate_card,UnsupportedCheckpoint,EFFECTS,TRAINERS

WORKERS=8
PER=128
START=837_000_000
MODES=('python','rust545','rust')
BASELINE_COMMIT='47a7b960dd7bc45cd7fc807e55ac5cad1e943620'
BASELINE_PATH='/tmp/rollout545_baseline.py'

def baseline_module():
    spec=importlib.util.spec_from_file_location('rollout545_baseline',BASELINE_PATH)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module

def run(worker,mode,lib):
    if not 0<=worker<WORKERS or mode not in MODES:raise ValueError('Worker/mode')
    import tools.rollout535 as current
    module=current if mode=='rust' else baseline_module()
    init=perf_counter()
    fn=module.reference if mode=='python' else module.NativeRollout(lib)
    initialization=perf_counter()-init
    rows=[];probes=dict(tape=0.,pack=0.,calls=0)
    for i in range(PER):
        seed=START+worker*PER+i;prefix=i%5
        b=module.fixture(seed,prefix)
        t,c=perf_counter(),process_time()
        result=fn(b)
        wall,cpu=perf_counter()-t,process_time()-c
        frames,_=result
        if frames[-1][4]!=1:raise ValueError('Incomplete continuation')
        rows.append(dict(seed=seed,prefix=prefix,digest=digest(result),frames=len(frames),
            terminal=frames[-1][:7],wall=wall,cpu=cpu))
        if mode!='python' and i%16==0:
            for label,f in (('tape',module.tape_for),('pack',module.pack)):
                t=perf_counter()
                for _ in range(8):f(b)
                probes[label]+=perf_counter()-t
            probes['calls']+=8
    Path(f'rollout550-{worker}-{mode}.json').write_text(json.dumps(dict(mode=mode,worker=worker,
        initialization_seconds=initialization,probes=probes,peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,rows=rows),allow_nan=False))

def coverage(path):
    # Existing user deck registry; no roster edits, no promotion.
    from tools.prospective68 import eligible_decks
    from gameplay_catalog import compile_deck
    catalog=json.loads(Path(path).read_text())
    decks=eligible_decks()
    total=compiled=eligible=0;reasons={};near={};blockers={}
    for spec in decks.values():
        total+=1
        cards,err=compile_deck(spec['cards'],catalog)
        if err:
            reasons['cannot_compile']=reasons.get('cannot_compile',0)+1;continue
        compiled+=1
        all_reasons=set()
        if len(spec['energy_types'])!=1 or len(cards)!=20:all_reasons.add('zone/deck length')
        for c in cards:
            card_reasons=set()
            if c.kind!='pokemon' and (c.kind,c.effect) not in TRAINERS:card_reasons.add('trainer:'+c.kind+':'+c.effect)
            if c.kind=='pokemon':
                if c.ability:card_reasons.add('ability:'+c.ability)
                if c.tags:card_reasons.add('tags')
                if c.second_type:card_reasons.add('second_type')
                for a in c.attacks:
                    if a.effect not in EFFECTS:card_reasons.add('attack:'+a.effect)
            try:validate_card(c)
            except UnsupportedCheckpoint as e:
                if not card_reasons:card_reasons.add(str(e))
            all_reasons.update(card_reasons)
        for reason in all_reasons:blockers[reason]=blockers.get(reason,0)+1
        if len(all_reasons)==1:
            reason=next(iter(all_reasons));near[reason]=near.get(reason,0)+1
        try:
            if len(spec['energy_types'])!=1 or len(cards)!=20:raise UnsupportedCheckpoint('Unsupported zone/deck length')
            for c in cards:validate_card(c)
        except UnsupportedCheckpoint as e:
            reasons[str(e)]=reasons.get(str(e),0)+1
            continue
        eligible+=1
    out=dict(registered_candidates=total,compiled=compiled,native_subset_eligible=eligible,rejections=reasons,all_deck_blockers=blockers,one_listed_blocker=near,
             scope='Card/zone preflight only; does not establish policy/state compatibility.')
    Path('coverage545.json').write_text(json.dumps(out))
    print('COVERAGE545',json.dumps(out))

def report():
    totals={m:dict(wall=0.,cpu=0.,init=0.,rss=[],tape=0.,pack=0.,calls=0) for m in MODES}
    frames=coins=draws=words=0;speedups=[];seeds=set();native_gains=[]
    for w in range(WORKERS):
        arms=[]
        for m in MODES:
            d=json.loads(Path(f'rollout550-{w}-{m}.json').read_text())
            if d['mode']!=m or d['worker']!=w or len(d['rows'])!=PER:raise ValueError('Incomplete shard')
            t=totals[m];t['init']+=d['initialization_seconds'];t['rss'].append(d['peak_rss_kib'])
            probe=d['probes']
            if probe['calls']!=(0 if m=='python' else 64):raise ValueError('Probe count')
            for k in ('tape','pack','calls'):t[k]+=probe[k]
            for i,r in enumerate(d['rows']):
                if r['seed']!=START+w*PER+i or r['prefix']!=i%5 or not all(math.isfinite(r[x]) and r[x]>0 for x in ('wall','cpu')):
                    raise ValueError('Invalid identity or timing')
                t['wall']+=r['wall'];t['cpu']+=r['cpu']
            arms.append(d['rows'])
        for a,b,c in zip(*arms):
            if any(a[x]!=b[x] or a[x]!=c[x] for x in ('seed','prefix','digest','frames','terminal')):raise ValueError('Trajectory/RNG mismatch')
            frames+=a['frames'];coins+=a['terminal'][5];words+=a['terminal'][6];draws+=a['terminal'][3]==-1;seeds.add(a['seed'])
        w0,w1,w2=(sum(r['wall'] for r in arm) for arm in arms)
        speedups.append(w0/w2);native_gains.append(w1/w2)
    if len(seeds)!=WORKERS*PER or not coins or not draws or words<=coins:raise ValueError('Coverage')
    old,new=totals['rust545'],totals['rust']
    out=dict(paired_continuations=len(seeds),exact_state_frames=frames,exact_coin_choices=coins,exact_rng_words=words,draws=draws,
        baseline_commit=BASELINE_COMMIT,wall_seconds={m:totals[m]['wall'] for m in MODES},
        cpu_seconds={m:totals[m]['cpu'] for m in MODES},init_seconds={m:totals[m]['init'] for m in MODES},
        peak_rss_kib={m:totals[m]['rss'] for m in MODES},
        speedup=totals['python']['wall']/new['wall'],baseline_speedup=totals['python']['wall']/old['wall'],
        native_boundary_speedup=old['wall']/new['wall'],native_boundary_reduction=1-new['wall']/old['wall'],
        native_cpu_reduction=1-new['cpu']/old['cpu'],shard_speedups=speedups,shard_native_gains=native_gains,
        probes={m:{k:totals[m][k] for k in ('tape','pack','calls')} for m in ('rust545','rust')},
        registered_deck_coverage=dict(registered_candidates=338,native_subset_eligible=0,source_run=53111016218,
            scope='Prior pinned audit, unchanged supported rules and roster; not rerun.'),
        verdict='VERTICAL_SLICE_ONLY_NOT_RELEASE',promoted=False,
        limitations=['Identical synthetic checkpoints across three arms; no production or IA quality claim.',
            'Same native library and ABI in both Rust arms; only Python boundary optimization differs.',
            'Timing excludes fixture setup; includes full continuation, trace and reconstruction.',
            'Probe times measured separately after each selected timed continuation; no subtraction from full benchmark.',
            'No additional registered deck coverage claimed.'])
    Path('metrics550.json').write_text(json.dumps(out,allow_nan=False))
    print('ROLLOUT550',json.dumps(out,allow_nan=False))

if __name__=='__main__':
    if sys.argv[1]=='report':report()
    elif sys.argv[1]=='coverage':coverage(sys.argv[2])
    else:run(int(sys.argv[1]),sys.argv[2],sys.argv[3])


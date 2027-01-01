"""Paired complete native continuation benchmark; no quality/production claim."""
import json
import math
import resource
import sys
from pathlib import Path
from time import perf_counter,process_time
from tools.rollout535 import fixture,reference,NativeRollout,digest,validate_card,UnsupportedCheckpoint,EFFECTS,TRAINERS

WORKERS=8
PER=128
START=839_000_000

def run(worker,mode,lib):
    if not 0<=worker<WORKERS or mode not in ('python','rust'):raise ValueError('Worker/mode')
    init=perf_counter()
    fn=reference if mode=='python' else NativeRollout(lib)
    initialization=perf_counter()-init
    rows=[]
    for i in range(PER):
        seed=START+worker*PER+i;prefix=i%5
        b=fixture(seed,prefix)
        t,c=perf_counter(),process_time()
        result=fn(b)
        wall,cpu=perf_counter()-t,process_time()-c
        frames,_=result
        if frames[-1][4]!=1:raise ValueError('Incomplete continuation')
        rows.append(dict(seed=seed,prefix=prefix,digest=digest(result),frames=len(frames),
            terminal=frames[-1][:7],wall=wall,cpu=cpu))
    Path(f'rollout555-{worker}-{mode}.json').write_text(json.dumps(dict(mode=mode,worker=worker,
        initialization_seconds=initialization,peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,rows=rows),allow_nan=False))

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
    Path('coverage555.json').write_text(json.dumps(out))
    print('COVERAGE555',json.dumps(out))

def report():
    totals=[dict(wall=0.,cpu=0.,init=0.,rss=[]) for _ in range(2)]
    frames=coins=draws=words=0;speedups=[];seeds=set()
    for w in range(WORKERS):
        pair=[]
        for k,m in enumerate(('python','rust')):
            d=json.loads(Path(f'rollout555-{w}-{m}.json').read_text())
            if d['mode']!=m or d['worker']!=w or len(d['rows'])!=PER:raise ValueError('Incomplete shard')
            totals[k]['init']+=d['initialization_seconds'];totals[k]['rss'].append(d['peak_rss_kib'])
            for i,r in enumerate(d['rows']):
                if r['seed']!=START+w*PER+i or r['prefix']!=i%5 or not all(math.isfinite(r[x]) and r[x]>0 for x in ('wall','cpu')):
                    raise ValueError('Invalid identity or timing')
                totals[k]['wall']+=r['wall'];totals[k]['cpu']+=r['cpu']
            pair.append(d['rows'])
        for a,b in zip(*pair):
            if any(a[x]!=b[x] for x in ('seed','prefix','digest','frames','terminal')):raise ValueError('Trajectory/RNG mismatch')
            frames+=a['frames'];coins+=a['terminal'][5];words+=a['terminal'][6];draws+=a['terminal'][3]==-1;seeds.add(a['seed'])
        speedups.append(sum(r['wall'] for r in pair[0])/sum(r['wall'] for r in pair[1]))
    if len(seeds)!=WORKERS*PER or not coins or not draws or words<=coins:raise ValueError('Coverage')
    cov=json.loads(Path('coverage555.json').read_text())
    cpu=totals[1]['cpu']/totals[0]['cpu'];rss=max(totals[1]['rss'])/max(totals[0]['rss'])
    out=dict(paired_continuations=len(seeds),exact_state_frames=frames,exact_coin_choices=coins,exact_rng_words=words,draws=draws,
        wall_seconds={m:totals[i]['wall'] for i,m in enumerate(('python','rust'))},
        cpu_seconds={m:totals[i]['cpu'] for i,m in enumerate(('python','rust'))},
        init_seconds={m:totals[i]['init'] for i,m in enumerate(('python','rust'))},
        peak_rss_kib={m:totals[i]['rss'] for i,m in enumerate(('python','rust'))},
        speedup=totals[0]['wall']/totals[1]['wall'],cpu_ratio=cpu,peak_rss_ratio=rss,shard_speedups=speedups,
        registered_deck_coverage=cov,verdict='VERTICAL_SLICE_ONLY_NOT_RELEASE',promoted=False,
        limitations=['Synthetic legal Basic/evolution/trainer decks, not the production roster or ISMCTS policy.',
            'Resume from Python-initialized checkpoints; opening shuffling/selection excluded from timings.',
            'Timing includes state preflight, packing, RNG tape, full native or Python pilot, trace decoding and terminal RNG reconstruction.',
            'Exact snapshots of declared contract at every half-turn; not full log, every effect or full Python object graph.',
            'One native call per complete continuation; unsupported states rejected before entry.'])
    Path('metrics555.json').write_text(json.dumps(out,allow_nan=False))
    print('ROLLOUT555',json.dumps(out,allow_nan=False))

if __name__=='__main__':
    if sys.argv[1]=='report':report()
    elif sys.argv[1]=='coverage':coverage(sys.argv[2])
    else:run(int(sys.argv[1]),sys.argv[2],sys.argv[3])


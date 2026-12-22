"""Expand the public belief pool for the energy scenario gate.

Use only frozen prior lists and the published-in-app C2 presets, not the real
opponent roster. If exact visible-card compatibility fails, allow up to two
same-kind trainer substitutions in a public template. Never invent a hidden
card identity from the live deck. The gate's scenario thresholds are unchanged.
"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import gzip
import json
import multiprocessing as mp
from pathlib import Path

from action_learning import legal
from battle_engine import validate_deck,RuleError
from batch_runner import run_technical_batch
from champion_decisions import _context
import champion_runtime as champion
import champion_energy as earlier
import champion_energy_targeted as targeted
import champion_energy_lookahead as look
import monte_carlo as mc

HISTORICAL=((0,7,15,24,26,41),(1,16,29),7430000000)
C2_BASE=7440000000
VARIANT_BASE=7450000000
MAX_REPAIRS=2
POOL=()
MODEL=None
PANELS={}


def signature(cards,zone):
    return tuple(sorted(c.id for c in cards)),tuple(sorted(zone))


def merge_pool(old,public):
    unique={}
    for cards,zone in (*old,*public):
        validate_deck(list(cards),tuple(zone))
        unique.setdefault(signature(cards,zone),(tuple(cards),tuple(sorted(zone))))
    return tuple(unique.values())


def repaired_templates(pool,visible,zone,hidden_count):
    """A bounded approximate posterior based exclusively on visible cards.

    Preserve each template's Pokemon line and trainer category counts.
    Skip a template if it cannot account for all visible cards in <=2 repairs.
    """
    need=Counter(c.id for c in visible)
    repairs=[]
    for cards,energy in pool:
        if energy!=tuple(sorted(zone)):
            continue
        have=Counter(c.id for c in cards)
        missing=list((need-have).elements())
        if not 0<len(missing)<=MAX_REPAIRS:
            continue
        by_id={c.id:c for c in visible}
        if any(by_id[cid].kind=='pokemon' for cid in missing):
            continue
        roster=list(cards)
        success=True
        for cid in sorted(missing):
            replacement=by_id[cid]
            surplus=Counter(c.id for c in roster)-need
            slots=[i for i,c in enumerate(roster)
                   if surplus[c.id]>0 and c.kind==replacement.kind and c.id!=cid]
            for i in sorted(slots,key=lambda i:(roster[i].id,i)):
                alternative=roster.copy()
                alternative[i]=replacement
                try:
                    validate_deck(alternative,energy)
                except RuleError:
                    continue
                roster=alternative
                break
            else:
                success=False
                break
        if success and mc._remaining(roster,visible,hidden_count) is not None:
            repairs.append((tuple(roster),energy))
    return merge_pool((),repairs)


def compatible_pool(b,side,pool):
    context,exact=mc._hypotheses(b,side,pool)
    if exact:
        return pool,'exact'
    if context is None:
        return pool,'own_unsupported'
    foe=b.players[1-side]
    repaired=repaired_templates(pool,mc.visible_cards(foe,False),foe.energy_types,
                                len(foe.deck)+len(foe.hand))
    return (repaired,'repaired') if repaired else (pool,'no_compatible_template')


def factory(model,events,expanded):
    import reply_search as rs
    targeted.validate(model)
    def create(line):
        base=type(champion.factory(line))
        class Candidate(base):
            considered=False
            def _coordinate_action(self,b,kind,proposed):
                prior=super()._coordinate_action(b,kind,proposed)
                if kind!='energy' or prior is None or self.considered or b.finished:
                    return prior
                p=b.players[b.current]
                options=[m for m in p.all_in_play() if legal(b,p,'energy',m)]
                if not any(m is prior for m in options) or len(options)<2 or not b.players[1-b.current].active:
                    return prior
                alternatives=[m for m in options if m is not prior]
                v=earlier.features(self,b,p,[prior,*alternatives])
                ctx=_context(b)
                j=targeted.select(v[0],v[1:],ctx,model)
                if j is None:
                    return prior
                self.considered=True
                event=dict(context=ctx,prior=v[0],alternative=v[j+1])
                pool,method=compatible_pool(b,b.current,POOL) if expanded else (rs.pool,'frozen')
                evidence=look.paired_worlds(b,b.current,prior,alternatives[j],line,pool,rs.weights)
                events.append(dict(proposal=event,belief_method=method,**evidence))
                return alternatives[j] if evidence['accepted'] else prior
        return Candidate(line)
    return create


def evaluate(task):
    panel,i,j,seed,offset=task
    decks,zones,line=PANELS[panel]
    proposal,old,new=[],[],[]
    def run(f,pid):
        r=run_technical_batch(decks[i],decks[j],zones[i],zones[j],line_map=line,
                              games=1,seed=seed,round_offset=offset,keep_replay=False,
                              collect_details=False,collect_outcomes=True,agent_modes=('strategic','strategic'),
                              agent_factories=(f,None),policy_ids=(pid,'strategic'))
        if r['completed']!=1 or r['failed'] or r['not_attempted']:
            raise ValueError('Incomplete belief-pool validation')
        return (r['round_outcomes'][0],r['checked_actions'],r['total_half_turns'])
    ref=run(champion.factory,champion.ID)
    alt=run(targeted.factory(MODEL,proposal),'energy-contextual:'+champion.ID)
    a=run(factory(MODEL,old,False),'energy-frozen-belief:'+champion.ID)
    z=run(factory(MODEL,new,True),'energy-expanded-belief:'+champion.ID)
    if len(proposal)>1 or len(old)!=len(proposal) or len(new)!=len(proposal):
        raise ValueError('Proposal count changed')
    for outcome,events in ((a,old),(z,new)):
        accepted=bool(events and events[0]['accepted'])
        if (events and events[0]['proposal']!=proposal[0]) or outcome!=(alt if accepted else ref):
            raise ValueError('Unrelated trajectory changed')
    return dict(panel=panel,player=i,rival=j,seed=seed,offset=offset,
                reference=ref[0],ungated=alt[0],old=a[0],candidate=z[0],old_events=old,new_events=new)


def summarize(rows):
    s=dict(expanded_vs_champion=targeted.comparison(rows,'candidate','reference',comparisons=2),
           expanded_vs_frozen=targeted.comparison(rows,'candidate','old',comparisons=2),
           frozen_vs_champion=targeted.comparison(rows,'old','reference',comparisons=1))
    for name in ('old','new'):
        e=[r[name+'_events'][0] for r in rows if r[name+'_events']]
        s[name]=dict(proposed=len(e),accepted=sum(x['accepted'] for x in e),
                     evaluated=sum(len(x['deltas'])==look.SAMPLES for x in e),
                     reasons=dict(Counter(x['reason'] for x in e)),
                     methods=dict(Counter(x['belief_method'] for x in e)),
                     continuations=sum(x['completed'] for x in e))
    return s


def heldout_variant(cards,zone,pool,all_trainers,offset):
    """Make a controlled, legal off-template test list AFTER freezing the pool.

    Two trainer-slot substitutions; exact test variants cannot occur in prior.
    Never add these private test lists to the belief pool.
    """
    known={signature(c,z) for c,z in pool}
    source=list(cards)
    trainers=sorted(all_trainers,key=lambda c:c.id)
    for i,c in enumerate(source):
        if c.kind=='pokemon':
            continue
        for j in range(i+1,len(source)):
            d=source[j]
            if d.kind=='pokemon':
                continue
            first=[v for v in trainers if v.kind==c.kind and v.id not in {m.id for m in source}]
            second=[v for v in trainers if v.kind==d.kind and v.id not in {m.id for m in source}]
            for a in first[offset:]+first[:offset]:
                for b in second[offset:]+second[:offset]:
                    candidate=source.copy()
                    candidate[i],candidate[j]=a,b
                    try:
                        validate_deck(candidate,zone)
                    except RuleError:
                        continue
                    if signature(candidate,zone) not in known:
                        return candidate
    raise ValueError('No legal distinct variant')


def main():
    global POOL,MODEL,PANELS
    import reply_search as rs
    from c2_training import CHECK,TRAIN
    from meta_decks import C2_SLUGS,get_preset
    from gameplay_catalog import evolution_line_map
    from matchup_compatibility import load_compiled_deck
    cli=argparse.ArgumentParser(description=__doc__)
    for name in ('bundle','targeted','lookahead','catalog','output'):
        cli.add_argument('--'+name,required=True)
    cli.add_argument('--history-rounds',type=int,default=64)
    cli.add_argument('--c2-rounds',type=int,default=96)
    cli.add_argument('--variant-rounds',type=int,default=96)
    cli.add_argument('--workers',type=int,default=8)
    args=cli.parse_args()
    raw=Path(args.targeted).read_bytes()
    previous_raw=Path(args.lookahead).read_bytes()
    prior,previous_report=(json.loads(gzip.decompress(x)) for x in (raw,previous_raw))
    catalog_raw=Path(args.catalog).read_bytes()
    if (prior['reference']!=champion.ID or previous_report['reference']!=champion.ID or
        previous_report['targeted_sha256']!=sha256(raw).hexdigest() or
        previous_report['catalog_sha256']!=sha256(catalog_raw).hexdigest() or
        previous_report['sources']['champion_energy_lookahead.py']!=sha256(Path(look.__file__).read_bytes()).hexdigest()):
        raise ValueError('Incompatible frozen inputs')
    MODEL=prior['model']
    targeted.validate(MODEL)
    if targeted.digest(MODEL)!=prior['model_sha256']:
        raise ValueError('Frozen model changed')
    champion.activate(Path(args.bundle).read_bytes())
    PANELS['historical']=(rs.common.decks,rs.common.zones,rs.common.line)
    catalog=json.loads(catalog_raw)
    public={}
    unavailable=[]
    for slug in C2_SLUGS:
        try:
            d=get_preset(slug)
            cards=load_compiled_deck(d,catalog)
            zones=tuple(d['energy_types'])
            validate_deck(cards,zones)
            public[slug]=(tuple(cards),tuple(sorted(zones)))
        except (KeyError,ValueError,RuleError,TypeError):
            unavailable.append(slug)
    POOL=merge_pool(rs.pool,tuple(public.values()))
    # Pool frozen before any private test-variant creation.
    pool_hash=targeted.digest([signature(c,z) for c,z in POOL])
    keys=CHECK+TRAIN[:3]
    pairs=[public[k] for k in keys]
    line=evolution_line_map(catalog)
    PANELS['c2']=([list(c) for c,z in pairs],[z for c,z in pairs],line)
    trainers={c.id:c for cards,_ in POOL for c in cards if c.kind!='pokemon'}
    variants=[heldout_variant(c,z,POOL,list(trainers.values()),i*7) for i,(c,z) in enumerate(pairs[4:])]
    variant_signatures=[signature(c,z) for c,(_,z) in zip(variants,pairs[4:])]
    if len(set(variant_signatures))!=3 or set(variant_signatures)&{signature(c,z) for c,z in POOL}:
        raise ValueError('Unexpected variant overlap')
    PANELS['variants']=([list(c) for c,z in pairs[:3]]+variants,
                        [z for c,z in pairs[:3]]+[z for c,z in pairs[4:]],line)
    tasks=[('historical',*t) for t in earlier.tasks(HISTORICAL,args.history_rounds)]
    tasks += [('c2',*t) for t in earlier.tasks((tuple(range(4)),(4,5,6),C2_BASE),args.c2_rounds)]
    tasks += [('variants',*t) for t in earlier.tasks(((0,1,2),(3,4,5),VARIANT_BASE),args.variant_rounds)]
    if len({s+o for _,_,_,s,o in tasks})!=len(tasks):
        raise ValueError('Overlapping seeds')
    print('Frozen pool:',len(rs.pool),'->',len(POOL),'C2 compatible presets:',len(public),
          'unavailable:',len(unavailable),'paired cases:',len(tasks),flush=True)
    ctx=mp.get_context('fork')
    rows=[]
    with ProcessPoolExecutor(max_workers=args.workers,mp_context=ctx) as pool:
        for row in pool.map(evaluate,tasks,chunksize=8):
            rows.append(row)
            if len(rows)%384==0:print('Completed',len(rows),'/',len(tasks),flush=True)
    if targeted.digest([signature(c,z) for c,z in POOL])!=pool_hash:
        raise ValueError('Belief pool changed during validation')
    summary=dict(overall=summarize(rows),**{k:summarize([r for r in rows if r['panel']==k]) for k in PANELS})
    report=dict(schema=1,purpose='experimental_only',reference=champion.ID,
                targeted_sha256=sha256(raw).hexdigest(),lookahead_sha256=sha256(previous_raw).hexdigest(),
                model_sha256=targeted.digest(MODEL),catalog_sha256=sha256(catalog_raw).hexdigest(),
                frozen_pool=len(rs.pool),expanded_pool=len(POOL),pool_sha256=pool_hash,
                public_presets=list(public),unavailable=unavailable,variant_signatures=variant_signatures,
                historical=HISTORICAL,c2_keys=keys,history_rounds=args.history_rounds,
                c2_rounds=args.c2_rounds,variant_rounds=args.variant_rounds,
                validation_executions=4*len(rows),summary=summary,rows=rows,
                sources={p.name:sha256(p.read_bytes()).hexdigest() for p in
                         (Path(__file__),Path(look.__file__),Path(mc.__file__),Path(targeted.__file__))})
    Path(args.output).write_bytes(gzip.compress(json.dumps(report,allow_nan=False).encode(),mtime=0))
    print(json.dumps(summary,indent=2),flush=True)


if __name__=='__main__':
    main()

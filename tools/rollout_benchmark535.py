"""Paired complete native continuation benchmark; no quality/production claim."""
import json
import math
import resource
import sys
from array import array
from pathlib import Path
from time import perf_counter,process_time
from tools.rollout535 import fixture,reference,NativeRollout,digest,validate_card,UnsupportedCheckpoint,EFFECTS,TRAINERS,PASSIVE,CountedBattle,pack,CatalogCache,validate_zone,required_zone,metadata_blockers,zone_types,roster_lineage

WORKERS=8
PER=128
START=887_000_000

def run(worker,mode,lib):
    if not 0<=worker<WORKERS or mode not in ('python','rust'):raise ValueError('Worker/mode')
    init=perf_counter()
    fn=reference if mode=='python' else NativeRollout(lib)
    initialization=perf_counter()-init
    rows=[];profiles=[]
    for i in range(PER):
        seed=START+worker*PER+i;prefix=i%5
        b=fixture(seed,prefix,multi=bool(i%2))
        t,c=perf_counter(),process_time()
        result=fn(b)
        wall,cpu=perf_counter()-t,process_time()-c
        if mode=='rust' and i%8==0:
            parts={};cold={};fresh={};old={};check=fn(b,profile=parts);cold_result=fn(b,profile=cold,use_cache=False);fresh_result=fn(b,profile=fresh,reuse_rng=False)
            # Compare exact old/new bridge paths on the same warmed catalog; alternate order.
            ab={}
            for fast in (True,False) if i%16==0 else (False,True):
                prof={};again=fn(b,profile=prof,fast_bridge=fast)
                if again!=result:raise ValueError('Bridge path changed trajectory')
                ab[fast]=prof
            old=ab[False];new=ab[True]
            validation={}
            for fast in (False,True) if i%16==0 else (True,False):
                prof={};again=fn(b,profile=prof,fast_validation=fast)
                if again!=result:raise ValueError('Inventory validation changed trajectory')
                validation[fast]=prof
            metadata={}
            for fast in (True,False) if i%16==0 else (False,True):
                prof={};again=fn(b,profile=prof,fast_metadata=fast)
                if again!=result:raise ValueError('Metadata optimization changed trajectory')
                metadata[fast]=prof
            serialization={}
            for fast in (False,True) if i%16==0 else (True,False):
                prof={};again=fn(b,profile=prof,fast_serialization=fast)
                if again!=result:raise ValueError('State serialization changed trajectory')
                serialization[fast]=prof
            inventory={}
            for fast in (False,True) if i%16==0 else (True,False):
                prof={};again=fn(b,profile=prof,fast_inventory=fast)
                if again!=result:raise ValueError('Inventory identity optimization changed trajectory')
                inventory[fast]=prof
            parts.update(old_inventory=inventory[False]['dynamic_validation'],new_inventory=inventory[True]['dynamic_validation'],
                         old_inventory_total=sum(inventory[False][k] for k in ('preflight_pack_rng','native_call','decode_rng_restore')),
                         new_inventory_total=sum(inventory[True][k] for k in ('preflight_pack_rng','native_call','decode_rng_restore')))
            boundary={}
            for fast in (False,True) if i%16==0 else (True,False):
                prof={};again=fn(b,profile=prof,fast_boundary=fast)
                if again!=result:raise ValueError('Boundary optimization changed trajectory')
                boundary[fast]=prof
            parts.update(old_boundary=boundary[False]['dynamic_validation'],new_boundary=boundary[True]['dynamic_validation'],
                         old_boundary_total=sum(boundary[False][k] for k in ('preflight_pack_rng','native_call','decode_rng_restore')),
                         new_boundary_total=sum(boundary[True][k] for k in ('preflight_pack_rng','native_call','decode_rng_restore')))
            state_checks={};combined={}
            for fast in (True,False) if i%16==0 else (False,True):
                prof={};again=fn(b,profile=prof,fast_state_checks=fast)
                if again!=result:raise ValueError('State checks changed trajectory')
                state_checks[fast]=prof
                prof={};again=fn(b,profile=prof,fast_state_checks=fast,fast_metadata=fast,fast_serialization=fast)
                if again!=result:raise ValueError('Combined optimization changed trajectory')
                combined[fast]=prof
            if check!=result or cold_result!=result or fresh_result!=result:raise ValueError('Profile or cache changed result')
            # Separate microbenchmark on the identical checkpoint; not mixed into rollout time.
            times={}
            for label in ('list','raw') if i%16==0 else ('raw','list'):
                begin=perf_counter()
                payload=array('i',pack(b)) if label=='list' else pack(b,raw_array=True)
                times[label]=perf_counter()-begin
            parts.update(old_state_checks=state_checks[False]['dynamic_validation'],new_state_checks=state_checks[True]['dynamic_validation'],old_state_checks_total=sum(state_checks[False][k] for k in ('preflight_pack_rng','native_call','decode_rng_restore')),new_state_checks_total=sum(state_checks[True][k] for k in ('preflight_pack_rng','native_call','decode_rng_restore')),old_combined_total=sum(combined[False][k] for k in ('preflight_pack_rng','native_call','decode_rng_restore')),new_combined_total=sum(combined[True][k] for k in ('preflight_pack_rng','native_call','decode_rng_restore')),old_serialization=serialization[False]['state_serialization'],new_serialization=serialization[True]['state_serialization'],old_serialization_prepare=serialization[False]['preflight_pack_rng'],new_serialization_prepare=serialization[True]['preflight_pack_rng'],old_serialization_total=sum(serialization[False][k] for k in ('preflight_pack_rng','native_call','decode_rng_restore')),new_serialization_total=sum(serialization[True][k] for k in ('preflight_pack_rng','native_call','decode_rng_restore')),old_metadata_catalog=metadata[False]['catalog'],new_metadata_catalog=metadata[True]['catalog'],old_metadata_validation=metadata[False]['dynamic_validation'],new_metadata_validation=metadata[True]['dynamic_validation'],old_metadata_prepare=metadata[False]['preflight_pack_rng'],new_metadata_prepare=metadata[True]['preflight_pack_rng'],old_metadata_total=sum(metadata[False][k] for k in ('preflight_pack_rng','native_call','decode_rng_restore')),new_metadata_total=sum(metadata[True][k] for k in ('preflight_pack_rng','native_call','decode_rng_restore')),old_validation=validation[False]['dynamic_validation'],new_validation=validation[True]['dynamic_validation'],old_validation_total=sum(validation[False][k] for k in ('preflight_pack_rng','native_call','decode_rng_restore')),new_validation_total=sum(validation[True][k] for k in ('preflight_pack_rng','native_call','decode_rng_restore')),old_bridge_prepare=old['preflight_pack_rng'],new_bridge_prepare=new['preflight_pack_rng'],old_bridge_decode=old['decode_rng_restore'],new_bridge_decode=new['decode_rng_restore'],old_bridge_total=sum(old[k] for k in ('preflight_pack_rng','native_call','decode_rng_restore')),new_bridge_total=sum(new[k] for k in ('preflight_pack_rng','native_call','decode_rng_restore')),pack_list=times['list'],pack_raw=times['raw'],cold_preflight_pack_rng=cold['preflight_pack_rng'],cold_catalog=cold['catalog'],cold_catalog_encoding=cold['catalog_encoding'],fresh_rng_tape=fresh['rng_tape'],fresh_decode_rng_restore=fresh['decode_rng_restore']);profiles.append(parts)
        frames,_=result
        if frames[-1][4]!=1:raise ValueError('Incomplete continuation')
        rows.append(dict(seed=seed,prefix=prefix,zone_counts=[len(p.energy_types) for p in b.players],digest=digest(result),frames=len(frames),
            terminal=frames[-1][:8],wall=wall,cpu=cpu))
    Path(f'rollout825-{worker}-{mode}.json').write_text(json.dumps(dict(mode=mode,worker=worker,
        initialization_seconds=initialization,profiles=profiles,peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,rows=rows),allow_nan=False))

def family(reason):
    if reason.startswith('trainer:tool:'):return 'tools'
    if reason.startswith('trainer:stadium:'):return 'stadiums'
    if reason.startswith('ability:'):return 'abilities'
    if reason.startswith('trainer:'):
        effect=reason.split(':',2)[-1]
        if effect in ('cyrus','sabrina','repel','max_repel','blues_provocation','leaf','x_speed','lyra','professor_turo','ilima','parasol_lady','budding_expeditioner'):return 'mobility'
        if effect in ('rare_candy','quick_grow_extract','wally_colorless'):return 'evolution'
        if effect in ('potion','super_potion','lucky_ice_pop','center_lady','erika','lillie','sweet_honey','full_heal','big_malasada'):return 'healing_status'
        if any(k in effect for k in ('energy','charge','generator','patch','sada','misty','clemont','wallace','switch')):return 'energy'
        if effect in ('research','pokeball','copycat','serenas_choice','red_card','may','mars','silver','iono','gladion','skyla','canari','pokedex','pokemon_communication','serena_mega_search','sightseer','lisia','rika','poke_mart_guy'):return 'draw_search_hand'
        return 'other_trainers'
    if reason.startswith('attack:'):
        effect=reason.split(':',1)[1]
        if any(k in effect for k in ('sleep','poison','burn','paralyze','confuse','lock','jammer','gas','lullaby')):return 'attack_status'
        if effect=='secret_guidance' or any(k in effect for k in ('zone_','amass','discard_','energy','charge','turbo','generator')):return 'attack_energy'
        if any(k in effect for k in ('plus_','times_','coin','recoil','snipe','bench_only','earthquake','damage','press','slam')):return 'attack_damage'
        if any(k in effect for k in ('draw','search','find','guidance','family','summon')):return 'attack_draw_search'
        return 'other_attacks'
    return 'state_metadata'
 
def registered_schedule(names,previous_rows):
    """Retain exact earlier pairs and add only missing edges for new rosters."""
    names=sorted(names)
    if not names or len(names)!=len(set(names)):raise ValueError('Invalid roster schedule')
    allowed=set(names);rows=[];seeds=set();edges={};keys=set()
    for r in previous_rows:
        left,right,seed,first=(r[k] for k in ('left','right','seed','first'))
        if left not in allowed or right not in allowed or type(seed) is not int or seed in seeds or type(first) is not int or first not in (0,1):
            raise ValueError('Invalid or missing prior registered pair')
        if not isinstance(r.get('digest'),str) or len(r['digest'])!=64:raise ValueError('Missing prior trajectory digest')
        seeds.add(seed);keys.add((left,right));edges.setdefault((left,right),[]).append(first)
        rows.append((left,right,seed,first,r['digest']))
    if any(len(v)!=32 or v.count(0)!=16 for v in edges.values()):raise ValueError('Incomplete prior registered edge')
    next_seed=max([887399999,*seeds])+1
    for i,left in enumerate(names):
        for right in sorted({left,names[(i+1)%len(names)],names[(i-1)%len(names)]}):
            if (left,right) in keys:continue
            for k in range(32):
                rows.append((left,right,next_seed,k%2,None));next_seed+=1
    return rows

def registered_pairs(eligible,lib,previous_rows=(),line_map=None):
    if not eligible:raise ValueError('No registered decks passed the intended scope')
    native=NativeRollout(lib);python_cache=CatalogCache();names=sorted(eligible);rows=[];wall={'python':0.,'rust':0.};opening_wall=dict(wall);latency={m:[] for m in wall};total_latency={m:[] for m in wall}
    for left,right,seed,first,prior_digest in registered_schedule(names,previous_rows):
        cards0,z0=eligible[left];cards1,z1=eligible[right]
        lineage=roster_lineage((cards0,cards1),line_map)
        results={};pair_latency={};pair_opening={};strip_ambiguity={}
        for mode in ('python','rust') if first==0 else ('rust','python'):
            start=perf_counter();b=CountedBattle(list(cards0),list(cards1),z0,z1,seed=seed,force_first=first,lineage=lineage)
            opening=perf_counter()-start;opening_wall[mode]+=opening;pair_opening[mode]=opening
            t=perf_counter();result=reference(b,cache=python_cache) if mode=='python' else native(b);elapsed=perf_counter()-t
            wall[mode]+=elapsed;latency[mode].append(elapsed);total_latency[mode].append(opening+elapsed);pair_latency[mode]=elapsed;results[mode]=result
            if mode=='python':
                strip_ambiguity=dict(targets=b.strip_ambiguous_targets,actions=b.strip_ambiguous_actions)
                skip_events=sum(' Rare Candy:' in event for event in b.log)
        if results['python']!=results['rust']:
            for i,(a,b) in enumerate(zip(results['python'][0],results['rust'][0])):
                if a!=b:raise ValueError(f'Registered trajectory mismatch {left} {right} {seed} frame {i}: Python={a} Rust={b}')
            raise ValueError(f'Registered trajectory/RNG mismatch {left} {right} {seed}')
        if prior_digest is not None and digest(results['python'])!=prior_digest:
            raise ValueError(f'Historical registered trajectory changed {left} {right} {seed}')
        trace,_=results['python'];rows.append(dict(left=left,right=right,seed=seed,first=first,frames=len(trace),terminal=trace[-1][:8],digest=digest(results['python']),wall_seconds=pair_latency,opening_seconds=pair_opening,strip_ambiguity=strip_ambiguity,skip_events=skip_events))
    historical=[]
    # Re-run the previously divergent ownership case independently of timing and seed rotation.
    old_left='mewtwo_y_008_mega_mewtwo_y_ex_indeedee_ex'
    old_right='mewtwo_y_010_mega_mewtwo_y_ex_mega_diancie_ex'
    for left,right,seed,first in [(old_left,old_right,886400260,0)]:
        if left not in eligible or right not in eligible:
            raise ValueError('Historical parity regression roster missing')
        cards0,z0=eligible[left];cards1,z1=eligible[right]
        lineage=roster_lineage((cards0,cards1),line_map)
        b=CountedBattle(list(cards0),list(cards1),z0,z1,seed=seed,force_first=first,lineage=lineage)
        expected=reference(b,cache=python_cache)
        actual=native(CountedBattle(list(cards0),list(cards1),z0,z1,seed=seed,force_first=first,lineage=lineage))
        if actual!=expected:raise ValueError(f'Historical parity regression {left} {right} {seed}')
        historical.append(dict(left=left,right=right,seed=seed,first=first,digest=digest(expected),strip_ambiguous_actions=b.strip_ambiguous_actions,parity=True))
    Path('registered825.json').write_text(json.dumps(rows,allow_nan=False))
    def distribution(series):
        ordered=sorted(series)
        return dict(p50=ordered[math.ceil(len(ordered)*.5)-1],p95=ordered[math.ceil(len(ordered)*.95)-1],max=ordered[-1])
    return dict(latency_seconds={m:distribution(v) for m,v in latency.items()},
        latency_including_opening_seconds={m:distribution(v) for m,v in total_latency.items()},rosters_tested=names,historical_regressions=historical,baseline_replayed=len(previous_rows),new_pairs=len(rows)-len(previous_rows),skip_events=sum(r['skip_events'] for r in rows),skip_affected_pairs=sum(r['skip_events']>0 for r in rows),paired_continuations=len(rows),strip_ambiguity=dict(targets=sum(r['strip_ambiguity']['targets'] for r in rows),actions=sum(r['strip_ambiguity']['actions'] for r in rows),affected_pairs=sum(r['strip_ambiguity']['targets']>0 for r in rows),scope='Experimental pilot excludes value-equal cross-owner targets; reference action semantics not claimed for such targets.'),frames=sum(r['frames'] for r in rows),rng_words=sum(r['terminal'][6] for r in rows),wall_seconds=wall,opening_wall_seconds=opening_wall,mean_seconds_per_continuation={m:wall[m]/len(rows) for m in wall},mean_seconds_including_python_opening={m:(wall[m]+opening_wall[m])/len(rows) for m in wall},speedup=wall['python']/wall['rust'],scope='Registered lists, Python opening, constrained common pilot; self + adjacent opponents in both seats, 32 pairs per ordered matchup; earlier edges and exact digests retained; not standard IA.')

def python_registry_smoke(specs,agent_type=None,battle_type=None,line_map=None):
    """All compiled rosters, existing Python policy, no claim of native parity."""
    from battle_engine import Battle,MAX_TURNS
    if agent_type is None:
        from planning_agent import PlanningAgentV0914
        agent_type=PlanningAgentV0914
    if battle_type is None:battle_type=Battle
    lineage=dict(line_map or {});names=sorted(specs);rows=[]
    for i,left in enumerate(names):
        right=names[(i+1)%len(names)]
        for leg in (0,1):
            seed=877600000+i*2+leg
            ordered=(left,right) if leg==0 else (right,left)
            cards,zones=zip(*(specs[n] for n in ordered))
            start=perf_counter()
            row=dict(left=ordered[0],right=ordered[1],seed=seed,first=0,backend='python',
                     policy='PlanningAgentV0914',ok=False)
            try:
                agents=[agent_type(dict(lineage)),agent_type(dict(lineage))]
                for a,roster in zip(agents,cards):
                    if hasattr(a,'configure_own_deck'):a.configure_own_deck(roster)
                opens=tuple(getattr(a,'select_opening',None) for a in agents)
                b=battle_type(list(cards[0]),list(cards[1]),*zones,seed=seed,force_first=0,opening_selectors=opens)
                for _ in range(MAX_TURNS+1):
                    if b.finished:break
                    agents[b.current].play_turn(b)
                if not b.finished or b.winner not in (None,0,1) or not 0<=b.turn<=MAX_TURNS:
                    raise ValueError('Invalid or incomplete terminal state')
                row.update(ok=True,winner=b.winner,turns=b.turn,points=[p.points for p in b.players],
                           observed_skip_events=sum(' Rare Candy:' in event for event in b.log))
            except Exception as exc:
                row['error']=f'{type(exc).__name__}: {exc}'
            row['elapsed_seconds']=perf_counter()-start
            rows.append(row)
    complete={n for r in rows if r['ok'] for n in (r['left'],r['right'])}
    failed={n for r in rows if not r['ok'] for n in (r['left'],r['right'])}
    ok=[r for r in rows if r['ok']]
    return rows,dict(policy='PlanningAgentV0914',requested_decks=len(names),decks_with_successful_game=len(complete),
        decks_all_scheduled_games_passed=len(complete-failed),games=len(rows),passed=len(ok),failed=len(rows)-len(ok),
        lineage_entries=len(lineage),games_with_skip_events=sum(r['observed_skip_events']>0 for r in ok),
        observed_skip_events=sum(r['observed_skip_events'] for r in ok),
        mean_seconds=sum(r['elapsed_seconds'] for r in ok)/len(ok) if ok else None,
        max_seconds=max((r['elapsed_seconds'] for r in ok),default=None),
        scope='Existing Python engine and frozen planning reference, canonical supplied evolution map, neighboring rosters in both seats; technical smoke only; no training or native equivalence.')

def lineage_audit(specs,line_map):
    # Audit metadata already provided by the catalog. Never infer a missing ancestor
    # from a card name or treat catalog ancestry as native execution support.
    rows={}
    for name,(cards,_) in specs.items():
        names={c.name.casefold() for c in cards if c.kind=='pokemon' and c.stage==0}
        intermediate={c.name.casefold() for c in cards if c.kind=='pokemon' and c.stage==1}
        stage2={c for c in cards if c.kind=='pokemon' and c.stage==2}
        targets={c:line_map.get(c.evolves_from.casefold(),'').casefold() for c in stage2}
        rows[name]=dict(stage2_variants=len(stage2),
            unresolved_stage2=sum(not base for base in targets.values()),
            reachable_stage2=sum(base in names for base in targets.values()),
            reachable_without_intermediate=sum(base in names and c.evolves_from.casefold() not in intermediate for c,base in targets.items()),
            has_skip_item=any(c.kind=='item' and c.effect=='rare_candy' for c in cards))
    return rows,dict(map_entries=len(line_map),decks_with_skip_item=sum(r['has_skip_item'] for r in rows.values()),
        decks_with_unresolved_stage2=sum(r['unresolved_stage2']>0 for r in rows.values()),
        decks_with_reachable_without_intermediate=sum(r['reachable_without_intermediate']>0 and r['has_skip_item'] for r in rows.values()),
        scope='Metadata audit only; no changes to eligibility, policy or native protocol.')

def coverage_priority(entries,budget=8,limit=3):
    """Deterministic greedy shortlist of complete blocker sets, not eligibility."""
    from fractions import Fraction
    if budget<0 or limit<0:raise ValueError('Invalid coverage budget')
    names=set();eligible=set();blocked={};unclassified=[]
    for row in entries:
        name=row['deck']
        if name in names:raise ValueError('Duplicate registry deck')
        names.add(name)
        if row['native_paired_verified']:
            eligible.add(name);continue
        reasons=frozenset(row.get('blockers',()))
        # Unknown schema/compiler constraints are not executable capabilities.
        if row['route']!='python_reference_only' or not reasons or any(
            not reason.startswith(('attack:','ability:','trainer:')) for reason in reasons):
            unclassified.append(name);continue
        blocked[name]=reasons
    groups=set(blocked.values())
    resolved=frozenset();covered=set();steps=[]
    for _ in range(limit):
        ranked=[]
        for group in groups:
            added=group-resolved
            if not added or len(resolved|added)>budget:continue
            proposal=resolved|added
            candidates={name for name,reasons in blocked.items() if reasons<=proposal}-covered
            if not candidates:continue
            ranked.append((Fraction(len(candidates),len(added)),len(candidates),len(added),
                           tuple(sorted(added)),tuple(sorted(candidates)),proposal))
        if not ranked:break
        _,gain,cost,added,candidates,resolved=min(ranked,key=lambda x:(-x[0],-x[1],x[2],x[3]))
        covered.update(candidates)
        steps.append(dict(new_blockers=list(added),incremental_candidates=list(candidates),
            incremental_count=gain,cumulative_candidate_count=len(covered),remaining_budget=budget-len(resolved)))
    return dict(verified=len(eligible),blocked=len(names)-len(eligible),
        classified_blocked=len(blocked),unclassified_blocked=sorted(unclassified),
        blocker_budget=budget,steps=steps,conditional_additional=len(covered),
        conditional_total=len(eligible)+len(covered),
        scope='Greedy metadata-only shortlist; every listed blocker must be resolved and parity validated. Not a prediction of implementation effort or native eligibility.')

def coverage_budget_search(entries,budget=8,limit=3,max_states=500000):
    """Maximize metadata-only coverage over unions of complete blocker sets.
    
    Breadth-first enumeration visits the shortest path to each union first.
    The greedy proposal remains an incumbent if the explicit state cap is hit.
    """
    from collections import Counter
    entries=list(entries)
    if max_states<1:raise ValueError('Invalid search state cap')
    greedy=coverage_priority(entries,budget,limit)
    excluded=set(greedy['unclassified_blocked'])
    blocked={r['deck']:frozenset(r['blockers']) for r in entries
             if not r['native_paired_verified'] and r['deck'] not in excluded}
    vocabulary=sorted(set().union(*blocked.values()) if blocked else set())
    bit={reason:1<<i for i,reason in enumerate(vocabulary)}
    masks={name:sum(bit[r] for r in reasons) for name,reasons in blocked.items()}
    weights=Counter(masks.values())
    groups=sorted(m for m in weights if m.bit_count()<=budget)
    def score(mask):
        return sum(n for g,n in weights.items() if g&mask==g)
    def labels(mask):
        return tuple(r for r in vocabulary if bit[r]&mask)
    best=sum(bit[r] for step in greedy['steps'] for r in step['new_blockers'])
    best_score=score(best)
    frontier=[0];seen={0};complete=True
    for _ in range(limit):
        nxt=[]
        for mask in frontier:
            for group in groups:
                proposal=mask|group
                if proposal in seen or proposal.bit_count()>budget:continue
                if len(seen)>=max_states:
                    complete=False;break
                seen.add(proposal);nxt.append(proposal)
                gain=score(proposal)
                if (-gain,proposal.bit_count(),labels(proposal))<(-best_score,best.bit_count(),labels(best)):
                    best,best_score=proposal,gain
            if not complete:break
        if not complete or not nxt:break
        frontier=nxt
    covered=sorted(name for name,mask in masks.items() if mask&best==mask)
    return dict(blocker_budget=budget,step_limit=limit,state_cap=max_states,states_visited=len(seen),
                search_complete=complete,greedy_candidates=greedy['conditional_additional'],
                conditional_additional=len(covered),conditional_total=greedy['verified']+len(covered),
                selected_blockers=list(labels(best)),conditional_candidates=covered,
                scope='Metadata-only union search, no new runtime eligibility. Complete means optimal within the stated equal-cost budget and union limit.')

def coverage_budget_frontier(entries,budgets=(8,10,12,16),limit=3,max_states=500000):
    """Compare complete blocker bundles at several explicit equal-cost budgets.

    A capped search reports only a lower bound, never an optimality claim.
    No changes to eligibility or the engine.
    """
    entries=list(entries)
    if not budgets or tuple(sorted(set(budgets)))!=tuple(budgets) or any(type(b) is not int or b<0 for b in budgets):
        raise ValueError('Invalid frontier budgets')
    results=[coverage_budget_search(entries,budget=b,limit=limit,max_states=max_states) for b in budgets]
    # Preserve a feasible incumbent from smaller budgets when the cap cuts off a search.
    # Complete searches must dominate all earlier feasible proposals.
    best=None
    for row in results:
        if best is not None and row['conditional_additional']<best['conditional_additional']:
            if row['search_complete']:raise ValueError('Non-monotonic complete coverage search')
            for key in ('conditional_additional','conditional_total','selected_blockers','conditional_candidates'):
                row[key]=best[key]
        best=row
    return dict(budgets=list(budgets),step_limit=limit,state_cap=max_states,results=results,
                scope='Conditional metadata-only coverage. Equal blocker costs are not engineering effort estimates; parity still required.')

def hybrid_registry_pairs(specs,projection_lib=None,line_map=None,backend=None):
    """Whole existing Python games; native code only projects compact numeric rows.
    Lockstep comparison of engine attributes and exact RNG after every turn.
    Unsupported projection inputs use the unchanged Python methods.
    """
    from battle_engine import Battle,MAX_TURNS
    from planning_agent import PlanningAgentV0914
    from tools.projection525 import ProjectionAdapter,NativeProjection,CachedProjection,extract
    init=perf_counter()
    if not specs:raise ValueError('No registered rosters for hybrid audit')
    if backend is not None and projection_lib is not None:raise ValueError('Conflicting projection backends')
    backend_is_native=backend is None
    if backend_is_native:
        if projection_lib is None:raise ValueError('Projection backend required')
        backend=NativeProjection(projection_lib)
    hooks=extract()
    initialization_seconds=perf_counter()-init
    lineage=dict(line_map or {});names=sorted(specs);rows=[]
    # This comparison never exports hidden state or feeds it to the policy.
    def same(a,b):
        return a.rng.getstate()==b.rng.getstate() and {k:v for k,v in vars(a).items() if k!='rng'}=={k:v for k,v in vars(b).items() if k!='rng'}
    for i,left in enumerate(names):
        right=names[(i+1)%len(names)]
        for leg in (0,1):
            seed=882700000+i*2+leg
            ordered=(left,right) if leg==0 else (right,left)
            cards,zones=zip(*(specs[n] for n in ordered))
            row=dict(left=ordered[0],right=ordered[1],seed=seed,first=0,ok=False,compared_boundaries=0)
            times=dict(reference=0.,hybrid=0.);cpu=dict(times);setup=dict(times);setup_cpu=dict(times)
            games={};agents={};adapters=[];caches=[]
            try:
                for mode in ('reference','hybrid') if leg==0 else ('hybrid','reference'):
                    t,c=perf_counter(),process_time()
                    if mode=='hybrid':
                        caches=[CachedProjection(backend) for _ in range(2)]
                        adapters=[ProjectionAdapter(cache,hooks=hooks) for cache in caches]
                        classes=[a.agent_class(PlanningAgentV0914) for a in adapters]
                    else:classes=[PlanningAgentV0914]*2
                    agents[mode]=[cls(dict(lineage)) for cls in classes]
                    for agent,roster in zip(agents[mode],cards):
                        if hasattr(agent,'configure_own_deck'):agent.configure_own_deck(roster)
                    opens=tuple(getattr(a,'select_opening',None) for a in agents[mode])
                    games[mode]=Battle(list(cards[0]),list(cards[1]),*zones,seed=seed,force_first=0,opening_selectors=opens)
                    setup[mode]=perf_counter()-t;setup_cpu[mode]=process_time()-c
                a,b=games['reference'],games['hybrid']
                for turn in range(MAX_TURNS+1):
                    if not same(a,b):raise ValueError(f'Engine or RNG mismatch at boundary {turn}')
                    row['compared_boundaries']+=1
                    if a.finished:break
                    for mode in ('reference','hybrid') if (turn+leg)%2==0 else ('hybrid','reference'):
                        g=games[mode];t,c=perf_counter(),process_time()
                        agents[mode][g.current].play_turn(g)
                        times[mode]+=perf_counter()-t;cpu[mode]+=process_time()-c
                if not a.finished or not b.finished:raise ValueError('Incomplete paired games')
                row.update(ok=True,winner=a.winner,turns=a.turn,points=[p.points for p in a.players])
            except Exception as exc:
                row['error']=f'{type(exc).__name__}: {exc}'
            finally:
                row.update(play_seconds=times,play_cpu_seconds=cpu,setup_seconds=setup,setup_cpu_seconds=setup_cpu,
                           sides=[dict(projection=dict(a.stats),cache=dict(c.stats)) for a,c in zip(adapters,caches)])
            rows.append(row)
    summary=hybrid_summary(rows,names,backend_is_native=backend_is_native)
    summary['initialization_seconds']=initialization_seconds
    return rows,summary

def hybrid_summary(rows,names,backend_is_native):
    ordered=sorted(names)
    expected=[(name,ordered[(i+1)%len(ordered)],882700000+i*2,0) if not leg else
              (ordered[(i+1)%len(ordered)],name,882700000+i*2+1,0)
              for i,name in enumerate(ordered) for leg in (0,1)]
    if [(r['left'],r['right'],r['seed'],r['first']) for r in rows]!=expected:raise ValueError('Hybrid pair schedule mismatch')
    names=set(names);passed=[r for r in rows if r['ok']];failed=[r for r in rows if not r['ok']]
    used=set();covered=set();failed_decks=set();calls=hits=fallbacks=0;max_rows=max_entries=0
    for r in rows:
        pair=(r['left'],r['right'])
        if r['ok'] and (len(r['sides'])!=2 or r['compared_boundaries']<1):
            raise ValueError('Incomplete successful hybrid evidence')
        if r['ok']:covered.update(pair)
        else:failed_decks.update(pair)
        for name,s in zip(pair,r['sides']):
            c=s['cache'];p=s['projection']
            if c['calls']!=c['hits']+c['backend_calls'] or c['max_rows']>2048 or c['max_entries']>128:
                raise ValueError('Hybrid cache invariant')
            if p['native_batches']!=c['calls']:raise ValueError('Hybrid projection accounting')
            if r['ok'] and c['backend_calls']:used.add(name)
            calls+=c['backend_calls'];hits+=c['hits'];fallbacks+=p['fallbacks']
            max_rows=max(max_rows,c['max_rows']);max_entries=max(max_entries,c['max_entries'])
    play={m:sum(r['play_seconds'][m] for r in passed) for m in ('reference','hybrid')}
    total={m:play[m]+sum(r['setup_seconds'][m] for r in passed) for m in play}
    cpu={m:sum(r['play_cpu_seconds'][m]+r['setup_cpu_seconds'][m] for r in passed) for m in play}
    exact=covered-failed_decks
    return dict(policy='PlanningAgentV0914',native_backend=backend_is_native,scheduled_decks=len(names),games=len(rows),passed=len(passed),failed=len(failed),
                exact_boundary_count=sum(r['compared_boundaries'] for r in passed),all_games_exact_decks=sorted(exact),
                decks_observed_backend=sorted(used),decks_exact_and_observed_backend=sorted(exact&used),failed_decks=sorted(failed_decks),
                backend_calls=calls,cache_hits=hits,python_fallbacks=fallbacks,max_cache_rows=max_rows,max_cache_entries=max_entries,
                play_seconds=play,total_seconds=total,cpu_seconds=cpu,
                performance_screen=bool(not failed and total['hybrid'] and total['reference']/total['hybrid']>=1.03 and cpu['hybrid']<=cpu['reference']),
                play_speedup=play['reference']/play['hybrid'] if play['hybrid'] else None,
                total_speedup=total['reference']/total['hybrid'] if total['hybrid'] else None,
                verdict='PARITY_PILOT_ONLY_NOT_RELEASE' if not failed and exact==names and calls else 'NO_GO_OR_INCOMPLETE',
                scope='Full Python engine and existing planning policy; only numeric projections use the optional backend. Timings exclude parity comparisons, include adapter setup separately. Coverage is not fully native rollout coverage; failed pairs excluded from timing and block promotion.')

def hybrid_coverage_routes(registry,summary,priority_names):
    """Partition measured hybrid coverage without promoting any native rollout route."""
    entries=list(registry);names={r['deck'] for r in entries if r['route']!='blocked_compile'}
    if len({r['deck'] for r in entries})!=len(entries):raise ValueError('Duplicate coverage entry')
    exact=set(summary['all_games_exact_decks'])
    observed=set(summary['decks_observed_backend'])
    both=set(summary['decks_exact_and_observed_backend'])
    if not (exact<=names and observed<=names and both==exact&observed and summary['scheduled_decks']==len(names)):
        raise ValueError('Hybrid coverage evidence mismatch')
    if summary['games']!=2*len(names) or summary['passed']+summary['failed']!=summary['games']:
        raise ValueError('Hybrid pair accounting mismatch')
    full={r['deck'] for r in entries if r['native_paired_verified']}
    if not full<=names:raise ValueError('Full rollout route outside registry')
    blocked=names-full
    priority=set(priority_names)
    if not priority<=blocked:raise ValueError('Priority set outside pending routes')
    # Observed Python projections may help testing, but are never Rust evidence.
    native_observed=both if summary['native_backend'] else set()
    def row(selected):
        return dict(requested=len(selected),exact=len(selected&exact),
                    observed_native=len(selected&native_observed),
                    observed_native_decks=sorted(selected&native_observed),
                    missing_native_decks=sorted(selected-native_observed))
    return dict(total=row(names),full_rollout_subset=row(full),pending_full_rollout=row(blocked),
                priority_candidates=row(priority),full_rollout_verified=len(full),
                scope='Only the existing numeric projection component is measured in real-policy games. Full native continuation coverage is unchanged by this audit.')

def coverage(path,lib,projection_lib,baseline_path):
    # Existing user deck registry; no roster edits, no promotion.
    from tools.prospective68 import eligible_decks
    from gameplay_catalog import compile_deck,evolution_line_map
    catalog=json.loads(Path(path).read_text());line_map=evolution_line_map(catalog)
    decks=eligible_decks()
    total=compiled=eligible=0;reasons={};near={};blockers={};family_counts={};family_only={};hist={};family_hist={};closest=[];eligible_specs={};compiled_specs={};registry={}
    for key,spec in decks.items():
        total+=1
        cards,err=compile_deck(spec['cards'],catalog)
        if err:
            registry[str(key)]=dict(deck=str(key),route='blocked_compile',errors=err,native_eligible=False)
            reasons['cannot_compile']=reasons.get('cannot_compile',0)+1;continue
        compiled+=1;compiled_specs[str(key)]=(cards,tuple(spec['energy_types']))
        all_reasons=set()
        try:zone_types(tuple(spec['energy_types']))
        except UnsupportedCheckpoint:all_reasons.add('zone/deck length')
        if len(cards)!=20:all_reasons.add('zone/deck length')
        for c in cards:
            card_reasons=set()
            if c.kind!='pokemon' and (c.kind,c.effect) not in TRAINERS:card_reasons.add('trainer:'+c.kind+':'+c.effect)
            if c.kind=='pokemon':
                if required_zone(c)-set(spec['energy_types']):card_reasons.add('required_zone_missing')
                if c.ability not in PASSIVE:card_reasons.add('ability:'+c.ability)
                card_reasons.update(metadata_blockers(c))
                for a in c.attacks:
                    if a.effect not in EFFECTS:card_reasons.add('attack:'+a.effect)
            try:validate_card(c)
            except UnsupportedCheckpoint as e:
                if not card_reasons:card_reasons.add(str(e))
            all_reasons.update(card_reasons)
        for reason in all_reasons:blockers[reason]=blockers.get(reason,0)+1
        families={family(reason) for reason in all_reasons}
        for f in families:family_counts[f]=family_counts.get(f,0)+1
        if len(families)==1:
            f=next(iter(families));family_only[f]=family_only.get(f,0)+1
        hist[len(all_reasons)]=hist.get(len(all_reasons),0)+1
        family_hist[len(families)]=family_hist.get(len(families),0)+1
        closest.append(dict(deck=str(key),blockers=sorted(all_reasons),families=sorted(families)))
        if len(all_reasons)==1:
            reason=next(iter(all_reasons));near[reason]=near.get(reason,0)+1
        try:
            if len(cards)!=20:raise UnsupportedCheckpoint('Unsupported zone/deck length')
            zone_types(tuple(spec['energy_types']))
            for c in cards:validate_card(c)
            validate_zone(cards,tuple(spec['energy_types']))
        except UnsupportedCheckpoint as e:
            reasons[str(e)]=reasons.get(str(e),0)+1
            registry[str(key)]=dict(deck=str(key),route='python_reference_only',native_eligible=False,blockers=sorted(all_reasons),rejection=str(e))
            continue
        eligible+=1;eligible_specs[str(key)]=(cards,tuple(spec['energy_types']))
        registry[str(key)]=dict(deck=str(key),route='native_candidate',native_eligible=True,blockers=[])
    previous_rows=json.loads(Path(baseline_path).read_text())
    if not previous_rows:raise ValueError('Prior registered evidence required')
    actual=registered_pairs(eligible_specs,lib,previous_rows,line_map=line_map)
    if set(actual['rosters_tested'])!=set(eligible_specs):raise ValueError('Native candidates omitted')
    # This audit never changes roster definitions or switches the production policy.
    lineage_rows,lineage_summary=lineage_audit(compiled_specs,line_map)
    rows,smoke=python_registry_smoke(compiled_specs,line_map=line_map)
    by_deck={n:[] for n in compiled_specs}
    for row in rows:
        for n in {row['left'],row['right']}:by_deck[n].append(row)
    for n,entry in registry.items():
        games=by_deck.get(n,[])
        entry.update(lineage=lineage_rows.get(n),signature=decks[n]['signature'],energy_types=list(decks[n]['energy_types']),
                     native_paired_verified=n in eligible_specs,python_games=len(games),
                     python_games_passed=sum(r['ok'] for r in games),
                     python_smoke_passed=bool(games) and all(r['ok'] for r in games))
    if len(registry)!=total or set(registry)!=set(map(str,decks)):raise ValueError('Registry omitted')
    priority=coverage_priority(registry.values())
    budget_frontier=coverage_budget_frontier(registry.values())
    budget_search=budget_frontier['results'][0]
    # All compiled rosters, including priority and otherwise blocked lists.
    # This is a separate experimental projection audit; no rollout whitelist changes.
    hybrid_rows,hybrid=hybrid_registry_pairs(compiled_specs,projection_lib=projection_lib,line_map=line_map)
    hybrid_routes=hybrid_coverage_routes(registry.values(),hybrid,budget_search['conditional_candidates'])
    Path('hybrid825.json').write_text(json.dumps(dict(rows=hybrid_rows,summary=hybrid,routes=hybrid_routes),allow_nan=False))
    print('HYBRID825',json.dumps(dict(games=hybrid['games'],passed=hybrid['passed'],failed=hybrid['failed'],
          exact_boundaries=hybrid['exact_boundary_count'],backend_calls=hybrid['backend_calls'],
          cache_hits=hybrid['cache_hits'],fallbacks=hybrid['python_fallbacks'],total_speedup=hybrid['total_speedup'],
          performance_screen=hybrid['performance_screen'],routes={k:{a:b for a,b in v.items() if not isinstance(b,list)}
          for k,v in hybrid_routes.items() if isinstance(v,dict)}),allow_nan=False),flush=True)
    Path('registry825.json').write_text(json.dumps(dict(decks=list(registry.values()),python_games=rows,
         native_pairs=actual['paired_continuations'],lineage_audit=lineage_summary,coverage_priority=priority,coverage_budget_search=budget_search,coverage_budget_frontier=budget_frontier,hybrid_routes=hybrid_routes,scope='Audit routes only; no runtime integration or release'),allow_nan=False))
    print('REGISTRY825',json.dumps(dict(registered=total,compiled=compiled,native_verified=eligible,
          python_reference_only=compiled-eligible,compile_blocked=total-compiled,python_smoke=smoke,lineage_audit=lineage_summary),allow_nan=False),flush=True)
    out=dict(registered_pairs=actual,registered_multi_source_verified=sorted(n for n,(_,z) in eligible_specs.items() if len(z)>1),registered_multi_source_candidates=sum(len(z)>1 for _,z in compiled_specs.values()),python_registry_smoke=smoke,lineage_audit=lineage_summary,coverage_priority=priority,coverage_budget_search=budget_search,coverage_budget_frontier=budget_frontier,hybrid_projection=hybrid,hybrid_routes=hybrid_routes,registered_candidates=total,compiled=compiled,native_subset_eligible=eligible,rejections=reasons,all_deck_blockers=blockers,one_listed_blocker=near,
             family_deck_counts=family_counts,family_only_candidates=family_only,blocker_count_histogram=hist,family_count_histogram=family_hist,
             closest_decks=sorted(closest,key=lambda row:(len(row['families']),len(row['blockers']),row['deck']))[:32],
             family_note='Name-based triage, not verified semantic grouping or eligibility; one-family candidate is not necessarily unlockable.',
             scope='Card/zone preflight only; does not establish policy/state compatibility.')
    Path('coverage825.json').write_text(json.dumps(out))
    print('COVERAGE825',json.dumps(out))
    print('PRIORITY825',json.dumps(priority))
    if hybrid['failed'] or hybrid_routes['total']['exact']!=compiled or not hybrid['native_backend'] or not hybrid['backend_calls']:
        raise ValueError('Hybrid parity incomplete; see hybrid825.json')

def report():
    totals=[dict(wall=0.,cpu=0.,init=0.,rss=[]) for _ in range(2)]
    frames=coins=draws=words=0;speedups=[];seeds=set();profiles=[];latency={m:[] for m in ('python','rust')}
    for w in range(WORKERS):
        pair=[]
        for k,m in enumerate(('python','rust')):
            d=json.loads(Path(f'rollout825-{w}-{m}.json').read_text())
            if d['mode']!=m or d['worker']!=w or len(d['rows'])!=PER:raise ValueError('Incomplete shard')
            totals[k]['init']+=d['initialization_seconds'];totals[k]['rss'].append(d['peak_rss_kib'])
            for i,r in enumerate(d['rows']):
                if r['seed']!=START+w*PER+i or r['prefix']!=i%5 or r['zone_counts']!=([1,1] if i%2==0 else [2+((r['seed']+j)%2) for j in (0,1)]) or not all(math.isfinite(r[x]) and r[x]>0 for x in ('wall','cpu')):
                    raise ValueError('Invalid identity or timing')
                totals[k]['wall']+=r['wall'];totals[k]['cpu']+=r['cpu'];latency[m].append(r['wall'])
            pair.append(d['rows']);profiles.extend(d.get('profiles',[]))
        for a,b in zip(*pair):
            different=[x for x in ('seed','prefix','zone_counts','digest','frames','terminal') if a[x]!=b[x]]
            if different:raise ValueError(f'Trajectory/RNG mismatch worker={w} seed={a["seed"]} prefix={a["prefix"]} fields={different} python_terminal={a["terminal"]} rust_terminal={b["terminal"]}')
            frames+=a['frames'];coins+=a['terminal'][5];words+=a['terminal'][6];draws+=a['terminal'][3]==-1;seeds.add(a['seed'])
        speedups.append(sum(r['wall'] for r in pair[0])/sum(r['wall'] for r in pair[1]))
    if len(seeds)!=WORKERS*PER or not coins or not draws or words<=coins:raise ValueError('Coverage')
    cov=json.loads(Path('coverage825.json').read_text())
    registry=json.loads(Path('registry825.json').read_text())
    manifest=registry['decks']
    audit=json.loads(Path('hybrid825.json').read_text())
    hybrid=audit['summary'];names=[r['deck'] for r in manifest if r['route']!='blocked_compile']
    computed=hybrid_summary(audit['rows'],names,backend_is_native=hybrid['native_backend'])
    computed['initialization_seconds']=hybrid['initialization_seconds']
    if computed!=hybrid or hybrid!=cov['hybrid_projection']:raise ValueError('Hybrid summary mismatch')
    routes=hybrid_coverage_routes(manifest,hybrid,cov['coverage_budget_search']['conditional_candidates'])
    if routes!=audit['routes'] or routes!=cov['hybrid_routes'] or routes!=registry['hybrid_routes']:
        raise ValueError('Hybrid route evidence mismatch')
    if registry['coverage_priority']!=cov['coverage_priority'] or coverage_priority(manifest)!=cov['coverage_priority']:raise ValueError('Coverage priority evidence mismatch')
    frontier=coverage_budget_frontier(manifest)
    if registry['coverage_budget_frontier']!=cov['coverage_budget_frontier'] or frontier!=cov['coverage_budget_frontier']:raise ValueError('Coverage frontier evidence mismatch')
    if registry['coverage_budget_search']!=cov['coverage_budget_search'] or frontier['results'][0]!=cov['coverage_budget_search']:raise ValueError('Coverage search evidence mismatch')
    if len(manifest)!=cov['registered_candidates'] or len({r['deck'] for r in manifest})!=len(manifest):raise ValueError('Incomplete all-deck manifest')
    if sum(r['native_paired_verified'] for r in manifest)!=cov['native_subset_eligible']:raise ValueError('Native coverage mismatch')
    if sorted(r['deck'] for r in manifest if r['native_paired_verified'] and len(r['energy_types'])>1)!=cov['registered_multi_source_verified']:raise ValueError('Multi-source coverage mismatch')
    smoke=cov['python_registry_smoke']
    if registry['lineage_audit']!=cov['lineage_audit'] or smoke['lineage_entries']!=cov['lineage_audit']['map_entries']:raise ValueError('Lineage evidence mismatch')
    if sum(r.get('observed_skip_events',0) for r in registry['python_games'])!=smoke['observed_skip_events']:raise ValueError('Observed event evidence mismatch')
    if len(registry['python_games'])!=smoke['games'] or sum(r['ok'] for r in registry['python_games'])!=smoke['passed']:raise ValueError('Python coverage mismatch')
    cpu=totals[1]['cpu']/totals[0]['cpu'];rss=max(totals[1]['rss'])/max(totals[0]['rss'])
    if len(profiles)!=WORKERS*(PER//8) or any(not all(math.isfinite(v) and v>0 for v in p.values()) for p in profiles):raise ValueError('Incomplete phase profile')
    phases={k:sum(p[k] for p in profiles)/len(profiles) for k in profiles[0]}
    def quantile(values,q):return sorted(values)[math.ceil(len(values)*q)-1]
    profile=dict(samples=len(profiles),mean_seconds=phases,phase_fractions={k:phases[k]/sum(phases[j] for j in ('preflight_pack_rng','native_call','decode_rng_restore')) for k in ('preflight_pack_rng','native_call','decode_rng_restore')},
        boundary_validation_speedup=phases['old_boundary']/phases['new_boundary'],boundary_total_speedup=phases['old_boundary_total']/phases['new_boundary_total'],
        inventory_identity_speedup=phases['old_inventory']/phases['new_inventory'],inventory_identity_total_speedup=phases['old_inventory_total']/phases['new_inventory_total'],
        state_checks_speedup=phases['old_state_checks']/phases['new_state_checks'],state_checks_total_speedup=phases['old_state_checks_total']/phases['new_state_checks_total'],combined_speedup=phases['old_combined_total']/phases['new_combined_total'],serialization_speedup=phases['old_serialization']/phases['new_serialization'],serialization_prepare_speedup=phases['old_serialization_prepare']/phases['new_serialization_prepare'],serialization_total_speedup=phases['old_serialization_total']/phases['new_serialization_total'],metadata_catalog_speedup=phases['old_metadata_catalog']/phases['new_metadata_catalog'],metadata_validation_speedup=phases['old_metadata_validation']/phases['new_metadata_validation'],metadata_prepare_speedup=phases['old_metadata_prepare']/phases['new_metadata_prepare'],metadata_total_speedup=phases['old_metadata_total']/phases['new_metadata_total'],validation_ab_speedup=phases['old_validation']/phases['new_validation'],validation_total_ab_speedup=phases['old_validation_total']/phases['new_validation_total'],bridge_ab_speedup=phases['old_bridge_total']/phases['new_bridge_total'],bridge_prepare_ab_speedup=phases['old_bridge_prepare']/phases['new_bridge_prepare'],bridge_decode_ab_speedup=phases['old_bridge_decode']/phases['new_bridge_decode'],pack_raw_vs_list_speedup=phases['pack_list']/phases['pack_raw'],warm_preparation_speedup=phases['cold_preflight_pack_rng']/phases['preflight_pack_rng'],rng_tape_reuse_speedup=phases['fresh_rng_tape']/phases['rng_tape'],rng_decode_reuse_speedup=phases['fresh_decode_rng_restore']/phases['decode_rng_restore'],latency_seconds={m:{'p50':quantile(values,.5),'p95':quantile(values,.95),'max':max(values)} for m,values in latency.items()},scope='Synthetic rollouts are cold by default; same checkpoint warm/cold preparation A/B uses separate instrumented calls; registered repeated rosters use bounded caches in both backends. RSS includes fixture setup.')
    out=dict(profile=profile,paired_continuations=len(seeds),multi_source_synthetic_pairs=WORKERS*(PER//2),exact_state_frames=frames,exact_coin_choices=coins,exact_rng_words=words,draws=draws,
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
    Path('metrics825.json').write_text(json.dumps(out,allow_nan=False))
    print('ROLLOUT825',json.dumps(out,allow_nan=False))
    if smoke['failed'] or cov['compiled']!=cov['registered_candidates']:raise ValueError('Registry smoke or compilation failures; see registry825.json')

if __name__=='__main__':
    if sys.argv[1]=='report':report()
    elif sys.argv[1]=='coverage':coverage(sys.argv[2],sys.argv[3],sys.argv[4],sys.argv[5])
    else:run(int(sys.argv[1]),sys.argv[2],sys.argv[3])



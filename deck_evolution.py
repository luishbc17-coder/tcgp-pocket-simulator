"""Bounded evolutionary search over compiled legal decks. Technical simulations only.
All charged games are reserved before execution, including failed screens. No holdout
results are fed back into search. Cache is local to a run and phase-specific.
"""
from collections import Counter, defaultdict
from dataclasses import replace
import random
from evolution_statistics import compare, conservative_merit, wilson
from deck_lab import (_indexes, _compiler, _shape, _energy_tuple, _energy_valid,
                      _structure, _compatible_reference, _screen, _HANDLERS)
from gameplay_catalog import evolution_line_map
from strategic_cards import profile, diagnostic_priorities, usage_by_card
from deck_objectives import OBJECTIVES, focus_summary, energy_review, objective_eligible
from deck_package_search import propose_packages, single_change

BUDGETS=(5000,20000,50000,100000)

def signature(cards): return tuple(sorted(cards.items()))

def distance(a,b):
    return sum(abs(a.get(k,0)-b.get(k,0)) for k in a.keys()|b.keys())//2

def measures(screen, priority=None):
    rows=screen['rivals']; games=screen['games']; focus=focus_summary(screen)
    first=sum(r['first_wins'] for r in rows)/(games/2)
    second=sum(r['second_wins'] for r in rows)/(games/2)
    target=next((r['wins']/r['played'] for r in rows if r['name']==priority),screen['rate'])
    return dict(win=screen['rate'],priority=target,first=first,second=second,
                worst=min(r['wins']/r['played'] for r in rows),focus=focus)

def merit(m, objective, priority=None):
    f=m['focus']; a=f['attack_presence'] or 0; s=f['attack_share'] or 0; p=f['presence'] or 0
    value=.64*m['win']+.16*m['priority']+.10*min(m['first'],m['second'])+.10*m['worst']
    if objective=='protagonist': value+=.22*s+.10*a
    elif objective=='shared': value+=.10*s+.07*a
    elif objective=='support': value+=.12*p
    return value

def pareto(rows, objective):
    def vector(r):
        m=r['metrics']; f=m['focus']
        return (m['win'],m['priority'],min(m['first'],m['second']),m['worst']) + (
            ((f['attack_share'] or 0),(f['attack_presence'] or 0)) if objective in ('protagonist','shared')
            else ((f['presence'] or 0),) if objective=='support' else ())
    # Collapse equal objective vectors for dominance checks; preserve their lists.
    vectors=[vector(r) for r in rows]; unique=set(vectors)
    front={v for v in unique if not any(u!=v and all(a>=b for a,b in zip(u,v)) for u in unique)}
    return [r for r,v in zip(rows,vectors) if v in front]

def optimize_deck(options, fixed, core, gameplay, *, opponents, priority=None,
                  objective='protagonist', budget=5000, seed=42, progress=None, allow_indirect=False, pilot_entry=None, package_search=False, memory=None,
                  preserve_team=False, evolve_team=False):
    if objective not in OBJECTIVES or type(budget) is not int or not 100 <= budget <= 100000:
        raise ValueError('Objetivo ou orçamento inválido.')
    if type(seed) is not int or not 0<=seed<2**63: raise ValueError('Semente inválida.')
    if not options: raise ValueError('Gere pelo menos uma lista inicial.')
    catalog,raw=_indexes(core,gameplay); get=_compiler(catalog,raw)
    line=evolution_line_map(list(raw.values())); zone=_energy_tuple(options[0]['energy_types'])
    fixed=_shape(fixed); focus=tuple(options[0].get('diagnosis',{}).get('focus_ids',()))
    base=_shape(options[0]['cards'])
    for cid in focus:
        fixed[cid]=max(fixed.get(cid,0),base.get(cid,0))
    if not _energy_valid(zone) or any(not get(cid)[0] for cid in base.keys()|fixed.keys()):
        raise ValueError('Lista inicial ou Zona não suportada.')
    if not _structure(base,zone,get,line,fixed): raise ValueError('Lista inicial incompatível com cartas fixadas.')
    if focus and objective in ('protagonist','shared') and not allow_indirect and energy_review([get(c)[0] for c in focus],zone)['blocked']:
        raise ValueError('Energia incompatível com o foco.')
    rivals=[]; excluded=[]
    for entry in opponents:
        ready=_compatible_reference(entry,get); other=_energy_tuple(entry.get('energy_types'))
        name=str(entry.get('name','Rival'))
        if not ready or (ready==base and set(other)==set(zone)) or any(r[1]==ready and set(r[2])==set(other) for r in rivals):
            excluded.append(name); continue
        if len(rivals)<3: rivals.append((name,ready,other))
    if not rivals or len({r[0] for r in rivals}) != len(rivals):
        raise ValueError('Selecione adversários suportados, distintos e com nomes únicos.')
    k=len(rivals); rng=random.Random(seed); search_seed=seed+40_000_000; intermediate_seed=seed+60_000_000; validation_seed=seed+80_000_000
    # 4 independent holdout screens, each at most 1000 games/rival (batch limit).
    final_n=min(1000, max(4,round(budget*.46/(8*k))*2))
    search_n=16 if budget<10000 else 32 if budget<50000 else 64
    search_cap=budget-4*final_n*k
    if search_cap<search_n*k: search_n=max(2,(search_cap//k)//2*2)
    inter_n=search_n*2
    inter_count=min(8,max(0,(search_cap-search_n*k)//(2*inter_n*k)),int(budget*.155/(inter_n*k)))
    inter_cap=search_cap
    search_cap-=inter_count*inter_n*k
    charged=0; completed=0; failures=0; cache={}; archive=[]; history=[]; final=[]
    failure_log=[]; interventions=[]; packages=[]; neighbors=defaultdict(list); learning=defaultdict(lambda: {"tests":0,"sum_delta":0.,"positive":0}); method_learning=defaultdict(lambda: {"tests":0,"sum_delta":0.,"positive":0})
    if preserve_team and evolve_team:
        raise ValueError('Escolha apenas um modo de evolução.')
    if preserve_team or evolve_team:
        import bench_strategy
        donors = bench_strategy.sources(fixed, zone, get)
        def team(cards):
            return {cid: n for cid, n in cards.items() if get(cid)[0].kind == 'pokemon'}
        original_team = team(base)
        def valid_team(cards):
            current = team(cards)
            if preserve_team and current != original_team:
                return False
            if not bench_strategy.valid(cards, fixed, zone, get, donors):
                return False
            if current == original_team:
                return True
            # Only allow a new support, a usable attacker or its prerequisites.
            parents = {get(k)[0].evolves_from.casefold() for k in current}
            if any(get(k)[0].effect == 'rare_candy' for k in cards):
                parents.update(line[p].casefold() for p in tuple(parents) if line.get(p))
            for cid in current.keys() - original_team.keys():
                mon = get(cid)[0]
                if mon.name.casefold() in parents:
                    continue
                if any(set(a.cost) <= {*zone, 'colorless'} and
                       (a.damage >= 60 or a.effect == 'both_benches_times_20') for a in mon.attacks):
                    continue
                if 'energy_team' not in profile(mon, zone, [get(k)[0] for k in current],
                                                [get(k)[0] for k in focus])['roles']:
                    return False
            return True

    def valid(c):
        return (sum(c.values())==20 and all(0<n<=2 and get(cid)[0] for cid,n in c.items())
                and not any(c==r[1] and set(zone)==set(r[2]) for r in rivals)
                and (not (preserve_team or evolve_team) or valid_team(c))
                and _structure(c,zone,get,line,fixed))
    def evaluate(cards,phase,gen,parents=(),method='seed'):
        nonlocal charged,completed,failures
        sig=signature(cards); key=(phase,sig)
        if key in cache: return cache[key]
        n,s,cap={'search':(search_n,search_seed,search_cap),'intermediate':(inter_n,intermediate_seed,inter_cap),'validation':(final_n,validation_seed,budget)}[phase]
        if charged+n*k>cap or not valid(cards): return None
        charged+=n*k
        errors=[]
        try: screen=_screen(cards,zone,rivals,line,get,s,games_per_rival=n,focus_ids=focus,paired=True,failure_details=errors,pilot_entry=pilot_entry)
        except _HANDLERS + (AssertionError,) as exc:
            errors.append(dict(type=type(exc).__name__,message=str(exc))); screen=None
        if not screen or screen['games']!=n*k:
            failures+=1; cache[key]=None
            failure_log.append(dict(phase=phase,generation=gen,cards=dict(cards),energy_types=list(zone),seed=s,games_per_rival=n,details=errors or [{"message":"Tela incompleta ou inválida; sem detalhe do motor."}]))
            if progress: progress(charged,budget,gen,phase)
            return None
        completed+=screen['games']; m=measures(screen,priority)
        row=dict(cards=dict(cards),metrics=m,score=merit(m,objective,priority),generation=gen,method=method,
                 parents=list(parents),eligible=objective_eligible(objective,screen,focus),screen=screen,
                 conservative_score=conservative_merit(screen,m,objective,merit),win_interval=list(wilson(screen['wins'],screen['games'])))
        if phase=='search' and ('search',signature(base)) in cache and cache[('search',signature(base))]:
            row['comparison_to_original']=compare(screen,cache[('search',signature(base))]['screen'])
        cache[key]=row
        if progress: progress(charged,budget,gen,phase)
        return row
    # Compile once, de-duplicate alternate art with identical gameplay.
    known=[]; seen=set(); species=defaultdict(list)
    for cid in sorted(catalog):
        c=get(cid)[0]
        if not c: continue
        species[c.name.casefold()].append(c)
        key=replace(c,id='')
        if key not in seen or cid in base:
            known.append(c); seen.add(key)
    focused=[get(cid)[0] for cid in focus]
    contexts={}
    def context(parent):
        cards=parent['cards']; mons=[get(cid)[0] for cid in cards if get(cid)[0].kind=='pokemon']
        psig=signature(cards)
        if psig not in contexts:
            weights,_=diagnostic_priorities(parent['screen'],priority)
            usage=usage_by_card(parent['screen'],priority)
            names=Counter()
            for cid,n in cards.items(): names[get(cid)[0].name.casefold()]+=n
            pool=[]; probs=[]
            for c in known:
                if names[c.name.casefold()]>=2: continue
                p=profile(c,zone,mons,focused)
                if not p['roles']: continue
                pool.append(c); probs.append(.15+max(0,p['score'])*.1+sum(weights.get(r,0) for r in p['roles']))
            contexts[psig]=(usage,pool,probs)
        return contexts[psig]
    def mutation(parent, other=None):
        cards=parent['cards']; usage,pool,probs=context(parent)
        free=[cid for cid,n in cards.items() for _ in range(n-fixed.get(cid,0))]
        if not free: return None
        # A new evolutionary line is added as a package, with exact parent names.
        def pkg(c):
            result=[c.id]; cur=c
            while cur.stage and cur.kind=='pokemon':
                ps=[p for p in species[cur.evolves_from.casefold()] if p.stage==cur.stage-1 and (p.kind=='pokemon' or p.effect=='fossil')]
                if not ps: return []
                cur=rng.choice(ps)
                existing=next((cid for cid in cards if get(cid)[0].name.casefold()==cur.name.casefold()),None)
                if existing is None: result.append(cur.id)
            return result
        # Swap a whole set of prints of the same species (e.g. different Eevee).
        # Doing this explicitly avoids the two-copies-by-name pool filter.
        # Mild adaptive preference, with exploration floor; not a causal estimate.
        def weight(method):
            d=method_learning[method]; return max(.5,min(2.,1+4*d['sum_delta']/(d['tests']+5)))
        if rng.random()<min(.30,.15*weight('print_swap')):
            old=rng.choice(free); c=get(old)[0]
            alternatives=[x for x in species[c.name.casefold()] if x.id!=old and replace(x,id='')!=replace(c,id='')]
            if alternatives:
                inc=rng.choice(alternatives).id
                n=cards[old]-fixed.get(old,0)
                r=Counter(cards); r[old]-=n; r[inc]+=n
                result={cid:q for cid,q in r.items() if q>0}
                if valid(result): return result,'print_swap'
        if other and rng.random()<min(.65,.40*weight('crossover')):
            diff=list((Counter(other['cards'])-Counter(cards)).elements()); rng.shuffle(diff)
            incoming=diff[:rng.randint(1,min(3,len(diff)))] if diff else []
            method='crossover'
        else:
            if not pool: return None
            c=rng.choices(pool,weights=[v*max(.5,min(2.,1+4*learning[x.id]['sum_delta']/(learning[x.id]['tests']+5))) for x,v in zip(pool,probs)],k=1)[0]; incoming=pkg(c); method='package' if len(incoming)>1 else 'mutation'
            if incoming and len(incoming)==1 and rng.random()<min(.45,.25*weight('mutation')):
                incoming.append(rng.choices(pool,weights=probs,k=1)[0].id)
        if not incoming or len(incoming)>len(free): return None
        # Sample without replacement from physical copies; low-use trainers have
        # greater exploration weight, but high-use cards are not forbidden.
        outgoing=[]; free=list(free)
        for _ in incoming:
            probs=[1.15-usage.get(cid,.5) if get(cid)[0].kind!='pokemon' else .55 for cid in free]
            ix=rng.choices(range(len(free)),weights=probs,k=1)[0]; outgoing.append(free.pop(ix))
        c=Counter(cards); c.subtract(outgoing); c.update(incoming)
        result={cid:n for cid,n in c.items() if n>0}
        return (result,method) if valid(result) else None
    import loss_guidance
    issue = None
    targeted = []
    local_queues={}
    def local_swap(parent, target=False):
        cards=parent['cards']; sig=(signature(cards), target)
        if sig not in local_queues:
            usage,pool,probs=context(parent)
            # Low observed usage is a test priority, not a deletion rule.
            # Keep Pokemon and fixed cards in this controlled pass.
            outgoing=sorted((cid for cid,n in cards.items() if n>fixed.get(cid,0) and get(cid)[0].kind!='pokemon'),key=lambda cid:(usage.get(cid,.65),cid))[:4]
            incoming=sorted(zip(pool,probs),key=lambda t:(-(t[1]+learning[t[0].id]['sum_delta']/(learning[t[0].id]['tests']+5)),t[0].id))
            # First try each role and the strongest diagnostic alternatives;
            # round-robin the outgoing cards rather than exhausting one slot.
            choices=[]; seen_roles=set(); mons=[get(cid)[0] for cid in cards if get(cid)[0].kind=='pokemon']
            for c,w in incoming:
                if c.kind=='pokemon' or c.id in outgoing: continue
                roles=profile(c,zone,mons,focused)['roles']
                if set(roles)-seen_roles: choices.append(c.id); seen_roles.update(roles)
                if len(choices)>=8: break
            for c,w in incoming:
                if c.kind!='pokemon' and c.id not in choices and c.id not in outgoing: choices.append(c.id)
                if len(choices)>=12: break
            if target:
                choices = loss_guidance.targeted_choices(issue, [
                    (c, profile(c,zone,mons,focused)['roles']) for c,w in incoming
                    if c.kind != 'pokemon' and c.name not in targeted])
                local_queues[sig] = [(old,new) for old in outgoing for new in choices
                                     if get(old)[0].name != get(new)[0].name]
            else:
                local_queues[sig]=[(old,new) for new in choices for old in outgoing if old!=new]
        queue=local_queues[sig]
        while queue:
            old,new=queue.pop(0); c=Counter(cards); c[old]-=1; c[new]+=1
            if target and get(new)[0].name in targeted:
                continue
            proposal={cid:n for cid,n in c.items() if n>0}
            if valid(proposal) and ('search',signature(proposal)) not in cache:
                return proposal, ('loss_swap' if target else 'controlled_swap')
        return None
    def learn(row,parent):
        method=row['method']; effect=compare(row['screen'],parent['screen'])
        added=dict(Counter(row['cards'])-Counter(parent['cards'])); removed=dict(Counter(parent['cards'])-Counter(row['cards']))
        d=method_learning[method]; d['tests']+=1; d['sum_delta']+=effect['delta']; d['positive']+=effect['delta']>0
        if sum(added.values())==sum(removed.values())==1:
            neighbors[signature(parent['cards'])].append(row)
            cid=next(iter(added)); d=learning[cid]; d['tests']+=1; d['sum_delta']+=effect['delta']; d['positive']+=effect['delta']>0
            interventions.append(dict(generation=row['generation'],method=method,added=added,removed=removed,parent_cards=parent['cards'],cards=row['cards'],effect=effect,priority_delta=row['metrics']['priority']-parent['metrics']['priority'],focus_delta=row['metrics']['focus']['attack_share']-parent['metrics']['focus']['attack_share'] if row['metrics']['focus']['attack_share'] is not None and parent['metrics']['focus']['attack_share'] is not None else None))
    def ranked(rows): return sorted(rows,key=lambda r:(r['eligible'],r['conservative_score']+.15*r.get('comparison_to_original',{}).get('lower',0.),r['metrics']['win'],signature(r['cards'])),reverse=True)
    base_row=evaluate(base,'search',0)
    if base_row is None: raise ValueError('Não foi possível simular a referência.')
    base_row['comparison_to_original']=compare(base_row['screen'],base_row['screen'])
    if evolve_team:
        issue = loss_guidance.signal(base_row['screen'], priority)
    archive.append(base_row)
    for opt in options[1:]:
        c=_shape(opt['cards'])
        if set(opt['energy_types'])==set(zone) and signature(c)!=signature(base) and valid(c):
            r=evaluate(c,'search',0)
            if r and r not in archive: archive.append(r)
    # Historical results only supply compatible starting lists; new screens are
    # charged to the same budget and no historical rates enter the ranking.
    historical_seeds=0; historical_proposals=[]
    if memory:
        from deck_memory import contextual_seeds
        from deck_pilot import describe
        limit=max(0,min(4,(search_cap-charged)//(search_n*k)//5))
        items=contextual_seeds(memory,fixed,zone,focus,rivals=[r[0] for r in rivals],
            priority=priority,policy=describe(pilot_entry)['id'],
            seeds=(search_seed,intermediate_seed,validation_seed),
            exclude=[sig for phase,sig in cache if phase=='search'],valid=valid,limit=limit)
        for item in items:
            c=_shape(item['cards'])
            r=evaluate(c,'search',0,method='historical_seed')
            historical_proposals.append(dict(cards=c,source_seed=item['seed'],source_games=item['games'],
                source_policy=item['policy'],matched_rivals=sorted({x['name'] for x in item['rivals']} & {x[0] for x in rivals}),
                screened=r is not None))
            if r:archive.append(r);historical_seeds+=1
    gen=0; stagnant=0
    while charged+search_n*k<=search_cap and stagnant<3:
        gen+=1; old=len(archive)
        front=ranked(pareto(archive,objective)); order=ranked(archive)
        parents=[]
        for r in order[:2]+front+order:
            if r not in parents and (len(parents)<2 or all(distance(r['cards'],p['cards'])>=2 for p in parents)):
                parents.append(r)
            if len(parents)>=8: break
        attempts=0; new=0
        while new<12 and attempts<240 and charged+search_n*k<=search_cap:
            attempts+=1; p=rng.choice(parents); q=rng.choice(parents)
            # Reserve about half the successful slots for local tests. First
            # generation uses the reference, subsequent ones exploit elite lists.
            bundle=None
            # Reinvest at most three successful slots per generation in explicit
            # packages of measured siblings. Preserve local and random exploration.
            if package_search and 6<=new<9:
                for parent in [base_row]+parents:
                    proposals=propose_packages(parent,neighbors[signature(parent['cards'])],valid,
                        lambda sig:('search',sig) in cache,limit=1)
                    if proposals:
                        p=parent;bundle=proposals[0]
                        break
            if bundle:
                proposal=(bundle[0],'measured_package')
            elif new<6:
                p=base_row if gen==1 else parents[new%min(3,len(parents))]
                proposal = local_swap(p, target=True) if issue and gen == 1 and new < 3 else None
                if not proposal: proposal=local_swap(p)
                if not proposal: proposal=mutation(p,q)
            else: proposal=mutation(p,q)
            if not proposal: continue
            cards,method=proposal
            if ('search',signature(cards)) in cache: continue
            r=evaluate(cards,'search',gen,[signature(p['cards']),signature(q['cards'])] if method=='crossover' else [signature(p['cards'])],method)
            if r:
                if method == 'loss_swap':
                    incoming = next(iter(Counter(cards) - Counter(p['cards'])))
                    targeted.append(get(incoming)[0].name)
                archive.append(r); new+=1; learn(r,p)
                if bundle:
                    _,a,b=bundle
                    packages.append(dict(generation=gen,base=p['cards'],a=a['cards'],b=b['cards'],combined=r['cards'],
                        changes=[single_change(p['cards'],a['cards']),single_change(p['cards'],b['cards'])],
                        games=r['screen']['games'],base_rate=p['metrics']['win'],a_rate=a['metrics']['win'],
                        b_rate=b['metrics']['win'],combined_rate=r['metrics']['win'],
                        interaction=r['metrics']['win']-a['metrics']['win']-b['metrics']['win']+p['metrics']['win'],
                        comparison=compare(r['screen'],p['screen'])))
        best=ranked(archive)[0]
        history.append(dict(generation=gen,new_candidates=len(archive)-old,charged_games=charged,
                            best_win=best['metrics']['win'],best_focus=best['metrics']['focus'],best_cards=best['cards'],eligible=best['eligible']))
        stagnant=stagnant+1 if len(archive)==old else 0
    stop_reason='budget' if charged+search_n*k>search_cap else 'search_exhausted'
    # Progressive selection: a separate larger sample for promising, diverse lists.
    order=ranked(archive); front=ranked(pareto(archive,objective)); mid_picks=[]
    if inter_count:
        mid_picks=[base_row]
        for r in order[:2]+front+order:
            if len(mid_picks)>=inter_count: break
            if r not in mid_picks and (len(mid_picks)<2 or all(distance(r['cards'],p['cards'])>=2 for p in mid_picks)):
                mid_picks.append(r)
            if len(mid_picks)>=inter_count: break
        for r in order:
            if len(mid_picks)>=inter_count: break
            if r not in mid_picks: mid_picks.append(r)
    intermediate=[]
    for r in mid_picks:
        v=evaluate(r['cards'],'intermediate',r['generation'],r['parents'],r['method'])
        if v: intermediate.append(v)
    # Choose all finalists before reading the holdout. Never mix sample sizes in ranking.
    mid_base=next((r for r in intermediate if r['cards']==base),None)
    if mid_base:
        for r in intermediate:
            r['comparison_to_original']=compare(r['screen'],mid_base['screen'])
    candidates=intermediate if len(intermediate)>=4 else archive
    order=ranked(candidates); front=ranked(pareto(candidates,objective)); picks=[base_row]
    for r in order[:1]+front+order:
        if all(signature(r['cards'])!=signature(p['cards']) for p in picks) and (len(picks)<2 or all(distance(r['cards'],p['cards'])>=2 for p in picks[1:])): picks.append(r)
        if len(picks)==4: break
    for r in order:
        if len(picks)==4: break
        if all(signature(r['cards'])!=signature(p['cards']) for p in picks): picks.append(r)
    if evolve_team and not any(team(r['cards']) != original_team for r in picks):
        # Compare a different lineup on fresh games, without displacing the reference.
        alternate = next((r for r in ranked(archive) if r['eligible']
                          and team(r['cards']) != original_team), None)
        if alternate:
            picks = picks[:3] + [alternate]
    for r in picks:
        v=evaluate(r['cards'],'validation',r['generation'],r['parents'],r['method'])
        if v: final.append(v)
    if not final or final[0]['cards']!=base: raise ValueError('Validação da referência falhou; sem recomendação.')
    original=final[0]; approved=[]
    for r in final:
        m=r['metrics']; b=original['metrics']; r['delta']=m['win']-b['win']; r['priority_delta']=m['priority']-b['priority']
        r['comparison']=compare(r['screen'],original['screen'],comparisons=3)
        r['priority_comparison']=compare(r['screen'],original['screen'],rival=priority,comparisons=3) if priority in [x[0] for x in rivals] else None
        # A positive point estimate is not a confirmed improvement. No holdout feedback.
        r['approved']=r is not original and r['eligible'] and r['delta']>=.02 and r['comparison']['paired'] and r['comparison']['lower']>0 and (not priority or r['priority_delta']>=-.02)
        r['status']='reference' if r is original else 'approved' if r['approved'] else 'ineligible' if not r['eligible'] else 'promising_unconfirmed' if r['delta']>0 else 'not_improved'
        r['added']=dict(Counter(r['cards'])-Counter(base)); r['removed']=dict(Counter(base)-Counter(r['cards']))
        if r['approved']: approved.append(r)
    chosen=ranked(approved)[0] if approved else original
    from deck_pilot import describe
    # Persist only complete held-out observations; subsequent runs must
    # simulate historical starting lists again. Namespace includes exact rivals,
    # energy, focus, pilot and catalog; legacy blocks cannot be mixed with this.
    from deck_memory import clean,digest
    policy=describe(pilot_entry)
    context=digest(['evolution_0100_c7',rivals,zone,focus,policy['id'],digest(gameplay)])
    records=[clean(dict(cards=r['cards'],energy_types=list(zone),focus_ids=list(focus),role=[],plan='comparison',
        stage='evolution_validation',seed=validation_seed,policy=policy['id'],context=context,
        wins=r['screen']['wins'],games=r['screen']['games'],rivals=r['screen']['rivals'],selected=r['approved'])) for r in final]
    return dict(version='0.10.0-beta',package_search=package_search,packages=packages,historical_seeds=historical_seeds,historical_proposals=historical_proposals,records=records,pilot_policy=describe(pilot_entry),objective=objective,focus=list(focus),energy_types=list(zone),budget=budget,
                charged_games=charged,completed_games=completed,failed_screens=failures,search_seed=search_seed,
                validation_seed=validation_seed,intermediate_seed=intermediate_seed,search_games_per_rival=search_n,validation_games_per_rival=final_n,
                intermediate_games_per_rival=inter_n,intermediate_results=[{k:v for k,v in r.items() if k!='screen'} for r in intermediate],
                loss_signal=issue, targeted_trainers=targeted,
                team_variants=sum(team(r['cards']) != original_team for r in archive) if evolve_team else 0,
                candidates=len(archive),initial_seeds=sum(r['generation']==0 for r in archive),history=history,finalists=final,preferred_cards=chosen['cards'],recommended=chosen is not original,
                failure_log=failure_log,partial_games_in_failed_screens=sum(e.get('completed',0)+e.get('completed_previous',0) for f in failure_log for e in f['details']),interventions=interventions,learning={'cards':{cid:d for cid,d in learning.items() if d['tests']},'methods':{m:d for m,d in method_learning.items() if d['tests']}},
                statistics_note='Intervalos Wilson/Bonferroni aproximados, emparelhamento por semente e rival, 3 comparações finais; empates não são vitórias. Resultados adaptativos da busca são exploratórios.',
                original_meets_objective=original['eligible'],preferred_meets_objective=chosen['eligible'],excluded_rivals=excluded,
                rivals=[r[0] for r in rivals],stop_reason=stop_reason,
                search_results=[{k:v for k,v in r.items() if k!='screen'} for r in archive])


def confirm_evolution(option, candidate, fixed, core, gameplay, *, opponents,
                      objective, seed, priority=None, pilot_entry=None,
                      games_per_rival=1000, progress=None):
    """Evaluate one already selected candidate, without further search."""
    if (objective not in OBJECTIVES or type(games_per_rival) is not int
            or not 2 <= games_per_rival <= 1000 or games_per_rival % 2
            or type(seed) is not int or not 0 <= seed < 2**63 - 110_000):
        raise ValueError('Configuração de confirmação inválida.')
    from deck_memory import clean, digest
    from deck_pilot import describe

    catalog, raw = _indexes(core, gameplay)
    get = _compiler(catalog, raw)
    line = evolution_line_map(list(raw.values()))
    zone = _energy_tuple(option['energy_types'])
    base, variant = _shape(option['cards']), _shape(candidate)
    focus = tuple(option.get('diagnosis', {}).get('focus_ids', ()))
    fixed = _shape(fixed)
    for cid in focus:
        fixed[cid] = max(fixed.get(cid, 0), base.get(cid, 0))
    if base == variant or not _energy_valid(zone) or any(
        not all(get(cid)[0] for cid in cards)
        or not _structure(cards, zone, get, line, fixed)
        for cards in (base, variant)
    ):
        raise ValueError('Listas incompatíveis para confirmação.')
    rivals = []
    for entry in opponents:
        ready = _compatible_reference(entry, get)
        other = _energy_tuple(entry.get('energy_types'))
        name = str(entry.get('name', 'Rival'))
        if (not ready or (ready == base and set(other) == set(zone))
                or any(r[1] == ready and set(r[2]) == set(other) for r in rivals)):
            continue
        if len(rivals) < 3:
            rivals.append((name, ready, other))
    if (not rivals or len({r[0] for r in rivals}) != len(rivals)
            or any(variant == cards and set(zone) == set(energy)
                   for _, cards, energy in rivals)
            or (priority and priority not in {r[0] for r in rivals})):
        raise ValueError('Rivais incompatíveis para confirmação.')
    screens = []
    for cards in (base, variant):
        try:
            result = _screen(cards, zone, rivals, line, get, seed,
                             games_per_rival=games_per_rival, focus_ids=focus,
                             paired=True, pilot_entry=pilot_entry)
        except _HANDLERS + (AssertionError,) as exc:
            raise ValueError('Teste incompleto; nenhuma confirmação emitida.') from exc
        if not result or result['games'] != games_per_rival * len(rivals):
            raise ValueError('Teste incompleto; nenhuma confirmação emitida.')
        screens.append(result)
        if progress:
            progress(len(screens), 2)
    before, after = screens
    effect = compare(after, before)
    priority_effect = compare(after, before, rival=priority) if priority else None
    approved = bool(effect['paired'] and effect['delta'] >= .02 and effect['lower'] > 0
                    and objective_eligible(objective, after, focus)
                    and (not priority_effect or priority_effect['delta'] >= -.02))
    policy = describe(pilot_entry)
    context = digest(['evolution_confirmation_v1', rivals, zone, focus,
                      policy['id'], digest(gameplay)])
    records = [clean(dict(cards=cards, energy_types=list(zone), focus_ids=list(focus),
                          plan='comparison', stage='evolution_confirmation',
                          seed=seed, policy=policy['id'], context=context,
                          wins=screen['wins'], games=screen['games'],
                          rivals=screen['rivals'], selected=approved and cards == variant))
               for cards, screen in zip((base, variant), screens)]
    return dict(approved=approved, comparison=effect, priority_comparison=priority_effect,
                original=before, candidate=after, records=records)

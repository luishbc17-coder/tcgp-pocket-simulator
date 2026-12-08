"""Matched list experiments. Estimates are conditional on the tested context,
not universal card values. Imported history proposes hypotheses only."""
from collections import Counter,defaultdict
from itertools import combinations
from deck_memory import digest,clean
from deck_lab import _compiler,_indexes,_structure,_compatible_reference,_energy_tuple,_check_trials
from gameplay_catalog import evolution_line_map
from deck_search import SearchRunner
from deck_pilot import describe
from deck_objectives import focus_summary,objective_eligible,OBJECTIVES
from evolution_statistics import compare


def swapped(base,changes):
    c=Counter(base)
    for old,new in changes:
        if old==new or c[old]<1:raise ValueError('Troca inválida')
        c[old]-=1;c[new]+=1
    return dict(+c)


def learn_swaps(memory,get,policy=None,energy=None):
    """Compare exact single-copy neighbors only in the same measured block.
    Pool by effect as an explicitly exploratory prior; cap each block's influence.
    No pooling of unknown legacy seeds or mismatched policy/rival contexts."""
    groups=defaultdict(dict)
    for r in memory.get('records',[]):
        if r['seed'] is None or r['context']=='legacy_unknown' or r['policy']=='unknown':continue
        if policy is not None and r['policy']!=policy:continue
        if energy is not None and sorted(energy)!=r['energy_types']:continue
        k=digest([r['context'],r['policy'],r['seed'],r['stage'],r['energy_types'],r['focus_ids'],[(x['name'],x['played']) for x in r['rivals']]])
        groups[k][digest(r['cards'])]=r
    evidence=defaultdict(list)
    for block,rows in sorted(groups.items()):
        local=defaultdict(list)
        # Bounded to prevent quadratic growth on imported archives.
        for a,b in combinations(list(rows.values())[:128],2):
            x,y=Counter(a['cards']),Counter(b['cards']);drops=list((x-y).elements());adds=list((y-x).elements())
            if len(drops)!=1 or len(adds)!=1:continue
            old,new=get(drops[0])[0],get(adds[0])[0]
            if not old or not new or old.kind=='pokemon' or new.kind=='pokemon' or old.effect==new.effect:continue
            delta=b['wins']/b['games']-a['wins']/a['games'];n=min(a['games'],b['games'])
            for key in [('card',old.id,new.id),('effect',old.effect,new.effect)]:
                local[key].append((delta,n));local[(key[0],key[2],key[1])].append((-delta,n))
        for key,values in local.items():
            weight=min(384,max(n for _,n in values));d=sum(v*n for v,n in values)/sum(n for _,n in values)
            evidence[key].append((d,weight))
    # Shrink small samples toward zero (192 pseudo-games); independent blocks
    # are not assumed, so this is a ranking score, never a confidence interval.
    return {k:dict(score=sum(d*n for d,n in v)/(192+sum(n for _,n in v)),blocks=len(v),weight=sum(n for _,n in v)) for k,v in evidence.items()}


def propose(base,fixed,energy,focus,core,gameplay,memory,pilot=None,limit=12):
    catalog,raw=_indexes(core,gameplay);get=_compiler(catalog,raw);line=evolution_line_map(list(raw.values()))
    if not all(get(k)[0] for k in base) or not _structure(base,energy,get,line,fixed):raise ValueError('Base incompatível com o catálogo ou rascunho')
    from strategic_cards import profile
    mons=[get(k)[0] for k in base if get(k)[0].kind=='pokemon'];focused=[get(k)[0] for k in focus if get(k)[0]]
    model=learn_swaps(memory,get,describe(pilot)['id'],energy)
    # Prefer effects known to be relevant; one printing per effect, with existing copies preferred.
    pool={}
    for cid in sorted(catalog,key=lambda k:(k not in base,k)):
        if catalog[cid].get('type')=='Pokémon':continue
        c=get(cid)[0]
        if c and c.kind!='pokemon' and c.effect and c.effect!='fossil':pool.setdefault(c.effect,c)
    out=[]
    for old,q in sorted(base.items()):
        c=get(old)[0]
        if c.kind=='pokemon' or q<=fixed.get(old,0):continue
        for new in pool.values():
            if new.effect==c.effect:continue
            roles=profile(new,energy,mons,focused).get('roles',[])
            if not roles:continue
            change=(old,new.id);cards=swapped(base,[change])
            if not _structure(cards,energy,get,line,fixed):continue
            e=model.get(('card',old,new.id)) or model.get(('effect',c.effect,new.effect)) or {'score':0.,'blocks':0,'weight':0}
            # Heuristic tie-break only; do not mistake this for learned evidence.
            exploration=2*len(set(roles)&{'energy_team','transfer','mobility','heal','survival'})-4*(c.effect in ('research','pokeball'))
            out.append(dict(change=list(change),name=f'{c.name} → {new.name}',roles=sorted(roles),exploration=exploration,**e))
    out.sort(key=lambda r:(-r['score'],-r['blocks'],-r['exploration'],r['change']))
    # Balance exploitation and exploration rather than fill all slots from a single donor.
    selected=[];seen=set()
    for r in out:
        if r['change'][0] not in seen:
            selected.append(r);seen.add(r['change'][0])
        if len(selected)>=limit:break
    for r in out:
        if len(selected)>=limit:break
        if r not in selected:selected.append(r)
    return selected


def experiment(base,changes,fixed,energy,focus,core,gameplay,opponents,*,seed,pilot=None,games=64,workers=2,state=None,seconds=None,progress=None,objective='protagonist'):
    if len(changes) not in (1,2) or len({tuple(c) for c in changes})!=len(changes):raise ValueError('Escolha uma ou duas trocas distintas')
    if games not in (32,64,128,256,512) or objective not in OBJECTIVES:raise ValueError('Parâmetros inválidos')
    _check_trials(games,seed);catalog,raw=_indexes(core,gameplay);get=_compiler(catalog,raw);line=evolution_line_map(list(raw.values()));energy=_energy_tuple(energy)
    arms=[('base',[],base),('A',[changes[0]],swapped(base,[changes[0]]))]
    if len(changes)==2:arms.extend([('B',[changes[1]],swapped(base,[changes[1]])),('AB',changes,swapped(base,changes))])
    if len({digest(c) for _,_,c in arms})!=len(arms):raise ValueError('As trocas não produzem quatro listas distintas')
    if not all(all(get(k)[0] for k in c) and _structure(c,energy,get,line,fixed) and all(c.get(k,0)>=base.get(k,0) for k in focus) for _,_,c in arms):raise ValueError('Uma combinação é ilegal ou altera as cartas em foco')
    rivals=[]
    for r in opponents:
        c=_compatible_reference(r,get)
        if c:rivals.append((str(r['name']),c,_energy_tuple(r['energy_types'])))
    if not rivals:raise ValueError('Sem rivais compatíveis')
    with SearchRunner(energy,rivals,line,get,tuple(focus),pilot,workers=workers,state=state,seconds=seconds,progress=progress,paired=True) as run:
        screens=run.many([c for _,_,c in arms],seed,games,'Experimento de substituições')
        if any(s is None for s in screens):raise ValueError('Série incompleta; nenhuma derrota presumida. '+str(run.errors[:2]))
        rows=[];records=[]
        for (name,swaps,c),s in zip(arms,screens):
            result=compare(s,screens[0],comparisons=len(arms)-1) if name!='base' else None
            eligible=objective_eligible(objective,s,focus)
            rows.append(dict(arm=name,changes=swaps,cards=c,screen=s,comparison=result,focus=focus_summary(s),eligible=eligible,approved=bool(result and result['lower']>0 and eligible)))
            records.append(clean(dict(cards=c,energy_types=list(energy),focus_ids=list(focus),role=[],plan='comparison',stage='swap_experiment',seed=seed,policy=describe(pilot)['id'],context=run.namespace,wins=s['wins'],games=s['games'],rivals=s['rivals'])))
        interaction=screens[3]['rate']-screens[1]['rate']-screens[2]['rate']+screens[0]['rate'] if len(arms)==4 else None
        return dict(kind='deck_swap_experiment',schema=1,seed=seed,policy=describe(pilot),rows=rows,records=records,interaction=interaction,new_games=run.games,cached_screens=run.reused,note='Interação é contraste exploratório AB − A − B + base, não prova de sinergia. Aprovação exige intervalo simultâneo positivo e objetivo atendido; confirmar novamente com novas sementes.')

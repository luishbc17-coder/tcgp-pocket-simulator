"""Independent progressive confirmation under one frozen pilot. No pooling of
selection-stage rates; later stages use fresh seed blocks."""
from deck_lab import _compiler,_indexes,_structure,_compatible_reference,_energy_tuple,_check_trials
from gameplay_catalog import evolution_line_map
from deck_search import SearchRunner
from deck_memory import digest,clean
from deck_pilot import describe
from deck_objectives import objective_eligible,focus_summary,OBJECTIVES

STAGES=(32,128,512)

def confirmation(candidates,fixed,energy,focus,core,gameplay,opponents,*,seed,pilot=None,maximum=128,workers=2,state=None,seconds=None,progress=None,priority=None,objective="competitive"):
    if maximum not in STAGES or not 2<=len(candidates)<=12:raise ValueError('Escolha 2 a 12 listas e um limite válido.')
    if objective not in OBJECTIVES:raise ValueError("Objetivo inválido")
    _check_trials(32,seed)
    catalog,raw=_indexes(core,gameplay);get=_compiler(catalog,raw);line=evolution_line_map(list(raw.values()));energy=_energy_tuple(energy)
    cards=[r['cards'] for r in candidates]
    if len({digest(c) for c in cards})!=len(cards) or not all(all(get(k)[0] for k in c) and _structure(c,energy,get,line,fixed) for c in cards):raise ValueError('Listas incompatíveis ou repetidas.')
    rivals=[]
    for r in opponents:
        c=_compatible_reference(r,get)
        if c:rivals.append((str(r['name']),c,_energy_tuple(r['energy_types'])))
    if not rivals:raise ValueError('Sem rivais compatíveis.')
    if any(c==other and set(energy)==set(zone) for c in cards for _,other,zone in rivals):raise ValueError('Uma lista é idêntica ao rival; escolha outra.')
    state=state if state is not None else {};stages=[];records=[]
    with SearchRunner(energy,rivals,line,get,tuple(focus),pilot,workers=workers,state=state,seconds=seconds,progress=progress,paired=True) as run:
        for n,offset in zip(STAGES,(0,1_000_000,2_000_000)):
            if n>maximum:break
            results=run.many(cards,seed+offset,n,f'Confirmação · {n} partidas/rival')
            if any(r is None for r in results):raise ValueError('Série incompleta. Não foi contabilizada como derrota; tente retomar. '+str(run.errors[:2]))
            rows=[]
            for c,r in zip(cards,results):
                rr=clean(dict(cards=c,energy_types=list(energy),focus_ids=list(focus),role=[],plan='comparison',stage=f'confirmation_{n}',seed=seed+offset,policy=describe(pilot)['id'],context=run.namespace,wins=r['wins'],games=r['games'],rivals=r['rivals']))
                records.append(rr);rows.append(dict(cards=c,screen=r,focus=focus_summary(r),eligible=objective_eligible(objective,r,focus)))
            def rank(r):
                screen=r['screen'];target=next((x for x in screen['rivals'] if x['name']==priority),None)
                return (r['eligible'],target['wins']/target['played'] if target else screen['rate'],screen['rate'],digest(r['cards']))
            rows.sort(key=rank,reverse=True);stages.append(dict(games_per_rival=n,seed=seed+offset,rows=rows))
            cards=[r['cards'] for r in rows[:max(2,(len(rows)+1)//2)]]
        return dict(kind='deck_common_confirmation',schema=1,seed=seed,policy=describe(pilot),priority=priority,objective=objective,stages=stages,records=records,new_games=run.games,cached_screens=run.reused,note='Cada etapa usa sementes distintas. Ranking exploratório; não prova superioridade. Não combine taxas de etapas diferentes.')

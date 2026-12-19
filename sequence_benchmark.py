"""Compare frozen pilot policies on exactly one deck with a fixed opponent.
Each policy has a distinct cache identity; no automatic model promotion.
"""
from time import monotonic
from deck_lab import _indexes,_compiler,_structure,_energy_tuple,_compatible_reference,evolution_line_map,_check_trials
from deck_search import SearchRunner,SearchPaused
from deck_pilot import describe,versus
from deck_memory import clean
from deck_objectives import focus_summary,objective_eligible,OBJECTIVES
from evolution_statistics import compare
from paired_gate import screen_review


def benchmark(cards,fixed,energy,focus,core,gameplay,opponents,*,policies,rival_policy=None,seed=310000041,games=64,workers=2,state=None,seconds=None,progress=None,objective='protagonist'):
    if games not in (32,64,128,256,512) or not 2<=len(policies)<=4 or objective not in OBJECTIVES:raise ValueError('Configuração inválida')
    if len({describe(p)['id'] for p in policies})!=len(policies):raise ValueError('Escolha políticas distintas')
    _check_trials(games,seed);catalog,raw=_indexes(core,gameplay);get=_compiler(catalog,raw);line=evolution_line_map(list(raw.values()));energy=_energy_tuple(energy)
    if not all(get(k)[0] for k in cards) or not _structure(cards,energy,get,line,fixed) or any(k not in cards for k in focus):raise ValueError('Lista incompatível')
    rivals=[]
    for r in opponents:
        c=_compatible_reference(r,get)
        if c:rivals.append((str(r['name']),c,_energy_tuple(r['energy_types'])))
    if not rivals:raise ValueError('Sem adversários compatíveis')
    # Account for every additional comparison to the fixed planning reference.
    comparison_count=len(policies)-1+sum(any(p and p.get(flag) for p in policies) for flag in ('position','specialist','rollout','combo','fast_draw','selective','direct','opening','win_proof','development','integrated','coordinated','strategic_sequence','archetype_strategy'))
    state={} if state is None else state;rows=[];records=[];performance=[];new=0;reused=0;start=monotonic()
    for i,policy in enumerate(policies):
        actual=versus(policy,rival_policy)
        started_policy=monotonic()
        with SearchRunner(energy,rivals,line,get,tuple(focus),actual,workers=workers,state=state,paired=True,allow_mirror=True) as run:
            # Use exactly the same cache key on resume. A series is atomic;
            # stage deadline is checked between series, not mid-game.
            key=(run.namespace,tuple(sorted(cards.items())),seed,games)
            if seconds is not None and new and monotonic()-start>=seconds and key not in run.cache:raise SearchPaused('Continue a comparação com os mesmos parâmetros.')
            if progress:progress(i,len(policies),new,reused)
            s=run.many([cards],seed,games,'Comparação de pilotagem')[0]
            if s is None:raise ValueError('Série incompleta: '+str(run.errors[:2]))
            new+=run.games;reused+=run.reused
            rows.append(dict(policy=describe(policy),screen=s,focus=focus_summary(s),eligible=objective_eligible(objective,s,focus),comparison=compare(s,rows[0]['screen'],comparisons=comparison_count) if rows else None))
            records.append(clean(dict(cards=cards,energy_types=list(energy),focus_ids=list(focus),role=[],plan='comparison',stage='pilot_comparison',seed=seed,policy=describe(actual)['id'],context=run.namespace,wins=s['wins'],games=s['games'],rivals=s['rivals'])))
        elapsed=monotonic()-started_policy
        # Cache retrieval is not simulation throughput; keep timing out of
        # deterministic result rows, training memory and checkpoints.
        performance.append(dict(policy_id=describe(policy)['id'],new_games=run.games,
                                cached_screens=run.reused,wall_seconds=elapsed if run.games else None,
                                games_per_second=run.games/elapsed if run.games and elapsed>0 else None))
    for row in rows[1:]:
        row['validation_gate']=screen_review(row['screen'],rows[0]['screen'],comparison_families=len(rows)-1)
    if progress:progress(len(policies),len(policies),new,reused)
    from value_policy import NAME
    from archetype_policy import NAME as EXPERT
    screens={r['policy']['name']:r['screen'] for r in rows}
    paired_value=None
    if NAME in screens and 'Planejadora · memória importada' in screens:
        c=compare(screens[NAME],screens['Planejadora · memória importada'],comparisons=comparison_count)
        if c['paired']:paired_value=c
    paired_expert=None
    if EXPERT in screens and 'Planejadora · memória importada' in screens:
        c=compare(screens[EXPERT],screens['Planejadora · memória importada'],comparisons=comparison_count)
        if c['paired']:paired_expert=c
    paired_rollout=None
    from monte_carlo import NAME as MC
    by_id={r['policy']['id']:r for r in rows}
    candidate=next((r for r in rows if r['policy']['name']==MC),None)
    if candidate:
        reference=by_id.get(candidate['policy'].get('rollout_reference'))
        if reference:
            c=compare(candidate['screen'],reference['screen'],comparisons=comparison_count)
            if c['paired']:paired_rollout=dict(c,reference=reference['policy']['name'])
    paired_combo=None
    from turn_combo import NAME as COMBO
    candidate=next((r for r in rows if r['policy']['name']==COMBO),None)
    if candidate:
        reference=by_id.get(candidate['policy'].get('combo_reference'))
        if reference:
            c=compare(candidate['screen'],reference['screen'],comparisons=comparison_count)
            if c['paired']:paired_combo=dict(c,reference=reference['policy']['name'])
    paired_fast=None
    from turn_combo import FAST_NAME
    candidate=next((r for r in rows if r['policy']['name']==FAST_NAME),None)
    if candidate:
        reference=by_id.get(candidate['policy'].get('fast_reference'))
        if reference:
            c=compare(candidate['screen'],reference['screen'],comparisons=comparison_count)
            if c['paired']:paired_fast=dict(c,reference=reference['policy']['name'])
    paired_selective={}
    for row in rows:
        ref=by_id.get(row['policy'].get('selective_reference'))
        if ref:
            c=compare(row['screen'],ref['screen'],comparisons=comparison_count)
            if c['paired']:paired_selective[row['policy']['name']]=dict(c,reference=ref['policy']['name'])
    paired_opening_finish={}
    for row in rows:
        ref=by_id.get(row['policy'].get('opening_reference') or row['policy'].get('win_proof_reference'))
        if ref:
            c=compare(row['screen'],ref['screen'],comparisons=comparison_count)
            if c['paired']:paired_opening_finish[row['policy']['name']]=dict(c,reference=ref['policy']['name'])
    paired_development={}
    for row in rows:
        ref=by_id.get(row['policy'].get('archetype_strategy_reference') or row['policy'].get('strategic_sequence_reference') or row['policy'].get('coordinated_reference') or row['policy'].get('integrated_reference') or row['policy'].get('development_reference'))
        if ref:
            c=compare(row['screen'],ref['screen'],comparisons=comparison_count)
            if c['paired']:paired_development[row['policy']['name']]=dict(c,reference=ref['policy']['name'])
    return dict(performance=performance,development_comparison=paired_development,opening_finish_comparison=paired_opening_finish,selective_comparison=paired_selective,fast_comparison=paired_fast,combo_comparison=paired_combo,rollout_comparison=paired_rollout,specialist_comparison=paired_expert,position_comparison=paired_value,kind='deck_pilot_comparison',schema=1,seed=seed,cards=cards,energy_types=list(energy),objective=objective,rival_policy=describe(rival_policy),rows=rows,records=records,new_games=new,cached_screens=reused,note='Mesmo deck, adversários fixos e sementes pareadas. A primeira política é referência. Não promove automaticamente; intervalos aproximados simultâneos.')

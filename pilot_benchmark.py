"""Four-condition fixed-deck benchmark, paired by seed within each rival."""
from batch_runner import run_technical_batch
from matchup_compatibility import load_compiled_deck
from gameplay_catalog import evolution_line_map
from evolution_statistics import compare

CONDITIONS={
    'old_old':('strategic','strategic'),
    'new_old':('decision_v0921','strategic'),
    'old_new':('strategic','decision_v0921'),
    'new_new':('decision_v0921','decision_v0921'),
}

def benchmark_pilots(deck, opponents, gameplay, *, games=128, seed=77531041, focus_ids=(), progress=None):
    if type(games) is not int or games%4 or not 4<=games<=1000:
        raise ValueError('Partidas por condição devem ser múltiplo de quatro entre 4 e 1000.')
    if not opponents or len(opponents)>5: raise ValueError('Selecione de um a cinco adversários.')
    if type(seed) is not int or seed<0: raise ValueError('Semente inválida.')
    # All conditions compile identical ordered rosters. No card mutations.
    def compiled(payload):
        ordered={**payload,'cards':dict(sorted(payload['cards'].items()))}
        return load_compiled_deck(ordered,gameplay)
    left=compiled(deck); line=evolution_line_map(gameplay)
    rows={key:[] for key in CONDITIONS}; total=games*len(opponents)*len(CONDITIONS); charged=0
    for i, (label, rival) in enumerate(opponents.items()):
        right=compiled(rival); runseed=seed+i*10000
        for key,modes in CONDITIONS.items():
            report=run_technical_batch(left,right,tuple(deck['energy_types']),tuple(rival['energy_types']),
                line_map=line,games=games,seed=runseed,keep_replay=False,collect_details=False,
                agent_modes=modes,diagnose=True,focus_ids=focus_ids,collect_outcomes=True,
                progress=(lambda n,t,base=charged:progress(base+n,total)) if progress else None)
            rows[key].append(dict(name=label,round_seed=runseed,played=report['completed'],
                wins=report['outcomes']['left'],losses=report['outcomes']['right'],draws=report['outcomes']['draw'],
                round_outcomes=report['round_outcomes'],first_player_splits=report['first_player_splits'],
                seating_splits=report['seating_splits'],match_diagnostics=report['match_diagnostics'],
                pilot_counts=report['pilot_counts'],pilot_examples=report['pilot_examples'],errors=report['errors'],
                failed=report['failed'],not_attempted=report['not_attempted'],elapsed_seconds=report['elapsed_seconds']))
            charged+=games
            if progress: progress(charged,total)
    screens={key:dict(rivals=r,games=sum(x['played'] for x in r),wins=sum(x['wins'] for x in r)) for key,r in rows.items()}
    contrasts={}
    # Same opponent policy within each contrast. No pooling noncomparable conditions.
    for name,a,b in [('new_vs_old_fixed_old','new_old','old_old'),('new_vs_old_fixed_new','new_new','old_new'),('rival_policy_effect','old_new','old_old')]:
        if all(x['played']==games and not x['failed'] for k in (a,b) for x in rows[k]):
            contrasts[name]={'overall':compare(screens[a],screens[b],comparisons=3*(1+len(opponents))),
                'by_rival':{label:compare(screens[a],screens[b],rival=label,comparisons=3*(1+len(opponents))) for label in opponents}}
        else: contrasts[name]=None
    return dict(version='0.9.21',kind='pilot_fixed_decks',deck=deck,opponents=opponents,focus=list(focus_ids),
                seed=seed,games_per_condition_per_rival=games,configured=total,
                completed=sum(s['games'] for s in screens.values()),conditions={k:list(v) for k,v in CONDITIONS.items()},
                screens=screens,contrasts=contrasts,
                note='Mesmas listas, ordem, sementes e posições por condição. Agentes podem divergir nas trajetórias RNG. Não é prova de força contra humanos. Intervalos aproximados com ajuste para múltiplos contrastes.')

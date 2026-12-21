"""Read-only matched pilot comparisons on a fixed panel of existing lists."""
from hashlib import sha256
from pathlib import Path

from batch_runner import MODE_AGENTS, run_technical_batch
from deck_memory import digest
from deck_pilot import describe, factories
from evolution_statistics import compare
from gameplay_catalog import evolution_line_map
from matchup_compatibility import load_compiled_deck

MAX_GAMES = 12000


def source_id():
    # Separate implementation identity; do not invalidate historical policy IDs.
    root = Path(__file__).resolve().parent
    items = [(p.name, sha256(p.read_bytes()).hexdigest())
             for p in sorted(root.glob('*.py')) if not p.name.startswith('test_')]
    return digest(items)


def resolve(policy):
    if isinstance(policy, str):
        if policy not in MODE_AGENTS:
            raise ValueError('Política desconhecida.')
        return policy, policy, None
    if policy is not None and (not isinstance(policy, dict) or policy.get('versus')):
        raise ValueError('Escolha uma política individual congelada.')
    meta = describe(policy)
    f = factories(policy)
    return meta['id'], 'strategic', f[0] if f else None


def benchmark_panel(players, rivals, gameplay, policies, *, reference,
                    rival_policy='strategic', games=64, seed=913000001,
                    progress=None):
    """No training, no card changes, no automatic promotion. Same opponents
    and seed/seat schedule for each policy, with a separate identity manifest.
    """
    if not 2 <= len(players) <= 6 or not 1 <= len(rivals) <= 5:
        raise ValueError('Selecione 2–6 listas próprias e 1–5 adversários.')
    if not 2 <= len(policies) <= 4 or reference not in policies:
        raise ValueError('Escolha uma referência e de uma a três candidatas.')
    if (type(games) is not int or not 4 <= games <= 1000 or games % 4
            or type(seed) is not int or not 0 <= seed < 2**63 - 1_000_000):
        raise ValueError('Semente ou tamanho de amostra inválido.')
    total = len(players)*len(rivals)*len(policies)*games
    if total > MAX_GAMES:
        raise ValueError('Painel acima de 12.000 partidas. Reduza o tamanho.')
    resolved = {name:resolve(p) for name,p in policies.items()}
    if len({v[0] for v in resolved.values()}) != len(resolved):
        raise ValueError('Políticas duplicadas.')
    rid, rmode, rf = resolve(rival_policy)

    def compile_panel(panel):
        out=[]
        seen=set()
        for label,p in panel.items():
            ordered=dict(p,cards=dict(sorted(p['cards'].items())))
            identity=digest([ordered['cards'],sorted(p['energy_types'])])
            if identity in seen:
                raise ValueError('Listas duplicadas no mesmo painel.')
            if p.get('simulation_blocked_reason') or p.get('release_stage')=='catalog_only':
                raise ValueError('Lista indisponível para simulação.')
            seen.add(identity)
            out.append((label,ordered,load_compiled_deck(ordered,gameplay),identity))
        return out

    lefts, rights=compile_panel(players),compile_panel(rivals)
    line=evolution_line_map(gameplay)
    manifest=dict(source_sha256=source_id(),catalog_sha256=digest(gameplay),
                  players={x[0]:x[3] for x in lefts},
                  opponents={x[0]:x[3] for x in rights},
                  policies={name:v[0] for name,v in resolved.items()},
                  rival_policy=rid,reference=reference,games=games,seed=seed)
    rows={name:[] for name in policies}
    charged=0
    for i,(left_label,lp,left,_) in enumerate(lefts):
        for j,(right_label,rp,right,_) in enumerate(rights):
            label=f'{i+1}/{j+1}'
            runseed=seed+10_000*(i*len(rights)+j)
            for name,(pid,mode,f) in resolved.items():
                report=run_technical_batch(left,right,tuple(lp['energy_types']),
                    tuple(rp['energy_types']),line_map=line,games=games,seed=runseed,
                    round_offset=0,keep_replay=False,collect_details=False,
                    agent_modes=(mode,rmode),agent_factories=(f,rf),
                    policy_ids=(pid,rid),collect_outcomes=True,
                    left_payload=lp,right_payload=rp,
                    progress=(lambda n,t,base=charged:progress(base+n,total)) if progress else None)
                rows[name].append(dict(name=label,player=left_label,rival=right_label,
                    played=report['completed'],wins=report['outcomes']['left'],
                    round_seed=report['seed'],round_offset=report['round_offset'],
                    policy_ids=report['policy_ids'],
                    deck_signatures={s:d['signature'] for s,d in report['decks'].items()},
                    round_outcomes=report['round_outcomes'],failed=report['failed'],
                    not_attempted=report['not_attempted'],errors=report['errors'],
                    elapsed_seconds=report['elapsed_seconds']))
                charged+=games
                if progress:progress(charged,total)

    def screen(items):
        return dict(rivals=items,games=sum(r['played'] for r in items),
                    wins=sum(r['wins'] for r in items))

    def complete(items):
        return all(r['played']==games and not r['failed'] and not r['not_attempted']
                   for r in items)
    comparisons={}
    # Adjust for all policy comparisons, overall + each list's stratum.
    multiplicity=(len(policies)-1)*(1+len(lefts))
    baseline=rows[reference]
    for name,items in rows.items():
        if name==reference:continue
        if not complete(items) or not complete(baseline):
            comparisons[name]=None
            continue
        if any(a['deck_signatures']['left']!=b['deck_signatures']['left']
               for a,b in zip(items,baseline)):
            raise ValueError('Lista própria mudou durante comparação.')
        overall=compare(screen(items),screen(baseline),comparisons=multiplicity)
        by_deck={label:compare(screen([r for r in items if r['player']==label]),
                               screen([r for r in baseline if r['player']==label]),
                               comparisons=multiplicity) for label,_,_,_ in lefts}
        comparisons[name]=dict(overall=overall,by_deck=by_deck,
            screening_pass=bool(overall['paired'] and overall['delta']>=.02
                and overall['lower']>0 and all(x['paired'] and x['delta']>=-.03
                                             for x in by_deck.values())))
    return dict(kind='pilot_panel',schema=1,manifest=manifest,manifest_id=digest(manifest),
                planned_games=total,completed_games=sum(screen(r)['games'] for r in rows.values()),
                screens={name:screen(r) for name,r in rows.items()},comparisons=comparisons,
                production_ready=False,note='Triagem técnica; confirmação independente ainda necessária.')

"""Direct, seat-balanced head-to-head comparison of two AI policies (v0.9.6).

Both agents pilot the *same* verified 20-card deck, isolating deck choice.
First player and seating alternate across blocks of four rounds. This tests
performance *inside this prototype only*, not against human players.
"""
from __future__ import annotations
from collections import Counter
from typing import Callable
from time import monotonic

from battle_audit import AuditedBattle
from battle_engine import Card, RuleAgent, RuleError, UnsupportedEffect, validate_deck
from batch_runner import verify_engine_compatibility
from tactical_agent import TacticalAgent
from strategic_agent import StrategicAgent, StrategicAgentV097
from pilot_agent import TempoPilot
from decision_pilot import DecisionPilot
from tactical_finish import TacticalFinishAgent
from planning_agent import PlanningAgentV098, PlanningAgentV099, PlanningAgentV0910, PlanningAgentV0911, PlanningAgentV0912, PlanningAgentV09121, PlanningAgentV0913, PlanningAgentV0914
from battle_metrics import count_logged_actions, new_telemetry, serialize_telemetry
from matrix_insights import score_interval
from duel_insights import duel_efficiency

from neural195 import Neural195, Neural195Direct

POLICIES = {'decision_v0921':DecisionPilot, 'tempo_pilot':TempoPilot, 'baseline':RuleAgent, 'tactical':TacticalAgent,
            'strategic':StrategicAgentV097, 'strategic_v096':StrategicAgent, 'planning':PlanningAgentV0914, 'planning_v0915':TacticalFinishAgent, 'planning_v0913':PlanningAgentV0913, 'planning_v09121':PlanningAgentV09121, 'planning_v0912':PlanningAgentV0912, 'planning_v0911':PlanningAgentV0911, 'planning_v0910':PlanningAgentV0910, 'planning_v099':PlanningAgentV099, 'planning_v098':PlanningAgentV098, 'neural_195': Neural195, 'neural_195_direct': Neural195Direct}
MAX_HEAD_TO_HEAD_GAMES = 400


def duel_policies(cards: list[Card], energy_types: tuple[str,...],
                  line_map: dict[str,str] | None = None,
                  policy_a: str = 'tactical',policy_b: str = 'strategic',
                  games: int = 100, seed: int = 20261116,
                  progress: Callable[[int,int],None] | None = None,
                  keep_replay: bool = False, benchmark_split: str = 'development',
                  deck_name: str | None = None) -> dict:
    if policy_a not in POLICIES or policy_b not in POLICIES:
        raise ValueError('Escolha duas políticas de IA reconhecidas')
    if type(games) is not int or not 4 <= games <= MAX_HEAD_TO_HEAD_GAMES or games % 4:
        raise ValueError('Use um número de partidas múltiplo de 4 entre 4 e 400')
    if type(seed) is not int or seed < 0:
        raise ValueError('Semente deve ser um inteiro não negativo')
    if deck_name is not None and (not isinstance(deck_name,str) or not deck_name.strip()):
        raise ValueError('Nome do deck deve ser texto não vazio')
    if benchmark_split not in ('development', 'holdout'):
        raise ValueError('Conjunto de teste deve ser development ou holdout')
    effective_seed = seed + (10000000 if benchmark_split == 'holdout' else 0)
    energy_types=tuple(energy_types)
    validate_deck(cards,energy_types)
    verify_engine_compatibility()
    rounds=[];errors=[];wins=Counter();sides={'a_first':Counter(),'b_first':Counter()}
    seating={'a_p0':Counter(),'a_p1':Counter()}
    telemetry=new_telemetry(); trace=None;total_checked=0;total_turns=0
    decision_counts = {'a':Counter(),'b':Counter()}
    sequence_counts = {'a':Counter(),'b':Counter()}
    decision_samples=[]
    started=monotonic()
    for idx in range(games):
        # Four equally frequent combinations: A-P0 first, A-P0 second,
        # A-P1 first, A-P1 second. Independent per-game RNG seed.
        a_side = 0 if (idx % 4)<2 else 1
        first = a_side if idx%2==0 else 1-a_side
        agents=(POLICIES[policy_a](line_map or {}),POLICIES[policy_b](line_map or {}))
        for ai in agents:
            if hasattr(ai,'configure_own_deck'):
                ai.configure_own_deck(cards)  # same public pre-shuffle roster for mirrored duel
        battle=None
        try:
            battle=AuditedBattle(cards,cards,energy_types,energy_types,
                                 seed=effective_seed+idx,force_first=first,
                                 collect_trace=keep_replay and idx==0)
            while not battle.finished:
                agents[0 if battle.current==a_side else 1].play_turn(battle)
            outcome='draw' if battle.winner is None else 'a' if battle.winner==a_side else 'b'
            wins[outcome]+=1
            sides['a_first' if first==a_side else 'b_first'][outcome]+=1
            seating['a_p0' if a_side==0 else 'a_p1'][outcome]+=1
            total_checked+=battle.checked_actions;total_turns+=battle.turn
            stats=count_logged_actions(battle.log)
            for key,side in [('left',a_side),('right',1-a_side)]:
                telemetry[key]['counts'].update(stats[side]['counts'])
                telemetry[key]['attacks_by_name'].update(stats[side]['attacks_by_name'])
                telemetry[key]['trainers_by_name'].update(stats[side]['trainers_by_name'])
                for field in ('attacks_by_pokemon','reported_damage_by_pokemon','reported_damage_by_attack'):
                    telemetry[key][field].update(stats[side][field])
            # Structured decisions contain only own-public and public-board facts.
            for label, agent in zip(('a','b'),agents):
                notes = getattr(agent, 'decision_records', [])
                decision_counts[label].update(row['decision'] for row in notes)
                # Capped decision log; these measure choices/explanations,
                # not actual causality or counterfactual game outcomes.
                for note in notes:
                    if note.get('decision') == 'sequence':
                        sequence_counts[label]['plans_evaluated'] += 1
                        chosen = str(note.get('chosen', ''))
                        if 'energia→slot' in chosen:
                            sequence_counts[label]['plans_with_energy'] += 1
                        if 'recuo→slot' in chosen:
                            sequence_counts[label]['plans_with_retreat'] += 1
                        if 'ataque→' in chosen:
                            sequence_counts[label]['plans_with_attack'] += 1
                        lead = next((r for r in note.get('alternatives', [])
                                     if r.get('choice_id') == note.get('chosen_id')), {})
                        if lead.get('survives_worst_visible_reply') is False:
                            sequence_counts[label]['scenarios_with_ko_risk'] += 1
                    elif note.get('decision') == 'sequence_preparation':
                        for event in note.get('events', []):
                            if event.get('kind') == 'evolution':
                                sequence_counts[label]['evolutions_prioritized'] += 1
                            elif event.get('kind') == 'ability':
                                sequence_counts[label]['abilities_prioritized'] += 1
                if idx < 4:  # bounded examples; do not multiply JSON size by games
                    decision_samples.extend({'round':idx+1,'policy':label,**row}
                                            for row in notes[:12])
            # The unmodified reference agents expose no internal decision
            # scores. Preserve observed logs symmetrically, without inventing
            # a score or intention for those policies.
            if idx < 4:
                for event in battle.log:
                    if len(decision_samples) >= 80: break
                    if event.startswith(('P0 ','P1 ')) and (' uses ' in event or
                           ' retreats into ' in event or 'manual energy:' in event):
                        side=int(event[1]); label='a' if side==a_side else 'b'
                        if not getattr(agents[0 if label=='a' else 1], 'decision_records',None):
                            decision_samples.append({'round':idx+1,'policy':label,
                               'decision':'observed_action','observed_event':event,
                               'reason':'A política não expõe pontuação interna nesta versão'})
            rounds.append({'round':idx+1,'seed':effective_seed+idx,'a_side':a_side,
                           'first_player':first,'winner':battle.winner,
                           'outcome':outcome,'half_turns':battle.turn})
            if keep_replay and idx==0:
                trace={'seed':effective_seed,'events':list(battle.log),'snapshots':battle.trace,
                       'pilot_decisions':getattr(battle,'pilot_notes',[]),
                       'decision_records':{'a':getattr(agents[0],'decision_records',[]),
                                           'b':getattr(agents[1],'decision_records',[])},
                       'a_side':a_side,'first_player':first,'winner':battle.winner}
        except (RuleError,ValueError,IndexError,AssertionError,TypeError,AttributeError,RuntimeError) as ex:
            errors.append({'round':idx+1,'seed':effective_seed+idx,'type':type(ex).__name__,
                           'message':str(ex)[:400],
                           'recent_events':battle.log[-10:] if battle else []})
            break  # Never turn a failed round into a loss or extrapolate wins.
        if progress and ((idx+1)%25==0 or idx+1==games):
            progress(idx+1,games)
    completed=sum(wins.values());complete=completed==games and not errors
    ci=score_interval(wins['a'],wins['b'],wins['draw']) if complete else None
    scenario_intervals = {key:score_interval(value['a'],value['b'],value['draw'])
                          for key,value in sides.items()} if complete else None
    self_play = policy_a == policy_b
    first_wins = sum(1 for r in rounds if r['winner'] == r['first_player'])
    second_wins = sum(1 for r in rounds if r['winner'] is not None and r['winner'] != r['first_player'])
    first_interval = score_interval(first_wins, second_wins, completed-first_wins-second_wins) if complete else None
    selfplay_diagnostics = ({
        'same_policy_on_both_sides': True,
        'first_player_wins': first_wins,
        'second_player_wins': second_wins,
        'first_player_score_interval': first_interval,
        'starting_position_signal': ('second_player_advantage_in_this_sample'
            if first_interval and first_interval['upper_pct'] < 50 else
            'first_player_advantage_in_this_sample'
            if first_interval and first_interval['lower_pct'] > 50 else
            'inconclusive'),
        'player_zero_wins': sum(1 for r in rounds if r['winner'] == 0),
        'player_one_wins': sum(1 for r in rounds if r['winner'] == 1),
        'draws': completed-first_wins-second_wins,
        'interpretation': 'Resultado de IA contra clone idêntico mede assimetria de turno/assento e comportamento observado; 50% não demonstra força nem treinamento.',
        'seed_limitations': 'Sementes diferentes por partida; não são duelos contrafactuais emparelhados sob aleatoriedade idêntica.',
    } if self_play else None)
    return {'kind':'technical_policy_duel','version':'0.9.14','validated_competitive':False,
            'disclaimer':'Benchmark de políticas heurísticas com baralho espelhado, não prova de força contra humanos ou no meta.',
            'policy_a':policy_a,'policy_b':policy_b,'seed':seed,
            'mode':'self_play' if self_play else 'head_to_head',
            'self_play_diagnostics':selfplay_diagnostics,
            'deck_name':deck_name or 'Baralho espelhado (nome não informado)',
            'effective_seed': effective_seed, 'benchmark_split':benchmark_split,
            'seed_note':'Conjuntos development e holdout usam faixas de sementes sem sobreposição; sementes iguais não garantem estados RNG idênticos após decisões distintas.',
            'configured':games,'completed':completed,'failed':len(errors),'errors':errors,
            'outcomes':{key:wins[key] for key in ('a','b','draw')},
            'a_score_interval':ci, 'scenario_intervals':scenario_intervals,
            'first_player_splits':{label:{key:count[key] for key in ('a','b','draw')}
                                   for label,count in sides.items()},
            'seating_splits':{label:{key:count[key] for key in ('a','b','draw')}
                             for label,count in seating.items()},
            'rounds':rounds,'checked_actions':total_checked,
            'average_half_turns':round(total_turns/completed,2) if completed else None,
            'telemetry':serialize_telemetry(telemetry),
            'efficiency':duel_efficiency(serialize_telemetry(telemetry)),
            'attacker_efficiency_note':'Dano reportado é nominal do evento de ataque; não equivale necessariamente a dano efetivo, e nocautes/pontos não são atribuídos individualmente a Pokémon.',
            'decision_audit':{'coverage':{
                     'a':'structured' if hasattr(POLICIES[policy_a], '_note') else 'observed_only',
                     'b':'structured' if hasattr(POLICIES[policy_b], '_note') else 'observed_only'},
                     'counts':{k:dict(v) for k,v in decision_counts.items()},
                     'sequence_summary':{k:dict(v) for k,v in sequence_counts.items()},
                     'sequence_summary_note':'Contadores de planos nas auditorias limitadas a 50 registros por política por partida; não são resultados causais. Ações reais constam na telemetria.',
                              'examples':decision_samples[:80]},
            'second_player_advantage':{
                'a_second':{k:sides['b_first'][k] for k in ('a','b','draw')},
                'b_second':{k:sides['a_first'][k] for k in ('a','b','draw')}},
            'sample_replay':trace,'elapsed_seconds':round(monotonic()-started,3)}

"""Bounded, replayable technical matchup runs for TCG Pocket Lab v0.9.

Never present these results as verified metagame probabilities: the v0.8.x
agent is heuristic and this engine does not model all real-game interactions.
"""
from __future__ import annotations
from collections import Counter
import inspect
from time import monotonic
from typing import Callable
import battle_engine
import battle_audit
from battle_engine import Battle, Card, RuleAgent, RuleError, UnsupportedEffect, validate_deck
from battle_audit import AuditedBattle, StateInvariantError, snapshot
from deck_identity import describe_compiled, compare_decks
from tactical_agent import TacticalAgent
from strategic_agent import StrategicAgentV097
from pilot_agent import TempoPilot
from decision_pilot import DecisionPilot
from decision_pilot_fast_projection import DecisionPilotFastProjection
from decision_pilot_pre_bench_access import DecisionPilotBeforeBenchAccess
from decision_pilot_legacy import DecisionPilotBeforeRetreatFix
from pilot_ablation_agents import ABLATION_AGENTS
from planning_agent import PlanningAgentV0914
from tactical_finish import TacticalFinishAgent
from match_diagnostics import MatchDiagnostics, MatchObserver
from battle_metrics import ATTACK, DIVING, count_logged_actions, merge_telemetry, new_telemetry, serialize_telemetry

MAX_BATCH_GAMES = 1_000
MODE_AGENTS = {'baseline': RuleAgent, 'tactical': TacticalAgent,
               'strategic': StrategicAgentV097, 'planning': PlanningAgentV0914,
               'planning_v0915': TacticalFinishAgent, 'tempo_pilot': TempoPilot, 'decision_v0921': DecisionPilot, 'decision_fast_projection': DecisionPilotFastProjection, 'decision_before_bench_access': DecisionPilotBeforeBenchAccess, 'decision_before_retreat_fix': DecisionPilotBeforeRetreatFix, **ABLATION_AGENTS}


COMPARISON_SIDES = ('left', 'right')
_DURATION_BINS = ('1–5', '6–10', '11–15', '16–20', '21+')


class ComparisonMetrics:
    """Compact game counters, independent of replay or per-round retention."""
    def __init__(self):
        self.duration = Counter()
        self.first_attack = Counter()
        self.with_attack = Counter()
        self.attacks = {side: Counter() for side in COMPARISON_SIDES}
        self.trainers = {side: Counter() for side in COMPARISON_SIDES}

    def record(self, events, half_turns: int, reverse: bool) -> None:
        own_order = ('right', 'left') if reverse else COMPARISON_SIDES
        first = 'none'
        seen = set()
        for event in events:
            if len(event) < 4 or event[0] != 'P' or event[1] not in '01' or event[2] != ' ':
                continue
            if event.startswith(('P0 plays ', 'P1 plays ')):
                side = own_order[int(event[1])]
                self.trainers[side][event[9:]] += 1
            elif event.startswith(('P0 stadium: ', 'P1 stadium: ')):
                side = own_order[int(event[1])]
                self.trainers[side][event[12:].split(' (replaces ', 1)[0]] += 1
            elif event.startswith(('P0 attaches ', 'P1 attaches ')):
                side = own_order[int(event[1])]
                name, sep, _recipient = event[12:].partition(' to ')
                if sep:
                    self.trainers[side][name] += 1
            elif event.startswith(('P0 Rare Candy: ', 'P1 Rare Candy: ')):
                self.trainers[own_order[int(event[1])]]['Rare Candy'] += 1
            elif (' uses ' in event and ' damage' in event) or ' Diving Icicles: discards' in event:
                match = ATTACK.match(event)
                if match:
                    name = match.group(3)
                elif DIVING.match(event):
                    name = 'Diving Icicles'
                else:
                    continue
                side = own_order[int(event[1])]
                self.attacks[side][name] += 1
                if first == 'none':
                    first = side
                seen.add(side)

        self.duration[half_turns] += 1
        self.first_attack[first] += 1
        self.with_attack.update(seen)

    def merge(self, metrics: dict | None) -> None:
        if not metrics:
            return
        self.duration.update({int(key): count for key, count in
                              metrics['duration']['half_turn_histogram'].items()})
        self.first_attack.update(metrics['first_attack'])
        for side in COMPARISON_SIDES:
            self.with_attack[side] += metrics['attack_presence'][side]['games_with_attack']
            self.attacks[side].update(metrics['attack_counts'][side])
            self.trainers[side].update(metrics['trainer_counts'][side])

    def report(self) -> dict:
        durations = sorted(self.duration.items())
        completed = sum(self.duration.values())
        buckets = dict.fromkeys(_DURATION_BINS, 0)
        indexes = ((completed - 1) // 2, completed // 2)
        median_terms = []
        accumulated = 0
        for half_turns, count in durations:
            bucket = min(4, max(0, (half_turns - 1) // 5))
            buckets[_DURATION_BINS[bucket]] += count
            for idx in indexes:
                if accumulated <= idx < accumulated + count:
                    median_terms.append(half_turns)
            accumulated += count
        def ordered_counts(counters):
            return {side: dict(sorted(counters[side].items(), key=lambda kv: (-kv[1], kv[0])))
                    for side in COMPARISON_SIDES}
        return {
            'completed_games': completed,
            'duration': {
                'median_half_turns': sum(median_terms)/2 if completed else None,
                'min_half_turns': durations[0][0] if completed else None,
                'max_half_turns': durations[-1][0] if completed else None,
                'buckets': buckets,
                'half_turn_histogram': {str(key): count for key, count in durations},
            },
            'first_attack': {key: self.first_attack[key] for key in ('left', 'right', 'none')},
            'attack_presence': {
                side: {'games_with_attack': self.with_attack[side],
                       'games_without_attack': completed - self.with_attack[side]}
                for side in COMPARISON_SIDES
            },
            'attack_counts': ordered_counts(self.attacks),
            'trainer_counts': ordered_counts(self.trainers),
        }


def verify_engine_compatibility() -> None:
    """Fail before running matches if Streamlit has mixed old/new Python modules.

    A stale battle_engine.py previously produced a redacted TypeError from
    AuditedBattle.__init__ when force_first was passed. Do not silently use
    the old engine: a different implementation invalidates the batch audit.
    """
    expected_api = 3
    version = getattr(battle_engine, 'ENGINE_API_VERSION', None)
    parameters = inspect.signature(Battle.__init__).parameters
    if version != expected_api or 'force_first' not in parameters:
        raise RuleError(
            'Versões incompatíveis — publicação incompleta da v0.9.14: battle_engine.py, batch_runner.py e '
            'os demais arquivos Python devem ser atualizados juntos. '
            'Extraia o patch e envie todos os arquivos .py na raiz do GitHub; '
            'depois use Manage app → Reboot app.'
        )
    if getattr(battle_audit, 'AUDIT_SCHEMA_VERSION', None) != 3:
        raise RuleError(
            'Versões incompatíveis — battle_audit.py desatualizado. '
            'Substitua esse arquivo pelo do pacote cumulativo e reinicie o app.'
        )


def _final_experience_record(agent, battle, seat):
    """Collect optional terminal telemetry even when an agent never played."""
    finalize = getattr(agent, 'final_training_record', None)
    if callable(finalize):
        return finalize(battle, seat)
    return getattr(agent, 'training_records', [])


def run_technical_batch(left: list[Card], right: list[Card],
                        energy_left=('psychic',), energy_right=('darkness',),
                        line_map: dict[str, str] | None = None,
                        games: int = 100, seed: int = 20261116,
                        progress: Callable[[int, int], None] | None = None,
                        keep_replay: bool = True,
                        left_payload: dict | None = None,
                        right_payload: dict | None = None,
                        agent_mode: str = 'baseline', *,
                        round_offset: int = 0, collect_details: bool = True,
                        agent_modes: tuple[str,str] | None = None,
                        diagnose: bool = False, focus_ids=(), collect_outcomes: bool = False,
                        agent_factories=None, experience_sink=None, policy_ids=None,
                        tactical_audit: bool = False) -> dict:
    """Fair, deterministic experiment: two seating orders and first-player balance.

    The unaltered original decks are always 'left' and 'right'; if a round
    reverses seating, winners are mapped back to original deck names.
    Each round is independently seeded; invalid rounds are reported separately.
    """
    if type(tactical_audit) is not bool:
        raise ValueError('tactical_audit must be boolean')
    if type(games) is not int or not 1 <= games <= MAX_BATCH_GAMES:
        raise ValueError(f'games must be 1..{MAX_BATCH_GAMES}')
    if type(seed) is not int or seed < 0:
        raise ValueError('seed must be a nonnegative integer')
    if type(round_offset) is not int or round_offset < 0:
        raise ValueError('round_offset must be a nonnegative integer')
    if not collect_details and keep_replay:
        raise ValueError('A replay requires detailed round recording')
    modes = (agent_mode,agent_mode) if agent_modes is None else agent_modes
    if len(modes)!=2 or any(mode not in MODE_AGENTS for mode in modes):
        raise ValueError('Política de simulação inválida (agent_mode ou agent_modes)')
    if policy_ids is not None and (len(policy_ids)!=2 or any(not isinstance(v,str) or not v for v in policy_ids)):
        raise ValueError('Identidades de políticas inválidas')
    if policy_ids is None and not agent_factories:
        policy_ids=tuple(modes)
    verify_engine_compatibility()
    left_e, right_e = tuple(energy_left), tuple(energy_right)
    validate_deck(left, left_e)
    validate_deck(right, right_e)

    left_identity = describe_compiled(left, left_e, left_payload, fallback_name='Meu deck')
    right_identity = describe_compiled(right, right_e, right_payload, fallback_name='Adversário')
    matchup = compare_decks(left_identity, right_identity)

    counts = Counter()
    splits = {'left_first': Counter(), 'right_first': Counter()}
    seat_splits = {'left_as_p0': Counter(), 'left_as_p1': Counter()}
    errors = []
    rounds = []
    round_outcomes = []
    total_actions = 0
    total_turns = 0
    tactical_observed = 0
    tactical_missed = 0
    tactical_by_attack = Counter()
    tactical_examples = []
    replay = None
    agent_types = tuple(MODE_AGENTS[mode] for mode in modes)
    # Explicit local factories, never loaded from uploaded data. Defaults unchanged.
    if agent_factories is not None:
        if len(agent_factories)!=2 or any(f is not None and not callable(f) for f in agent_factories):
            raise ValueError('Fábricas de agente inválidas')
        agent_types=tuple(f or t for f,t in zip(agent_factories,agent_types))
    telemetry = new_telemetry()
    comparison = ComparisonMetrics()
    diagnostics = MatchDiagnostics(focus_ids) if diagnose else None
    pilot_counts = {'left':Counter(),'right':Counter()}
    decision_examples = {'left':[],'right':[]}
    start_time = monotonic()
    for idx in range(games):
        # Preserve seat and first-player sequence across chunks, including
        # non-multiples of four. The offset also keeps each RNG seed unique.
        round_index = idx + round_offset
        round_seed = seed + round_index
        reverse = (round_index // 2) % 2 == 1
        left_goes_first = round_index % 2 == 0
        left_side = 1 if reverse else 0
        first_side = left_side if left_goes_first else 1 - left_side
        a, b = (right, left) if reverse else (left, right)
        ea, eb = (right_e, left_e) if reverse else (left_e, right_e)
        battle = None
        try:
            # Independent agents per player AND per game: no hidden policy state
            # can leak between simulated opponents or consecutive matches.
            agents = tuple(agent_type(line_map or {}) for agent_type in (agent_types[::-1] if reverse else agent_types))
            for seat, roster in enumerate((a, b)):
                if hasattr(agents[seat], 'configure_own_deck'):
                    agents[seat].configure_own_deck(roster)
            openings=tuple(getattr(agent,'select_opening',None) for agent in agents)
            extra={'opening_selectors':openings} if any(openings) else {}
            battle_type = AuditedBattle
            if tactical_audit:
                from audited_battle import AuditedBattle as TacticalAuditedBattle
                battle_type = TacticalAuditedBattle
            battle = battle_type(a, b, ea, eb, seed=round_seed,
                                   force_first=first_side,
                                   collect_trace=keep_replay and idx == 0,**extra)
            if diagnostics is not None:
                battle.match_observer = MatchObserver(battle, left_side, focus_ids)
            while not battle.finished:
                agents[battle.current].play_turn(battle)
            if battle.winner is None:
                outcome = 'draw'
            elif battle.winner == left_side:
                outcome = 'left'
            else:
                outcome = 'right'
            if diagnostics is not None:
                diagnostics.record(battle.match_observer.finish(battle), outcome)
            for label, seat in [('left', left_side), ('right', 1-left_side)]:
                agent=agents[seat]
                pilot_counts[label].update(getattr(agent,'pilot_counts',{}))
                if len(decision_examples[label])<30 and hasattr(agent,'pilot_counts'):
                    decision_examples[label].extend([{'seed':round_seed, **note} for note in getattr(agent,'decision_records',[]) if note.get('decision') in ('mobility','energy_projection','retreat','attack','sequence')][:30-len(decision_examples[label])])
            if experience_sink is not None:
                experience_sink(round_seed, round_index, outcome,
                                _final_experience_record(agents[left_side], battle, left_side))
            if collect_outcomes: round_outcomes.append(outcome)
            counts[outcome] += 1
            splits['left_first' if left_goes_first else 'right_first'][outcome] += 1
            seat_splits['left_as_p1' if reverse else 'left_as_p0'][outcome] += 1
            if collect_details:
                rounds.append({
                    'round': round_index + 1, 'seed': round_seed,
                    'p0_deck': left_identity['signature'] if not reverse else right_identity['signature'],
                    'p1_deck': right_identity['signature'] if not reverse else left_identity['signature'],
                    'first_player': first_side, 'winner': battle.winner,
                    'outcome': outcome, 'half_turns': battle.turn,
                })
                merge_telemetry(telemetry, count_logged_actions(battle.log), reverse)
            comparison.record(battle.log, battle.turn, reverse)
            if tactical_audit:
                report = battle.tactical_recorder.summary()
                tactical_observed += report['observed_attack_decisions']
                tactical_missed += report['proven_missed_immediate_wins']
                tactical_by_attack.update(report['by_chosen_attack'])
                tactical_examples.extend(report['examples'][:max(0, 20 - len(tactical_examples))])
            total_actions += battle.checked_actions
            total_turns += battle.turn
            if keep_replay and idx == 0:
                replay = {
                    'seed': round_seed, 'round': round_index + 1, 'winner': battle.winner,
                    'agent_mode': agent_mode, 'agent_modes': list(modes),
                    'first_player': battle.first, 'turns': battle.turn,
                    'events': list(battle.log), 'snapshots': battle.trace,
                    'pilot_decisions': getattr(battle,'pilot_notes',[]), 'agent_modes': list(modes),
                    'agent_decisions': {label:getattr(agents[seat],'decision_records',[]) for label,seat in [('left',left_side),('right',1-left_side)]},
                    'energy_p0': list(ea), 'energy_p1': list(eb),
                    'p0_deck': left_identity if not reverse else right_identity,
                    'p1_deck': right_identity if not reverse else left_identity,
                    'left_deck': left_identity, 'right_deck': right_identity,
                    'note': 'Technical prototype replay, not a certified real-game match.'
                }
        except (RuleError, ValueError, IndexError, AssertionError, TypeError) as ex:
            errors.append({'round': round_index + 1, 'seed': round_seed,
                           'type': type(ex).__name__, 'message': str(ex),
                           'p0_deck': left_identity['signature'] if not reverse else right_identity['signature'],
                           'p1_deck': right_identity['signature'] if not reverse else left_identity['signature'],
                           'first_player': first_side,
                           'events': battle.log[-25:] if battle else []})
            if isinstance(ex, TypeError) or len(errors) >= 10:
                # TypeErrors indicate an implementation/schema mismatch, not a loss.
                # Do not fabricate further wins/losses or repeat a broken round.
                break
        if progress and ((idx + 1) % 25 == 0 or idx + 1 == games):
            progress(idx + 1, games)
    valid = sum(counts.values())
    attempted = valid + len(errors)
    comparison_report = comparison.report()
    return {
        'kind': 'technical_prototype_batch',
        'version': '0.9.0',
        'agent_mode': agent_mode, 'agent_modes': list(modes),
        'decks': {'left': left_identity, 'right': right_identity},
        'matchup': matchup,
        'rounds': rounds,
        'round_outcomes': round_outcomes if collect_outcomes else None,
        'round_offset': round_offset, 'policy_ids': list(policy_ids) if policy_ids is not None else None,
        'validated_competitive': False,
        'disclaimer': ('Contagens de um agente heurístico em motor parcial. '
                       'NÃO são probabilidades reais de vitória do metagame.'),
        'configured': games, 'attempted': attempted, 'completed': valid,
        'failed': len(errors), 'not_attempted': games - attempted, 'aborted_early': attempted < games,
        'outcomes': {k:counts[k] for k in ('left','right','draw')},
        'first_player_splits': {
            k:{o:splits[k][o] for o in ('left','right','draw')}
            for k in ('left_first','right_first')},
        'seating_splits': {
            k:{o:seat_splits[k][o] for o in ('left','right','draw')}
            for k in ('left_as_p0','left_as_p1')},
        'average_half_turns': round(total_turns / valid, 3) if valid else None,
        'checked_actions': total_actions, 'total_half_turns': total_turns,
        'telemetry': serialize_telemetry(telemetry),
        'duration_distribution': comparison_report['duration']['buckets'],
        'comparison_metrics': comparison_report,
        'match_diagnostics': diagnostics.report() if diagnostics is not None else None,
        'pilot_counts': {k:dict(v) for k,v in pilot_counts.items()},
        'pilot_examples': decision_examples,
        'tactical_audit': ({
            'schema': 1,
            'observed_attack_decisions': tactical_observed,
            'proven_missed_immediate_wins': tactical_missed,
            'missed_wins_per_1000_observations': (
                1000 * tactical_missed / tactical_observed if tactical_observed else None),
            'by_chosen_attack': dict(sorted(tactical_by_attack.items())),
            'examples': tactical_examples,
            'scope': 'deterministic immediate wins on public board only',
        } if tactical_audit else None),
        'seed': seed, 'errors': errors, 'sample_replay': replay,
        'elapsed_seconds': round(monotonic()-start_time, 3),
    }


def compare_policies(left: list[Card], right: list[Card],
                     energy_left=('psychic',), energy_right=('darkness',),
                     line_map: dict[str,str] | None = None,
                     games: int = 100, seed: int = 20261116,
                     left_payload: dict | None = None,
                     right_payload: dict | None = None) -> dict:
    """A/B diagnostic on the same deck lists and initial seeds, NOT a causal test.

    Both opponents use the same policy within each run; AI moves alter the
    subsequent RNG consumption, so trajectories are *not* matched outcomes.
    Compare telemetry and failure counts, never treat outcome deltas as skill.
    """
    opts = dict(energy_left=energy_left, energy_right=energy_right,
                line_map=line_map, games=games, seed=seed,
                left_payload=left_payload, right_payload=right_payload,
                keep_replay=False)
    baseline = run_technical_batch(left, right, agent_mode='baseline', **opts)
    tactical = run_technical_batch(left, right, agent_mode='tactical', **opts)
    return {
        'kind': 'technical_policy_comparison', 'version': '0.9.14',
        'validated_competitive': False,
        'disclaimer': ('Comparação de comportamento, não medição causal de força: '
                       'as jogadas alteram a trajetória aleatória subsequente.'),
        'games_per_policy': games, 'seed': seed,
        'decks': baseline['decks'], 'matchup': baseline['matchup'],
        'policies': {
            mode: {
                'completed': r['completed'], 'failed': r['failed'],
                'outcomes': r['outcomes'], 'average_half_turns': r['average_half_turns'],
                'telemetry': r['telemetry'], 'duration_distribution':r['duration_distribution'],
                'comparison_metrics': r['comparison_metrics'],
                'first_player_splits': r['first_player_splits'], 'seating_splits': r['seating_splits'],
                'configured': r['configured'], 'attempted': r['attempted'], 'not_attempted': r['not_attempted'],
                'errors':r['errors'],
            } for mode,r in [('baseline',baseline),('tactical',tactical)]
        },
    }


def compare_tempo_pilot(left, right, *, energy_left, energy_right, line_map=None,
                        games=128, seed=20261116, left_payload=None, right_payload=None):
    """Change the pilot on the left only, pairing by exact seed and seat."""
    if type(games) is not int or games not in (32,64,128,256):
        raise ValueError('Escolha 32, 64, 128 ou 256 partidas por piloto.')
    common=dict(energy_left=energy_left,energy_right=energy_right,line_map=line_map,games=games,
                seed=seed,left_payload=left_payload,right_payload=right_payload)
    control=run_technical_batch(left,right,keep_replay=False,
                                agent_modes=('strategic','strategic'),**common)
    pilot=run_technical_batch(left,right,keep_replay=True,
                              agent_modes=('tempo_pilot','strategic'),**common)
    old={r['seed']:r['outcome'] for r in control['rounds']}
    new={r['seed']:r['outcome'] for r in pilot['rounds']}
    common_seeds=old.keys() & new.keys()
    score={'left':2,'draw':1,'right':0}
    movements=Counter((score[new[s]]>score[old[s]])-(score[new[s]]<score[old[s]]) for s in common_seeds)
    return {'control':control,'pilot':pilot,'paired':len(common_seeds),
            'better':movements[1],'worse':movements[-1],'equal':movements[0]}

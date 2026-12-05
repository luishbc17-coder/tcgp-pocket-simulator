"""State validation and reproducible traces for TCG Pocket Lab v0.8.3.1.

These checks test internal consistency. They are NOT a certification that the
rules match Pokemon TCG Pocket or that a strategic policy is competitive.
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Callable
from battle_engine import Battle, InPlay, MAX_TURNS, RuleError

# Increment when snapshots or audit invariants must ship with the engine.
AUDIT_SCHEMA_VERSION = 3


class StateInvariantError(RuleError):
    pass


def inspect_state(game: Battle) -> list[str]:
    """Return contradictions visible in the current game state."""
    issues = []
    if len(game.players) != 2 or game.current not in (0, 1) or game.first not in (0, 1):
        issues.append('Player/first/current indices out of range')
        return issues
    if not (0 <= game.turn <= MAX_TURNS):
        issues.append(f'Invalid turn number {game.turn}')
    if game.winner not in (None, 0, 1):
        issues.append(f'Invalid winner {game.winner}')
    if not game.finished and game.winner is not None:
        issues.append('Winner declared before game completion')
    # A tie can occur before the turn cap when both sides satisfy win conditions.
    seen = set()
    for i, player in enumerate(game.players):
        if not (0 <= len(player.bench) <= 3):
            issues.append(f'P{i} bench exceeds 3 or is invalid')
        if len(player.hand) > 10:
            issues.append(f'P{i} hand exceeds 10')
        if player.points < 0:
            issues.append(f'P{i} points negative')
        if player.turns_taken < 0:
            issues.append(f'P{i} turns_taken negative')
        if len(player.energy_types) > 1 and any(t is not None and t not in player.energy_types
               for t in (player.zone_energy, player.zone_next)):
            issues.append(f'P{i} unconfigured Energy type in Zone')

        if player.active is None and not game.finished:
            issues.append(f'P{i} has no Active before game end')
        for pokemon in player.all_in_play():
            ident = id(pokemon)
            if ident in seen:
                issues.append(f'P{i} same in-play object in multiple slots')
            seen.add(ident)
            if pokemon.ability_suppressed and pokemon is not player.active:
                issues.append(f'P{i} ability suppression remained on Bench')
            if pokemon.card.kind != 'pokemon' or pokemon.card.hp <= 0:
                issues.append(f'P{i} invalid Pokemon in play')
            if pokemon.damage < 0:
                issues.append(f'P{i} negative damage on {pokemon.card.name}')
            if pokemon.damage >= pokemon.max_hp:
                issues.append(f'P{i} KO Pokemon remained in play: {pokemon.card.name}')
            if pokemon.card.stage not in (0,1,2):
                issues.append(f'P{i} invalid stage on {pokemon.card.name}')
            if pokemon.tool is not None and pokemon.tool.kind != 'tool':
                issues.append(f'P{i} non-tool attached as tool')
            if type(pokemon.poisoned) is not bool or (pokemon.poisoned and pokemon is not player.active):
                issues.append(f'P{i} invalid Poison state on {pokemon.card.name}')
            if type(pokemon.stiffened) is not bool or (pokemon.stiffened and pokemon is not player.active):
                issues.append(f'P{i} invalid Stiffen shield on {pokemon.card.name}')
            if type(pokemon.scorching_guard) is not bool or (pokemon.scorching_guard and pokemon is not player.active):
                issues.append(f'P{i} invalid Scorching Interruption reduction on {pokemon.card.name}')
            if type(pokemon.burned) is not bool or (pokemon.burned and pokemon is not player.active):
                issues.append(f'P{i} invalid Burn state on {pokemon.card.name}')
            if type(pokemon.retreat_locked) is not bool or (pokemon.retreat_locked and pokemon is not player.active):
                issues.append(f'P{i} invalid retreat lock on {pokemon.card.name}')
            if type(pokemon.stompy_jammed) is not bool or (pokemon.stompy_jammed and pokemon is not player.active):
                issues.append(f'P{i} invalid Stompy Jammer on {pokemon.card.name}')
            if type(pokemon.teary_reduction) is not bool or (pokemon.teary_reduction and pokemon is not player.active):
                issues.append(f'P{i} invalid Teary Attack state on {pokemon.card.name}')
            if pokemon.sleep_coins not in (1, 2) or (pokemon.sleep_coins != 1 and pokemon.status != 'asleep'):
                issues.append(f'P{i} invalid Sleep coin requirement on {pokemon.card.name}')
            if pokemon.status not in ('', 'asleep', 'paralyzed', 'confused'):
                issues.append(f'P{i} unknown status on {pokemon.card.name}')
            if pokemon.status in ('paralyzed', 'confused') and pokemon is not player.active:
                issues.append(f'P{i} {pokemon.status.capitalize()} Pokémon on Bench: {pokemon.card.name}')
            if pokemon.entered_at > game.turn or pokemon.evolved_at > game.turn:
                issues.append(f'P{i} future evolution/entry timestamp')
            if any(e not in ('grass','fire','water','lightning','psychic','fighting','darkness','metal','colorless')
                   for e in pokemon.energy):
                issues.append(f'P{i} invalid energy attached')
        if not game.finished and player.points >= 3:
            issues.append(f'P{i} reached 3 points without end')
    if game.finished and game.winner is not None:
        loser = game.players[1 - game.winner]
        winner = game.players[game.winner]
        if winner.points < 3 and loser.active is not None:
            issues.append('Winner lacks 3 points and opponent still has Active')
    return issues


def assert_state(game: Battle, context='') -> None:
    errors = inspect_state(game)
    if errors:
        raise StateInvariantError(f'{context}: ' + '; '.join(errors))


def snapshot(game: Battle, action: str) -> dict:
    def pokemon_state(p: InPlay | None):
        if p is None:
            return None
        return {
            'id': p.card.id, 'name': p.card.name, 'tags': list(p.card.tags),
            'fossil': p.card.effect == 'fossil',
            'disguise_ready': p.disguise_ready,
            'types': [kind for kind in (p.card.element, p.card.second_type) if kind],
            'retreat_locked': p.retreat_locked, 'teary_reduction': p.teary_reduction,
            'goozooka_retreat_tax': p.goozooka_retreat_tax,
            'ability_suppressed': p.ability_suppressed, 'insatiable_striking_turn': p.insatiable_striking_turn,
            'pre_evolutions': [c.name for c in p.pre_evolutions],
            'max_hp': p.max_hp, 'damage': p.damage,
            'hp_remaining': p.max_hp - p.damage,
            'energy': list(p.energy), 'status': p.status, 'poisoned': p.poisoned, 'burned': p.burned,
            'sleep_coins': p.sleep_coins,
            'tool': p.tool.name if p.tool else None,
            'mirror_shot_pending': p.mirror_shot_pending, 'stompy_jammed': p.stompy_jammed,
            'cursed_jewel_turn': p.cursed_jewel_turn, 'stiffened': p.stiffened,
            'scorching_guard': p.scorching_guard,
            'entered_at': p.entered_at, 'evolved_at': p.evolved_at,
            'entered_active_at': p.entered_active_at, 'starting_plains': p.starting_plains,
        }
    return {
        'action': action, 'half_turn': game.turn, 'active_player': game.current,
        'first_player': game.first, 'in_turn': game._in_turn,
        'finished': game.finished, 'winner': game.winner,
        'stadium': game.stadium.name if game.stadium else None,
        'players': [{
            'points': p.points, 'turns_taken': p.turns_taken,
            'trainer_locked': p.trainer_locked, 'korrina_boost': p.korrina_boost,
            'hand_count': len(p.hand), 'deck_count': len(p.deck), 'kids_room_used': p.kids_room_used, 'draw_stadiums_used': sorted(p.draw_stadiums_used),
            'discarded_energy': dict(p.energy_discard),
            'zone_energy': p.zone_energy, 'zone_next': p.zone_next,
            'discarded_tools': [card.name for card in p.discarded_tools],
            'discarded_fossils': [card.name for card in p.discarded_items if card.effect == 'fossil'],
            'active': pokemon_state(p.active),
            'bench': [pokemon_state(c) for c in p.bench],
        } for p in game.players],
    }


class AuditedBattle(Battle):
    """Check core invariants after each public action, optionally store snapshots."""
    AUDIT_ACTIONS = (
        'begin_turn', 'bench_basic', 'evolve', 'rare_candy', 'attach',
        'use_ability', 'equip_tool', 'play_stadium', 'use_stadium', 'play_trainer', 'retreat', 'discard_fossil', 'attack', 'end_turn'
    )

    def __init__(self, *args, collect_trace=False, **kwargs):
        try:
            super().__init__(*args, **kwargs)
        except TypeError as exc:
            # The 0.8.3 deployment exposed a raw TypeError here when an older
            # battle_engine module was imported alongside the new batch runner.
            raise RuleError(
                'Erro de compatibilidade na inicialização da partida. '
                'Verifique se battle_engine.py está atualizado; reinicie o '
                'app no Streamlit Cloud. Causa: '
                f'{type(exc).__name__}: {exc}'
            ) from exc
        self.trace = [] if collect_trace else None
        self.checked_actions = 0
        self._audit_action('setup')

    def _audit_action(self, name):
        assert_state(self, name)
        self.checked_actions += 1
        if self.trace is not None:
            self.trace.append(snapshot(self, name))


def _add_audit_wrappers():
    # Each entry point delegates to the original implementation and checks the
    # complete public-action boundary. The original Battle remains unmodified.
    for name in AuditedBattle.AUDIT_ACTIONS:
        original = getattr(Battle, name)
        def wrapped(self, *args, _action=name, _base=original, **kwargs):
            observer = getattr(self, 'match_observer', None)
            token = observer.before(self, _action, args, kwargs) if observer else None
            if observer and _action == 'attack' and token is not None:
                observer.attempt_turns.add(token[0])
            result = _base(self, *args, **kwargs)
            self._audit_action(_action)
            if observer:
                observer.after(self, _action, token)
            return result
        wrapped.__name__ = name
        setattr(AuditedBattle, name, wrapped)

_add_audit_wrappers()

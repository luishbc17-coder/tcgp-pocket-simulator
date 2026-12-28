"""TCG Pocket rules kernel, v0.8.4.

Only effects explicitly identified in cards are executable. Unsupported text MUST
prevent a real matchup from being run; tests may use synthetic fixtures.
"""
from __future__ import annotations
from collections import Counter
from dataclasses import dataclass, field, replace
import random
from typing import Callable

ENERGY_CODES = {'G': 'grass', 'R': 'fire', 'W': 'water', 'L': 'lightning',
                'P': 'psychic', 'F': 'fighting', 'D': 'darkness',
                'M': 'metal', 'C': 'colorless'}
# Exact self-discards whose typed costs guarantee the required Energy exists.
TYPED_SELF_DISCARD = {
    'discard_self_fire_1': ('fire', 1),
    'discard_self_fire_2': ('fire', 2),
    'discard_self_lightning_1': ('lightning', 1),
}
C2_ATTACKS = frozenset((
    'ascension', 'brutal_bash', 'energy_crush', 'turbo_shark', 'family_punch',
    'spread_40', 'armor_press', 'push_down', 'alluring_fireball', 'mystic_flare',
    'aqua_burst', 'tornado_shot', 'dive', 'pin_missile', 'volt_switch', 'zip_zap',
    'aqua_spark', 'junk_spark', 'triple_strike', 'psychic_40', 'dual_draw',
    'poltergeist', 'training', 'goal_saving', 'crunch', 'slashing_strike',
    'scratch_nails', 'surprise_attack', 'doom_desire', 'dragon_darts', 'peck_bugs',
))
METEOR_PROFILES = {
    'devilish_hands': (6, 20),
    'draco_meteor': (4, 50), 'draconic_meteor': (1, 250),
    'noivern_draco_meteor': (3, 60), 'rayquaza_draco_meteor': (4, 40),
}
NAMED_DAMAGE_SUPPORTERS = {
    'sophocles': (30, frozenset({'Alolan Golem', 'Vikavolt', 'Togedemaru'})),
    'blaine': (30, frozenset({'Ninetales', 'Rapidash', 'Magmar'})),
    'lorelei': (30, frozenset({'Dewgong', 'Cloyster', 'Lapras'})),
    'nemona': (80, frozenset({'Pawmot'})),
    'cynthia': (50, frozenset({'Garchomp', 'Togekiss'})),
    'hau': (30, frozenset({'Decidueye ex', 'Incineroar ex', 'Primarina ex'})),
}
BARRY_ATTACKERS = frozenset({'Snorlax', 'Heracross', 'Staraptor'})
ALL_BENCH_HIT = {'snipe_all_bench_10': 10, 'snipe_all_bench_20': 20}
MAX_TURNS = 30
ENGINE_API_VERSION = 3  # v0.9.14: Water effect handlers, Checkup and trainer API

class RuleError(ValueError):
    pass

class UnsupportedEffect(RuleError):
    pass


def parse_cost(value: str | None) -> tuple[str, ...]:
    """PocketDecks uses compact string costs, e.g. WWW or GCC."""
    if value is None or value == '' or value == '0' or (type(value) is int and value == 0):
        return ()
    if not isinstance(value, str) or any(code not in ENERGY_CODES for code in value):
        raise UnsupportedEffect(f'Unrecognized energy cost: {value!r}')
    return tuple(ENERGY_CODES[x] for x in value)


@dataclass(frozen=True)
class Attack:
    name: str
    cost: tuple[str, ...]
    damage: int
    effect: str = ''  # '', 'discard_2_global_random'; never raw card text


@dataclass(frozen=True)
class Card:
    id: str
    name: str
    kind: str  # pokemon, item, supporter; no tools/stadia until supported
    stage: int = 0
    evolves_from: str = ''
    hp: int = 0
    points: int = 0
    element: str = ''
    weakness: str = ''
    retreat: int = 0
    attacks: tuple[Attack, ...] = ()
    effect: str = ''  # exact recognized trainer effect
    ability: str = '' # exact recognized ability handler
    tags: tuple[str, ...] = ()  # source special_tags, including 'future'
    second_type: str = ''

    @property
    def is_ex(self) -> bool:
        return self.kind == 'pokemon' and self.name.casefold().endswith(' ex')

    @property
    def is_mega_ex(self) -> bool:
        # Pocket's Mega Evolution rule: a Mega Pokémon ex gives 3 points.
        return self.is_ex and self.points == 3 and self.name.startswith('Mega ')

    def has_type(self, element: str) -> bool:
        return bool(element) and element in (self.element, self.second_type)

    def physical_card(self) -> Card:
        # Fossils are Trainer Items outside of play (and under an evolution).
        return replace(self, kind='item') if self.effect == 'fossil' and self.kind == 'pokemon' else self


@dataclass
class InPlay:
    card: Card
    damage: int = 0
    energy: list[str] = field(default_factory=list)
    entered_at: int = -1
    entered_active_at: int = -1  # half-turn of a movement from Bench
    starting_plains: bool = False
    evolved_at: int = -1
    ability_used_turn: int = -1
    tool: Card | None = None
    status: str = ''  # Asleep, Paralyzed and Confused replace one another
    sleep_coins: int = 1  # Wake requirement for this application of Sleep.
    mirror_shot_pending: bool = False  # next turn: coin on attack attempt
    pre_evolutions: list[Card] = field(default_factory=list)  # card stack for Turo

    cursed_jewel_turn: int = -1  # half-turn of next opposing attack
    stiffened: bool = False  # damage shield until end of next opposing turn
    diving: bool = False
    doom_turn: int = -1
    slash_locked: bool = False
    slash_turn: int = -1
    scorching_guard: bool = False  # Scorching Interruption reduction
    poisoned: bool = False  # independent of Asleep; can coexist
    teary_reduction: bool = False  # defending Pokémon's next turn only
    retreat_locked: bool = False  # Splash of Darkness; expires at the end of the affected turn
    goozooka_retreat_tax: int = 0  # Trainer effect on this Pokémon through the end of its owner's next turn.
    stompy_jammed: bool = False  # One extra Colorless until the end of this Pokémon's next turn
    disguise_spent: bool = False  # Once per instance in play, including Bench.
    burned: bool = False  # independent of Poison and Asleep; never stacks with itself
    ability_suppressed: bool = False  # Attack effect on the defending Active Pokémon.
    insatiable_striking_turn: int = -1  # Owner's next half-turn, if still Active.

    @property
    def ability(self) -> str:
        """Live Ability of this Pokémon; do not mutate the underlying Card."""
        return '' if self.ability_suppressed else self.card.ability

    def hand_parent(self):
        # This alternate name is valid only for evolution from the hand.
        return 'eevee' if self.ability == 'veevee_evolve' else self.card.name.casefold()

    def insatiable_striking_bonus(self, attack: Attack, turn: int | None = None) -> int:
        return 40 if (attack.effect == 'insatiable_striking' and self.insatiable_striking_turn >= 0
                      and (turn is None or self.insatiable_striking_turn == turn)) else 0

    @property
    def disguise_ready(self) -> bool:
        return getattr(self, 'ability', self.card.ability) == 'disguise' and not self.disguise_spent

    @property
    def has_special_condition(self) -> bool:
        return bool(self.status or self.poisoned or self.burned)

    @property
    def can_attack(self) -> bool:
        return self.status not in ('asleep', 'paralyzed')

    @property
    def can_retreat(self) -> bool:
        return self.can_attack and not self.retreat_locked and self.card.effect != 'fossil'

    def set_special_status(self, status: str, *, sleep_coins: int = 1):
        self.status = status
        self.sleep_coins = sleep_coins if status == 'asleep' else 1

    def special_conditions(self) -> tuple[str, ...]:
        return tuple(kind for kind in (self.status, 'poisoned' if self.poisoned else '',
                                       'burned' if self.burned else '') if kind)

    def remove_special_condition(self, condition: str):
        if condition == self.status:
            self.set_special_status('')
        elif condition == 'poisoned':
            self.poisoned = False
        elif condition == 'burned':
            self.burned = False

    def clear_special_conditions(self):
        self.set_special_status('')
        self.poisoned = False
        self.burned = False

    def clear_active_effects(self):
        # Switching to the Bench or evolving also clears temporary attack effects.
        self.clear_special_conditions()
        self.mirror_shot_pending = False
        self.cursed_jewel_turn = -1
        self.stiffened = False
        self.diving = False
        self.doom_turn = -1
        self.slash_locked = False
        self.scorching_guard = False
        self.retreat_locked = False
        self.stompy_jammed = False
        self.teary_reduction = False
        self.ability_suppressed = False
        self.insatiable_striking_turn = -1

    @property
    def available_attacks(self) -> tuple[Attack, ...]:
        attacks = self._visible_attacks()
        return tuple(a for a in attacks if a.effect != 'slashing_strike') if self.slash_locked else attacks

    def _visible_attacks(self) -> tuple[Attack, ...]:
        if self.tool is None or self.tool.effect != 'memory_light':
            return self.card.attacks
        # A skipped evolution was never in the stack and cannot donate attacks.
        return tuple(dict.fromkeys((*self.card.attacks,
                    *(a for card in self.pre_evolutions for a in card.attacks))))

    @property
    def hp_without_tool(self) -> int:
        return self.card.hp + (20 if self.starting_plains and self.card.stage == 0 else 0)

    @property
    def max_hp(self) -> int:
        """HP-boosting Tools may stop applying after removal or evolution."""
        bonus = 0
        if self.tool is not None:
            if self.tool.effect == 'giant_cape':
                bonus += 20
            if self.tool.effect == 'elegant_cape' and self.card.stage == 1:
                bonus += 30
            if self.tool.effect == 'ancient_booster_capsule' and 'ancient' in self.card.tags:
                bonus += 40
            if self.tool.effect == 'leaf_cape' and self.card.has_type('grass'):
                bonus += 30
        return self.hp_without_tool + bonus


@dataclass
class Player:
    deck: list[Card]
    energy_types: tuple[str, ...]
    hand: list[Card] = field(default_factory=list)
    active: InPlay | None = None
    bench: list[InPlay] = field(default_factory=list)
    points: int = 0
    turns_taken: int = 0
    energy_used: bool = False
    supporter_used: bool = False
    retreated: bool = False
    item_locked: bool = False  # a pending Jingly Noise lock, expires after this player takes a turn
    retreat_discount: int = 0
    stadium_used: bool = False
    stadium_action_used: bool = False
    fragrant_forest_used: bool = False
    mesagoza_used: bool = False
    kids_room_used: bool = False
    draw_stadiums_used: set[str] = field(default_factory=set)  # One use of each named effect per turn.
    energy_discard: Counter = field(default_factory=Counter)
    discarded_pokemon: list[Card] = field(default_factory=list)  # Pokémon cards recoverable by Elder.
    will_pending: bool = False  # next eligible own effect flip during this turn
    discarded_bench_cards: list[Card] = field(default_factory=list)
    discarded_items: list[Card] = field(default_factory=list)  # Physical Items, never revivable as Basics.
    discarded_tools: list[Card] = field(default_factory=list)  # Recoverable Tool cards, not Energy.
    looker_used: bool = False  # AI need not spend a second Supporter to see the same deck list.
    eevee_attack_bonus: int = 0  # Eevee Bag; reset at owner's next turn
    korrina_boost: bool = False
    next_turn_defense: list[tuple[int, str]] = field(default_factory=list)
    active_damage_supporter: str = ''  # turn-scoped attack modifier, including Barry
    clemont_damage_bonus: int = 0  # sums once per Backpack played this turn
    trainer_locked: bool = False  # Labyrinth of Shadows; expires after affected player's turn
    zone_energy: str | None = None
    zone_next: str | None = None
    starting_roster: tuple[Card, ...] = ()  # Own known pre-game deck list, not shuffled order.

    @property
    def selected_energy(self) -> str | None:
        # Historical mono-energy policy previews have no explicit Zone state.
        return self.energy_types[0] if len(self.energy_types) == 1 else self.zone_energy

    no_points_turn: int = -1

    def playable_hand(self) -> list[Card]:
        # A Trainer lock does not remove any cards from the actual hand.
        return [card for card in self.hand if card.kind == 'pokemon'] if self.trainer_locked else self.hand

    def all_in_play(self) -> list[InPlay]:
        return ([self.active] if self.active else []) + self.bench


def validate_deck(cards: list[Card], energy_types: tuple[str, ...]) -> None:
    if len(cards) != 20:
        raise RuleError('Deck must have 20 cards')
    if any('rental' in card.tags for card in cards):
        raise RuleError('A generated rental card is not part of the starting deck')
    if not any(c.kind == 'pokemon' and c.stage == 0 for c in cards):
        raise RuleError('Deck has no Basic Pokémon')
    if any(n > 2 for n in Counter(c.name.casefold() for c in cards).values()):
        raise RuleError('More than 2 copies of a name')
    if not 1 <= len(energy_types) <= 3 or len(set(energy_types)) != len(energy_types):
        raise RuleError('Invalid Energy Zone types')
    if any(x not in (set(ENERGY_CODES.values()) - {'colorless'}) for x in energy_types):
        raise RuleError('Energy Zone contains invalid type')


def default_opening(basics):
    return max(basics,key=lambda c:(c.ability=='strange_singing',max((a.damage for a in c.attacks),default=0),c.hp))


class Battle:
    """Strict, no-effect guessing. All actions validated and replayable via event log.

    Zone generation uses the selected types, with one available Energy per
    eligible turn and a preview of the next type.
    """
    def __init__(self, left: list[Card], right: list[Card],
                 energy_left=('water',), energy_right=('water',), seed=0,
                 force_first: int | None = None, *, opening_selectors=None):
        validate_deck(left, tuple(energy_left))
        validate_deck(right, tuple(energy_right))
        self.rng = random.Random(seed)
        self.players = [Player(list(left), tuple(energy_left), starting_roster=tuple(left)),
                        Player(list(right), tuple(energy_right), starting_roster=tuple(right))]
        self.turn = 0
        if force_first is not None and force_first not in (0, 1):
            raise RuleError('force_first must be P0, P1 or None')
        self.current = self.rng.randrange(2) if force_first is None else force_first
        self.first = self.current
        self.winner: int | None = None
        self.finished = False
        self.log: list[str] = []
        self._in_turn = False
        self.stadium: Card | None = None
        if opening_selectors is None:opening_selectors=(None,None)
        if len(opening_selectors)!=2 or any(x is not None and not callable(x) for x in opening_selectors):
            raise RuleError('Invalid opening selectors')
        for i, player in enumerate(self.players):
            self._initial_hand(player)
            basics = [c for c in player.hand if c.kind == 'pokemon' and c.stage == 0]
            choice = default_opening(basics)
            selector=opening_selectors[i]
            if selector is not None:
                # Only own immutable opening cards, known roster and first-player
                # flag are exposed. In particular no opponent board/hand or RNG.
                selected=selector(tuple(player.hand),tuple(player.starting_roster),tuple(player.energy_types),i==self.first)
                if not any(selected is c for c in basics):
                    raise RuleError('Opening selector must choose a Basic from its own hand')
                choice=selected
            player.hand.remove(choice)
            player.active = InPlay(choice, entered_at=-1)
            self.log.append(f'Setup P{i} active {choice.name}')
            # Opening Bench is placed before either player takes a turn.
            # Baseline strategy: put up to three remaining Basics on Bench.
            for card in list(player.hand):
                if card.kind == 'pokemon' and card.stage == 0 and len(player.bench) < 3:
                    player.hand.remove(card)
                    player.bench.append(InPlay(card, entered_at=-1))
                    self.log.append(f'Setup P{i} bench {card.name}')

        for p in self.players:
            p.zone_next = self._generate_zone_type(p)

    def _generate_zone_type(self, p: Player) -> str:
        # Preserve mono replays: no new RNG draw for a fixed type.
        return p.energy_types[0] if len(p.energy_types) == 1 else self.rng.choice(p.energy_types)

    def _advance_zone(self, p: Player):
        p.zone_energy = p.zone_next or self._generate_zone_type(p)
        p.zone_next = self._generate_zone_type(p)

    def _initial_hand(self, p: Player):
        # Draw 5 cards conditioned on a Basic; deck order remains randomized.
        # This is an explicit approximation of the game's guaranteed Basic draw.
        for _ in range(20000):
            self.rng.shuffle(p.deck)
            proposed = p.deck[-5:]
            if any(c.kind == 'pokemon' and c.stage == 0 for c in proposed):
                p.hand.extend(p.deck[-5:])
                del p.deck[-5:]
                return
        raise RuleError('Unable to form opening hand')

    def begin_turn(self):
        if self.finished or self._in_turn:
            raise RuleError('Cannot begin turn')
        p = self.players[self.current]
        p.turns_taken += 1
        p.energy_used = False
        if self.turn == 0 and self.current == self.first:
            p.zone_energy = None
        else:
            self._advance_zone(p)
        p.supporter_used = False
        p.retreated = False
        p.retreat_discount = 0
        p.stadium_used = False
        p.stadium_action_used = False
        p.fragrant_forest_used = False
        p.mesagoza_used = False
        p.kids_room_used = False
        p.draw_stadiums_used.clear()
        p.eevee_attack_bonus = 0
        self._in_turn = True
        # In Pocket the first player does not draw on the opening turn.
        if not (self.turn == 0 and self.current == self.first):
            self.draw(self.current, 1)
        self.log.append(f'Turn {self.turn + 1}, P{self.current}')
        if len(p.energy_types) > 1:
            self.log.append(f'P{self.current} Energy Zone: {p.zone_energy or "unavailable"}; next {p.zone_next}')
        if p.active and p.active.ability == 'strange_singing' and len(p.hand) < 10:
            eligible = [idx for idx, card in enumerate(p.deck)
                        if card.kind == 'pokemon' and card.has_type('psychic')]
            if eligible:
                p.hand.append(p.deck.pop(self.rng.choice(eligible)))
                self.log.append(f'P{self.current} Strange Singing: puts a Psychic Pokémon into hand')

    def _require_action(self, player: int):
        if self.finished or not self._in_turn or self.current != player:
            raise RuleError('Action outside your turn')

    def _effect_coin(self, owner: int, source: str) -> bool:
        '''Printed card effect flip, unlike Checkup or Confusion rule flips.'''
        p = self.players[owner]
        if self._in_turn and owner == self.current and p.will_pending:
            p.will_pending = False
            self.log.append(f'P{owner} Will: guarantees heads for {source}')
            return True
        return self.rng.choice((True, False))

    def draw(self, who, count=1):
        p = self.players[who]
        for _ in range(count):
            if p.deck and len(p.hand) < 10:
                p.hand.append(p.deck.pop())

    def bench_basic(self, card: Card, trigger_bench_ability: bool = False):
        i = self.current
        self._require_action(i)
        p = self.players[i]
        if card not in p.hand or card.kind != 'pokemon' or card.stage != 0 or len(p.bench) >= 3:
            raise RuleError('Cannot bench Pokémon')
        p.hand.remove(card)
        incoming = InPlay(card, entered_at=self.turn,
                          starting_plains=bool(self.stadium and self.stadium.effect == 'starting_plains'))
        p.bench.append(incoming)
        self.log.append(f'P{i} benches {card.name}')
        self._refresh_soothing_wind(i)
        if trigger_bench_ability and card.ability == 'legendary_drive' and p.active:
            all_energy = [e for mon in p.all_in_play() if mon is not incoming for e in mon.energy]
            for mon in p.all_in_play():
                if mon is not incoming:
                    mon.energy.clear()
            incoming.energy.extend(all_energy)
            old = p.active
            p.bench.remove(incoming)
            self._move_to_active(p, incoming)
            old.clear_active_effects()
            p.bench.append(old)
            self.log.append(f'P{i} {card.name} — Legendary Drive: switches with {old.card.name}; transfers {len(all_energy)} Energy')
        elif trigger_bench_ability and card.ability != 'legendary_drive':
            raise RuleError('No triggered bench ability on this Pokémon')

    def evolve(self, target: InPlay, evolution: Card, *, trigger_duplication: bool = True,
               trigger_dig_up: bool = True):
        i = self.current
        self._require_action(i)
        p = self.players[i]
        boosted = target is p.active and target.ability == 'boosted_evolution'
        if (p.turns_taken == 1 and not boosted) or target not in p.all_in_play():
            raise RuleError('Evolution not allowed now')
        if ((target.entered_at == self.turn and not boosted) or target.evolved_at == self.turn or
            evolution not in p.hand or evolution.kind != 'pokemon' or
            evolution.stage != target.card.stage + 1 or
            evolution.evolves_from.casefold() != target.hand_parent()):
            raise RuleError('Illegal evolution')
        old_name = target.card.name
        old_spot = 'Ativo' if target is p.active else 'Banco'
        p.hand.remove(evolution)
        target.pre_evolutions.append(target.card.physical_card())
        target.card = evolution
        target.clear_active_effects()
        target.evolved_at = self.turn
        self.log.append(f'P{i} evolves {old_name} -> {evolution.name} ({old_spot})')
        if target.damage >= target.max_hp:
            self._damage_target(i, target, 0, 1-i, source=f'Evolution HP change: {evolution.name}')
            return
        # Directly bench the drawn Stage 1; it is not played from hand, does
        # not bring a Froakie, and does not trigger another evolution ability.
        if evolution.ability == 'sudden_duplication' and trigger_duplication and len(p.bench) < 3:
            candidates = [idx for idx, card in enumerate(p.deck)
                          if card.kind == 'pokemon' and card.name == 'Frogadier' and card.stage == 1]
            if candidates:
                clone = p.deck.pop(self.rng.choice(candidates))
                p.bench.append(InPlay(clone, entered_at=self.turn, starting_plains=target.starting_plains))
                self.log.append(f'P{i} Sudden Duplication: benches {clone.name} ({clone.id}) from deck')
        if evolution.ability == 'dig_up' and trigger_dig_up:
            count = min(2, len(p.discarded_tools), max(0, 10 - len(p.hand)))
            if count:
                tools = self.rng.sample(p.discarded_tools, count)
                for tool in tools:
                    p.discarded_tools.remove(tool)
                    p.hand.append(tool)
                self.log.append(f'P{i} Dig Up: retrieves {count} tools: ' + ', '.join(c.name for c in tools))
        # Ignition triggers only when Charmeleon is played from hand to evolve.
        # It is separate from the regular once-per-turn Energy attachment.
        if (evolution.ability == 'ignition' and 'fire' in p.energy_types
                and p.active and p.active.card.has_type('fire')):
            self._zone_attach(i, p.active, 'fire', 'Charmeleon — Ignition')

    @staticmethod
    def _deck_evolution_candidates(player: Player, target: InPlay, element: str = '') -> list[int]:
        return [idx for idx, card in enumerate(player.deck)
                if card.kind == 'pokemon' and card.stage == target.card.stage + 1
                and card.evolves_from.casefold() == target.card.name.casefold()
                and (not element or card.has_type(element))]

    def _evolve_from_deck(self, who: int, target: InPlay, candidates: list[int], source: str):
        # The source places the Evolution directly: no when-played-from-hand abilities.
        owner = self.players[who]
        evolution = owner.deck.pop(self.rng.choice(candidates))
        old = target.card
        target.pre_evolutions.append(old.physical_card())
        target.card = evolution
        target.clear_active_effects()
        target.evolved_at = self.turn
        spot = 'Ativo' if target is owner.active else 'Banco'
        self.log.append(f'P{who} {source}: {old.name} -> {evolution.name} ({spot})')
        if target.damage >= target.max_hp:
            self._damage_target(who, target, 0, 1-who, source=f'{source} HP change: {evolution.name}')

    def wallace_targets(self, who: int) -> list[InPlay]:
        owner = self.players[who]
        return [mon for mon in owner.all_in_play()
                if mon.card.has_type('water') and mon.max_hp <= 50
                and self._deck_evolution_candidates(owner, mon, 'water')]

    @staticmethod
    def recovery_supporter_targets(effect: str, owner: Player, foe: Player) -> list[InPlay]:
        if effect == 'lusamine' and foe.points >= 1 and any(n > 0 for n in owner.energy_discard.values()):
            return [mon for mon in owner.all_in_play() if 'ultra_beasts' in mon.card.tags]
        if effect == 'volkner' and owner.energy_discard['lightning'] > 0:
            return [mon for mon in owner.all_in_play() if mon.card.name in ('Electivire', 'Luxray')]
        return []

    @staticmethod
    def surge_energy_count(owner: Player) -> int:
        if owner.active is None or owner.active.card.name not in ('Raichu', 'Electrode', 'Electabuzz'):
            return 0
        return sum(mon.energy.count('lightning') for mon in owner.bench)

    def quick_grow_extract_targets(self, who: int) -> list[InPlay]:
        owner = self.players[who]
        if owner.turns_taken <= 1 or owner.item_locked or owner.trainer_locked:
            return []
        return [mon for mon in owner.all_in_play()
                if mon.card.has_type('grass') and mon.entered_at != self.turn
                and mon.evolved_at != self.turn
                and self._deck_evolution_candidates(owner, mon, 'grass')]

    def rare_candy(self, candy: Card, target: InPlay, evolution: Card, line_map: dict[str, str]):
        i = self.current
        self._require_action(i)
        p = self.players[i]
        if (candy not in p.hand or candy.effect != 'rare_candy' or p.item_locked or p.trainer_locked or p.turns_taken == 1 or
            target not in p.all_in_play() or target.card.stage != 0 or
            target.entered_at == self.turn or target.evolved_at == self.turn or
            evolution not in p.hand or evolution.stage != 2 or
            line_map.get(evolution.evolves_from.casefold(), '').casefold() != target.card.name.casefold()):
            raise RuleError('Illegal Rare Candy')
        old_name = target.card.name
        old_spot = 'Ativo' if target is p.active else 'Banco'
        p.hand.remove(candy)
        p.discarded_items.append(candy)
        p.hand.remove(evolution)
        target.pre_evolutions.append(target.card.physical_card())
        target.card = evolution
        target.clear_active_effects()
        target.evolved_at = self.turn
        self.log.append(f'P{i} Rare Candy: {old_name} -> {evolution.name} ({old_spot})')
        if target.damage >= target.max_hp:
            self._damage_target(i, target, 0, 1-i, source=f'Rare Candy HP change: {evolution.name}')
            return

    @staticmethod
    def soothing_wind_protects(player: Player, target: InPlay) -> bool:
        return bool(target.energy) and any(m.ability == 'soothing_wind' for m in player.all_in_play())

    @staticmethod
    def steel_apron_protects(target: InPlay) -> bool:
        return bool(target.tool and target.tool.effect == 'steel_apron' and target.card.has_type('metal'))

    def _special_condition_shield(self, player: Player, target: InPlay) -> str:
        if self.steel_apron_protects(target):
            return 'Steel Apron'
        return self.condition_protection(player, target) or ''

    @staticmethod
    def poncho_on_bench(player: Player, target: InPlay) -> bool:
        return bool(target.tool and target.tool.effect == 'protective_poncho'
                    and any(target is mon for mon in player.bench))

    @staticmethod
    def condition_protection(player: Player, target: InPlay) -> str | None:
        if getattr(target, 'ability', target.card.ability) == 'immunity':
            return 'Immunity'
        if Battle.soothing_wind_protects(player, target):
            return 'Soothing Wind'
        if 'psychic' in target.energy and any(m.ability == 'flower_shield' for m in player.all_in_play()):
            return 'Flower Shield'
        return None

    def _refresh_soothing_wind(self, owner: int):
        # Also reconciles Flower Shield after attaching or moving Energy, or
        # adding Comfey to the board. Unlike Soothing Wind, the Energy type matters.
        player = self.players[owner]
        for mon in player.all_in_play():
            if mon.has_special_condition:
                shield = self._special_condition_shield(player, mon)
                if shield:
                    mon.clear_special_conditions()
                    self.log.append(f'P{owner} {shield}: clears conditions from {mon.card.name}')

    def _zone_attach(self, i: int, target: InPlay, energy: str, source: str):
        target.energy.append(energy)
        self.log.append(f'P{i} {source}: +1 {energy} to {target.card.name}')
        self._refresh_soothing_wind(i)
        amount = {'nightmare_aura': 20, 'flame_aura': 30}.get(target.ability, 0)
        expected = {'nightmare_aura': 'darkness', 'flame_aura': 'fire'}
        if amount and energy == expected[target.ability]:
            self._damage_target(1-i, self.players[1-i].active, amount, i,
                                source=f'{target.card.name} — {target.ability}')

    def attach(self, target: InPlay):
        i = self.current
        self._require_action(i)
        p = self.players[i]
        if (not any(target is mon for mon in p.all_in_play()) or p.energy_used or
                (self.turn == 0 and i == self.first) or p.selected_energy is None):
            raise RuleError('Energy attachment unavailable')
        energy = p.selected_energy
        p.energy_used = True
        p.zone_energy = None
        self._zone_attach(i, target, energy, 'manual energy')

    @staticmethod
    def attack_damage_after_tool(pokemon: InPlay, amount: int, attacker_card: Card | None = None,
                                 *, effective_retreat: int | None = None, include_metal_barrier: bool = True,
                                 include_disguise: bool = True) -> int:
        """Apply damage defenses to opposing attacks, not abilities, Checkup or recoil."""
        if (attacker_card is not None and attacker_card.is_ex
                and pokemon.ability == 'safeguard_ex'):
            return 0
        if (pokemon.tool and pokemon.tool.effect == 'eviolite'
                and pokemon.card.stage == 0):
            amount = max(0, amount - 20)
        if (pokemon.ability == 'fur_coat' or pokemon.stiffened) and attacker_card is not None:
            amount = max(0, amount - 20 * (int(pokemon.ability == 'fur_coat') + int(pokemon.stiffened)))
        if pokemon.scorching_guard and attacker_card is not None:
            amount = max(0, amount - 30)
        if (attacker_card is not None and pokemon.tool and pokemon.tool.effect == 'heavy_helmet'
                and (pokemon.card.retreat if effective_retreat is None else effective_retreat) >= 3):
            amount = max(0, amount - 20)
        if attacker_card is not None and Battle.steel_apron_protects(pokemon):
            amount = max(0, amount - 10)
        if (include_metal_barrier and attacker_card is not None and pokemon.card.has_type('metal')
                and pokemon.tool and pokemon.tool.effect == 'metal_core_barrier'):
            amount = max(0, amount - 50)
        return 0 if include_disguise and attacker_card is not None and pokemon.disguise_ready else amount

    def _apply_disguise(self, victim: int, pokemon: InPlay, amount: int,
                        *, preview: bool = False) -> int:
        if amount <= 0 or not pokemon.disguise_ready:
            return amount
        if not preview:
            pokemon.disguise_spent = True
            self.log.append(f'P{victim} Disguise: prevents {amount} damage to {pokemon.card.name}')
        return 0

    def _discard_tool(self, owner: int, pokemon: InPlay):
        if pokemon.tool is not None:
            self.players[owner].discarded_tools.append(pokemon.tool)
            pokemon.tool = None

    @staticmethod
    def damage_supporter_bonus(effect: str, defender: InPlay, attacker: Card | None = None) -> int:
        if effect == 'grimsley':
            return 100 if attacker and attacker.name in ('Liepard', 'Bisharp') else 0
        if effect == 'giovanni':
            return 10
        if effect == 'red_supporter':
            return 20 if defender.card.is_ex else 0
        amount, names = NAMED_DAMAGE_SUPPORTERS.get(effect, (0, ()))
        return (amount if attacker is not None and attacker.name in names
                and (effect != 'nemona' or defender.card.is_ex) else 0)

    @staticmethod
    def weakness_damage(amount: float, attacker: Card | None, defender: Card,
                        stadium: Card | None = None) -> float:
        # Input is post-attacker modifiers, pre-defender prevention/reduction.
        if amount <= 0 or attacker is None or not attacker.has_type(defender.weakness):
            return amount
        if stadium and stadium.effect == 'bounded_field' and not attacker.is_mega_ex:
            return 2 * amount
        return amount + 20

    @staticmethod
    def defensive_trainer_applies(effect: str, card: Card, attacker_card: Card | None) -> bool:
        if effect == 'young_expeditioner':
            return card.stage == 0
        if effect == 'blue_defense':
            return True
        if effect == 'adaman_defense':
            return card.has_type('metal')
        if effect == 'jasmine_defense':
            return card.name in ('Steelix', 'Skarmory ex')
        if effect == 'cheren_defense':
            return card.name in ('Watchog', 'Stoutland') and bool(attacker_card and attacker_card.is_ex)
        if effect == 'hala_defense':
            return card.name in ('Hariyama', 'Crabominable')
        return effect == 'beast_wall_defense' and 'ultra_beasts' in card.tags

    DEFENSIVE_TRAINERS = {
        'young_expeditioner': ('Young Expeditioner', 20),
        'blue_defense': ('Blue', 10), 'adaman_defense': ('Adaman', 20),
        'jasmine_defense': ('Jasmine', 50), 'cheren_defense': ('Cheren', 100),
        'hala_defense': ('Hala', 0), 'beast_wall_defense': ('Beast Wall', 20),
    }

    def _defensive_trainer_reduction(self, victim, pokemon, amount, attacker_card, log):
        if attacker_card is None or victim == self.current:
            return amount
        for expires, effect in self.players[victim].next_turn_defense:
            if expires == self.turn and self.defensive_trainer_applies(effect, pokemon.card, attacker_card):
                name, maximum = self.DEFENSIVE_TRAINERS[effect]
                reduction = min(amount, maximum)
                if reduction > 0:
                    log(f'P{victim} {name}: prevents {reduction} attack damage to {pokemon.card.name}')
                    amount -= reduction
        return amount

    def _attack_damage_to(self, victim: int, pokemon: InPlay, amount: int,
                          attacker_card: Card | None, *, apply_weakness: bool = False,
                          preview: bool = False, damage_supporter: str | None = None,
                          ignore_defender_effects: bool = False) -> int:
        attacker = self.players[1-victim].active
        log = self.log.append if not preview else lambda _: None
        if pokemon.diving and not ignore_defender_effects and victim != self.current:
            return 0
        if (amount and apply_weakness and attacker_card and attacker_card.stage == 0
                and pokemon is self.players[victim].active):
            amount += 30 * sum(m.ability == 'cheering_tailwind'
                               for m in self.players[1-victim].all_in_play())
        # Lorelei is the broad damage modifier: existing positive attack
        # damage to any opposing Pokémon. The other Supporters only boost
        # Active hits (identified by this damage route's weakness flag).
        effect = (self.players[1-victim].active_damage_supporter
                  if damage_supporter is None else damage_supporter)
        if (apply_weakness or effect == 'lorelei') and amount > 0 and attacker_card is not None:
            bonus = self.damage_supporter_bonus(effect, pokemon, attacker_card)
            if bonus:
                amount += bonus
                name = 'Red' if effect == 'red_supporter' else effect.capitalize()
                spot = 'Active' if pokemon is self.players[victim].active else 'Bench'
                log(f'P{1-victim} {name}: +{bonus} damage to opposing {spot}')
        if apply_weakness and amount > 0 and attacker_card is not None and attacker is not None and attacker.tool:
            tool = attacker.tool
            points = self.players[1-victim].points
            extra = (10 * points if tool.effect == 'beastite' and 'ultra_beasts' in attacker_card.tags
                     else 20 if tool.effect == 'future_booster_energy_capsule' and 'future' in attacker_card.tags
                     else 0)
            if extra:
                amount += extra
                log(f'P{1-victim} {tool.name}: +{extra} damage to opposing Active')
        if attacker_card is not None and amount > 0 and self._bench_shield(self.players[victim], pokemon):
            log(f'P{victim} {self._bench_shield(self.players[victim], pokemon)}: prevents {amount} attack damage to {pokemon.card.name}')
            return 0
        if attacker is not None and attacker.teary_reduction and amount > 0:
            reduction = min(amount, 30)
            amount -= reduction
            log(f'P{1-victim} Teary Attack: reduces outgoing damage by {reduction}')
        if apply_weakness and pokemon is self.players[victim].active:
            if (amount > 0 and self.stadium and self.stadium.effect == 'bounded_field'
                    and attacker_card and not attacker_card.is_mega_ex
                    and attacker_card.has_type(pokemon.card.weakness)):
                log(f'P{1-victim} Bounded Field: Weakness ×2 ({amount} to {2 * amount})')
            amount = self.weakness_damage(amount, attacker_card, pokemon.card, self.stadium)
        if ignore_defender_effects and pokemon is self.players[victim].active:
            if amount > 0:
                log(f'P{1-victim} Brick Break: ignores opposing Active damage effects')
            return self._mark_opposing_attack_damage(victim, pokemon, amount, attacker_card, preview, ignore_hala=True)
        amount = self._defensive_trainer_reduction(victim, pokemon, amount, attacker_card, log)
        if not (pokemon.tool and pokemon.tool.effect == 'heavy_helmet'):
            result = self.attack_damage_after_tool(pokemon, amount, attacker_card,
                                                   include_metal_barrier=False, include_disguise=False)
            if (attacker_card is not None and pokemon.card.has_type('metal') and pokemon.tool
                    and pokemon.tool.effect == 'metal_core_barrier' and result > 0):
                reduced = min(result, 50)
                result -= reduced
                log(f'P{victim} Metal Core Barrier: prevents {reduced} attack damage')
            result = self._metal_scrum_reduce(victim, pokemon, result, attacker_card, preview=preview)
            if attacker_card is not None:
                result = self._apply_disguise(victim, pokemon, result, preview=preview)
                result = self._carefree_damage(victim, pokemon, result, preview=preview)
            return self._mark_opposing_attack_damage(victim, pokemon, result, attacker_card, preview)
        owner = self.players[victim]
        # Active-only retreat modifiers (e.g. Villainous Delivery and X Speed)
        # do not change the bench Pokémon's cost.
        discount = owner.retreat_discount if victim == self.current else 0
        effective = (self.retreat_cost(pokemon, owner.bench, discount, self.stadium)
                     if pokemon is owner.active else self.retreat_cost(pokemon, [], stadium=self.stadium))
        result = self.attack_damage_after_tool(pokemon, amount, attacker_card,
                                               effective_retreat=effective, include_disguise=False)
        if effective >= 3:
            raw = self.attack_damage_after_tool(pokemon, amount, attacker_card, effective_retreat=0,
                                                include_disguise=False)
            if raw > result:
                log(f'P{victim} Heavy Helmet: prevents {raw-result} attack damage to {pokemon.card.name}')
        result = self._metal_scrum_reduce(victim, pokemon, result, attacker_card, preview=preview)
        if attacker_card is not None:
            result = self._apply_disguise(victim, pokemon, result, preview=preview)
            result = self._carefree_damage(victim, pokemon, result, preview=preview)
        return self._mark_opposing_attack_damage(victim, pokemon, result, attacker_card, preview)

    def _mark_opposing_attack_damage(self, victim: int, pokemon: InPlay, amount: int,
                                      attacker_card: Card | None, preview: bool, *, ignore_hala: bool = False) -> int:
        if (not ignore_hala and attacker_card is not None and victim == 1-self.current
                and pokemon.damage < pokemon.max_hp <= pokemon.damage + amount
                and self.defensive_trainer_applies('hala_defense', pokemon.card, attacker_card)
                and (self.turn, 'hala_defense') in self.players[victim].next_turn_defense):
            amount = max(0, pokemon.max_hp - pokemon.damage - 10)
            if not preview:
                self.log.append(f'P{victim} Hala: {pokemon.card.name} survives attack damage with 10 HP')
        if (attacker_card is not None and not preview and victim == 1-self.current and
                amount > 0 and pokemon.damage < pokemon.max_hp <= pokemon.damage + amount and
                hasattr(self, '_direct_attack_kos')):
            self._direct_attack_kos.add(id(pokemon))
        return amount

    def _carefree_damage(self, owner: int, pokemon: InPlay, damage: int, *, preview: bool = False) -> int:
        if damage <= 0 or pokemon.ability != 'carefree_steps':
            return damage
        if preview:
            return 0  # No guaranteed damage against a possible prevention.
        heads = self._effect_coin(owner, 'Carefree Steps')
        result = f'heads, prevents {damage} attack damage' if heads else 'tails'
        self.log.append(f'P{owner} {pokemon.card.name} — Carefree Steps: {result}')
        return 0 if heads else damage

    def _metal_scrum_reduce(self, victim: int, pokemon: InPlay, amount: int, attacker_card: Card | None, *, preview: bool = False) -> int:
        if (attacker_card is not None and amount > 0 and pokemon.card.has_type('metal')
                and any(mon.ability == 'metal_scrum' for mon in self.players[victim].all_in_play())):
            reduced = min(amount, 20)
            if not preview:
                self.log.append(f'P{victim} Metal Scrum: prevents {reduced} attack damage')
            return amount - reduced
        return amount

    def _award(self, scorer, amount):
        player = self.players[scorer]
        if player.no_points_turn != self.turn:
            player.points += amount
        else:
            self.log.append(f'P{scorer} Goal-Saving Chop prevents {amount} point(s)')

    def _bench_shield(self, owner, mon):
        if self.poncho_on_bench(owner, mon):
            return 'Protective Poncho'
        if self.stadium and self.stadium.effect == 'sunken_temple' and any(mon is m for m in owner.bench):
            return 'Sunken Temple'
        return ''

    def _damage_target(self, victim: int, pokemon: InPlay | None, amount: int,
                       scorer: int, source: str, attack_damage=False, *, ability_damage=False):
        """Apply direct/bench damage (without weakness), then resolve KO.

        Does not model simultaneous KO arbitration or prevention effects yet.
        """
        if pokemon is None or self.finished or amount < 0:
            return
        if (ability_damage and victim != scorer and amount > 0
                and self._bench_shield(self.players[victim], pokemon)):
            self.log.append(f'P{victim} {self._bench_shield(self.players[victim], pokemon)}: prevents {amount} Ability damage to {pokemon.card.name}')
            return
        if attack_damage and victim != scorer:
            amount = self._attack_damage_to(victim, pokemon, amount, self.players[scorer].active.card if self.players[scorer].active else None)
        direct = attack_damage and victim != scorer and amount > 0 and pokemon.damage < pokemon.max_hp <= pokemon.damage + amount
        pokemon.damage += amount
        if direct:
            self._lucky_mittens_draw(scorer, self.players[scorer].active, pokemon)
        self.log.append(f'{source}: {amount} damage to P{victim} {pokemon.card.name}')
        if pokemon.damage >= pokemon.max_hp:
            if self.players[victim].active is pokemon:
                self._knockout(victim, scorer, from_attack=attack_damage, direct_opposing_attack=direct)
            elif pokemon in self.players[victim].bench:
                self.players[victim].energy_discard.update(pokemon.energy)
                if (attack_damage and victim != scorer and pokemon.tool is not None and
                        pokemon.tool.effect == 'lucky_egg'):
                    self.draw(victim, max(0, 5-len(self.players[victim].hand)))
                    self.log.append(f'P{victim} Lucky Egg draws to {len(self.players[victim].hand)} cards')
                self.players[victim].bench.remove(pokemon)
                self._put_knocked_stack(victim, pokemon, direct)
                self._discard_tool(victim, pokemon)
                self._award(scorer, pokemon.card.points)
                self.log.append(f'P{victim} bench KO {pokemon.card.name}; P{scorer} score {self.players[scorer].points}')
                if self.players[scorer].points >= 3:
                    self.finished = True
                    self.winner = scorer

    def use_ability(self, pokemon: InPlay, target: InPlay | None = None, *, energy: str | None = None):
        """Execute only explicit, compiled once-per-turn abilities.

        Volt Charge/Ice Maker attach one extra typed Energy from a *single-type*
        Energy Zone and do not consume the regular manual attachment.
        """
        i = self.current
        self._require_action(i)
        own, other = self.players[i], self.players[1-i]
        if pokemon not in own.all_in_play():
            raise RuleError('Ability user is not in play')
        if pokemon.ability_suppressed:
            raise RuleError('Ability suppressed by Prickly Powder')
        effect = pokemon.ability
        if effect != 'wash_out' and pokemon.ability_used_turn == self.turn:
            raise RuleError('Ability already used this turn')
        if energy is not None and effect != 'dragon_blessing':
            raise RuleError("Only Dragon's Blessing allows a discard Energy choice")
        if effect == 'frozen_flow':
            if pokemon is not own.active or target is not None or not other.bench:
                raise RuleError('Frozen Flow requires an Active user and an opposing Bench')
            pokemon.ability_used_turn = self.turn
            self._swap_c2(other, self._promotion_choice(other))
            return
        if effect in ('mach_draw', 'stinging_scales'):
            if target is not None or (effect == 'mach_draw' and len(own.hand) >= 10):
                raise RuleError('Invalid C2 ability use')
            pokemon.ability_used_turn = self.turn
            if effect == 'mach_draw':
                self.draw(i)
                self.log.append(f'P{i} Mach Draw')
            else:
                for mon in other.all_in_play():
                    if mon.damage and not self._bench_shield(other, mon):
                        mon.damage += 10
                        self.log.append(f'Stinging Scales: 10 to {mon.card.name}')
                self._resolve_attack_knockouts(False, source='Stinging Scales')
            return
        if effect == 'energy_plunder':
            if target is not None:
                raise RuleError('Energy Plunder moves all Darkness Energy to its user')
            donors = [(mon, mon.energy.count('darkness')) for mon in own.all_in_play() if mon is not pokemon]
            total = sum(count for _, count in donors)
            if not total:
                raise RuleError('No Darkness Energy on another Pokémon')
            for mon, count in donors:
                if count:
                    mon.energy[:] = [kind for kind in mon.energy if kind != 'darkness']
            pokemon.energy.extend(['darkness'] * total)
            pokemon.ability_used_turn = self.turn
            self.log.append(f'P{i} Energy Plunder: moves {total} Darkness Energy to {pokemon.card.name}')
            self._refresh_soothing_wind(i)
        elif effect == 'dragon_blessing':
            if (not any(pokemon is m for m in own.bench) or not own.active
                    or not own.active.card.has_type('dragon')
                    or (target is not None and target is not own.active)):
                raise RuleError("Dragon's Blessing needs a Benched user and your Active Dragon Pokémon")
            if energy is None:
                kinds = [kind for kind, count in own.energy_discard.items() if count > 0]
                if kinds:
                    ready = Counter(own.active.energy)
                    def need(kind):
                        return max(((atk.damage + (140 if atk.effect in ('draco_meteor','draconic_meteor') else 0))
                                    for atk in own.active.available_attacks if atk.cost.count(kind) > ready[kind]), default=0)
                    energy = max(sorted(kinds), key=need)
            if energy is None or own.energy_discard[energy] <= 0:
                raise RuleError("Dragon's Blessing needs that Energy in your discard")
            pokemon.ability_used_turn = self.turn
            own.energy_discard[energy] -= 1
            own.active.energy.append(energy)  # discard recovery, not Zone attachment
            self._refresh_soothing_wind(i)
            self.log.append(f"P{i} Dragon's Blessing: recovers 1 {energy} Energy to {own.active.card.name}")
        elif effect == 'broken_space_bellow':
            if target is not None and target is not pokemon:
                raise RuleError('Broken-Space Bellow only attaches to its user')
            pokemon.ability_used_turn = self.turn
            self._zone_attach(i, pokemon, 'psychic', 'Broken-Space Bellow')
            self.end_turn()
        elif effect == 'reckless_shearing':
            if not own.deck or not isinstance(target, Card) or not any(target is c for c in own.hand):
                raise RuleError('Reckless Shearing requires an own hand card and a nonempty deck')
            own.hand.pop(next(i for i, card in enumerate(own.hand) if card is target))
            if target.kind == 'pokemon':
                own.discarded_pokemon.append(target)
            elif target.kind == 'tool':
                own.discarded_tools.append(target)
            pokemon.ability_used_turn = self.turn
            self.draw(i, 1)
            self.log.append(f'P{i} Reckless Shearing: discards {target.name}; draws 1')
        elif effect == 'wash_out':
            # The printed ability is repeatable, not once per turn. The target
            # is the own Benched Water Pokémon donating ONE Water Energy.
            if (not own.active or not own.active.card.has_type('water') or target not in own.bench
                    or not target.card.has_type('water') or 'water' not in target.energy):
                raise RuleError('Wash Out needs Benched Water donor and Active Water recipient')
            target.energy.remove('water')
            own.active.energy.append('water')  # transfer, NOT an attachment from Energy Zone
            self._refresh_soothing_wind(i)
            self.log.append(f'P{i} Wash Out: Water Energy {target.card.name} -> {own.active.card.name}')
        elif effect == 'honey_gather':
            if target is not None or len(own.hand) >= 10:
                raise RuleError('Honey Gather requires a free slot in your hand')
            own.hand.append(Card('rental-sweet-honey','Sweet Honey','item',effect='sweet_honey',tags=('rental',)))
            pokemon.ability_used_turn = self.turn
            self.log.append(f'P{i} Honey Gather: creates a Sweet Honey rental Item')
        elif effect == 'sunny_heal':
            if not own.active or own.active.damage == 0 or (target is not None and target is not own.active):
                raise RuleError('Sunny Heal requires your damaged Active Pokémon')
            healed = min(30, own.active.damage)
            own.active.damage -= healed
            pokemon.ability_used_turn = self.turn
            self.log.append(f'P{i} Sunny Heal: heals {healed} from {own.active.card.name}')
        elif effect == 'rising_road':
            if not own.active or not any(mon is pokemon for mon in own.bench):
                raise RuleError('Rising Road requires a benched Solgaleo ex and an Active Pokémon')
            if target is not None and target is not own.active:
                raise RuleError('Rising Road can only replace your Active Pokémon')
            old = own.active
            old.clear_active_effects()
            own.bench.remove(pokemon)
            self._move_to_active(own, pokemon)
            own.bench.append(old)
            pokemon.ability_used_turn = self.turn
            self.log.append(f'P{i} Rising Road: {old.card.name} -> {pokemon.card.name}')
        elif effect == 'shifting_stream':
            if not own.active or not own.active.card.has_type('water'):
                raise RuleError('Shifting Stream requires an Active Water Pokémon')
            slot = next((idx for idx, mon in enumerate(own.bench) if mon is target), None)
            if slot is None:
                raise RuleError('Shifting Stream requires a target on your Bench')
            old = own.active
            old.clear_active_effects()
            self._move_to_active(own, own.bench.pop(slot))
            own.bench.append(old)
            pokemon.ability_used_turn = self.turn
            self.log.append(f'P{i} Shifting Stream: {old.card.name} -> {target.card.name}')
        elif effect == 'dark_chase':
            if pokemon is not own.active or not other.active:
                raise RuleError('Dark Chase requires your Active Umbreon ex')
            candidates = [(idx, mon) for idx, mon in enumerate(other.bench) if mon.damage > 0]
            if target is None and candidates:
                target = min((mon for _, mon in candidates), key=lambda mon: mon.max_hp - mon.damage)
            slot = next((idx for idx, mon in candidates if mon is target), None)
            if slot is None:
                raise RuleError('Dark Chase requires a damaged opposing Benched Pokémon')
            old = other.active
            old.clear_active_effects()
            self._move_to_active(other, other.bench.pop(slot))
            other.bench.append(old)
            pokemon.ability_used_turn = self.turn
            self.log.append(f'P{i} Dark Chase: {old.card.name} -> {target.card.name}')
        elif effect == 'watch_over':
            if not own.active or (target is not None and target is not own.active) or own.active.damage <= 0:
                raise RuleError('Watch Over requires a damaged own Active Pokémon')
            healed = min(20, own.active.damage)
            own.active.damage -= healed
            pokemon.ability_used_turn = self.turn
            self.log.append(f'P{i} Watch Over: heals {healed} damage from {own.active.card.name}')
        elif effect == 'water_shuriken':
            if target is None:
                target = other.active
            if target not in other.all_in_play():
                raise RuleError('Water Shuriken target not in play')
            pokemon.ability_used_turn = self.turn
            self._damage_target(1-i, target, 20, i, source='Greninja — Water Shuriken', ability_damage=True)
        elif effect == 'volt_charge':
            if 'lightning' not in own.energy_types:
                raise RuleError('Volt Charge requires Lightning Energy Zone')
            pokemon.ability_used_turn = self.turn
            self._zone_attach(i, pokemon, 'lightning', 'Magneton — Volt Charge')
        elif effect == 'aqua_charge':
            if 'water' not in own.energy_types or (target is not None and target is not pokemon):
                raise RuleError('Aqua Charge requires a Water Energy Zone and attaches only to its user')
            pokemon.ability_used_turn = self.turn
            self._zone_attach(i, pokemon, 'water', 'Aqua Charge')
        elif effect == 'electrocreation':
            if ('lightning' not in own.energy_types or not own.active
                    or not own.active.card.has_type('lightning')):
                raise RuleError('Electrocreation requires Active Lightning Pokémon and Lightning Energy Zone')
            if target is not None and target is not own.active:
                raise RuleError('Electrocreation only targets your Active Pokémon')
            pokemon.ability_used_turn = self.turn
            self._zone_attach(i, own.active, 'lightning', 'Electrocreation')
        elif effect == 'ice_maker':
            if ('water' not in own.energy_types or not own.active
                    or not own.active.card.has_type('water')):
                raise RuleError('Ice Maker requires Active Water Pokémon and Water Energy Zone')
            pokemon.ability_used_turn = self.turn
            self._zone_attach(i, own.active, 'water', 'Baxcalibur — Ice Maker')
        elif effect == 'roar_in_unison':
            if 'darkness' not in own.energy_types:
                raise RuleError('Roar in Unison requires Darkness Energy Zone')
            pokemon.ability_used_turn = self.turn
            self._zone_attach(i, pokemon, 'darkness', 'Hydreigon — Roar in Unison')
            self._zone_attach(i, pokemon, 'darkness', 'Hydreigon — Roar in Unison')
            self._damage_target(i, pokemon, 30, 1-i, source='Hydreigon — Roar in Unison recoil')
        else:
            raise RuleError('No activatable ability handler for this Pokémon')

    def play_c2_actions(self):
        owner = self.players[self.current]
        for mon in owner.all_in_play():
            if mon.ability_used_turn == self.turn:
                continue
            if ((mon.ability == 'mach_draw' and owner.deck and len(owner.hand) < 10)
                    or mon.ability == 'stinging_scales'):
                self.use_ability(mon)
                if self.finished:
                    return
        for c in list(owner.playable_hand()):
            if c.kind == 'supporter' and owner.supporter_used:
                continue
            if c.effect == 'silver_feather' and not owner.item_locked and owner.active.card.name == 'Lugia ex' and owner.energy_discard['water']:
                self.play_trainer(c)
            elif c.effect == 'canari' and len(owner.hand) < 10:
                self.play_trainer(c)
            elif c.effect == 'grimsley' and owner.active.card.name in ('Liepard','Bisharp'):
                self.play_trainer(c)
            elif c.effect == 'young_expeditioner' and owner.active.card.stage == 0:
                self.play_trainer(c)
            elif c.effect == 'giant_bomb' and not owner.active.tool and not self.tools_locked():
                self.equip_tool(c, owner.active)
            elif (c.effect == 'sunken_temple' and not owner.stadium_used and owner.bench
                  and (not self.stadium or self.stadium.name != c.name)):
                self.play_stadium(c)

    def try_equip(self, tool, target):
        if not self.tools_locked():
            self.equip_tool(tool, target)

    def tools_locked(self):
        return any(mon.ability == 'seal_in_clay' for player in self.players for mon in player.all_in_play())

    def equip_tool(self, tool: Card, target: InPlay):
        i = self.current
        self._require_action(i)
        p = self.players[i]
        if (self.tools_locked() or p.trainer_locked or tool not in p.hand or tool.kind != 'tool' or
                target not in p.all_in_play() or target.tool is not None):
            raise RuleError('Illegal Pokémon Tool attachment')
        if tool.effect not in ('giant_bomb', 'lucky_egg', 'deceptive_needle', 'dark_pendant',
                               'giant_cape', 'eviolite', 'inflatable_boat', 'small_balloon', 'light_ball', 'heavy_helmet', 'elegant_cape', 'rocky_helmet', 'metal_core_barrier', 'leaf_cape', 'memory_light', 'ancient_booster_capsule', 'steel_apron', 'leftovers', 'protective_poncho', 'lum_berry', 'sitrus_berry', 'electrical_cord', 'beastite', 'future_booster_energy_capsule',
                               'poison_barb', 'rescue_scarf', 'big_air_balloon', 'clear_veil', 'lucky_mittens'):
            raise UnsupportedEffect('Pokémon Tool effect has no handler')
        p.hand.remove(tool)
        target.tool = tool
        self.log.append(f'P{i} attaches {tool.name} to {target.card.name}')
        if tool.effect == 'steel_apron':
            self._refresh_soothing_wind(i)

    def _set_stadium(self, stadium: Card | None):
        self.stadium = stadium
        plains = bool(stadium and stadium.effect == 'starting_plains')
        for p in self.players:
            for mon in p.all_in_play():
                mon.starting_plains = plains
        # Removing a continuous +HP modifier may KO both players at once.
        if any(mon.damage >= mon.max_hp for p in self.players for mon in p.all_in_play()):
            self._resolve_attack_knockouts(from_attack=False)

    def _move_to_active(self, player: Player, incoming: InPlay):
        player.active = incoming
        incoming.entered_active_at = self.turn

    def play_stadium(self, card: Card):
        i = self.current
        self._require_action(i)
        p = self.players[i]
        if (p.trainer_locked or card.kind != 'stadium' or card not in p.hand or p.stadium_used
                or (self.stadium and self.stadium.name == card.name)
                or card.effect not in ('sunken_temple', 'training_area', 'bounded_field', 'rainbow_cave', 'hiking_trail', 'soothing_shore', 'arena_of_antiquity',
                                       'peculiar_plaza', 'starting_plains', 'fragrant_forest', 'mesagoza', 'kids_room',
                                       'abandoned_station', 'arcade', 'area_zero')):
            raise RuleError('Illegal Stadium card play')
        previous = self.stadium
        p.hand.remove(card)
        p.stadium_used = True
        self.log.append(f'P{i} stadium: {card.name}' + (f' (replaces {previous.name})' if previous else ''))
        self._set_stadium(card)

    def use_stadium(self, *, selected_card: Card | None = None):
        """Use each supported active Stadium effect at most once per player's turn."""
        i = self.current
        self._require_action(i)
        p = self.players[i]
        if self.stadium and self.stadium.effect in ('abandoned_station', 'arcade', 'area_zero'):
            effect, name = self.stadium.effect, self.stadium.name
            if effect in p.draw_stadiums_used:
                raise RuleError(f'{name} already used this turn')
            if effect == 'area_zero':
                slot = next((j for j, c in enumerate(p.hand)
                             if c is selected_card and c.kind == 'pokemon' and c.stage == 0), None)
                if slot is None:
                    raise RuleError('Area Zero needs a chosen Basic Pokémon from your own hand')
                outgoing = p.hand.pop(slot)
                p.deck.append(outgoing)
                self.rng.shuffle(p.deck)
                self.draw(i)
                p.draw_stadiums_used.add(effect)
                self.log.append(f'P{i} Area Zero: shuffles {outgoing.name} into the deck and draws 1')
                return
            limit = 10 if effect == 'abandoned_station' else 7
            if selected_card is not None or not p.deck or len(p.hand) >= limit:
                raise RuleError(f'{name} needs cards in deck and room to draw, with no chosen hand card')
            p.draw_stadiums_used.add(effect)
            flips = 1 if effect == 'abandoned_station' else 3
            heads = sum(self._effect_coin(i, name) for _ in range(flips))
            before = len(p.hand)
            if heads == flips:
                self.draw(i, 1 if effect == 'abandoned_station' else limit - before)
            self.log.append(f'P{i} {name}: {heads}/{flips} heads; draws {len(p.hand)-before}')
            return
        if self.stadium and self.stadium.effect == 'kids_room':
            if p.kids_room_used or not 1 <= len(p.hand) <= 10:
                raise RuleError("Kid's Room requires one unused action and a card in hand")
            slot = next((j for j, card in enumerate(p.hand) if card is selected_card), None)
            if slot is None:
                raise RuleError("Kid's Room requires a chosen card from your hand")
            tools = [j for j, card in enumerate(p.deck) if card.kind == 'tool']
            if not tools:
                raise RuleError("Kid's Room requires a Pokémon Tool in your deck")
            deck_slot = self.rng.choice(tools)
            outgoing, incoming = p.hand[slot], p.deck[deck_slot]
            p.hand[slot], p.deck[deck_slot] = incoming, outgoing
            # Same random exchange convention as Pokémon Communication:
            # pick from the original deck only, then hide the returned card.
            self.rng.shuffle(p.deck)
            p.kids_room_used = True
            self.log.append(f"P{i} Kid's Room: swaps {outgoing.name} for {incoming.name}")
            return
        if selected_card is not None:
            raise RuleError('This stadium does not select a card in hand')
        if self.stadium and self.stadium.effect == 'mesagoza':
            if p.mesagoza_used or not p.deck or len(p.hand) >= 10:
                raise RuleError('Mesagoza unavailable this turn')
            p.mesagoza_used = True
            heads = self._effect_coin(i, 'Mesagoza')
            self.log.append(f'P{i} Mesagoza: {"heads" if heads else "tails"}')
            if heads:
                matches = [idx for idx, card in enumerate(p.deck) if card.kind == 'pokemon']
                if matches:
                    p.hand.append(p.deck.pop(self.rng.choice(matches)))
                    self.log.append(f'P{i} Mesagoza: finds {p.hand[-1].name}')
            return
        if self.stadium and self.stadium.effect == 'fragrant_forest':
            if p.fragrant_forest_used or len(p.hand) >= 10:
                raise RuleError('Fragrant Forest already used or hand is full')
            eligible = [j for j, c in enumerate(p.deck)
                        if c.kind == 'pokemon' and c.stage == 0 and c.has_type('grass')]
            p.fragrant_forest_used = True
            if eligible:
                card = p.deck.pop(self.rng.choice(eligible))
                p.hand.append(card)
                self.log.append(f'P{i} Fragrant Forest: puts {card.name} in hand')
            else:
                self.log.append(f'P{i} Fragrant Forest: no Grass Basic in deck')
            return
        if (not self.stadium or self.stadium.effect != 'rainbow_cave' or p.stadium_action_used
                or p.energy_used or not p.zone_energy):
            raise RuleError('Rainbow Cave requires unspent Energy and one use per turn')
        before = p.zone_energy
        p.stadium_action_used = True
        p.energy_discard[before] += 1
        self._advance_zone(p)
        self.log.append(f'P{i} Rainbow Cave: replaces {before} with {p.zone_energy}; next {p.zone_next}')

    @staticmethod
    def rika_candidates(player: Player) -> list[InPlay]:
        return [mon for mon in player.all_in_play()
                if mon.card.name in ('Whiscash', 'Paldean Clodsire')]

    @staticmethod
    def sada_allocations(player: Player) -> tuple[tuple[str, InPlay], ...]:
        # Greedy placement uses the available distinct discarded Energy types.
        ancient = [m for m in player.all_in_play() if 'ancient' in m.card.tags]
        if not ancient:
            return ()
        current = [Counter(m.energy) for m in ancient]
        options = {kind for kind, amount in player.energy_discard.items() if amount > 0}
        result = []
        while options and len(result) < 3:
            def value(kind, index):
                mon = ancient[index]
                pool = current[index]
                fills_type = max((a.damage for a in mon.card.attacks
                                  if Counter(a.cost)[kind] > pool[kind]), default=0)
                needs_any = max((a.damage for a in mon.card.attacks
                                 if len(a.cost) > pool.total()), default=0)
                return fills_type, needs_any, mon is player.active, -pool.total(), -index, kind
            kind, index = max(((kind, j) for kind in options for j in range(len(ancient))),
                              key=lambda pair: value(*pair))
            current[index][kind] += 1
            result.append((kind, ancient[index]))
            options.remove(kind)
        return tuple(result)

    @staticmethod
    def targeted_search_matches(effect: str, candidate: Card) -> bool:
        if effect == 'poke_mart_guy':
            return candidate.kind == 'item' and candidate.name in ('Super Potion', 'Max Repel', 'Full Heal')
        if effect == 'cabbie_stadium_search':
            return candidate.kind == 'stadium'
        if effect == 'juliana_stage2_search':
            return candidate.kind == 'pokemon' and candidate.stage == 2
        return False

    def targeted_search_possible(self, card: Card) -> bool:
        """Expose only legal availability, not the identities or order of targets."""
        p = self.players[self.current]
        return any(self.targeted_search_matches(card.effect, candidate) for candidate in p.deck)

    def max_repel_replacement(self, owner: Player, attacker: InPlay | None) -> InPlay:
        """Default defending policy for choosing a forced replacement."""
        def value(mon: InPlay):
            options = self.available_attacks(mon, owner.all_in_play())
            ready = [a.damage for a in options if mon.can_attack and self.can_pay_energy(mon, a, attacker)]
            return bool(ready), max(ready, default=0), len(mon.energy), mon.max_hp - mon.damage
        return max(owner.bench, key=value)

    def _take_back_pokemon(self, owner: int, pokemon: InPlay,
                           source: str, replacement: InPlay | None = None) -> list[Card]:
        """Remove one stack without KO, discard attachments, and promote if Active."""
        p = self.players[owner]
        if pokemon is p.active:
            if replacement is None:
                replacement = max(p.bench, key=lambda mon: (len(mon.energy), mon.max_hp-mon.damage))
            slot = next(idx for idx, mon in enumerate(p.bench) if mon is replacement)
            self._move_to_active(p, p.bench.pop(slot))
            self.log.append(f'P{owner} {source} promotes {replacement.card.name}')
        else:
            p.bench.remove(pokemon)
        p.energy_discard.update(pokemon.energy)
        self._discard_tool(owner, pokemon)
        return [*pokemon.pre_evolutions, pokemon.card.physical_card()]

    def discard_fossil(self, target: InPlay, *, replacement: InPlay | None = None):
        """Use a face-up Fossil's own discard effect, without a retreat or KO."""
        i = self.current
        self._require_action(i)
        p = self.players[i]
        if target.card.effect != 'fossil' or not any(target is mon for mon in p.all_in_play()):
            raise RuleError('Discard requires an own unevolved Fossil in play')
        if replacement is not None and (target is not p.active or not any(replacement is mon for mon in p.bench)):
            raise RuleError('Fossil replacement must be an own Benched Pokémon')
        self.log.append(f'P{i} Fossil discarded: {target.card.name}')
        if target is p.active and not p.bench:
            # Discard does not award a point, but a side with no in-play cards loses.
            p.active = None
            p.energy_discard.update(target.energy)
            self._discard_tool(i, target)
            p.discarded_items.append(target.card.physical_card())
            self.finished, self.winner = True, 1-i
            self.log.append(f'Fossil discarded: P{i} has no Pokémon remaining; result=P{1-i}')
            return
        p.discarded_items.extend(self._take_back_pokemon(i, target, 'Fossil discard', replacement))

    @staticmethod
    def _record_discarded_stack(owner: Player, stack: list[Card]):
        for card in stack:
            if card.effect == 'fossil':
                owner.discarded_items.append(card.physical_card())
            else:
                owner.discarded_pokemon.append(card)

    @staticmethod
    def return_supporter_targets(player: Player, effect: str) -> list[InPlay]:
        return [mon for mon in player.all_in_play()
                if (mon is not player.active or player.bench)
                and len(player.hand) + len(mon.pre_evolutions) <= 10
                and ((effect == 'koga' and mon is player.active and mon.card.name in ('Muk', 'Weezing'))
                     or (effect == 'ilima' and mon.card.has_type('colorless') and mon.damage > 0)
                     or (effect == 'parasol_lady' and mon.card.has_type('water') and not mon.card.is_ex))]

    @staticmethod
    def acerola_targets(player: Player) -> list[InPlay]:
        return [mon for mon in player.all_in_play() if mon.damage > 0
                and mon.card.name in ('Palossand', 'Mimikyu')]

    @staticmethod
    def gladion_matches(card: Card) -> bool:
        return card.kind == 'pokemon' and card.name in ('Type: Null', 'Silvally')

    @staticmethod
    def fishing_net_matches(card: Card) -> bool:
        return card.kind == 'pokemon' and card.stage == 0 and card.has_type('water')

    @staticmethod
    def nasty_notice_defender_discards(defender: Player, count: int) -> tuple[int, ...]:
        """Choose from the defender's perspective using only their visible resources."""
        board = defender.all_in_play()
        copies = Counter(c.name for c in defender.hand)
        def keep(choice: Card) -> int:
            if choice.kind == 'pokemon' and choice.stage == 0:
                return 9 if len(defender.bench) < 3 else 3
            if choice.kind == 'pokemon':
                return 10 if any(mon.card.name.casefold() == choice.evolves_from.casefold()
                                 for mon in board) else 2
            if choice.effect == 'research':
                return 8 if defender.deck else 0
            if choice.kind == 'tool':
                return 5 if any(mon.tool is None for mon in board) else 1
            return 5
        def value(j: int):
            choice = defender.hand[j]
            return keep(choice) - min(3, copies[choice.name]-1), j
        chosen = []
        remaining = list(range(len(defender.hand)))
        for _ in range(count):
            j = min(remaining, key=value)
            chosen.append(j)
            remaining.remove(j)
            copies[defender.hand[j].name] -= 1
        return tuple(chosen)

    @staticmethod
    def has_puppy_pile(card: Card) -> bool:
        return card.kind == 'pokemon' and any(atk.effect == 'puppy_pile' for atk in card.attacks)

    @staticmethod
    def rocket_researcher_matches(card: Card) -> bool:
        return card.kind == 'pokemon' and 'team rocket' in card.name.casefold()

    @staticmethod
    def genome_converter_donors(player: Player) -> list[InPlay]:
        if not player.active or player.active.card.name != 'Mega Mewtwo Y ex':
            return []
        return [mon for mon in player.bench if mon.card.has_type('psychic') and 'psychic' in mon.energy]

    @staticmethod
    def thieving_machine_slots(foe: Player) -> list[int]:
        return [idx for idx, item in enumerate(foe.discarded_items)
                if item.kind == 'item' and item.effect != 'thieving_machine'
                and item.name.casefold().replace('’', "'") != "team rocket's thieving machine"]

    @staticmethod
    def top_reorder_count(player: Player, effect: str) -> int:
        kind = 'fighting' if effect == 'hiker' else 'psychic'
        return sum(mon.card.has_type(kind) for mon in player.all_in_play())

    @staticmethod
    def _rank_revealed_draw(card: Card, board: list[InPlay]) -> int:
        """Relative draw quality using only this revealed card and face-up board."""
        if card.effect in ('research', 'copycat', 'pokeball'):
            return 8
        if card.kind == 'pokemon':
            if card.stage == 0:
                return 6 if len(board) < 4 and not any(m.card.name == card.name for m in board) else 3
            if any(m.card.name.casefold() == card.evolves_from.casefold() for m in board):
                return 10
            return 1
        if card.effect == 'rare_candy' and any(m.card.stage == 0 for m in board):
            return 7
        return 4 if card.kind in ('item', 'supporter') else 2

    def play_trainer(self, card: Card, target: InPlay | None = None,
                     selected_card: Card | None = None, option: str | None = None, *,
                     choose_penny_effect: Callable[[Card], dict] | None = None, **choices):
        i = self.current
        self._require_action(i)
        player = self.players[i]
        if choose_penny_effect is not None and card.effect != 'penny':
            raise RuleError('Only Penny chooses how to execute a revealed Supporter')
        if card.effect == 'penny':
            if target is not None or selected_card is not None or option is not None or choices:
                raise RuleError('Choose Penny effect targets only after its random Supporter is revealed')
            return self._play_penny(card, choose_penny_effect)
        # A played Item can remove itself, return itself (Lucky Ice Pop), or
        # draw an indistinguishable second printing. Use a unique resolution
        # token so only the actually consumed card is recorded in discard.
        if card.kind != 'item' or card.effect == 'fossil' or card not in player.hand:
            return self._play_trainer_effect(card, target, selected_card, option, **choices)
        slot = next((j for j, item in enumerate(player.hand) if item is card), player.hand.index(card))
        physical = player.hand[slot]
        token = replace(physical, id=f'__resolving_item__:{physical.id}')
        player.hand[slot] = token
        committed = False
        try:
            result = self._play_trainer_effect(token, target, selected_card, option, **choices)
            committed = True
            return result
        finally:
            slot = next((j for j, item in enumerate(player.hand) if item is token), None)
            if slot is not None:
                player.hand[slot] = physical
            elif committed:
                player.discarded_items.append(physical)

    def _play_penny(self, penny: Card, choose_effect: Callable[[Card], dict] | None):
        i = self.current
        own, foe = self.players[i], self.players[1-i]
        if own.trainer_locked or own.supporter_used or penny.kind != 'supporter' or penny not in own.hand:
            raise RuleError('Illegal Penny')
        slots = [j for j, card in enumerate(foe.deck) if card.kind == 'supporter'
                 and card.effect != 'penny' and card.name.casefold() != 'penny']
        pos = next((j for j, c in enumerate(own.hand) if c is penny), own.hand.index(penny))
        if not slots:
            # No private legality oracle: the other deck may have no Supporters.
            own.hand.pop(pos)
            own.supporter_used = True
            self.log.append(f'P{i} Penny: no eligible Supporter in the opposing deck')
            self.log.append(f'P{i} plays Penny')
            return None
        revealed = foe.deck.pop(self.rng.choice(slots))
        foe.deck.append(revealed)
        self.rng.shuffle(foe.deck)
        self.log.append(f'P{i} Penny: copies {revealed.name}')
        token = replace(revealed, id=f'__penny__:{revealed.id}')
        own.hand[pos] = token
        first_effect_event = len(self.log)
        supplied = {}
        try:
            supplied = choose_effect(revealed) if choose_effect is not None else {}
            return self._play_trainer_effect(token, **supplied)
        except UnsupportedEffect:
            # Matchup selection must reject unsupported opposing cards; never
            # silently approximate one with a different eligible Supporter.
            raise
        except RuleError as error:
            if supplied or not any(c is token for c in own.hand):
                raise  # An invalid explicit choice or mid-resolution bug is not a fizzle.
            self.log.append(f'P{i} Penny: {revealed.name} has no applicable effect ({error})')
            return None
        finally:
            slot = next((j for j, c in enumerate(own.hand) if c is token), None)
            if slot is not None:
                own.hand.pop(slot)
            else:
                # Do not report a fictitious second Supporter play in replays.
                event = f'P{i} plays {revealed.name}'
                for idx in range(len(self.log)-1, first_effect_event-1, -1):
                    if self.log[idx] == event:
                        self.log.pop(idx)
                        break
            own.supporter_used = True
            self.log.append(f'P{i} plays Penny')

    def _play_trainer_effect(self, card: Card, target: InPlay | None = None,
                     selected_card: Card | None = None, option: str | None = None, *,
                     energy_allocations: tuple[tuple[str, InPlay], ...] | None = None,
                     choose_revealed_supporter: Callable[[tuple[Card, ...]], Card] | None = None,
                     choose_rocket_basics: Callable[[tuple[Card, ...], int], tuple[int, ...]] | None = None,
                     replacement: InPlay | None = None,
                     defender_discard: Callable[[tuple[Card, ...], int], tuple[int, ...]] | None = None,
                     choose_rotom_shuffle: Callable[[Card], bool] | None = None,
                     maintenance_cards: tuple[Card, Card] | None = None,
                     reorder_top: Callable[[tuple[Card, ...]], tuple[int, ...]] | None = None):
        i = self.current
        self._require_action(i)
        p, opp = self.players[i], self.players[1-i]
        if reorder_top is not None and card.effect not in ('hiker', 'morty'):
            raise RuleError('Private top-deck reordering requires Hiker or Morty')
        if choose_rotom_shuffle is not None and card.effect != 'rotom_dex':
            raise RuleError('Private top-card decision requires Rotom Dex')
        if p.trainer_locked:
            raise RuleError('Trainer cards locked by Labyrinth of Shadows')
        if card not in p.hand or card.kind not in ('supporter', 'item'):
            raise RuleError('Illegal trainer')
        if p.item_locked and card.kind == 'item':
            raise RuleError('Item cards locked by Jingly Noise')
        if p.supporter_used and card.kind == 'supporter':
            raise RuleError('Supporter already used')
        if energy_allocations is not None and card.effect != 'professor_sada':
            raise RuleError('Explicit Energy distribution requires Professor Sada')
        if choose_revealed_supporter is not None and card.effect != 'silver':
            raise RuleError('Revealed Supporter selection requires Silver')
        if choose_rocket_basics is not None and card.effect != 'team_rockets_boss':
            raise RuleError("Bench selection from the opposing hand requires Team Rocket's Boss")
        if replacement is not None and card.effect not in ('budding_expeditioner', 'koga', 'ilima', 'parasol_lady'):
            raise RuleError('Explicit promotion requires a Pokémon-return Supporter')
        if defender_discard is not None and card.effect != 'nasty_notice':
            raise RuleError('Defending discard choice requires Nasty Notice')
        if card.effect in ('lusamine', 'volkner', 'lt_surge', 'wallace') and (
                selected_card is not None or option is not None):
            raise RuleError(f'{card.name} does not allow choosing a card or Energy')
        from remaining_supporters import EFFECTS, play_remaining
        if card.effect in EFFECTS:
            return play_remaining(self, card, target, selected_card, option, RuleError)
        if card.effect in ('looker', 'hiker', 'morty', 'elesa', 'thieving_machine') and (
                target is not None or selected_card is not None or option is not None):
            raise RuleError(f'{card.name} does not take a target or card selection')
        if card.effect in ('hiker', 'morty'):
            recipient = p if card.effect == 'hiker' else opp
            count = min(self.top_reorder_count(p, card.effect), len(recipient.deck))
            if not count:
                raise RuleError(f'{card.name} requires at least one qualifying Pokémon and a nonempty deck')
            p.hand.remove(card)
            p.supporter_used = True
            viewed = tuple(reversed(recipient.deck[-count:]))
            order = (tuple(reorder_top(viewed)) if reorder_top is not None else
                     tuple(sorted(range(count), key=lambda j: self._rank_revealed_draw(
                         viewed[j], recipient.all_in_play()), reverse=card.effect == 'hiker')))
            if any(type(slot) is not int for slot in order) or sorted(order) != list(range(count)):
                raise RuleError('Use each revealed position exactly once in the new top-deck order')
            recipient.deck[-count:] = [viewed[j] for j in reversed(order)]
            self.log.append(f'P{i} {card.name}: reorders {count} top card(s) of P{(i if recipient is p else 1-i)} deck')
            self.log.append(f'P{i} plays {card.name}')
            return viewed
        elif card.effect == 'looker':
            p.hand.remove(card)
            p.supporter_used = True
            p.looker_used = True
            # A sorted multiset reveals names/counts, not their positions.
            revealed = tuple(sorted((c for c in opp.deck if c.kind == 'supporter'),
                                    key=lambda c: (c.name, c.id)))
            self.log.append(f'P{i} Looker: P{1-i} reveals {len(revealed)} Supporter(s): ' +
                            (', '.join(c.name for c in revealed) or 'none'))
            self.log.append(f'P{i} plays {card.name}')
            return revealed
        elif card.effect == 'elesa':
            attached = [(owner, mon, mon.tool) for owner, pl in enumerate(self.players)
                        for mon in pl.all_in_play() if mon.tool is not None]
            if not attached:
                raise RuleError('Elesa needs at least one Pokémon Tool attached')
            p.hand.remove(card)
            for owner, mon, tool in attached:
                mon.tool = None
                player = self.players[owner]
                if len(player.hand) < 10:
                    player.hand.append(tool)
                    self.log.append(f'P{i} Elesa: returns {tool.name} from P{owner} {mon.card.name} to hand')
                else:
                    player.discarded_tools.append(tool)
                    self.log.append(f'P{i} Elesa: discards {tool.name} from P{owner} {mon.card.name} (hand full)')
            # Resolve all HP changes as one simultaneous non-attack group.
            if any(mon.damage >= mon.max_hp for player in self.players for mon in player.all_in_play()):
                self._resolve_attack_knockouts(from_attack=False, source='Elesa')
        elif card.effect == 'thieving_machine':
            slots = self.thieving_machine_slots(opp)
            if not slots:
                raise RuleError("Team Rocket's Thieving Machine needs an eligible opposing discarded Item")
            p.hand.remove(card)
            taken = opp.discarded_items.pop(self.rng.choice(slots))
            p.hand.append(taken)
            self.log.append(f"P{i} Team Rocket's Thieving Machine: takes {taken.name} from P{1-i} discard to hand")
        elif card.effect == 'fossil':
            if (len(p.bench) >= 3 or target is not None or selected_card is not None or option is not None):
                raise RuleError('A Fossil needs an open own Bench slot')
            p.hand.remove(card)
            p.bench.append(InPlay(replace(card, kind='pokemon'), entered_at=self.turn,
                                  starting_plains=bool(self.stadium and self.stadium.effect == 'starting_plains')))
            self.log.append(f'P{i} Fossil played: {card.name}')
            self._refresh_soothing_wind(i)
        elif card.effect == 'genome_converter_y':
            donors = self.genome_converter_donors(p)
            if target is None:
                target = max(donors, key=lambda m: m.energy.count('psychic'), default=None)
            if (selected_card is not None or option is not None
                    or not any(target is mon for mon in donors)):
                raise RuleError('Genome Converter Y needs one own Benched Psychic donor and Mega Mewtwo Y ex Active')
            amount = target.energy.count('psychic')
            p.hand.remove(card)
            target.energy[:] = [kind for kind in target.energy if kind != 'psychic']
            p.active.energy.extend(['psychic'] * amount)
            self._refresh_soothing_wind(i)
            self.log.append(f'P{i} Genome Converter Y: moves {amount} Psychic Energy from {target.card.name} to Mega Mewtwo Y ex')
        elif card.effect in ('lusamine', 'volkner'):
            eligible = self.recovery_supporter_targets(card.effect, p, opp)
            if target is None:
                target = eligible[0] if eligible else None
            if not any(target is mon for mon in eligible):
                raise RuleError(f'{card.name} requires an eligible own Pokémon and Energy in discard')
            if card.effect == 'lusamine':
                pool = sorted(p.energy_discard.elements())
                energies = self.rng.sample(pool, min(2, len(pool)))
            else:
                energies = ['lightning'] * min(2, p.energy_discard['lightning'])
            p.hand.remove(card)
            for kind in energies:
                p.energy_discard[kind] -= 1
                target.energy.append(kind)
            self._refresh_soothing_wind(i)
            self.log.append(f'P{i} {card.name}: recovers {len(energies)} Energy from discard to {target.card.name}: {", ".join(energies)}')
        elif card.effect == 'lt_surge':
            amount = self.surge_energy_count(p)
            if not amount or (target is not None and target is not p.active):
                raise RuleError('Lt. Surge needs an eligible own Active and Benched Lightning Energy')
            p.hand.remove(card)
            for mon in p.bench:
                mon.energy[:] = [kind for kind in mon.energy if kind != 'lightning']
            p.active.energy.extend(['lightning'] * amount)
            self._refresh_soothing_wind(i)
            self.log.append(f'P{i} Lt. Surge: moves {amount} Lightning Energy from Bench to {p.active.card.name}')
        elif card.effect == 'wallace':
            eligible = self.wallace_targets(i)
            if target is None:
                target = max(eligible, key=lambda m: (m is p.active, len(m.energy), m.damage), default=None)
            if not any(target is mon for mon in eligible):
                raise RuleError('Wallace needs an own Water Pokémon with at most 50 max HP and a Water evolution in deck')
            p.hand.remove(card)
            # Card-effect evolution, not a regular evolution from hand.
            self._evolve_from_deck(i, target, self._deck_evolution_candidates(p, target, 'water'), 'Wallace')
        elif card.effect == 'professor_sada':
            proposed = (self.sada_allocations(p) if energy_allocations is None else energy_allocations)
            places = [mon for mon in p.all_in_play() if 'ancient' in mon.card.tags]
            allowed = {kind for kind, amount in p.energy_discard.items() if amount > 0}
            types = {kind for kind, _ in proposed}
            if (not proposed or len(proposed) != min(len(allowed), 3) or
                    len(types) != len(proposed) or not types <= allowed or
                    any(all(mon is not possible for possible in places) for _, mon in proposed)):
                raise RuleError('Professor Sada requires distinct discarded Energy and own Ancient targets')
            p.hand.remove(card)
            for kind, mon in proposed:
                p.energy_discard[kind] -= 1
                self._zone_attach(i, mon, kind, 'Professor Sada')
                if self.finished:
                    break
        elif card.effect == 'poke_mart_guy':
            if target is not None or selected_card is not None or option is not None:
                raise RuleError('Poké Mart Guy searches random named Items; no card is chosen')
            eligible = [j for j, candidate in enumerate(p.deck)
                        if self.targeted_search_matches(card.effect, candidate)]
            if not eligible:
                raise RuleError('Poké Mart Guy needs Super Potion, Max Repel or Full Heal in deck')
            p.hand.remove(card)
            slots = self.rng.sample(eligible, min(2, len(eligible), 10-len(p.hand)))
            found = [p.deck[j] for j in slots]
            for j in sorted(slots, reverse=True):
                p.deck.pop(j)
            p.hand.extend(found)
            self.log.append(f'P{i} Poké Mart Guy: finds {len(found)} named Item(s): ' +
                            ', '.join(chosen.name for chosen in found))
        elif card.effect in ('order_pad', 'arven'):
            expected = 'item' if card.effect == 'order_pad' else 'supporter'
            if card.kind != expected or target is not None or selected_card is not None or option is not None:
                raise RuleError(f'{card.name} searches a random eligible card without a chosen target')
            p.hand.remove(card)
            heads = self._effect_coin(i, card.name)
            searched_kind = 'item' if heads else ('tool' if card.effect == 'arven' else None)
            outcome = 'heads' if heads else 'tails'
            options = [j for j, candidate in enumerate(p.deck) if candidate.kind == searched_kind]
            if options:
                found = p.deck.pop(self.rng.choice(options))
                p.hand.append(found)
                self.log.append(f'P{i} {card.name}: {outcome}; found {searched_kind} {found.name}')
            else:
                self.log.append(f'P{i} {card.name}: {outcome}; no card found')
        elif card.effect in ('goozooka', 'squirt_bottle', 'hitting_hammer', 'team_rocket_grunt'):
            active = opp.active
            expected = 'supporter' if card.effect == 'team_rocket_grunt' else 'item'
            if (card.kind != expected or active is None or target is not None
                    or selected_card is not None or option is not None):
                raise RuleError(f"{card.name} affects only your opponent's Active Pokémon")
            if card.effect == 'goozooka':
                p.hand.remove(card)
                active.goozooka_retreat_tax += 1
                self.log.append(f"P{i} Goo-zooka: {active.card.name} retreat cost +1 (total +{active.goozooka_retreat_tax})")
            else:
                if not active.energy or (card.effect == 'squirt_bottle' and 'fire' not in active.energy):
                    raise RuleError(f'{card.name}: no eligible Energy on the opposing Active')
                discarded = []
                if card.effect == 'squirt_bottle':
                    active.energy.remove('fire')
                    discarded.append('fire')
                elif card.effect == 'hitting_hammer':
                    flips = [self._effect_coin(i, card.name) for _ in range(2)]
                    self.log.append(f"P{i} Hitting Hammer: {sum(flips)}/2 heads")
                    if all(flips):
                        discarded.append(active.energy.pop(self.rng.randrange(len(active.energy))))
                else:
                    heads = 0
                    for _ in range(1024):
                        if not self._effect_coin(i, card.name):
                            break
                        heads += 1
                    else:
                        raise RuleError('Team Rocket Grunt coin sequence exceeded safety limit')
                    self.log.append(f'P{i} Team Rocket Grunt: {heads} heads before tails')
                    for _ in range(min(heads, len(active.energy))):
                        discarded.append(active.energy.pop(self.rng.randrange(len(active.energy))))
                p.hand.remove(card)
                opp.energy_discard.update(discarded)
                if discarded:
                    self.log.append(f"P{i} {card.name}: discards {', '.join(discarded)} Energy from opposing Active {active.card.name}")
        elif card.effect in ('giovanni', 'red_supporter', 'barry', 'iris', 'drayden', *NAMED_DAMAGE_SUPPORTERS):
            if card.effect in ('barry', 'iris', 'drayden', *NAMED_DAMAGE_SUPPORTERS) and (card.kind != 'supporter' or
                    target is not None or selected_card is not None or option is not None):
                raise RuleError(f'{card.name} is a turn-wide Supporter with no target')
            p.hand.remove(card)
            p.active_damage_supporter = card.effect
        elif card.effect == 'gladion':
            if target is not None or selected_card is not None or option is not None:
                raise RuleError('Gladion does not allow choosing the card')
            if not p.deck:
                raise RuleError('Gladion requires cards in your deck')
            choices = [j for j, candidate in enumerate(p.deck) if self.gladion_matches(candidate)]
            p.hand.remove(card)
            if choices:
                found = p.deck.pop(self.rng.choice(choices))
                p.hand.append(found)
                self.log.append(f'P{i} Gladion: finds {found.name}')
            else:
                self.log.append(f'P{i} Gladion: no eligible Pokémon found')
        elif card.effect == 'rocket_researcher':
            if not p.deck or target is not None or selected_card is not None or option is not None:
                raise RuleError("Team Rocket's Researcher requires a deck and searches random Pokémon")
            p.hand.remove(card)
            for heads in range(1024):
                if not self._effect_coin(i, card.name):
                    break
            else:
                raise RuleError("Team Rocket's Researcher coin sequence exceeded safety limit")
            choices = [c for c in p.deck if self.rocket_researcher_matches(c)]
            found = []
            for _ in range(min(heads, len(choices), 10 - len(p.hand))):
                candidate = choices.pop(self.rng.randrange(len(choices)))
                p.deck.remove(candidate)
                p.hand.append(candidate)
                found.append(candidate.name)
            detail = f'; finds {", ".join(found)}' if found else '; no eligible card added'
            self.log.append(f"P{i} Team Rocket's Researcher: {heads} heads{detail}")
        elif card.effect == 'puppy_loving_girl':
            if not p.deck or target is not None or selected_card is not None or option is not None:
                raise RuleError('Puppy-Loving Girl requires a deck and looks at its top cards')
            p.hand.remove(card)
            looked = [p.deck.pop() for _ in range(min(4, len(p.deck)))]
            returned = []
            taken = 0
            for candidate in looked:
                if self.has_puppy_pile(candidate) and len(p.hand) < 10:
                    p.hand.append(candidate)
                    taken += 1
                else:
                    returned.append(candidate)
            if returned:
                p.deck.extend(returned)
                self.rng.shuffle(p.deck)
            self.log.append(f'P{i} Puppy-Loving Girl: takes {taken} Puppy Pile Pokémon from {len(looked)} viewed')
        elif card.effect in ('rotom_dex', 'pokedex'):
            is_rotom = card.effect == 'rotom_dex'
            if (not p.deck or target is not None or selected_card is not None
                    or option not in ((None,'keep','shuffle') if is_rotom else (None,))
                    or (choose_rotom_shuffle is not None and option is not None)):
                raise RuleError(f'{card.name} requires its own deck and no card selection')
            p.hand.remove(card)
            looked = tuple(reversed(p.deck[-(1 if is_rotom else 3):]))
            if is_rotom:
                shuffle = choose_rotom_shuffle(looked[0]) if choose_rotom_shuffle is not None else option == 'shuffle'
                if shuffle:
                    self.rng.shuffle(p.deck)
                self.log.append(f'P{i} Rotom Dex: looks at 1 top card; {"shuffles deck" if shuffle else "keeps order"}')
            else:
                self.log.append(f'P{i} Pokédex: looks at {len(looked)} top cards')
            self.log.append(f'P{i} plays {card.name}')
            return looked  # Intentional private result for the acting caller.
        elif card.effect == 'mythical_slab':
            if not p.deck or target is not None or selected_card is not None or option is not None:
                raise RuleError('Mythical Slab requires a top card and cannot choose a target')
            p.hand.remove(card)
            examined = p.deck.pop()
            if examined.kind == 'pokemon' and examined.has_type('psychic'):
                p.hand.append(examined)
                self.log.append(f'P{i} Mythical Slab: adds {examined.name} to hand')
            else:
                p.deck.insert(0, examined)
                self.log.append(f'P{i} Mythical Slab: moves non-Psychic card to bottom')
        elif card.effect == 'fishing_net':
            if target is not None or selected_card is not None or option is not None:
                raise RuleError('Fishing Net does not allow choosing the card')
            choices = [j for j, candidate in enumerate(p.discarded_pokemon)
                       if self.fishing_net_matches(candidate)]
            if not choices:
                raise RuleError('Fishing Net requires an own Basic Water Pokémon in discard')
            p.hand.remove(card)
            recovered = p.discarded_pokemon.pop(self.rng.choice(choices))
            p.hand.append(recovered)
            self.log.append(f'P{i} Fishing Net: recovers {recovered.name} from discard')
        elif card.effect == 'skyla':
            if not p.active or p.active.card.stage != 1 or not p.bench:
                raise RuleError('Skyla requires your Active Stage 1 Pokémon and an own Bench target')
            if target is None:
                target = max(p.bench, key=lambda mon: (len(mon.energy), mon.max_hp - mon.damage))
            slot = next((j for j, mon in enumerate(p.bench) if target is mon), None)
            if slot is None:
                raise RuleError('Skyla needs an own Benched Pokémon')
            p.hand.remove(card)
            old = p.active
            old.clear_active_effects()
            self._move_to_active(p, p.bench.pop(slot))
            p.bench.append(old)
            self.log.append(f'P{i} Skyla: switches {old.card.name} into {target.card.name}')
        elif card.effect == 'sweet_honey':
            choices = [mon for mon in p.all_in_play() if mon.damage > 0]
            if target is None:
                target = max(choices, key=lambda mon: (mon is p.active, mon.damage), default=None)
            if not any(target is mon for mon in choices):
                raise RuleError('Sweet Honey requires your damaged Pokémon')
            p.hand.remove(card)
            heads = 0
            while self._effect_coin(i, card.name):
                heads += 1
            heal = min(heads*20, target.damage)
            target.damage -= heal
            self.log.append(f'P{i} Sweet Honey: heals {heal} from {target.card.name} ({heads} heads)')
        elif card.effect == 'will':
            p.hand.remove(card)
            p.will_pending = True
        elif card.effect == 'celestic_town_elder':
            eligible = [j for j, c in enumerate(p.discarded_pokemon)
                        if c.kind == 'pokemon' and c.stage == 0]
            if not eligible:
                raise RuleError('Celestic Town Elder needs a Basic Pokémon in discard')
            p.hand.remove(card)
            recovered = p.discarded_pokemon.pop(self.rng.choice(eligible))
            p.hand.append(recovered)
            self.log.append(f'P{i} Celestic Town Elder: recovers {recovered.name} from discard')
        elif card.effect == 'korrina':
            p.hand.remove(card)
            p.korrina_boost = True
        elif card.effect == 'clemonts_backpack':
            p.hand.remove(card)
            p.clemont_damage_bonus += 20
            self.log.append(f"P{i} Clemont's Backpack: Magneton/Heliolisk +{p.clemont_damage_bonus} attack damage this turn")
        elif card.effect == 'electric_generator':
            candidates = [mon for mon in p.bench if mon.card.has_type('lightning')]
            if target is None and candidates:
                target = candidates[0]
            if not any(target is mon for mon in candidates):
                raise RuleError('Electric Generator requires an own Benched Lightning Pokémon')
            p.hand.remove(card)
            heads = self._effect_coin(i, 'Electric Generator')
            self.log.append(f'P{i} Electric Generator: {"heads" if heads else "tails"}')
            if heads:
                self._zone_attach(i, target, 'lightning', 'Electric Generator')
        elif card.effect in ('dawn_move_energy', 'elemental_switch'):
            elemental = card.effect == 'elemental_switch'
            types = {'fire', 'water', 'lightning'} if elemental else set(ENERGY_CODES.values())
            if target is None and elemental:
                target = next((m for m in p.bench if any(e in types for e in m.energy)), None)
            if p.active is None or not any(target is mon for mon in p.bench):
                raise RuleError(f'{card.name} requires an own Benched Pokémon with eligible Energy')
            choices = [e for e in target.energy if e in types]
            energy = option if option is not None else (choices[0] if choices else None)
            if energy not in choices:
                raise RuleError(f'{card.name} requires an eligible Energy attached to its target')
            target.energy.remove(energy)
            p.active.energy.append(energy)
            self._refresh_soothing_wind(i)
            p.hand.remove(card)
            self.log.append(f'P{i} {card.name}: moves 1 {energy} Energy from {target.card.name} to {p.active.card.name}')
        elif card.effect == 'rika':
            candidates = self.rika_candidates(p)
            if target is None:
                target = candidates[0] if candidates else None
            if not any(target is mon for mon in candidates):
                raise RuleError('Rika needs an own Whiscash or Paldean Clodsire in play')
            p.hand.remove(card)
            # The printed "Produce" grants the specified Energy independently
            # of the next manual Energy generated by this Zone.
            for _ in range(2):
                self._zone_attach(i, target, 'fighting', 'Rika')
        elif card.effect == 'misty':
            if 'water' not in p.energy_types:
                raise RuleError('Misty requires Water Energy in Energy Zone')
            if target is None:
                target = p.active if p.active and p.active.card.has_type('water') else next(
                    (x for x in p.bench if x.card.has_type('water')), None)
            if target not in p.all_in_play() or not target.card.has_type('water'):
                raise RuleError('Misty target must be an own Water Pokémon')
            p.hand.remove(card)
            heads = 0
            # Extremely unlikely pathological all-heads streams fail visibly;
            # never silently invent a tails outcome.
            for _ in range(1024):
                if not self._effect_coin(i, 'Misty'):
                    break
                heads += 1
                self._zone_attach(i,target,'water','Misty')
                if self.finished:
                    break
            else:
                raise RuleError('Misty coin sequence exceeded safety limit')
            self.log.append(f'P{i} Misty: {heads} heads before tails')
        elif card.effect == 'pokemon_communication':
            choices = [c for c in p.hand if c is not card and c.kind == 'pokemon']
            available = [c for c in p.deck if c.kind == 'pokemon']
            if not choices or not available:
                raise RuleError('Pokémon Communication needs hand and deck Pokémon')
            chosen = selected_card if selected_card is not None else min(
                choices,key=lambda c:(c.stage,c.hp,c.name))
            if chosen not in choices:
                raise RuleError('Pokémon Communication requires own hand Pokémon')
            incoming = self.rng.choice(available)  # before returning chosen card
            p.deck.remove(incoming)
            p.hand.remove(chosen)
            p.hand.remove(card)
            p.hand.append(incoming)
            p.deck.append(chosen)
            self.rng.shuffle(p.deck)
            self.log.append(f'P{i} Pokémon Communication: {chosen.name} -> {incoming.name}')
        elif card.effect == 'eevee_bag':
            line = [mon for mon in p.all_in_play() if mon.card.evolves_from.casefold() == 'eevee']
            if not line:
                raise RuleError('Eevee Bag needs a Pokémon evolved from Eevee')
            if option is None:
                option = 'heal' if any(mon.damage>=20 for mon in line) else 'boost'
            if option not in ('heal','boost'):
                raise RuleError('Eevee Bag option must be heal or boost')
            p.hand.remove(card)
            if option=='heal':
                amount=sum(min(20,mon.damage) for mon in line)
                for mon in line: mon.damage=max(0,mon.damage-20)
                self.log.append(f'P{i} Eevee Bag heals {amount} across Eevee evolutions')
            else:
                p.eevee_attack_bonus += 10
                self.log.append(f'P{i} Eevee Bag: cumulative +{p.eevee_attack_bonus} Active attack damage by Eevee evolutions this turn')
        elif card.effect == 'research':
            p.hand.remove(card)
            self.draw(i, 2)
        elif card.effect == 'pokeball':
            basics = [c for c in p.deck if c.kind == 'pokemon' and c.stage == 0]
            if not basics:
                raise RuleError('No Basic Pokémon to search')
            found = self.rng.choice(basics)
            p.deck.remove(found)
            p.hand.remove(card)
            if len(p.hand) < 10:
                p.hand.append(found)
            else:
                p.deck.append(found)
        elif card.effect == 'traveling_merchant':
            if not p.deck:
                raise RuleError('Traveling Merchant requires cards in deck')
            p.hand.remove(card)
            viewed = [p.deck.pop() for _ in range(min(4, len(p.deck)))]
            returned = []
            taken = 0
            for candidate in viewed:
                if candidate.kind == 'tool' and len(p.hand) < 10:
                    p.hand.append(candidate)
                    taken += 1
                else:
                    returned.append(candidate)
            if returned:
                p.deck.extend(returned)
                self.rng.shuffle(p.deck)
            self.log.append(f'P{i} Traveling Merchant: takes {taken} Tools from {len(viewed)} viewed cards')
        elif card.effect == 'sightseer':
            if not p.deck:
                raise RuleError('Sightseer requires cards in deck')
            p.hand.remove(card)
            viewed = [p.deck.pop() for _ in range(min(4, len(p.deck)))]
            taken = 0
            for candidate in viewed:
                if candidate.kind == 'pokemon' and candidate.stage == 1 and len(p.hand) < 10:
                    p.hand.append(candidate)
                    taken += 1
                else:
                    p.deck.append(candidate)
            self.rng.shuffle(p.deck)
            self.log.append(f'P{i} Sightseer: takes {taken} Stage 1 Pokémon from {len(viewed)} viewed cards')
        elif card.effect in ('cabbie_stadium_search', 'juliana_stage2_search'):
            matches = [idx for idx, candidate in enumerate(p.deck)
                       if self.targeted_search_matches(card.effect, candidate)]
            if card.kind != 'supporter' or not matches or len(p.hand) > 10:
                raise RuleError(f'{card.name}: no eligible search/hand space')
            if target is not None or selected_card is not None or option is not None:
                raise RuleError(f'{card.name}: the search has no selectable target')
            found = p.deck.pop(self.rng.choice(matches))
            p.hand.remove(card)
            p.hand.append(found)
            self.log.append(f'P{i} {card.name}: searches {found.name}')
        elif card.effect == 'serena_mega_search':
            matching = [candidate for candidate in p.deck if candidate.is_mega_ex]
            if not matching:
                raise RuleError('Serena requires a Mega Evolution Pokémon ex in deck')
            found = self.rng.choice(matching)
            p.hand.remove(card)
            p.deck.remove(found)
            p.hand.append(found)
            self.log.append(f'P{i} Serena: searches {found.name}')
        elif card.effect == 'serenas_choice':
            if not p.deck:
                raise RuleError("Serena's Choice requires cards in deck")
            p.hand.remove(card)
            viewed = [p.deck.pop() for _ in range(min(3, len(p.deck)))]
            # Choose from viewed cards only, without knowing future deck order.
            priority = {'pokemon': 4, 'item': 3, 'supporter': 2, 'tool': 1}
            chosen = max(viewed, key=lambda c: (priority.get(c.kind, 0), c.stage, c.hp))
            viewed.remove(chosen)
            p.hand.append(chosen)
            p.deck.extend(viewed)
            self.rng.shuffle(p.deck)
            self.log.append(f"P{i} Serena's Choice: selects {chosen.name} from {len(viewed)+1} cards")
        elif card.effect in ('lisia','clemont'):
            if card.effect == 'lisia':
                matching = [x for x in p.deck if x.kind == 'pokemon' and x.stage == 0 and x.hp <= 50]
            else:
                matching = [x for x in p.deck if x.name in ('Magneton', 'Heliolisk', "Clemont's Backpack")]
            if not matching:
                raise RuleError(f'{card.name}: no eligible cards/space')
            p.hand.remove(card)
            for _ in range(min(2,len(matching),10-len(p.hand))):
                chosen = self.rng.choice(matching)
                matching.remove(chosen)
                p.deck.remove(chosen)
                p.hand.append(chosen)
                self.log.append(f'P{i} {card.name}: searches {chosen.name}')
        elif card.effect == 'may':
            matching = [x for x in p.deck if x.kind == 'pokemon']
            if not matching:
                raise RuleError('May needs Pokémon in deck and hand space')
            p.hand.remove(card)
            drawn = []
            for _ in range(min(2,len(matching),10-len(p.hand))):
                chosen = self.rng.choice(matching)
                matching.remove(chosen)
                p.deck.remove(chosen)
                p.hand.append(chosen)
                drawn.append(chosen)
            # Shuffle as many Pokémon back as were actually found.
            for _ in drawn:
                returns = [x for x in p.hand if x.kind == 'pokemon']
                if not returns:
                    raise RuleError('May cannot return searched Pokémon')
                chosen = min(returns, key=lambda x:(x.stage, x.hp))
                p.hand.remove(chosen)
                p.deck.append(chosen)
            self.rng.shuffle(p.deck)
            self.log.append(f'P{i} May searches {len(drawn)} Pokémon and returns {len(drawn)}')
        elif card.effect == 'wally_colorless':
            # Wally explicitly takes a *Colorless* Energy from the Zone.
            # This is an additional Supporter attachment, independent of the
            # mono-type Energy Zone configuration and manual attachment.
            candidates = [mon for mon in p.all_in_play() if mon.card.stage == 2]
            if target is None:
                target = max(candidates, key=lambda mon: (
                    mon is p.active, -len(mon.energy))) if candidates else None
            if target is None or target not in candidates:
                raise RuleError('Wally needs a Stage 2 Pokémon in play')
            p.hand.remove(card)
            self._zone_attach(i, target, 'colorless', 'Wally')
        elif card.effect == 'professor_turo':
            # special_tags['future'] comes from the battle catalogue. A
            # Future-looking name alone never qualifies for Turo.
            candidates = [mon for mon in p.all_in_play() if 'future' in mon.card.tags]
            if target is None:
                bench_candidates = [mon for mon in p.bench if mon in candidates]
                target = max(bench_candidates, key=lambda mon: (
                    mon.damage, -len(mon.energy))) if bench_candidates else (
                    p.active if p.active in candidates and p.bench else None)
            if target is None or target not in candidates:
                raise RuleError('Professor Turo needs a Future Pokémon in play')
            if target is p.active and not p.bench:
                # Avoid leaving no Active Pokémon in a game that continues.
                raise RuleError('Professor Turo cannot remove the only Active Pokémon')
            p.hand.remove(card)
            returned = self._take_back_pokemon(i, target, card.name)
            p.deck.extend(returned)
            self.rng.shuffle(p.deck)
            self.log.append(f'P{i} Professor Turo shuffles {target.card.name} '
                            f'({len(returned)} Pokémon card(s)) into deck; '
                            f'discards {len(target.energy)} Energy')
        elif card.effect == 'flame_patch':
            if (not p.active or not p.active.card.has_type('fire')
                    or p.energy_discard['fire'] <= 0):
                raise RuleError('Flame Patch requires Active Fire Pokémon and discarded Fire Energy')
            p.hand.remove(card)
            p.energy_discard['fire'] -= 1
            p.active.energy.append('fire')  # discard pile != Energy Zone; no Flame Aura trigger
            self._refresh_soothing_wind(i)
            self.log.append(f'P{i} Flame Patch: +1 discarded Fire to {p.active.card.name}')
        elif card.effect == 'iono':
            # The Supporter itself is not shuffled back and neither player
            # inherits the other's draw count.
            p.hand.remove(card)
            counts = (len(p.hand), len(opp.hand))
            for owner, count in zip((i, 1-i), counts):
                if count:
                    participant = self.players[owner]
                    participant.deck.extend(participant.hand)
                    participant.hand.clear()
                    self.rng.shuffle(participant.deck)
                    self.draw(owner, count)
            self.log.append(f'P{i} Iono: redraws {len(p.hand)}; P{1-i} redraws {len(opp.hand)}')
        elif card.effect == 'copycat':
            p.hand.remove(card)
            shuffled_count = len(p.hand)
            opponent_hand = len(opp.hand)
            p.deck.extend(p.hand)
            p.hand.clear()
            self.rng.shuffle(p.deck)
            self.draw(i, opponent_hand)
            self.log.append(f'P{i} Copycat: shuffles {shuffled_count} hand cards, draws {len(p.hand)} (opponent had {opponent_hand})')
        elif card.effect == 'quick_grow_extract':
            eligible = self.quick_grow_extract_targets(i)
            if target is None:
                target = max(eligible, key=lambda mon: (mon is p.active, len(mon.energy), mon.card.stage),
                             default=None)
            if not any(target is mon for mon in eligible):
                raise RuleError('Quick-Grow Extract requires a Grass Pokémon able to evolve from the deck')
            p.hand.remove(card)
            self._evolve_from_deck(i, target, self._deck_evolution_candidates(p, target, 'grass'), 'Quick-Grow Extract')
        elif card.effect == 'erika':
            eligible = [mon for mon in p.all_in_play() if mon.card.has_type('grass') and mon.damage > 0]
            if target is None:
                target = max(eligible, key=lambda mon: (min(50,mon.damage), mon is p.active), default=None)
            if not any(target is mon for mon in eligible):
                raise RuleError('Erika requires a damaged Grass Pokémon')
            healed = min(50,target.damage)
            target.damage -= healed
            p.hand.remove(card)
            self.log.append(f'P{i} Erika: heals {healed} from {target.card.name}')
        elif card.effect == 'diantha':
            candidates = [mon for mon in p.all_in_play()
                          if mon.card.has_type('psychic') and mon.energy.count('psychic') >= 2]
            if target is None:
                target = max(candidates, key=lambda m: m.damage, default=None)
            if not any(target is mon for mon in candidates):
                raise RuleError('Diantha needs an own Psychic Pokémon with at least two Psychic Energy')
            healed = min(90, target.damage)
            target.damage -= healed
            if healed:
                for _ in range(2):
                    target.energy.remove('psychic')
                p.energy_discard['psychic'] += 2
            p.hand.remove(card)
            self.log.append(f'P{i} Diantha: heals {healed} from {target.card.name}; discards {2 if healed else 0} Psychic Energy')
        elif card.effect == 'lillie':
            eligible = [mon for mon in p.all_in_play() if mon.card.stage == 2 and mon.damage > 0]
            if target is None:
                target = max(eligible, key=lambda mon: (min(60, mon.damage), mon is p.active), default=None)
            if not any(target is mon for mon in eligible):
                raise RuleError('Lillie requires a damaged Stage 2 Pokémon')
            healed = min(60, target.damage)
            target.damage -= healed
            p.hand.remove(card)
            self.log.append(f'P{i} Lillie: heals {healed} from {target.card.name}')
        elif card.effect == 'irida':
            p.hand.remove(card)
            healed = 0
            for mon in p.all_in_play():
                if 'water' in mon.energy:
                    amount = min(40, mon.damage)
                    mon.damage -= amount
                    healed += amount
            self.log.append(f'P{i} Irida: heals {healed} total from Pokémon with Water Energy')
        elif card.effect == 'lyra':
            if p.active is None or p.active.damage <= 0 or not p.bench:
                raise RuleError('Lyra requires a damaged Active Pokémon and an own Bench target')
            if target is None:
                target = max(p.bench, key=lambda m: (len(m.energy),m.max_hp-m.damage))
            if not any(target is mon for mon in p.bench):
                raise RuleError('Lyra needs a Benched Pokémon')
            p.hand.remove(card)
            old = p.active
            old.clear_active_effects()
            p.bench.pop(next(j for j, mon in enumerate(p.bench) if mon is target))
            self._move_to_active(p, target)
            p.bench.append(old)
            self.log.append(f'P{i} Lyra: switches {old.card.name} into {target.card.name}')
        elif card.effect == 'full_heal':
            active = p.active
            if active is None or (target is not None and target is not active) or not active.has_special_condition:
                raise RuleError('Full Heal requires your Active Pokémon with a Special Condition')
            active.clear_special_conditions()
            p.hand.remove(card)
            self.log.append(f'P{i} Full Heal: clears all Special Conditions from {active.card.name}')
        elif card.effect == 'big_malasada':
            active = p.active
            if (active is None or (target is not None and target is not active)
                    or selected_card is not None or option is not None
                    or (not active.damage and not active.has_special_condition)):
                raise RuleError('Big Malasada needs your damaged or affected Active Pokémon')
            p.hand.remove(card)
            healed = min(10, active.damage)
            active.damage -= healed
            eligible = active.special_conditions()
            condition = self.rng.choice(eligible) if eligible else None
            if condition:
                active.remove_special_condition(condition)
            self.log.append(f'P{i} Big Malasada: heals {healed} from {active.card.name}; '
                            f'removes {condition or "no condition"}')
        elif card.effect == 'super_potion':
            choices = [mon for mon in p.all_in_play() if mon.damage > 0 and mon.energy]
            if target is None:
                target = max(choices, key=lambda mon: (min(mon.damage,40), mon is p.active), default=None)
            if selected_card is not None or option is not None or not any(target is mon for mon in choices):
                raise RuleError('Super Potion needs your damaged Pokémon with attached Energy')
            p.hand.remove(card)
            healed = min(40, target.damage)
            target.damage -= healed
            # Uniform over attached units, so duplicate types retain their weight.
            energy = target.energy.pop(self.rng.randrange(len(target.energy)))
            p.energy_discard[energy] += 1
            self._refresh_soothing_wind(i)
            self.log.append(f'P{i} Super Potion: heals {healed}; discards 1 {energy} Energy from {target.card.name}')
        elif card.effect == 'potion':
            damaged = [mon for mon in p.all_in_play() if mon.damage > 0]
            if target is None:
                target = max(damaged, key=lambda mon: (min(mon.damage,20), mon is p.active), default=None)
            if not any(target is mon for mon in damaged):
                raise RuleError('Potion requires your damaged Pokémon')
            healed = min(20,target.damage)
            target.damage -= healed
            p.hand.remove(card)
            self.log.append(f'P{i} Potion: heals {healed} from {target.card.name}')
        elif card.effect == 'center_lady':
            candidates = p.all_in_play()
            if target is None:
                target = max(candidates, key=lambda x:(x.damage, x.has_special_condition)) if candidates else None
            if target is None or target not in candidates:
                raise RuleError('Pokémon Center Lady target must be your Pokémon')
            if target.damage == 0 and not target.has_special_condition:
                raise RuleError('Pokémon Center Lady has nothing to heal')
            amount = min(30, target.damage)
            target.damage = max(0,target.damage-30)
            target.clear_special_conditions()
            p.hand.remove(card)
            self.log.append(f'P{i} Pokémon Center Lady heals {amount} from {target.card.name}, clears status')
        elif card.effect in ('sabrina','blues_provocation'):
            if card.effect == 'blues_provocation' and not any(
                    m.card.name in ('Venusaur','Charizard','Blastoise','Pidgeot') for m in p.all_in_play()):
                raise RuleError("Blue's Provocation requires a named Pokémon in play")
            if not opp.active or not opp.bench:
                raise RuleError('Opponent has no Benched Pokémon for switching')
            if target is None:
                target = max(opp.bench,key=lambda x:(len(x.energy),x.max_hp-x.damage)) if card.effect == 'sabrina' else min(opp.bench,key=lambda x:(x.max_hp-x.damage,x.card.points))
            if not any(target is mon for mon in opp.bench):
                raise RuleError('Switch target must be opposing Benched Pokémon')
            p.hand.remove(card)
            old = opp.active
            old.clear_active_effects()
            opp.bench.pop(next(j for j, mon in enumerate(opp.bench) if mon is target))
            self._move_to_active(opp, target)
            opp.bench.append(old)
            self.log.append(f'P{i} {card.name}: switches opponent {old.card.name} -> {target.card.name}')
        elif card.effect in ('repel', 'max_repel'):
            max_repel = card.effect == 'max_repel'
            eligible_stage = 2 if max_repel else 0
            stage_name = 'Stage 2' if max_repel else 'Basic'
            if not opp.active or opp.active.card.stage != eligible_stage or not opp.bench:
                raise RuleError(f'{card.name} requires opposing {stage_name} Active and Bench')
            # An explicit target records the defending player's choice.
            if target is None:
                target = (self.max_repel_replacement(opp, p.active) if max_repel else
                          max(opp.bench, key=lambda x:(len(x.energy), x.max_hp-x.damage)))
            slot = next((idx for idx, mon in enumerate(opp.bench) if mon is target), None)
            if slot is None:
                raise RuleError(f'{card.name} replacement must come from opponent Bench')
            p.hand.remove(card)
            old = opp.active
            old.clear_active_effects()
            opp.bench.pop(slot)
            self._move_to_active(opp, target)
            opp.bench.append(old)
            self.log.append(f'P{i} {card.name} switches P{1-i} Active {old.card.name} -> {target.card.name} ({stage_name}; opposing Bench)')
        elif card.effect == 'pokemon_flute':
            if len(opp.bench) >= 3 or target is not None or option is not None:
                raise RuleError('Pokémon Flute needs an open space on the opposing Bench')
            eligible = [(j, candidate) for j, candidate in enumerate(opp.discarded_pokemon)
                        if candidate.kind == 'pokemon' and candidate.stage == 0]
            if selected_card is None:
                slot = min(eligible, key=lambda pair: (pair[1].hp, pair[0]), default=None)
            else:
                slot = next((pair for pair in eligible if pair[1] is selected_card), None)
            if slot is None:
                raise RuleError('Pokémon Flute must choose an actual Basic in the opposing discard')
            p.hand.remove(card)
            revived = opp.discarded_pokemon.pop(slot[0])
            # Putting a Basic in play by effect is not playing it from hand.
            incoming = InPlay(revived, entered_at=self.turn,
                              starting_plains=bool(self.stadium and self.stadium.effect == 'starting_plains'))
            opp.bench.append(incoming)
            self._refresh_soothing_wind(1-i)
            self.log.append(f'P{i} Pokémon Flute: benches P{1-i} {revived.name} from discard')
        elif card.effect == 'team_rockets_boss':
            if not opp.hand or target is not None or selected_card is not None or option is not None:
                raise RuleError("Team Rocket's Boss requires a nonempty opposing hand")
            p.hand.remove(card)
            p.supporter_used = True
            # The acting player sees the hand only after committing the card.
            # Do not put unplayed private card names into the shared log.
            looked = tuple(opp.hand)
            capacity = 3 - len(opp.bench)
            eligible = tuple(idx for idx, target_card in enumerate(looked)
                             if target_card.kind == 'pokemon' and target_card.stage == 0)
            chosen = (choose_rocket_basics(looked, capacity) if choose_rocket_basics
                      else eligible[:capacity])
            if (len(chosen) > capacity or any(type(j) is not int or j not in eligible for j in chosen)
                    or len(set(chosen)) != len(chosen)):
                raise RuleError("Team Rocket's Boss selection must fit opposing Bench and use distinct Basic cards")
            for idx in sorted(chosen, reverse=True):
                opp.hand.pop(idx)
            for idx in chosen:
                # Effect placement, not the opponent playing a Basic during
                # their turn (so no Legendary Drive on-play trigger).
                incoming = InPlay(looked[idx], entered_at=self.turn,
                                  starting_plains=bool(self.stadium and self.stadium.effect == 'starting_plains'))
                opp.bench.append(incoming)
                self.log.append(f"P{i} Team Rocket's Boss: benches P{1-i} {incoming.card.name}")
            self._refresh_soothing_wind(1-i)
            if not chosen:
                self.log.append(f"P{i} Team Rocket's Boss: looks at P{1-i} hand; benches none")
        elif card.effect == 'guzma':
            targets = [mon for mon in opp.all_in_play() if mon.tool is not None]
            if not targets or target is not None or selected_card is not None or option is not None:
                raise RuleError('Guzma removes all opposing Tools; no target is chosen')
            p.hand.remove(card)
            for mon in targets:
                self.log.append(f'P{i} Guzma: removes {mon.tool.name} from P{1-i} {mon.card.name}')
                self._discard_tool(1-i, mon)
            # No damage is dealt. Re-check every affected HP limit together,
            # and do not trigger effects specific to an attack knockout.
            if any(mon.damage >= mon.max_hp for mon in targets):
                self._resolve_attack_knockouts(from_attack=False, source='Guzma')
        elif card.effect == 'prank_spinner':
            if target is not None or selected_card is not None or option is not None or len(p.hand) + len(opp.hand) <= 1:
                raise RuleError('Prank Spinner requires a remaining hand card and selects it randomly')
            p.hand.remove(card)
            # Sampling an index from the combined hands is uniform over
            # individual cards. The Item just played is not in that pool.
            idx = self.rng.randrange(len(p.hand) + len(opp.hand))
            owner, slot = (i, idx) if idx < len(p.hand) else (1-i, idx-len(p.hand))
            owner_state = self.players[owner]
            chosen = owner_state.hand.pop(slot)
            owner_state.deck.append(chosen)
            self.rng.shuffle(owner_state.deck)
            self.log.append(f'P{i} Prank Spinner: reveals P{owner} {chosen.name} and shuffles it into their deck')
        elif card.effect == 'maintenance':
            if target is not None or selected_card is not None or option is not None or len(p.hand) < 3:
                raise RuleError('Maintenance requires exactly two other cards from your hand')
            item_slot = next((j for j, c in enumerate(p.hand) if c is card), p.hand.index(card))
            choices = [j for j in range(len(p.hand)) if j != item_slot]
            if maintenance_cards is None:
                slots = choices[-2:]
            else:
                if len(maintenance_cards) != 2:
                    raise RuleError('Maintenance needs exactly two cards')
                slots = []
                for chosen in maintenance_cards:
                    slot = next((j for j in choices if p.hand[j] is chosen), None)
                    if slot is None:
                        raise RuleError('Maintenance choices must be distinct physical cards in your hand')
                    slots.append(slot)
                    choices.remove(slot)
            kept_private = [p.hand[j] for j in slots]
            for j in sorted([item_slot, *slots], reverse=True):
                p.hand.pop(j)
            p.deck.extend(kept_private)
            self.rng.shuffle(p.deck)
            self.draw(i)
            self.log.append(f'P{i} Maintenance: shuffles 2 own hand cards and draws 1')
        elif card.effect in ('silver_feather', 'canari', 'grimsley'):
            if target is not None or selected_card is not None or option is not None:
                raise RuleError('Unexpected trainer target')
            if card.effect == 'silver_feather':
                if not p.active or p.active.card.name != 'Lugia ex' or not p.energy_discard['water']:
                    raise RuleError('Requires active Lugia ex and discarded Water')
                n = min(2, p.energy_discard['water'])
                p.energy_discard['water'] -= n
                p.active.energy.extend(['water']*n)
                self._refresh_soothing_wind(i)
            p.hand.remove(card)
            if card.effect == 'canari':
                for _ in range(2):
                    slots = [j for j,c in enumerate(p.deck) if c.kind == 'pokemon'
                             and c.stage == 0 and c.has_type('lightning')]
                    if not slots or len(p.hand) >= 10:
                        break
                    p.hand.append(p.deck.pop(self.rng.choice(slots)))
                self.rng.shuffle(p.deck)
            if card.effect == 'grimsley' and self._effect_coin(i, card.name):
                p.active_damage_supporter = card.effect
        elif card.effect in self.DEFENSIVE_TRAINERS:
            if target is not None or selected_card is not None or option is not None:
                raise RuleError(f'{card.name} protects eligible Pokémon without selecting one')
            if card.effect == 'beast_wall_defense' and opp.points:
                raise RuleError('Beast Wall requires your opponent to have zero points')
            p.hand.remove(card)
            p.next_turn_defense.append((self.turn + 1, card.effect))
            self.log.append(f'P{i} {card.name}: protects eligible Pokémon during the next opposing turn')
        elif card.effect == 'hand_scope':
            if not opp.hand or target is not None or selected_card is not None or option is not None:
                raise RuleError('Hand Scope requires a nonempty opposing hand and no chosen card')
            p.hand.remove(card)
            revealed = tuple(opp.hand)
            self.log.append(f'P{i} Hand Scope: P{1-i} reveals hand: ' + ', '.join(c.name for c in revealed))
            self.log.append(f'P{i} plays {card.name}')
            return revealed
        elif card.effect == 'nasty_notice':
            count = len(opp.hand) - 4
            if count <= 0 or target is not None or selected_card is not None or option is not None:
                raise RuleError('Nasty Notice requires more than four opposing hand cards; defender chooses')
            p.hand.remove(card)
            chosen = (defender_discard(tuple(opp.hand), count) if defender_discard is not None
                      else self.nasty_notice_defender_discards(opp, count))
            if (len(chosen) != count or any(type(j) is not int or not 0 <= j < len(opp.hand) for j in chosen)
                    or len(set(chosen)) != count):
                raise RuleError('Nasty Notice defender must choose exactly enough distinct cards')
            discarded = [opp.hand[j] for j in chosen]
            for j in sorted(chosen, reverse=True):
                opp.hand.pop(j)
            opp.discarded_pokemon.extend(c for c in discarded if c.kind == 'pokemon')
            opp.discarded_tools.extend(c for c in discarded if c.kind == 'tool')
            opp.discarded_items.extend(c for c in discarded if c.kind == 'item')
            self.log.append(f'P{i} Nasty Notice: P{1-i} discards {len(discarded)} to four: ' +
                            ', '.join(c.name for c in discarded))
        elif card.effect == 'silver':
            if not opp.hand or target is not None or option is not None:
                raise RuleError('Silver requires a nonempty opposing hand')
            revealed = tuple(opp.hand)
            supporters = tuple(c for c in revealed if c.kind == 'supporter')
            if selected_card is not None and (choose_revealed_supporter is not None or
                                              selected_card not in supporters):
                raise RuleError('Silver choice must be a revealed Supporter')
            p.hand.remove(card)
            p.supporter_used = True
            self.log.append(f'P{i} Silver: P{1-i} reveals hand: ' + ', '.join(c.name for c in revealed))
            if supporters:
                chosen = selected_card
                if chosen is None:
                    chosen = (choose_revealed_supporter(revealed) if choose_revealed_supporter
                              else supporters[0])
                if chosen not in supporters:
                    # A choice callback is a policy, not a player action;
                    # complete the committed reveal without allowing a rewind.
                    chosen = supporters[0]
                idx = next((j for j, c in enumerate(opp.hand) if c is chosen), None)
                if idx is None:
                    idx = opp.hand.index(chosen)
                opp.deck.append(opp.hand.pop(idx))
                self.rng.shuffle(opp.deck)
                self.log.append(f'P{i} Silver: shuffles {chosen.name} into P{1-i} deck')
            else:
                self.log.append(f'P{i} Silver: no Supporter revealed')
        elif card.effect in ('mars', 'red_card'):
            p.hand.remove(card)
            shuffled_count = len(opp.hand)
            draw_count = max(0, 3 - opp.points) if card.effect == 'mars' else 3
            opp.deck.extend(opp.hand)
            opp.hand.clear()
            self.rng.shuffle(opp.deck)
            self.draw(1-i, draw_count)
            detail = f' (remaining points {draw_count})' if card.effect == 'mars' else ''
            self.log.append(f'P{i} {card.name}: P{1-i} shuffles {shuffled_count} hand cards and draws {len(opp.hand)}{detail}')
        elif card.effect == 'cyrus':
            candidates = [x for x in opp.bench if x.damage > 0]
            if not candidates:
                raise RuleError('No damaged benched Pokémon for Cyrus')
            if target is None:
                target = max(candidates, key=lambda x:(x.damage, -(x.max_hp-x.damage)))
            if not any(target is mon for mon in candidates):
                raise RuleError('Cyrus target must be damaged and benched')
            p.hand.remove(card)
            old = opp.active
            opp.bench.pop(next(j for j, mon in enumerate(opp.bench) if mon is target))
            self._move_to_active(opp, target)
            if old:
                old.clear_active_effects()
                opp.bench.append(old)
            self.log.append(f'P{i} Cyrus switches P{1-i} Active {old.card.name if old else "none"} -> {target.card.name} ({target.damage} damage; opposing Bench)')
        elif card.effect == 'lucky_ice_pop':
            if not p.active or p.active.damage == 0:
                raise RuleError('Lucky Ice Pop needs a damaged Active Pokémon')
            p.hand.remove(card)
            healed = min(p.active.damage, 20)
            p.active.damage = max(0, p.active.damage - 20)
            self.log.append(f'P{i} Lucky Ice Pop heals {healed} from {p.active.card.name}')
            if self._effect_coin(i, 'Lucky Ice Pop'):
                p.hand.append(card)
                self.log.append('Lucky Ice Pop coin: heads, returned to hand')
            else:
                self.log.append('Lucky Ice Pop coin: tails, discarded')
        elif card.effect in ('koga', 'ilima', 'parasol_lady'):
            candidates = self.return_supporter_targets(p, card.effect)
            if target is None:
                target = max(candidates, key=lambda mon: (mon.damage, mon is p.active), default=None)
            if (card.kind != 'supporter' or not any(mon is target for mon in candidates)
                    or selected_card is not None or option is not None):
                raise RuleError(f'{card.name} requires an eligible Pokémon, room for its full stack in hand, and a Bench if Active')
            if replacement is not None and (target is not p.active or
                    not any(mon is replacement for mon in p.bench)):
                raise RuleError('Replacement must come from your Bench when returning the Active Pokémon')
            p.hand.remove(card)
            returned = self._take_back_pokemon(i, target, card.name, replacement)
            p.hand.extend(returned)
            self.log.append(f'P{i} {card.name} returns {target.card.name} to hand; '
                            f'{len(returned)} Pokémon card(s), discards {len(target.energy)} Energy')
        elif card.effect == 'acerola':
            candidates = self.acerola_targets(p)
            if target is None:
                target = max(candidates, key=lambda mon: (min(40, mon.damage), mon is p.active), default=None)
            if (card.kind != 'supporter' or not opp.active or not any(mon is target for mon in candidates)
                    or selected_card is not None or option is not None):
                raise RuleError('Acerola requires your damaged Palossand or Mimikyu and an opposing Active Pokémon')
            amount = min(40, target.damage)
            p.hand.remove(card)
            target.damage -= amount
            self.log.append(f'P{i} Acerola: transfers {amount} damage from {target.card.name} to {opp.active.card.name}')
            # Moving existing damage is not an attack or an Ability. Do not
            # apply weakness, attack shields, or on-attack KO triggers.
            self._damage_target(1-i, opp.active, amount, i, source=f'P{i} Acerola')
        elif card.effect == 'budding_expeditioner':
            mew = p.active
            if (mew is None or not mew.card.is_ex or mew.card.name != 'Mew ex'
                    or mew.card.stage != 0 or (target is not None and target is not mew)
                    or not p.bench or selected_card is not None or option is not None):
                raise RuleError('Budding Expeditioner needs your Active Mew ex and a replacement from your Bench')
            if replacement is not None and not any(mon is replacement for mon in p.bench):
                raise RuleError('Replacement must be on your Bench')
            p.hand.remove(card)
            p.hand.extend(self._take_back_pokemon(i, mew, card.name, replacement))
            self.log.append(f'P{i} Budding Expeditioner returns Mew ex to hand; '
                            f'discards {len(mew.energy)} Energy')
        elif card.effect == 'leaf':
            if target is not None or selected_card is not None or option is not None:
                raise RuleError('Leaf applies to your Active Pokémon this turn; no target is chosen')
            p.hand.remove(card)
            p.retreat_discount += 2
            self.log.append(f'P{i} Leaf: retreat cost discounted by 2 this turn')
        elif card.effect == 'x_speed':
            p.hand.remove(card)
            p.retreat_discount += 1
            self.log.append(f'P{i} X Speed: retreat cost discounted by {p.retreat_discount} this turn')
        elif card.effect == 'field_blower':
            found = [x for x in opp.all_in_play() + p.all_in_play() if x.tool is not None]
            if option == 'stadium' and (target is not None or self.stadium is None):
                raise RuleError('Field Blower requires a Stadium to discard')
            if (not found or option == 'stadium') and self.stadium is not None:
                old_stadium = self.stadium.name
                p.hand.remove(card)
                self.log.append(f'P{i} Field Blower: discards stadium {old_stadium}')
                self._set_stadium(None)
                self.log.append(f'P{i} plays {card.name}')
                return
            if not found:
                raise RuleError('Field Blower has no Pokémon Tool or Stadium to discard')
            if target is None:
                target = found[0]
            if target not in found:
                raise RuleError('Field Blower target must have a Tool')
            removed = target.tool.name
            p.hand.remove(card)
            owner = i if target in p.all_in_play() else 1-i
            self._discard_tool(owner, target)
            self.log.append(f'P{i} Field Blower: removes {removed} from P{owner} {target.card.name}')
            if target.damage >= target.max_hp:
                self._damage_target(owner, target, 0, 1-owner, source=f'{removed} removed')
        else:
            raise UnsupportedEffect('Trainer effect requires handler')
        if card.kind == 'supporter':
            p.supporter_used = True
        self.log.append(f'P{i} plays {card.name}')

    @staticmethod
    def big_air_balloon_applies(mon: InPlay) -> bool:
        return bool(mon.tool and mon.tool.effect == 'big_air_balloon' and mon.card.stage == 2)

    @staticmethod
    def retreat_cost(mon: InPlay, bench: list[InPlay], discount: int = 0, stadium: Card | None = None) -> int:
        if Battle.big_air_balloon_applies(mon):
            return 0
        boat = bool(mon.tool and mon.tool.effect == 'inflatable_boat' and mon.card.has_type('water'))
        balloon = bool(mon.tool and mon.tool.effect == 'small_balloon' and mon.card.stage == 0)
        villainous = (sum(other.ability == 'villainous_delivery' for other in bench)
                      if mon.card.has_type('darkness') else 0)
        plaza = 2 if stadium and stadium.effect == 'peculiar_plaza' and mon.card.has_type('psychic') else 0
        return max(0, mon.card.retreat + mon.goozooka_retreat_tax - discount - int(boat) - int(balloon) - villainous - plaza)

    def retreat(self, incoming: InPlay):
        i = self.current
        self._require_action(i)
        p = self.players[i]
        slot = next((j for j, mon in enumerate(p.bench) if mon is incoming), None)
        if p.retreated or not p.active or slot is None or not p.active.can_retreat:
            raise RuleError('Illegal retreat')
        undiscounted = self.retreat_cost(p.active, [], p.retreat_discount, self.stadium)
        need = self.retreat_cost(p.active, p.bench, p.retreat_discount, self.stadium)
        if len(p.active.energy) < need:
            raise RuleError('Not enough energy to retreat')
        p.energy_discard.update(p.active.energy[:need])
        del p.active.energy[:need]
        current = p.active
        if self.big_air_balloon_applies(current):
            self.log.append(f'P{i} Big Air Balloon: {current.card.name} retreats for 0 Energy')
        current.clear_active_effects()
        p.bench.pop(slot)
        self._move_to_active(p, incoming)
        p.bench.append(current)
        p.retreated = True
        if need < undiscounted:
            self.log.append(f'P{i} Villainous Delivery: saves {undiscounted-need} retreat Energy')
        self.log.append(f'P{i} retreats into {incoming.card.name}')

    @staticmethod
    def available_attacks(pokemon: InPlay, board: list[InPlay]) -> tuple[Attack, ...]:
        own = pokemon.available_attacks
        if not pokemon.pre_evolutions or not any(mon.ability == 'time_recall' for mon in board):
            return own
        return tuple(dict.fromkeys((*own, *(attack for prior in pokemon.pre_evolutions for attack in prior.attacks
                                        if not pokemon.slash_locked or attack.effect != 'slashing_strike'))))

    @staticmethod
    def can_pay_energy(attacker: InPlay, attack: Attack, defender: InPlay | None = None,
                       *, attack_supporter: str = '') -> bool:
        # Pass the opposing Active when checking a real attack. Colorless
        # surcharges and discounts don't change required typed Energy.
        total = len(attack.cost) + int(bool(defender and defender.ability == 'sticky_membrane')) + int(attacker.stompy_jammed)
        total -= Battle.barry_discount(attacker, attack, defender, attack_supporter)
        if len(attacker.energy) < total:
            return False
        owned = Counter(attacker.energy)
        required = Counter(x for x in attack.cost if x != 'colorless')
        return all(owned[t] >= n for t, n in required.items())

    @staticmethod
    def barry_discount(attacker: InPlay, attack: Attack, defender: InPlay | None,
                       attack_supporter: str) -> int:
        if attack_supporter != 'barry' or attacker.card.name not in BARRY_ATTACKERS:
            return 0
        colorless = attack.cost.count('colorless') + int(bool(defender and defender.ability == 'sticky_membrane')) + int(attacker.stompy_jammed)
        return min(2, colorless)

    @staticmethod
    def psychic_blaster_forecast(attacker: InPlay, defender: InPlay, *,
                                 psychic: int | None = None, will: bool = False,
                                 defense_bench: tuple[InPlay, ...] = (), stadium: Card | None = None,
                                 supporter: str = '') -> tuple[float, float]:
        """Public-board expected useful damage and KO probability, no draws or flips."""
        from math import comb
        coins = attacker.energy.count('psychic') if psychic is None else psychic
        hp = defender.max_hp - defender.damage
        if hp <= 0 or coins < 2:
            return 0.0, 0.0
        fair = coins - int(will)
        hit_chance = 0.5 if defender.ability == 'carefree_steps' else 1.0
        bonus = Battle.damage_supporter_bonus(supporter, defender, attacker.card)
        retreat = Battle.retreat_cost(defender, list(defense_bench), stadium=stadium)
        scrum = defender.card.has_type('metal') and any(
            mon.ability == 'metal_scrum' for mon in (defender, *defense_bench))
        damage = ko = 0.0
        for fair_heads in range(fair + 1):
            heads = fair_heads + int(will)
            amount = 60 * heads + (bonus if heads else 0)
            if attacker.teary_reduction:
                amount = max(0, amount-30)
            amount = Battle.weakness_damage(amount, attacker.card, defender.card, stadium)
            amount = Battle.attack_damage_after_tool(defender, amount, attacker.card, effective_retreat=retreat)
            if scrum:
                amount = max(0, amount-20)
            prob = comb(fair, fair_heads) / (2 ** fair) * hit_chance
            damage += min(hp, amount) * prob
            ko += prob * (amount >= hp)
        return damage, ko

    @staticmethod
    def slam_forecast(attacker: InPlay, defender: InPlay, *, stadium: Card | None = None) -> tuple[float, float]:
        remaining = defender.max_hp - defender.damage
        expected = knockout = 0.0
        for nominal, p in ((0, .25), (20, .50), (40, .25)):
            if attacker.teary_reduction:
                nominal = max(0, nominal - 30)
            nominal = Battle.weakness_damage(nominal, attacker.card, defender.card, stadium)
            damage = Battle.attack_damage_after_tool(defender, nominal, attacker.card)
            expected += p * min(remaining, damage)
            knockout += p * (damage > 0 and damage >= remaining)
        return expected, knockout

    @staticmethod
    def earthquake_bench_damage(attacker: InPlay, recipient: InPlay, *, include_disguise: bool = True) -> int:
        # No Weakness on the Bench. Fur Coat is not opponent-specific;
        # Eviolite, Heavy Helmet and Metal Scrum protect only from opponents.
        return 0 if (attacker.teary_reduction or recipient.ability == 'fur_coat'
                     or (include_disguise and recipient.disguise_ready)) else 20

    @staticmethod
    def earthquake_bench_penalty(attacker: InPlay, bench: list[InPlay]) -> float:
        penalty = 0.0
        for mon in bench:
            damage = Battle.earthquake_bench_damage(attacker, mon)
            remaining = mon.max_hp - mon.damage
            penalty += 0.35 * min(damage, remaining)
            if damage and damage >= remaining:
                penalty += 100 + 45 * mon.card.points
        return penalty

    @staticmethod
    def continuous_steps_forecast(attacker: InPlay, defender: InPlay, attack: Attack, *, stadium: Card | None = None) -> tuple[float, float]:
        # Pr(N heads before tails) = 2^(-N-1). At 64 heads the omitted tail
        # is < 6e-20; only the policy estimate is truncated, not actual play.
        remaining = defender.max_hp - defender.damage
        damage = ko = 0.0
        for heads in range(64):
            nominal = attack.damage * heads
            if attacker.teary_reduction:
                nominal = max(0, nominal - 30)
            nominal = Battle.weakness_damage(nominal, attacker.card, defender.card, stadium)
            amount = Battle.attack_damage_after_tool(defender, nominal, attacker.card)
            if amount > 0 and amount >= remaining:
                # This damage and all greater rolls are lethal. Sum the tail
                # once; uncapped damage is monotonic as the heads pile grows.
                ko = 0.5 ** heads
                return damage + remaining * ko, ko
            damage += min(remaining, amount) * (0.5 ** (heads + 1))
        return damage, ko

    @staticmethod
    def rabbit_jump_tosses(board: list[InPlay]) -> int:
        return 2 + 3 * sum(mon.ability == 'jumping_coach' for mon in board)

    @staticmethod
    def rabbit_jump_forecast(attacker: InPlay, defender: InPlay, attack: Attack,
                             board: list[InPlay], *, bonus: int = 0, stadium: Card | None = None) -> tuple[float, float]:
        from math import comb
        tosses = Battle.rabbit_jump_tosses(board)
        remaining = defender.max_hp - defender.damage
        damage = ko = 0.0
        for heads in range(tosses + 1):
            nominal = heads * attack.damage + (bonus if heads else 0)
            if attacker.teary_reduction:
                nominal = max(0, nominal - 30)
            nominal = Battle.weakness_damage(nominal, attacker.card, defender.card, stadium)
            amount = Battle.attack_damage_after_tool(defender, nominal, attacker.card)
            probability = comb(tosses, heads) / (2 ** tosses)
            damage += probability * min(remaining, amount)
            ko += probability * (amount >= remaining and amount > 0)
        return damage, ko

    @staticmethod
    def light_ball_damage(attacker: InPlay, damage: int | float) -> int | float:
        if (damage > 0 and attacker.card.name == 'Pikachu ex' and attacker.tool
                and attacker.tool.effect == 'light_ball'):
            return damage + 30
        return damage

    def _resolve_dragonite_charge(self, i: int, attack: Attack, target: InPlay | None):
        me, them = self.players[i], self.players[1-i]
        if attack.effect == 'skys_blessing':
            if target is not None:
                raise RuleError("Sky's Blessing can only power the attacker")
            target = me.active
            energy = ('water', 'lightning')
        else:
            eligible = [mon for mon in me.bench if mon.card.stage == 0]
            if target is not None and all(target is not mon for mon in eligible):
                raise RuleError('Energy Toss requires an own Benched Basic Pokémon')
            energy = ({'crackly_toss': 'lightning', 'splashy_toss': 'water', 'toasty_toss': 'fire'}[attack.effect],)
            if target is None and attack.effect == 'toasty_toss':
                def charge_value(mon):
                    # Prefer a useful Fire requirement or an immediate Colorless attack.
                    charged = InPlay(mon.card, energy=[*mon.energy, 'fire'])
                    enables = max((a.damage for a in mon.available_attacks
                                   if not self.can_pay_energy(mon, a) and self.can_pay_energy(charged, a)),
                                  default=0)
                    return (mon.ability == 'flame_aura', enables, mon.card.has_type('fire'),
                            -len(mon.energy), mon.max_hp - mon.damage)
                target = max(eligible, key=charge_value, default=None)
            if target is None:
                # Practical deterministic default: fuel the Dratini line,
                # preferring a recipient that still lacks the specified type.
                target = max(eligible, default=None, key=lambda mon: (
                    mon.card.name == 'Dratini', energy[0] not in mon.energy,
                    len(mon.energy), mon.max_hp - mon.damage))
        self.log.append(f'P{i} {me.active.card.name} uses {attack.name}, 0 damage to P{1-i} Active {them.active.card.name}')
        if target is not None:
            for kind in energy:
                # These cards explicitly generate the printed energy type(s),
                # not the normal manually available type of the Energy Zone.
                self._zone_attach(i, target, kind, attack.name)

    @staticmethod
    def _promotion_choice(player):
        return max(player.bench, key=lambda m: (len(m.energy), m.max_hp-m.damage))

    def frozen_flow_useful(self, mon):
        foe = self.players[1-self.current]
        if (mon is not self.players[self.current].active or not foe.bench
                or mon.ability_used_turn == self.turn or not mon.can_attack):
            return False
        # Let the opponent choose. Only switch for a new immediate KO.
        def knockout(target):
            return any(self.can_pay_energy(mon, a, target)
                       and self._attack_damage_to(1-self.current, target, a.damage,
                           mon.card, apply_weakness=True, preview=True) >= target.max_hp-target.damage
                       for a in mon.card.attacks)
        return not knockout(foe.active) and all(knockout(m) for m in foe.bench)

    def _swap_c2(self, owner, incoming):
        old = owner.active
        slot = next(j for j,m in enumerate(owner.bench) if m is incoming)
        old.clear_active_effects()
        owner.bench[slot] = old
        self._move_to_active(owner, incoming)
        self.log.append(f'{incoming.card.name} replaces {old.card.name}')

    def _c2_spread(self, i, attack, choices):
        me, foe = self.players[i], self.players[1-i]
        board = foe.all_in_play()
        if attack.effect == 'dragon_darts':
            # Default prioritizes KOs, then the Active. Targets must be distinct.
            board = choices if choices is not None else sorted(
                board, key=lambda m: (m.max_hp-m.damage <= 60, m is foe.active), reverse=True)[:2]
        active_damage = 0
        for mon in board:
            active = mon is foe.active
            amount = self._attack_damage_to(1-i, mon, 40 if attack.effect == 'spread_40' else 60,
                                             me.active.card, apply_weakness=active)
            mon.damage += amount
            if active:
                active_damage = amount
            else:
                self.log.append(f'{attack.name}: {amount} damage to Bench {mon.card.name}')
            self._resolve_attack_retaliation(mon, me.active, amount)
            self._trigger_dark_pendant(mon, amount)
        self.log.append(f'P{i} {me.active.card.name} uses {attack.name}, {active_damage} damage to P{1-i} Active {foe.active.card.name}')
        self._resolve_attack_knockouts()
        self.end_turn()

    def _c2_damage(self, attack, me, foe):
        effect = attack.effect
        if effect == 'energy_crush':
            return attack.damage + 20 * sum(len(mon.energy) for mon in foe.all_in_play())
        if effect == 'brutal_bash':
            return 30 * sum(mon.card.has_type('darkness') for mon in me.bench)
        if effect == 'aqua_burst':
            return 30 * me.active.energy.count('water')
        if effect == 'aqua_spark':
            return attack.damage + 60 * ('water' in me.active.energy)
        if effect == 'junk_spark':
            return attack.damage + 10 * len(me.discarded_items)
        if effect == 'psychic_40':
            return attack.damage + 40 * len(foe.active.energy)
        if effect == 'poltergeist':
            return 40 * sum(c.kind in ('supporter','item','tool','stadium') for c in foe.hand)
        if effect == 'peck_bugs':
            return attack.damage + 40 * foe.active.card.has_type('grass')
        if effect in ('pin_missile','triple_strike','surprise_attack'):
            rolls = {'pin_missile':4, 'triple_strike':3, 'surprise_attack':1}[effect]
            heads = sum(self._effect_coin(self.current, attack.name) for _ in range(rolls))
            self.log.append(f'{attack.name}: {heads} heads out of {rolls}')
            return attack.damage * heads
        if effect == 'alluring_fireball':
            return 40
        return attack.damage

    def _resolve_meteor(self, i: int, attack: Attack):
        me, them = self.players[i], self.players[1-i]
        board = them.all_in_play()
        rolls, unit = METEOR_PROFILES[attack.effect]
        if me.active_damage_supporter == 'drayden' and attack.name == 'Draco Meteor':
            rolls += 1
            self.log.append(f'P{i} Drayden: adds one random Draco Meteor selection ({rolls} total)')
        # Take all selections from the same unchanged board, with replacement.
        # Resolve one damage amount per Pokémon, then KO the entire group.
        counts = Counter(self.rng.choice(range(len(board))) for _ in range(rolls))
        active_damage = 0
        hits = []
        for index, mon in enumerate(board):
            times = counts[index]
            if not times:
                continue
            amount = times * unit
            amount = self._attack_damage_to(1-i, mon, amount, me.active.card, apply_weakness=(index == 0))
            mon.damage += amount
            hits.append((index, mon, times, amount))
            if index == 0:
                active_damage = amount
        self.log.append(f'P{i} {me.active.card.name} uses {attack.name}, {active_damage} damage to P{1-i} Active {them.active.card.name}')
        for index, mon, times, amount in hits:
            spot = 'Active' if index == 0 else 'Bench'
            self.log.append(f'P{i} {attack.name}: {times} selection(s), {amount} damage to P{1-i} {spot} {mon.card.name}')
            self._resolve_attack_retaliation(mon, me.active, amount)
            self._trigger_dark_pendant(mon, amount)

    def _trigger_dark_pendant(self, defender: InPlay, damage: int):
        i = self.current
        if (damage <= 0 or defender is not self.players[1-i].active
                or not defender.card.has_type('darkness')
                or defender.tool is None or defender.tool.effect != 'dark_pendant'):
            return
        attacker = self.players[i]
        if not attacker.hand:  # No random choice or shuffle if there is no card to reveal.
            return
        card = attacker.hand.pop(self.rng.randrange(len(attacker.hand)))
        attacker.deck.append(card)
        self.rng.shuffle(attacker.deck)
        self.log.append(f'P{1-i} Dark Pendant: P{i} reveals {card.name} and shuffles it into their deck')

    VEIL_ACTIVE_ATTACK_EFFECTS = frozenset((
        'prickly_powder', 'coin_paralyze', 'rapid_smashers', 'confuse_active',
        'fire_fang_incineroar', 'sleep_active', 'poison_and_sleep', 'soothing_lullaby',
        'stompy_jammer', 'severe_gas', 'discard_grass_1_poison', 'discard_fire_1_burn',
        'burn_if_stadium', 'teary_attack', 'lock_retreat', 'mirror_shot',
    ))

    @staticmethod
    def clear_veil_applies(target: InPlay) -> bool:
        return target.diving or bool(target.tool and target.tool.effect == 'clear_veil')

    def _prevent_opposing_attack_effect(self, owner: int, target: InPlay,
                                        source: str) -> bool:
        """Block a non-damage attack effect on this Pokémon, not on its player."""
        if owner != 1-self.current or not self.clear_veil_applies(target):
            return False
        shield = 'Dive' if target.diving else 'Clear Veil'
        self.log.append(f'P{owner} {shield}: prevents {source} effect on {target.card.name}')
        return True

    def _lucky_mittens_draw(self, scorer: int, attacker: InPlay | None, target: InPlay):
        if not (attacker and attacker.tool and attacker.tool.effect == 'lucky_mittens'):
            return
        player = self.players[scorer]
        before = len(player.hand)
        self.draw(scorer, 1)
        self.log.append(f'P{scorer} Lucky Mittens: draws {len(player.hand)-before} card after KO of {target.card.name}')

    def _resolve_attack_retaliation(self, defender: InPlay, attacker: InPlay, damage: int):
        # These damage reactions are not attacks and resolve before the KO group.
        if damage <= 0 or defender is not self.players[1-self.current].active:
            return
        if defender.ability == 'body_trap':
            attacker.damage += 20
            self.log.append('Body Trap: 20')
        if defender.tool and defender.tool.effect == 'giant_bomb' and damage >= 120:
            attacker.damage += 80
            self.log.append('Giant Bomb: 80')
        if defender.ability == 'reflexive_retaliation':
            attacker.damage += 30
            self.log.append(f'P{1-self.current} Reflexive Retaliation: 30 damage to {attacker.card.name}')
        if defender.tool is not None and defender.tool.effect == 'rocky_helmet':
            attacker.damage += 20
            self.log.append(f'P{1-self.current} Rocky Helmet: 20 damage to {attacker.card.name}')
        if defender.tool is not None and defender.tool.effect == 'poison_barb':
            shield = self._special_condition_shield(self.players[self.current], attacker)
            if shield:
                self.log.append(f'P{self.current} {shield}: prevents Poison from Poison Barb on {attacker.card.name}')
            else:
                attacker.poisoned = True
                self.log.append(f'P{1-self.current} Poison Barb: P{self.current} {attacker.card.name} now Poisoned')
        if defender.cursed_jewel_turn == self.turn:
            defender.cursed_jewel_turn = -1
            attacker.damage += 40
            self.log.append(f'P{1-self.current} Cursed Jewel: 40 damage to {attacker.card.name}')

    def fighting_attack_bonuses(self, attacker: InPlay, defender: InPlay, owner: Player):
        if not attacker.card.has_type('fighting'):
            return ()
        bonuses = [('Fighting Coach', 20 * sum(m.ability == 'fighting_coach' for m in owner.all_in_play()))]
        if defender.card.is_ex:
            if owner.korrina_boost:
                bonuses.append(('Korrina', 30))
            if self.stadium is not None and self.stadium.effect == 'arena_of_antiquity':
                bonuses.append(('Arena of Antiquity', 20))
        return tuple((name, amount) for name, amount in bonuses if amount)

    @classmethod
    def secret_guidance_priority(cls, bench: list[InPlay]) -> list[InPlay]:
        """Three hypothetical recipients, chosen from public information before coins.

        Prioritize reaching payable, strong attacks. A target may receive several
        attachments; if everything is already powered, use a deterministic fallback.
        """
        eligible = [mon for mon in bench if mon.card.has_type('psychic')]
        if not eligible:
            return []
        extra = [0] * len(eligible)
        recipients = []
        for _ in range(3):
            def value(index):
                mon = eligible[index]
                trial = InPlay(mon.card, energy=[*mon.energy, *(['psychic'] * extra[index])])
                payable = max((atk.damage for atk in mon.available_attacks if cls.can_pay_energy(trial, atk)), default=0)
                trial.energy.append('psychic')
                best = 0
                for atk in mon.available_attacks:
                    if atk.damage <= payable:
                        continue
                    need = Counter(kind for kind in atk.cost if kind != 'colorless')
                    paid = Counter(trial.energy)
                    if any(need[kind] > paid[kind] for kind in need if kind != 'psychic'):
                        continue
                    remaining = max(0, len(atk.cost)-len(trial.energy), need['psychic']-paid['psychic'])
                    best = max(best, (atk.damage - payable) / (remaining + 1))
                return best, -len(trial.energy), mon.max_hp - mon.damage, -index
            chosen = max(range(len(eligible)), key=value)
            extra[chosen] += 1
            recipients.append(eligible[chosen])
        return recipients

    @classmethod
    def secret_guidance_value(cls, bench: list[InPlay]) -> float:
        # Expected useful attachments; evaluates 1/2/3 prefixes with P(H>=k),
        # never consults Battle.rng or any hidden opposing state.
        priority = cls.secret_guidance_priority(bench)
        added: Counter[int] = Counter()
        result = 0.0
        for target, probability in zip(priority, (0.875, 0.5, 0.125)):
            added[id(target)] += 1
            useful = any(
                a.damage > 0 and len(a.cost) >= len(target.energy)+added[id(target)]
                and set(a.cost).issubset(set(target.energy)|{'psychic','colorless'})
                for a in target.available_attacks
            )
            result += probability * (47 if useful else 6)
        return result

    @staticmethod
    def remove_typed_self_discard(energy: list[str], attack: Attack) -> tuple[str, int]:
        kind, amount = TYPED_SELF_DISCARD[attack.effect]
        for _ in range(amount):
            energy.remove(kind)
        return kind, amount

    @staticmethod
    def scorching_discards(energy: list[str], attack: Attack) -> list[str]:
        remaining = Counter(energy)
        required = Counter(kind for kind in attack.cost if kind != 'colorless')
        result = []
        for _ in range(2):
            options = [kind for kind, amount in remaining.items() if amount > 0]
            kind = max(options, key=lambda k: (remaining[k] - required[k], k))
            remaining[kind] -= 1
            result.append(kind)
        return result

    @staticmethod
    def fantasia_force_recipients(player: Player) -> tuple[InPlay, ...]:
        eligible = [mon for mon in player.all_in_play() if mon.card.has_type('psychic')]
        if not eligible:
            return ()
        # Policy: first power a legitimate next attacker, preferring Diancie
        # when it is present; put any spare Energy on the healthiest attacker.
        def priority(mon):
            payable = [a for a in mon.card.attacks if all(t in ('psychic', 'colorless') for t in a.cost)]
            power = max((a.damage for a in payable), default=0)
            needed = any(not Battle.can_pay_energy(mon, a) and all(t in ('psychic', 'colorless') for t in a.cost)
                         for a in payable)
            return needed, mon.card.name == 'Mega Diancie ex', power, mon.max_hp - mon.damage
        recipient = max(eligible, key=priority)
        return (recipient,) * 3

    def energizer_wheel_recipient(self, owner: Player) -> InPlay | None:
        """Choose using the board and own hand only; two Energy stay together."""
        def value(mon):
            old = mon.energy
            trial = InPlay(mon.card, energy=[*old, 'darkness', 'darkness'])
            def quality(attacks, holder):
                best = 0
                for move in attacks:
                    missing = Counter(k for k in move.cost if k != 'colorless') - Counter(holder.energy)
                    if any(k != 'darkness' for k in missing):
                        continue
                    gap = max(sum(missing.values()), len(move.cost) - len(holder.energy), 0)
                    best = max(best, move.damage / (1 + gap))
                return best
            board_moves = self.available_attacks(mon, owner.all_in_play())
            old_power, new_power = quality(board_moves, mon), quality(board_moves, trial)
            for evo in owner.hand:
                if (evo.kind == 'pokemon' and evo.stage == mon.card.stage + 1
                        and evo.evolves_from.casefold() == mon.card.name.casefold()):
                    old_power = max(old_power, 0.75 * quality(evo.attacks, mon))
                    new_power = max(new_power, 0.75 * quality(evo.attacks, trial))
            return new_power - old_power, new_power, mon.max_hp - mon.damage

        return max(owner.bench, key=value, default=None)

    @staticmethod
    def feather_discard_choice(player: Player) -> Card | None:
        # Preserve useful evolutions, new Basics and strong draws. Never consult
        # the hidden deck content or order for the default discard.
        board = player.all_in_play()
        hand = Counter(c.id for c in player.hand)
        def value(card: Card):
            needed_evolution = card.kind == 'pokemon' and card.stage > 0 and any(
                mon.card.name.casefold() == card.evolves_from.casefold() for mon in board)
            useful_basic = card.kind == 'pokemon' and card.stage == 0 and len(player.bench) < 3
            if needed_evolution:
                score = 80
            elif useful_basic:
                score = 55
            elif card.effect in ('research', 'copycat', 'monochrome'):
                score = 50
            elif card.kind == 'tool':
                score = 30 if any(m.tool is None for m in board) else 10
            else:
                score = {'pokemon': 24, 'supporter': 32, 'item': 29, 'stadium': 27}.get(card.kind, 20)
            return score - 12 * (hand[card.id] > 1)
        return min(player.hand, key=value, default=None)

    @staticmethod
    def has_attack_resources(player: Player, attack: Attack) -> bool:
        # A Feather attempt without a card is legal but explicitly does nothing.
        return attack.effect != 'supernatural_feather' or len(player.hand) > 0

    def ice_blade_target(self, owner: int, attack: Attack, targets: list[InPlay]) -> InPlay:
        attacker, foe = self.players[owner].active, self.players[1-owner]
        def value(mon):
            amount = self._attack_damage_to(1-owner, mon, attack.damage, attacker.card,
                                            apply_weakness=mon is foe.active, preview=True)
            remaining = mon.max_hp-mon.damage
            return (mon.card.points if amount >= remaining else 0, min(amount, remaining),
                    -remaining, mon is foe.active)
        return max(targets, key=value)

    def attack(self, selected: Attack, target: InPlay | None = None,
               bench_targets: tuple[InPlay,...] | None = None, *, sacrifice: InPlay | None = None,
               energy_targets: tuple[InPlay, ...] | None = None, discard_card: Card | None = None):
        i = self.current
        self._require_action(i)
        self._direct_attack_kos = set()
        me, them = self.players[i], self.players[1-i]
        if not me.active or not them.active or selected not in self.available_attacks(me.active, me.all_in_play()):
            raise RuleError('Illegal attack')
        if not me.active.can_attack:
            raise RuleError(f'An {me.active.status.capitalize()} Pokémon cannot attack')
        if not self.can_pay_energy(me.active, selected, them.active,
                                   attack_supporter=me.active_damage_supporter):
            raise RuleError('Attack energy cost unpaid')
        if discard_card is not None and (selected.effect != 'supernatural_feather'
                                         or not any(discard_card is c for c in me.hand)):
            raise RuleError('Supernatural Feather requires a chosen card in your own hand')
        if sacrifice is not None:
            if (selected.effect != 'chase_order' or not any(sacrifice is m for m in me.bench)
                    or sacrifice.card.stage != 0 or not sacrifice.card.has_type('grass')):
                raise RuleError('Chase Order may discard only your Benched Basic Grass Pokémon')
        if energy_targets is not None:
            eligible = [mon for mon in me.all_in_play() if mon.card.has_type('psychic')]
            if (selected.effect != 'fantasia_force' or len(energy_targets) != 3
                    or any(not any(mon is own for own in eligible) for mon in energy_targets)):
                raise RuleError('Fantasia Force needs three allocations to your Psychic Pokémon')
        if selected.effect == 'energizer_wheel' and (bench_targets is not None
                or (target is not None and not any(target is mon for mon in me.bench))):
            raise RuleError('Energizer Wheel requires one own Benched Pokémon')
        if selected.effect == 'zone_water_one_bench' and target is not None and not any(
                target is mon for mon in me.bench):
            raise RuleError('Choose one Pokémon on your own Bench')
        if selected.effect == 'psy_turbo_one_psychic' and target is not None and not any(
                target is mon and mon.card.has_type('psychic') for mon in me.bench):
            raise RuleError('Psy Turbo can choose only one of your Benched Psychic Pokémon')
        if selected.effect == 'secret_guidance':
            eligible = [mon for mon in me.bench if mon.card.has_type('psychic')]
            if target is not None or (bench_targets is not None and (
                    len(bench_targets) != (3 if eligible else 0) or
                    any(not any(mon is own for own in eligible) for mon in bench_targets))):
                raise RuleError('Secret Guidance requires a three-slot plan of your Benched Psychic Pokémon')
        if selected.effect in C2_ATTACKS:
            if bench_targets is not None:
                if (selected.effect != 'dragon_darts' or len(bench_targets) != min(2,len(them.all_in_play()))
                        or len(set(map(id,bench_targets))) != len(bench_targets)
                        or any(not any(t is mon for mon in them.all_in_play()) for t in bench_targets)):
                    raise RuleError('Invalid Dragon Darts targets')
            if target is not None:
                pool = ([m for m in me.bench if m.card.has_type('water')] if selected.effect == 'turbo_shark' else
                        me.bench if selected.effect == 'volt_switch' else
                        them.bench if selected.effect in ('tornado_shot','alluring_fireball') else [])
                if (not any(target is m for m in pool)
                        or selected.effect == 'volt_switch' and not target.card.has_type('lightning')):
                    raise RuleError('Illegal C2 target')
        if me.active.status == 'confused':
            heads = self.rng.choice((True, False))  # Not a card effect flip; Will does not apply.
            self.log.append(f'P{i} Confusion: {"heads" if heads else "tails"}')
            if not heads:
                # Pocket does not deal self-damage for a failed Confusion flip.
                self.end_turn()
                return
        if me.active.mirror_shot_pending:
            me.active.mirror_shot_pending = False
            heads = self.rng.choice((True,False))
            self.log.append(f'P{i} Mirror Shot restriction: {"heads" if heads else "tails"}')
            if not heads:
                self.end_turn()
                return
        valid = ('', 'discard_2_global_random', 'heal_self_30', 'sunny_wind', 'coin_bonus_30',
                 'bench_plus_30', 'snipe_20_bench', 'recoil_20',
                 'discard_opponent_supporter', 'item_lock_next_turn', 'sleep_active',
                 'soothing_lullaby', 'supernatural_feather',
                 'both_benches_times_20', 'fire_extra_2_plus_60', 'recoil_50', 'head_smash_recoil', 'merciless_strike', 'frenzied_blade',
                 'water_snipe_130_discard', 'ice_blade', 'mirror_shot',
                 'lightning_each_plus_20','basic_plus_50','discard_all_self_energy',
                 'draw_1','zone_water_one_bench','zone_water_to_two_bench','cursed_jewel',
                 'zone_lightning_to_self','discard_2_lightning','snipe_10_bench',
                 'lightning_board_4_plus_70','evolution_plus_80','search_colorless_1','bench_only_30','bench_only_50',
                 'astonish_shuffle','poison_and_sleep','trainer_lock_next_turn','stiffen','discard_fire_1_burn','burn_if_stadium','lock_retreat','discard_grass_1_poison','two_coins_30_each','rabbit_jumping','psychic_blaster',
                 'coin_paralyze',*ALL_BENCH_HIT,'own_point_bonus_30','amass_fighting_2','crushing_rampage','against_ex_plus_30','extra_fighting_plus_50','teary_attack','search_rockruff_evolution','teleport','amass_metal_1','recoil_10',
                 'chase_order','three_coins_20_each','both_active_energy_5','stadium_plus_40','slam_20_twice','falling_edge',
                 'find_friend_any','call_family_basic','fire_fang_incineroar','scar_charged_smash','brave_buddies','gold_breaker','feisty_flames','enhanced_blade','power_press_fighting','search_eevee_evolution','honey_rush','exciting_voltage','puppy_pile')
        valid += ('earthquake', 'world_wrecker', 'continuous_steps', 'discard_1_self_random', 'discard_2_self_random', 'tail_strike',
                  'scorching_interruption', 'mega_burst', 'growth_spurt', 'synthesis', 'long_neck_hammering',
                  *TYPED_SELF_DISCARD, 'brick_break', 'stompy_jammer', 'severe_gas', 'energizer_wheel')
        dragonite_effects = ('crackly_toss', 'splashy_toss', 'toasty_toss', 'skys_blessing', *METEOR_PROFILES)
        psychic_effects = ('zone_psychic_to_two_bench', 'psychic_board_plus_20', 'hexing_flight', 'secret_guidance', 'fantasia_force', 'confuse_active', 'psy_turbo_one_psychic')
        if selected.effect not in C2_ATTACKS and selected.effect not in valid + dragonite_effects + psychic_effects + ('rapid_smashers', 'shredding_claw', 'opponent_ability_plus_40', 'own_tools_times_40', 'opponent_energy_plus_30', 'prickly_powder', 'insatiable_striking'):
            raise UnsupportedEffect('Attack effect requires handler')
        discount = self.barry_discount(me.active, selected, them.active, me.active_damage_supporter)
        if discount:
            self.log.append(f'P{i} Barry: saves {discount} Colorless Energy for {me.active.card.name} — {selected.name}')
        if selected.effect == 'secret_guidance':
            # Lock the deterministic allocation preference before random draws.
            recipients = self.secret_guidance_priority(me.bench) if bench_targets is None else bench_targets
            heads = sum(self._effect_coin(i, selected.name) for _ in range(3))
            self.log.append(f'P{i} {me.active.card.name} uses {selected.name}, 0 damage to P{1-i} Active {them.active.card.name}')
            self.log.append(f'P{i} Secret Guidance: {heads} heads')
            for mon in recipients[:heads]:
                self._zone_attach(i, mon, 'psychic', selected.name)
            self.end_turn()
            return
        if selected.effect == 'ascension':
            candidates = self._deck_evolution_candidates(me, me.active)
            if candidates:
                self._evolve_from_deck(i, me.active, candidates, selected.name)
                self.rng.shuffle(me.deck)
            else:
                self.log.append('Ascension: no evolution in deck')
            self.end_turn()
            return
        if selected.effect in ('spread_40','dragon_darts'):
            return self._c2_spread(i, selected, bench_targets)
        if selected.effect == 'alluring_fireball':
            if not them.bench or self._prevent_opposing_attack_effect(1-i, them.active, selected.name):
                self.end_turn()
                return
            incoming = target or min(them.bench, key=lambda m: m.max_hp-m.damage)
            if self._prevent_opposing_attack_effect(1-i, incoming, selected.name):
                self.end_turn()
                return
            self._swap_c2(them, incoming)
            target = None
        if selected.effect in dragonite_effects:
            if bench_targets is not None:
                raise RuleError('Bench targets only supported for Oceanic Gift')
            if selected.effect in METEOR_PROFILES:
                if target is not None:
                    raise RuleError('Meteor targets are random')
                self._resolve_meteor(i, selected)
            else:
                self._resolve_dragonite_charge(i, selected, target)
            self._resolve_attack_knockouts()
            self.end_turn()
            return
        if selected.effect == 'teleport':
            if bench_targets is not None:
                raise RuleError('Bench targets only supported for Oceanic Gift')
            if target is not None and not any(target is mon for mon in me.bench):
                raise RuleError('Teleport target must be your Benched Pokémon')
            old = me.active
            self.log.append(f'P{i} {old.card.name} uses {selected.name}, 0 damage to P{1-i} Active {them.active.card.name}')
            if me.bench:
                if target is None:
                    target = max(me.bench, key=lambda m: (len(m.energy), m.max_hp-m.damage))
                old.clear_active_effects()
                me.bench.remove(target)
                self._move_to_active(me, target)
                me.bench.append(old)
                self.log.append(f'P{i} Teleport: {old.card.name} -> {target.card.name}')
            self.end_turn()
            return
        if selected.effect == 'ice_blade':
            if bench_targets is not None or (target is not None and
                    not any(target is mon for mon in them.all_in_play())):
                raise RuleError('Ice Blade needs exactly one opposing Pokémon in play')
            if target is None:
                target = self.ice_blade_target(i, selected, them.all_in_play())
            active_hit = target is them.active
            amount = self._attack_damage_to(1-i, target, selected.damage, me.active.card,
                                            apply_weakness=active_hit)
            target.damage += amount
            spot = 'Active' if active_hit else 'Bench'
            self.log.append(f'P{i} {me.active.card.name} uses {selected.name}, {amount} damage to P{1-i} {spot} {target.card.name}')
            self._resolve_attack_retaliation(target, me.active, amount)
            self._trigger_dark_pendant(target, amount)
            self._resolve_attack_knockouts()
            self.end_turn()
            return
        if selected.effect == 'water_snipe_130_discard':
            if target is None:
                target = min(them.all_in_play(), key=lambda x:(x.max_hp-x.damage, x.card.points))
            if target not in them.all_in_play():
                raise RuleError('Diving Icicles target must be an opposing Pokémon in play')
            count = me.active.energy.count('water')
            me.energy_discard.update(['water']*count)
            me.active.energy = [e for e in me.active.energy if e != 'water']
            self.log.append(f'P{i} {me.active.card.name} Diving Icicles: discards {count} Water Energy')
            amount = 130
            # Damage to an attacker-selected Pokémon; Bench does not take Weakness.
            amount = self._attack_damage_to(1-i, target, amount, me.active.card, apply_weakness=(target is them.active))
            target.damage += amount
            self.log.append(f'P{i} Diving Icicles: {amount} damage to P{1-i} {target.card.name}')
            self._resolve_attack_retaliation(target, me.active, amount)
            self._trigger_dark_pendant(target, amount)
            self._resolve_attack_knockouts()
            self.end_turn()
            return
        if target is not None and selected.effect not in ('energizer_wheel', 'psy_turbo_one_psychic', 'zone_water_one_bench', 'volt_switch', 'tornado_shot', 'turbo_shark') and (
                selected.effect not in ('snipe_10_bench', 'snipe_20_bench', 'bench_only_30', 'bench_only_50')
                or not any(target is mon for mon in them.bench)):
            raise RuleError('Explicit target must be an opposing Benched Pokémon for this attack')
        if selected.effect == 'zone_lightning_to_self' and 'lightning' not in me.energy_types:
            raise RuleError('Charge requires Lightning Energy Zone')
        zone_gifts = ('zone_water_to_two_bench', 'zone_psychic_to_two_bench')
        if bench_targets is not None and selected.effect not in zone_gifts:
            raise RuleError('Bench targets only supported for gifts')
        if selected.effect in zone_gifts:
            energy = 'water' if selected.effect == 'zone_water_to_two_bench' else 'psychic'
            if energy == 'water' and 'water' not in me.energy_types:
                raise RuleError('Oceanic Gift needs Water Energy Zone')
            eligible = me.bench
            if bench_targets is None:
                recipients = sorted(eligible, key=lambda mon:(len(mon.energy),-mon.max_hp))[:2]
            else:
                recipients = list(bench_targets)
                if len(recipients) != min(2,len(eligible)) or any(
                        all(mon is not own for own in eligible) for mon in recipients
                ) or len({id(mon) for mon in recipients}) != len(recipients):
                    raise RuleError(f'{selected.name} needs distinct own Benched Pokémon')
            for mon in recipients:
                self._zone_attach(i,mon,energy,selected.name)
                if self.finished: break
            self.log.append(f'P{i} {me.active.card.name} uses {selected.name}, 0 damage to P{1-i} Active {them.active.card.name}')
            self.log.append(f'P{i} {me.active.card.name} {selected.name} gives {len(recipients)} {energy.title()} Energy')
            self._resolve_attack_knockouts()
            self.end_turn()
            return
        if selected.effect == 'hexing_flight' and me.active.entered_active_at != self.turn:
            self.log.append(f'P{i} {me.active.card.name} uses {selected.name}, 0 damage to P{1-i} Active {them.active.card.name}')
            self.log.append(f'P{i} Hexing Flight: failed, no Bench-to-Active movement this turn')
            self.end_turn()
            return
        # These attacks do not damage the opposing Active. Resolve them before
        # direct damage modifiers so e.g. Eevee Bag cannot invent Active damage.
        if selected.effect in ('search_colorless_1', 'search_rockruff_evolution', 'bench_only_30', 'bench_only_50',
                               'astonish_shuffle', 'find_friend_any', 'call_family_basic', 'search_eevee_evolution'):
            self.log.append(f'P{i} {me.active.card.name} uses {selected.name}, 0 damage to P{1-i} Active {them.active.card.name}')
            if selected.effect == 'astonish_shuffle':
                heads = self._effect_coin(i, selected.name)
                if heads and them.hand:
                    card = them.hand.pop(self.rng.randrange(len(them.hand)))
                    them.deck.append(card)
                    self.rng.shuffle(them.deck)
                    self.log.append(f'P{i} Astonish: heads, reveals and shuffles {card.name}')
                else:
                    self.log.append(f'P{i} Astonish: {"heads (empty hand)" if heads else "tails"}')
            elif selected.effect == 'find_friend_any':
                eligible = [idx for idx, card in enumerate(me.deck) if card.kind == 'pokemon'] if len(me.hand) < 10 else []
                if eligible:
                    card = me.deck.pop(self.rng.choice(eligible))
                    me.hand.append(card)
                    self.log.append(f'P{i} Find a Friend: finds {card.name} for hand')
                else:
                    self.log.append(f'P{i} Find a Friend: no Pokémon added (hand full or no target in deck)')
            elif selected.effect == 'call_family_basic':
                eligible = [idx for idx, card in enumerate(me.deck)
                            if card.kind == 'pokemon' and card.stage == 0] if len(me.bench) < 3 else []
                if eligible:
                    card = me.deck.pop(self.rng.choice(eligible))
                    # This is a deck-to-Bench placement, not playing the card
                    # from the hand. Don't dispatch Legendary Drive or similar.
                    me.bench.append(InPlay(card, entered_at=self.turn,
                                           starting_plains=bool(self.stadium and self.stadium.effect == 'starting_plains')))
                    self._refresh_soothing_wind(i)
                    self.log.append(f'P{i} Call for Family: benches {card.name} from deck')
                else:
                    self.log.append(f'P{i} Call for Family: no Pokémon added (Bench full or no Basic in deck)')
            elif selected.effect in ('search_rockruff_evolution', 'search_eevee_evolution'):
                parent = 'rockruff' if selected.effect == 'search_rockruff_evolution' else 'eevee'
                eligible = [idx for idx, card in enumerate(me.deck)
                            if card.kind == 'pokemon' and card.evolves_from.casefold() == parent
                            ] if len(me.hand) < 10 else []
                if eligible:
                    me.hand.append(me.deck.pop(self.rng.choice(eligible)))
                self.log.append(f'P{i} Signs of Evolution: {int(bool(eligible))} {parent.title()} Evolution added')
            elif selected.effect == 'search_colorless_1':
                eligible = [idx for idx, card in enumerate(me.deck) if card.kind == 'pokemon'
                            and card.has_type('colorless')] if len(me.hand) < 10 else []
                if eligible:
                    me.hand.append(me.deck.pop(self.rng.choice(eligible)))
                self.log.append(f'P{i} Find a Friend: {int(bool(eligible))} Colorless Pokémon added')
            elif them.bench:
                base = 50 if selected.effect == 'bench_only_50' else 30

                def bench_hit_value(mon):
                    damage = self.attack_damage_after_tool(mon, base, me.active.card)
                    remaining = mon.max_hp - mon.damage
                    return (mon.card.points if damage >= remaining else 0, min(damage, remaining), -remaining)
                victim = target if target is not None else max(them.bench, key=bench_hit_value)
                amount = self._attack_damage_to(1-i, victim, base, me.active.card)
                victim.damage += amount
                self.log.append(f'P{i} {selected.name}: {amount} damage to P{1-i} Bench {victim.card.name}')
            self._resolve_attack_knockouts()
            self.end_turn()
            return
        if selected.effect == 'supernatural_feather':
            if not me.hand:
                self.log.append(f'P{i} Supernatural Feather: no hand card; attack does nothing')
                self.log.append(f'P{i} {me.active.card.name} uses {selected.name}, 0 damage to P{1-i} Active {them.active.card.name}')
                self.end_turn()
                return
            chosen = discard_card if discard_card is not None else self.feather_discard_choice(me)
            card = me.hand.pop(next(j for j, candidate in enumerate(me.hand) if candidate is chosen))
            if card.kind == 'pokemon':
                me.discarded_pokemon.append(card)
            elif card.kind == 'tool':
                me.discarded_tools.append(card)
            elif card.kind == 'item':
                me.discarded_items.append(card)
            self.log.append(f'P{i} Supernatural Feather: discards {card.name} from hand')
        if selected not in me.active.card.attacks:
            source = 'Memory Light' if selected in me.active.available_attacks else 'Time Recall'
            self.log.append(f'P{i} {source}: {me.active.card.name} uses inherited {selected.name}')
        damage = self._c2_damage(selected, me, them) if selected.effect in C2_ATTACKS else selected.damage
        if selected.effect == 'puppy_pile':
            revealed = [c for c in [*(mon.card for mon in me.all_in_play()), *me.hand] if self.has_puppy_pile(c)]
            damage = 20 * len(revealed)
            self.log.append(f'P{i} Puppy Pile: reveals {len(revealed)} qualifying Pokémon'
                            + (': ' + ', '.join(c.name for c in revealed) if revealed else ''))
        if selected.effect == 'insatiable_striking':
            bonus = me.active.insatiable_striking_bonus(selected, self.turn)
            damage += bonus
            me.active.insatiable_striking_turn = self.turn + 2
            if bonus:
                self.log.append(f'P{i} Insatiable Striking: +40 from the previous own turn')
        if selected.effect == 'shredding_claw':
            heads = 0
            for _ in range(1024):
                if not self._effect_coin(i, selected.name):
                    break
                heads += 1
            else:
                raise RuleError('Shredding Claw coin sequence exceeded safety limit')
            damage += 50 * heads
            self.log.append(f'P{i} Shredding Claw: {heads} heads before tails')
        if selected.effect == 'opponent_ability_plus_40' and them.active.ability:
            damage += 40
            self.log.append(f'P{i} Cosmic Tackle: adds 40 for defending Ability')
        if selected.effect == 'own_tools_times_40':
            count = sum(mon.tool is not None for mon in me.all_in_play())
            damage = 40 * count
            self.log.append(f'P{i} Dede-Circuit: {count} own Tools, {damage} base damage')
        if selected.effect == 'opponent_energy_plus_30':
            extra = 30 * len(them.active.energy)
            damage += extra
            self.log.append(f'P{i} Psychic: adds {extra} from opposing Active Energy')
        if selected.effect == 'chase_order' and sacrifice is not None:
            # This is a discard, not a knockout; the opponent gets no points.
            slot = next(j for j, m in enumerate(me.bench) if sacrifice is m)
            me.bench.pop(slot)
            me.discarded_bench_cards.extend([*sacrifice.pre_evolutions, sacrifice.card])
            self._record_discarded_stack(me, [*sacrifice.pre_evolutions, sacrifice.card])
            me.energy_discard.update(sacrifice.energy)
            self._discard_tool(i, sacrifice)
            self.log.append(f'P{i} Chase Order: discards Benched {sacrifice.card.name}; +70 damage')
            damage += 70
        if selected.effect == 'three_coins_20_each':
            heads = sum(self._effect_coin(i, selected.name) for _ in range(3))
            damage = 20 * heads
            self.log.append(f'P{i} Triple Slap: {heads} heads out of 3')
        if selected.effect == 'both_active_energy_5' and len(me.active.energy) + len(them.active.energy) >= 5:
            damage += 60
            self.log.append(f'P{i} Energized Leaves: +60 (5+ Energy on the two Active Pokémon)')
        if selected.effect == 'stadium_plus_40' and self.stadium is not None:
            damage += 40
            self.log.append(f'P{i} Dual Impact: +40 with {self.stadium.name} in play')
        if selected.effect == 'feisty_flames' and me.active.damage > 0:
            damage += 70
            self.log.append(f'P{i} Feisty Flames: +70 while damaged')
        if selected.effect == 'enhanced_blade' and me.active.tool is not None:
            damage += 30
            self.log.append(f'P{i} {selected.name}: +30 with Pokémon Tool')
        if selected.effect == 'exciting_voltage' and me.active.energy.count('lightning') >= selected.cost.count('lightning') + 2:
            damage += 80
            self.log.append(f'P{i} {selected.name}: +80 with 2 extra Lightning Energy')
        if selected.effect == 'power_press_fighting' and me.active.energy.count('fighting') >= 4:
            damage += 60
            self.log.append(f'P{i} Power Press: +60 with 3 extra Fighting Energy')
        if selected.effect == 'honey_rush':
            count = sum(card.effect == 'sweet_honey' and card.name == 'Sweet Honey' for card in me.hand)
            damage = 50 * count
            self.log.append(f'P{i} Honey Rush: reveals {count} Sweet Honey')
        if selected.effect == 'scar_charged_smash' and me.active.damage > 0:
            damage += 60
            self.log.append(f'P{i} Scar-Charged Smash: +60 while damaged')
        if selected.effect == 'brave_buddies' and me.supporter_used:
            damage += 50
            self.log.append(f'P{i} Brave Buddies: +50 after Supporter')
        if selected.effect == 'gold_breaker' and them.active.card.is_ex:
            damage += 90
            self.log.append(f'P{i} Gold Breaker: +90 against opposing Pokémon ex')
        if selected.effect == 'against_ex_plus_30' and them.active.card.is_ex:
            damage += 30
            self.log.append(f'P{i} Fighting Fist: +30 against opposing Pokémon ex')
        if selected.effect == 'extra_fighting_plus_50' and me.active.energy.count('fighting') >= 3:
            damage += 50
            self.log.append(f'P{i} Fighting Pulse: +50 with extra Fighting Energy')
        clemont_bonus = (me.clemont_damage_bonus
                         if me.active.card.name in ('Magneton', 'Heliolisk') else 0)
        if selected.effect == 'own_point_bonus_30':
            damage += 30 * me.points
            self.log.append(f'P{i} Lightning Accelerator: +{30 * me.points} from {me.points} point(s)')
        if selected.effect == 'psychic_blaster':
            flips = me.active.energy.count('psychic')
            heads = sum(self._effect_coin(i, selected.name) for _ in range(flips))
            damage = selected.damage * heads
            self.log.append(f'P{i} Psychic Blaster: {heads} heads out of {flips} Psychic Energy')
        if selected.effect == 'rabbit_jumping':
            tosses = self.rabbit_jump_tosses(me.all_in_play())
            heads = sum(self._effect_coin(i, selected.name) for _ in range(tosses))
            damage = selected.damage * heads
            self.log.append(f'P{i} Rabbit Jumping: {heads} heads out of {tosses}')
        if selected.effect == 'rapid_smashers':
            heads = sum(self._effect_coin(i, selected.name) for _ in range(2))
            damage = 90 * heads
            self.log.append(f'P{i} Rapid Smashers: {heads} heads out of 2')
        if selected.effect == 'continuous_steps':
            for heads in range(1024):
                if not self._effect_coin(i, selected.name):
                    break
            else:
                raise RuleError('Continuous Steps coin sequence exceeded safety limit')
            damage = selected.damage * heads
            self.log.append(f'P{i} Continuous Steps: {heads} heads before tails')
        if selected.effect == 'slam_20_twice':
            heads = sum(self._effect_coin(i, selected.name) for _ in range(2))
            damage = 20 * heads
            self.log.append(f'P{i} Slam: {heads} heads out of 2')
        if selected.effect == 'two_coins_30_each':
            heads = sum(self._effect_coin(i, selected.name) for _ in range(2))
            damage = 30 * heads
            self.log.append(f'P{i} Double Headbutt: {heads} heads out of 2')
        if selected.effect == 'tail_strike':
            heads = self._effect_coin(i, selected.name)
            damage += 20 if heads else 0
            self.log.append(f'P{i} {selected.name}: {"heads" if heads else "tails"}')
        if selected.effect in ('mega_burst', 'scorching_interruption'):
            discarded = ([e for e in me.active.energy if e in ('fire', 'lightning')]
                         if selected.effect == 'mega_burst'
                         else self.scorching_discards(me.active.energy, selected))
            for kind in discarded:
                me.active.energy.remove(kind)
                me.energy_discard[kind] += 1
            if selected.effect == 'mega_burst':
                damage = len(discarded) * selected.damage
            self.log.append(f'P{i} {selected.name}: discards {", ".join(discarded)} Energy')
        if selected.effect == 'coin_bonus_30':
            heads = self._effect_coin(i, selected.name)
            self.log.append(f'P{i} coin flip: {"heads" if heads else "tails"}')
            if heads:
                damage += 30
        if selected.effect == 'bench_plus_30':
            damage += 30 * len(me.bench)
        if selected.effect in ('both_benches_times_20', 'frenzied_blade'):
            damage = (damage if selected.effect == 'frenzied_blade' else 0) + 20 * (len(me.bench) + len(them.bench))
        if selected.effect == 'merciless_strike' and them.active.damage > 0:
            damage += 50
        if selected.effect == 'lightning_each_plus_20':
            damage += 20 * me.active.energy.count('lightning')
        if selected.effect == 'basic_plus_50' and them.active.card.stage == 0:
            damage += 50
        if selected.effect == 'evolution_plus_80' and them.active.card.stage > 0:
            damage += 80
            self.log.append(f'P{i} Clean Hit: +80 against evolved Active')
        if (me.eevee_attack_bonus and me.active.card.evolves_from.casefold() == 'eevee'
                and damage >= 0):
            damage += me.eevee_attack_bonus
        if (self.stadium and self.stadium.effect == 'training_area'
                and me.active.card.stage == 1 and damage > 0):
            damage += 10
        if selected.effect == 'fire_extra_2_plus_60':
            # Blazing Beatdown needs two *additional* Fire on top of RR cost.
            if Counter(me.active.energy)['fire'] >= 4:
                damage += 60
        if (selected.effect == 'lightning_board_4_plus_70'
                and sum(mon.energy.count('lightning') for mon in me.all_in_play()) >= 4):
            damage += 70
            self.log.append(f'P{i} High-Voltage Cannon: +70 with 4+ Lightning Energy in play')
        if selected.effect == 'psychic_board_plus_20':
            extra = 20 * sum(mon.energy.count('psychic') for mon in me.all_in_play())
            damage += extra
            self.log.append(f'P{i} Brilliant Storm: +{extra} damage from Psychic Energy in play')
        if damage > 0:
            damage += clemont_bonus
        adjusted = self.light_ball_damage(me.active, damage)
        if adjusted > damage:
            self.log.append(f'P{i} Light Ball: +30 damage to opposing Active')
        damage = adjusted
        if damage > 0:
            for source, bonus in self.fighting_attack_bonuses(me.active, them.active, me):
                damage += bonus
                self.log.append(f'P{i} {source}: +{bonus} damage to opposing Active')
        damage = self._attack_damage_to(1-i, them.active, damage, me.active.card, apply_weakness=True,
                                        ignore_defender_effects=selected.effect == 'brick_break')
        struck_active = them.active
        struck_active.damage += damage
        self.log.append(f'P{i} {me.active.card.name} uses {selected.name}, {damage} damage to P{1-i} Active {them.active.card.name}')
        if selected.effect == 'scorching_interruption':
            me.active.scorching_guard = True
            self.log.append(f'P{i} Scorching Interruption: {me.active.card.name} takes 30 less attack damage next opposing turn')
        if selected.effect == 'stiffen':
            me.active.stiffened = True
            self.log.append(f'P{i} Stiffen: {me.active.card.name} takes 20 less attack damage next opposing turn')
        if selected.effect == 'cursed_jewel':
            me.active.cursed_jewel_turn = self.turn + 1
        self._resolve_attack_retaliation(them.active, me.active, damage)
        veil_blocks = lambda: self._prevent_opposing_attack_effect(1-i, them.active, selected.name)
        if (selected.effect == 'prickly_powder' and them.active.damage < them.active.max_hp
                and not veil_blocks()):
            them.active.ability_suppressed = True
            self.log.append(f'P{i} Prickly Powder: suppresses Abilities on {them.active.card.name}')
        if selected.effect == 'item_lock_next_turn':
            them.item_locked = True
        condition_shield = self._special_condition_shield(them, them.active)
        if selected.effect == 'mystic_flare' and not condition_shield and not veil_blocks():
            self.log.append('Mystic Flare: Burned and Confused')
            them.active.burned = True
            them.active.set_special_status('confused')
        if (selected.effect == 'zip_zap' and me.active.entered_active_at == self.turn
                and not condition_shield and not veil_blocks()):
            them.active.set_special_status('paralyzed')
        if selected.effect == 'armor_press':
            me.active.scorching_guard = True
        if selected.effect == 'training' and 'fighting' in me.energy_types:
            self._zone_attach(i, me.active, 'fighting', selected.name)
        if selected.effect == 'dual_draw':
            self.draw(i)
            self.draw(1-i)
        if selected.effect == 'goal_saving':
            them.no_points_turn = self.turn + 1
            self.log.append(f'Goal-Saving Chop: P{1-i} cannot score next turn')
        if selected.effect == 'dive':
            me.active.diving = bool(self._effect_coin(i, selected.name))
            self.log.append(f'Dive: protection {me.active.diving}')
        if selected.effect == 'slashing_strike':
            me.active.slash_locked = True
            me.active.slash_turn = self.turn
        if selected.effect == 'doom_desire' and not veil_blocks():
            them.active.doom_turn = self.turn + 1
            self.log.append(f'Doom Desire: {them.active.card.name} marked')
        if selected.effect in ('crunch','scratch_nails') and not veil_blocks():
            count = 1 if selected.effect == 'crunch' else sum(self._effect_coin(i, selected.name) for _ in range(2))
            for _ in range(min(count, len(them.active.energy))):
                removed = them.active.energy.pop(self.rng.randrange(len(them.active.energy)))
                them.energy_discard[removed] += 1
                self.log.append(f'{selected.name}: discards {removed}')
        if selected.effect == 'tornado_shot':
            if 'water' in me.active.energy:
                me.active.energy.remove('water')
                me.energy_discard['water'] += 1
            if them.bench:
                recipient = target or min(them.bench, key=lambda m: m.max_hp-m.damage)
                amount = self._attack_damage_to(1-i, recipient, 30, me.active.card)
                recipient.damage += amount
                self.log.append(f'{selected.name}: {amount} damage to Bench {recipient.card.name}')
        if selected.effect == 'coin_paralyze':
            heads = self._effect_coin(i, selected.name)
            self.log.append(f'P{i} Thunder Shock: {"heads" if heads else "tails"}')
            if heads and veil_blocks():
                pass
            elif heads and not condition_shield:
                them.active.set_special_status('paralyzed')
                self.log.append(f'P{i} Thunder Shock: P{1-i} {them.active.card.name} now Paralyzed')
            elif heads:
                self.log.append(f'P{1-i} {condition_shield}: prevents Paralysis on {them.active.card.name}')
        if selected.effect in ('rapid_smashers', 'confuse_active') and not veil_blocks():
            if not condition_shield:
                them.active.set_special_status('confused')
                self.log.append(f'P{i} {selected.name}: P{1-i} {them.active.card.name} now Confused')
            else:
                self.log.append(f'P{1-i} {condition_shield}: prevents Confusion on {them.active.card.name}')
        if selected.effect == 'fire_fang_incineroar' and not veil_blocks():
            if not condition_shield:
                them.active.burned = True
                self.log.append(f'P{i} Fire Fang: P{1-i} {them.active.card.name} now Burned')
            else:
                self.log.append(f'P{1-i} {condition_shield}: prevents Burned on {them.active.card.name}')
        sleep_blocked = (selected.effect in ('sleep_active', 'poison_and_sleep', 'soothing_lullaby')
                         and veil_blocks())
        if selected.effect in ('sleep_active', 'poison_and_sleep', 'soothing_lullaby') and not sleep_blocked:
            if not condition_shield:
                coins = 2 if selected.effect == 'soothing_lullaby' else 1
                them.active.set_special_status('asleep', sleep_coins=coins)
                if coins == 2:
                    self.log.append(f'P{i} Soothing Lullaby: {them.active.card.name} sleeps (needs 2 heads)')
            else:
                self.log.append(f'P{1-i} {condition_shield}: prevents {selected.name} conditions on {them.active.card.name}')
        if selected.effect == 'stompy_jammer' and not veil_blocks():
            them.active.stompy_jammed = True
            self.log.append(f'P{i} Stompy Jammer: {them.active.card.name} attacks cost one extra Colorless next turn')
        if selected.effect == 'severe_gas' and not veil_blocks():
            if not condition_shield:
                them.active.poisoned = True
                self.log.append(f'P{i} Severe Gas: P{1-i} {them.active.card.name} now Poisoned')
            else:
                self.log.append(f'P{1-i} {condition_shield}: prevents Poison on {them.active.card.name}')
        if selected.effect == 'poison_and_sleep' and not sleep_blocked and not condition_shield:
            them.active.poisoned = True
            self.log.append(f'P{i} {selected.name}: P{1-i} {them.active.card.name} now Poisoned and Asleep')
        if selected.effect == 'discard_grass_1_poison':
            # The exact GG cost guarantees one Grass attachment can be discarded.
            me.active.energy.remove('grass')
            me.energy_discard['grass'] += 1
            if veil_blocks():
                self.log.append(f'P{i} Terminating Tail: discards 1 Grass Energy')
            elif not condition_shield:
                them.active.poisoned = True
                self.log.append(f'P{i} Terminating Tail: discards 1 Grass Energy; P{1-i} {them.active.card.name} now Poisoned')
            else:
                self.log.append(f'P{i} Terminating Tail: discards 1 Grass Energy; condition prevented by {condition_shield}')
                self.log.append(f'P{1-i} {condition_shield}: prevents Poison on {them.active.card.name}')
        if selected.effect == 'discard_fire_1_burn':
            # The exact RR cost guarantees the presence of Fire Energy.
            me.active.energy.remove('fire')
            me.energy_discard['fire'] += 1
            self.log.append(f'P{i} Mega Burning: discards 1 Fire Energy')
        if ((selected.effect == 'discard_fire_1_burn' or
                (selected.effect == 'burn_if_stadium' and self.stadium is not None)) and not veil_blocks()):
            if not condition_shield:
                them.active.burned = True
                self.log.append(f'P{i} {selected.name}: P{1-i} {them.active.card.name} now Burned')
            else:
                self.log.append(f'P{1-i} {condition_shield}: prevents Burned on {them.active.card.name}')
        if selected.effect == 'trainer_lock_next_turn':
            them.trainer_locked = True
            self.log.append(f'P{i} Labyrinth of Shadows: locks P{1-i} Trainer cards next turn')
        if selected.effect == 'teary_attack' and not veil_blocks():
            them.active.teary_reduction = True
            self.log.append(f'P{i} Teary Attack: {them.active.card.name} deals less attack damage next turn')
        if selected.effect == 'lock_retreat' and not veil_blocks():
            them.active.retreat_locked = True
            self.log.append(f'P{i} {selected.name}: {them.active.card.name} cannot retreat next turn')
        if selected.effect == 'mirror_shot' and not veil_blocks():
            them.active.mirror_shot_pending = True
        if selected.effect == 'discard_opponent_supporter':
            supporters = [c for c in them.hand if c.kind == 'supporter']
            if supporters:
                chosen = supporters[0]  # deterministic baseline choice, not optimal
                them.hand.remove(chosen)
                self.log.append(f'Mega Absol ex discards opposing Supporter: {chosen.name}')
        if selected.effect in ('zone_water_one_bench','turbo_shark') and 'water' in me.energy_types:
            eligible = [m for m in me.bench if selected.effect != 'turbo_shark' or m.card.has_type('water')]
            if eligible:
                recipient = target or min(eligible, key=lambda mon: (len(mon.energy), -mon.max_hp))
                self._zone_attach(i, recipient, 'water', selected.name)
        if selected.effect == 'psy_turbo_one_psychic':
            eligible = [mon for mon in me.bench if mon.card.has_type('psychic')]
            def utility(mon):
                return (mon.card.name == 'Mega Mewtwo Y ex',
                        max((a.damage - 20*max(0,len(a.cost)-len(mon.energy)-2) for a in mon.card.attacks),
                            default=0), -len(mon.energy))
            recipient = target or max(eligible, key=utility, default=None)
            if recipient is not None:
                for _ in range(2):
                    self._zone_attach(i, recipient, 'psychic', selected.name)
        if selected.effect == 'fantasia_force':
            recipients = self.fantasia_force_recipients(me) if energy_targets is None else energy_targets
            for mon in recipients:
                self._zone_attach(i, mon, 'psychic', selected.name)
        if selected.effect in ('growth_spurt','synthesis'):
            for _ in range(2 if selected.effect == 'synthesis' else 1):
                self._zone_attach(i, me.active, 'grass', selected.name)
        if selected.effect == 'amass_metal_1':
            self._zone_attach(i, me.active, 'metal', 'Amass')
        if selected.effect == 'amass_fighting_2':
            # Card specifies the granted type; it does not change the regular
            # Energy Zone or replace its turn's generated Energy.
            for _ in range(2):
                self._zone_attach(i, me.active, 'fighting', 'Amass')
        if selected.effect in ('crushing_rampage', 'world_wrecker'):
            count = 2 if selected.effect == 'crushing_rampage' else 1
            discarded = [me.deck.pop() for _ in range(min(count, len(me.deck)))]
            me.discarded_tools.extend(card for card in discarded if card.kind == 'tool')
            me.discarded_pokemon.extend(card for card in discarded if card.kind == 'pokemon')
            me.discarded_items.extend(card for card in discarded if card.kind == 'item')
            self.log.append(f'P{i} {selected.name}: discards {len(discarded)} from deck'
                            + (': ' + ', '.join(card.name for card in discarded) if discarded else ''))
        if selected.effect == 'energizer_wheel':
            recipient = target if target is not None else self.energizer_wheel_recipient(me)
            if recipient is not None:
                for _ in range(2):
                    me.active.energy.remove('darkness')
                    recipient.energy.append('darkness')
                self._refresh_soothing_wind(i)
                self.log.append(f'P{i} Energizer Wheel: moves 2 Darkness Energy from {me.active.card.name} to {recipient.card.name}')
        if selected.effect == 'zone_lightning_to_self':
            self._zone_attach(i, me.active, 'lightning', 'Charge')
        if selected.effect == 'draw_1':
            before = len(me.hand)
            self.draw(i,1)
            self.log.append(f'P{i} {me.active.card.name} {selected.name} draws {len(me.hand)-before} card')
        if selected.effect in ('heal_self_30','sunny_wind'):
            old = me.active.damage
            me.active.damage = max(0, old - (20 if selected.effect == 'sunny_wind' else 30))
            if selected.effect == 'sunny_wind':
                self.log.append(f'P{i} {selected.name}: heals {old-me.active.damage} from {me.active.card.name}')
            else:
                self.log.append(f'P{i} heals {old-me.active.damage}')
        if selected.effect in ('discard_1_self_random', 'discard_2_self_random'):
            count = 1 if selected.effect == 'discard_1_self_random' else 2
            for _ in range(min(count, len(me.active.energy))):
                discarded = me.active.energy.pop(self.rng.randrange(len(me.active.energy)))
                me.energy_discard[discarded] += 1
                self.log.append(f'P{i} {selected.name}: discards random {discarded} Energy from {me.active.card.name}')
        if selected.effect == 'discard_2_global_random':
            # Select physical Energy units without replacement from the complete
            # pool. A selected protected unit is not discarded or re-rolled.
            spent = Counter()
            for _ in range(2):
                pool = [(owner, pokemon) for owner, player in enumerate(self.players)
                        for pokemon in player.all_in_play()
                        for _ in range(len(pokemon.energy) - spent[id(pokemon)])]
                if not pool:
                    break
                owner_idx, pokemon = self.rng.choice(pool)
                idx = self.rng.randrange(len(pokemon.energy) - spent[id(pokemon)])
                if self._prevent_opposing_attack_effect(owner_idx, pokemon, selected.name):
                    spent[id(pokemon)] += 1
                    continue
                discarded = pokemon.energy.pop(idx)
                self.players[owner_idx].energy_discard[discarded] += 1
                self.log.append(f'{pokemon.card.name} discards 1 random Energy')
        # Resolve *all* attack damage before checking KOs. Pocket treats KOs
        # from the same attack (including recoil and Bench damage) together;
        # stopping after a single first KO produced impossible survivors.
        if selected.effect == 'earthquake':
            for victim in me.bench:
                amount = self.earthquake_bench_damage(me.active, victim, include_disguise=False)
                amount = self._apply_disguise(i, victim, amount)
                amount = self._carefree_damage(i, victim, amount)
                victim.damage += amount
                self.log.append(f'P{i} Earthquake: {amount} damage to own Bench {victim.card.name}')
        if selected.effect in ALL_BENCH_HIT:
            for victim in them.bench:
                base = ALL_BENCH_HIT[selected.effect] + clemont_bonus
                amount = self._attack_damage_to(1-i, victim, base, me.active.card)
                victim.damage += amount
                self.log.append(f'P{i} {selected.name}: {amount} damage to P{1-i} Bench {victim.card.name}')
        if selected.effect == 'long_neck_hammering' and them.bench:
            victim = self.rng.choice(them.bench)
            amount = self._attack_damage_to(1-i, victim, 50, me.active.card)
            victim.damage += amount
            self.log.append(f'P{i} Long-Neck Hammering: {amount} damage to P{1-i} Bench {victim.card.name}')
        if selected.effect == 'snipe_20_bench' and them.bench:
            if target is None:
                target = min(them.bench, key=lambda x: (x.max_hp-x.damage, x.max_hp))
            bench_damage = self._attack_damage_to(1-i, target, 20, me.active.card)
            target.damage += bench_damage
            if selected.name == 'Shadow Bullet':  # retain existing replay format
                self.log.append(f'Hoopa ex — Shadow Bullet: {bench_damage} damage to P{1-i} {target.card.name}')
            else:
                self.log.append(f'P{i} {selected.name}: {bench_damage} damage to P{1-i} Bench {target.card.name}')
        if selected.effect == 'snipe_10_bench' and them.bench:
            if target is None:
                target = max(them.bench, key=lambda mon: (
                    mon.card.points if mon.max_hp-mon.damage <= self.attack_damage_after_tool(mon, 10, me.active.card) else 0,
                    -(mon.max_hp-mon.damage)))
            amount = self._attack_damage_to(1-i, target, 10, me.active.card)
            target.damage += amount
            self.log.append(f'P{i} Voltaic Bullet: {amount} damage to P{1-i} Bench {target.card.name}')
        if (selected.effect in ('recoil_10', 'recoil_20', 'recoil_50') or
                (selected.effect == 'head_smash_recoil' and id(struck_active) in self._direct_attack_kos)):
            recoil = 50 if selected.effect == 'head_smash_recoil' else int(selected.effect.rsplit('_',1)[1])
            recoil = self._apply_disguise(i, me.active, recoil)
            recoil = self._carefree_damage(i, me.active, recoil)
            me.active.damage += recoil
            self.log.append(f'P{i} {me.active.card.name} recoil: {recoil} damage')
        if selected.effect == 'falling_edge':
            # Sample attached Energy positions uniformly, without replacement.
            # The WFC cost ensures at least three attachments are available.
            discarded = [me.active.energy.pop(self.rng.randrange(len(me.active.energy))) for _ in range(2)]
            me.energy_discard.update(discarded)
            self.log.append(f'P{i} Falling Edge: discards 2 random Energy ({", ".join(discarded)})')
        if selected.effect in TYPED_SELF_DISCARD:
            kind, amount = self.remove_typed_self_discard(me.active.energy, selected)
            me.energy_discard[kind] += amount
            self.log.append(f'P{i} {selected.name}: discards {amount} {kind.capitalize()} Energy')
        if selected.effect == 'discard_2_lightning':
            for _ in range(2):
                me.active.energy.remove('lightning')  # LL in the cost ensures both exist
            me.energy_discard.update(['lightning'] * 2)
            self.log.append(f'P{i} Thundertail: discards 2 Lightning Energy')
        if selected.effect in ('discard_all_self_energy','doom_desire'):
            me.energy_discard.update(me.active.energy)
            self.log.append(f'P{i} {me.active.card.name}: discards all {len(me.active.energy)} Energy')
            me.active.energy.clear()
        # Complete the attack's text, then resolve this damage-triggered Tool
        # before checking KOs (a lethal hit is still positive attack damage).
        if (selected.effect == 'push_down' and them.bench and struck_active.damage < struck_active.max_hp
                and not veil_blocks()):
            self._swap_c2(them, max(them.bench, key=lambda m: (len(m.energy), m.max_hp-m.damage)))
        if selected.effect == 'volt_switch' and me.active.damage < me.active.max_hp:
            choices = [m for m in me.bench if m.card.has_type('lightning')]
            if choices:
                self._swap_c2(me, target or max(choices, key=lambda m: len(m.energy)))
        original_attacker = me.active
        self._trigger_dark_pendant(struck_active, damage)
        self._resolve_attack_knockouts()
        # The defending player promotes between hits. Resolve all reactions
        # and check for a finished game or loss of the attacker first.
        if selected.effect == 'family_punch' and not self.finished and me.active is original_attacker:
            second = 40
            for _, bonus in self.fighting_attack_bonuses(me.active, them.active, me):
                second += bonus
            defender = them.active
            amount = self._attack_damage_to(1-i, defender, second, me.active.card, apply_weakness=True)
            defender.damage += amount
            self.log.append(f'P{i} {selected.name} second hit: {amount} damage to {defender.card.name}')
            self._resolve_attack_retaliation(defender, me.active, amount)
            self._trigger_dark_pendant(defender, amount)
            self._resolve_attack_knockouts()
        self.end_turn()

    @staticmethod
    def _cord_recipient_priority(mon: InPlay):
        trial = InPlay(mon.card, energy=[*mon.energy, 'lightning'])
        current = max((a.damage for a in mon.available_attacks if Battle.can_pay_energy(mon, a)), default=0)
        extra = max((a.damage for a in mon.available_attacks if Battle.can_pay_energy(trial, a)), default=0)
        return extra - current, any('lightning' in a.cost for a in mon.available_attacks), mon.max_hp - mon.damage

    def _resolve_attack_knockouts(self, from_attack: bool = True, *, source: str = "Attack"):
        """Score all simultaneous KOs from one effect as one resolution group.

        Winners are determined by *number of satisfied conditions* (3+ points,
        or all opposing Pokemon gone), not by arbitrary processing order.
        """
        # Collect before mutating the field so no KO is lost to early finish.
        direct_kos = getattr(self, '_direct_attack_kos', set()) if from_attack else set()
        self._direct_attack_kos = set()
        knocked = {
            idx: ([p.active] if p.active and p.active.damage >= p.active.max_hp else []) +
                 [x for x in p.bench if x.damage >= x.max_hp]
            for idx, p in enumerate(self.players)
        }
        attacker = self.players[self.current].active if direct_kos else None
        for pokemon in knocked[1-self.current]:
            if id(pokemon) in direct_kos:
                self._lucky_mittens_draw(self.current, attacker, pokemon)
        for victim, victims in knocked.items():
            owner = self.players[victim]
            active = owner.active
            if (active is not None and id(active) in direct_kos and active.tool
                    and active.tool.effect == 'electrical_cord' and active.card.has_type('lightning')):
                survivors = [mon for mon in owner.bench if mon.damage < mon.max_hp]
                recipients = sorted(survivors, key=lambda mon: self._cord_recipient_priority(mon), reverse=True)
                moved = min(2, active.energy.count('lightning'), len(recipients))
                for recipient in recipients[:moved]:
                    active.energy.remove('lightning')
                    recipient.energy.append('lightning')
                if moved:
                    names = ', '.join(mon.card.name for mon in recipients[:moved])
                    self.log.append(f'P{victim} Electrical Cord: moves {moved} Lightning Energy to {names}')
                    self._refresh_soothing_wind(victim)
        for victim, victims in knocked.items():
            scorer = 1-victim
            owner = self.players[victim]
            for pokemon in victims:
                if owner.active is pokemon:
                    owner.active = None
                    spot = 'Active'
                else:
                    owner.bench.remove(pokemon)
                    spot = 'Bench'
                owner.energy_discard.update(pokemon.energy)
                direct = id(pokemon) in direct_kos
                self._put_knocked_stack(victim, pokemon, direct)
                if (from_attack and pokemon.tool and pokemon.tool.effect == 'lucky_egg' and victim != self.current):
                    self.draw(victim, max(0, 5-len(owner.hand)))
                    self.log.append(f'P{victim} Lucky Egg draws to {len(owner.hand)} cards')
                self._discard_tool(victim, pokemon)
                self._award(scorer, pokemon.card.points)
                if (direct and spot == 'Active' and attacker is not None and attacker.card.name == 'Haxorus'
                        and self.players[scorer].active_damage_supporter == 'iris'):
                    self._award(scorer, 1)
                    self.log.append(f'P{scorer} Iris: +1 point from Haxorus Active KO')
                self.log.append(f'P{victim} {spot} KO {pokemon.card.name}; '
                                f'P{scorer} score {self.players[scorer].points}')
        conditions = [
            (int(p.points >= 3) +
             int(self.players[1-i].active is None and not self.players[1-i].bench))
            for i, p in enumerate(self.players)
        ]
        if max(conditions) > 0:
            self.finished = True
            self.winner = 0 if conditions[0] > conditions[1] else 1 if conditions[1] > conditions[0] else None
            self.log.append(f'{source} end: conditions P0={conditions[0]}, P1={conditions[1]}; '
                            f'result={"tie" if self.winner is None else "P"+str(self.winner)}')
            return
        for idx, p in enumerate(self.players):
            if p.active is None and p.bench:
                replacement = max(p.bench, key=lambda x: (len(x.energy), x.max_hp-x.damage))
                p.bench.remove(replacement)
                self._move_to_active(p, replacement)
                self.log.append(f'P{idx} promotes {replacement.card.name}')

    def _put_knocked_stack(self, owner: int, pokemon: InPlay, direct_opposing_attack: bool):
        p = self.players[owner]
        stack = [*pokemon.pre_evolutions, pokemon.card.physical_card()]
        if direct_opposing_attack and pokemon.tool and pokemon.tool.effect == 'rescue_scarf':
            returned = min(len(stack), max(0, 10-len(p.hand)))
            p.hand.extend(stack[:returned])
            self._record_discarded_stack(p, stack[returned:])
            self.log.append(f'P{owner} Rescue Scarf: returns {returned} Pokémon card(s) to hand '
                            f'from {pokemon.card.name}; {len(stack)-returned} to discard')
        else:
            self._record_discarded_stack(p, stack)

    def _knockout(self, victim: int, scorer: int, from_attack=False, *, direct_opposing_attack=False):
        p = self.players[victim]
        if not p.active:
            raise RuleError('No active Pokémon to KO')
        knocked = p.active
        p.energy_discard.update(knocked.energy)
        self._put_knocked_stack(victim, knocked, direct_opposing_attack)
        p.active = None
        if (from_attack and victim != scorer and knocked.tool is not None and
                knocked.tool.effect == 'lucky_egg'):
            self.draw(victim, max(0, 5 - len(p.hand)))
            self.log.append(f'P{victim} Lucky Egg draws to {len(p.hand)} cards')
        self._discard_tool(victim, knocked)
        self._award(scorer, knocked.card.points)
        self.log.append(f'P{victim} KO {knocked.card.name}; P{scorer} score {self.players[scorer].points}')
        if self.players[scorer].points >= 3 or not p.bench:
            self.winner, self.finished = scorer, True
        else:
            # Promotion is chosen by the rule agent; this default is deterministic.
            replacement = max(p.bench, key=lambda x: (len(x.energy), x.max_hp-x.damage))
            p.bench.remove(replacement)
            self._move_to_active(p, replacement)
            self.log.append(f'P{victim} promotes {replacement.card.name}')

    def _end_turn_berries(self, *, own_lum_first: bool = False):
        owners = (self.current,) if own_lum_first else (self.current, 1-self.current)
        for owner in owners:
            for mon in self.players[owner].all_in_play():
                if mon.tool is None or mon.damage >= mon.max_hp:
                    continue
                if mon.tool.effect == 'lum_berry' and mon.has_special_condition:
                    cleared = ', '.join(mon.special_conditions())
                    mon.clear_special_conditions()
                    self._discard_tool(owner, mon)
                    self.log.append(f'P{owner} Lum Berry: clears {cleared} from {mon.card.name}')
                elif (not own_lum_first and mon.tool.effect == 'sitrus_berry'
                      and 2 * (mon.max_hp - mon.damage) <= mon.max_hp):
                    healed = min(30, mon.damage)
                    if healed:
                        mon.damage -= healed
                        self._discard_tool(owner, mon)
                        self.log.append(f'P{owner} Sitrus Berry: heals {healed} from {mon.card.name}')

    def end_turn(self):
        if not self._in_turn:
            raise RuleError('Turn not started')
        active = self.players[self.current].active
        if not self.finished and active and active.doom_turn == self.turn:
            self._knockout(self.current, 1-self.current)
        for holder in self.players[1-self.current].all_in_play():
            if holder.tool and holder.tool.effect == 'giant_bomb':
                self._discard_tool(1-self.current, holder)
        # Each copy still in play produces typed Energy at the end of its
        # owner's first turn, including when going first.
        p = self.players[self.current]
        if not self.finished and p.turns_taken == 1:
            for mon in p.all_in_play():
                if mon.ability == 'thunderclap_flash':
                    self._zone_attach(self.current, mon, 'lightning', 'Thunderclap Flash')
        # A Deceptive Needle attached to the current Darkness Active Pokémon
        # triggers at end of its owner's turn, even if it did not attack.
        if (not self.finished and p.active and p.active.card.has_type('darkness')
                and p.active.tool and p.active.tool.effect == 'deceptive_needle'):
            self._damage_target(1-self.current, self.players[1-self.current].active,
                                10, self.current, source='Deceptive Needle')
        if (not self.finished and p.active and p.active.damage > 0
                and p.active.tool and p.active.tool.effect == 'leftovers'):
            healed = min(10, p.active.damage)
            p.active.damage -= healed
            self.log.append(f'P{self.current} Leftovers: heals {healed} damage from {p.active.card.name}')
        # Legendary Pulse draws one card only while its owner remains Active
        # at the end of their turn. Respect the hand cap and game-over.
        if not self.finished and p.active and p.active.ability == 'legendary_pulse':
            before = len(p.hand)
            self.draw(self.current, 1)
            self.log.append(f'P{self.current} {p.active.card.name} — Legendary Pulse: '
                            f'draws {len(p.hand)-before} card(s)')
        # Bad Dreams fires at the end of either player's turn, before Asleep recovery.
        if not self.finished:
            # Client reports put the ending player's Lum ahead of opposing
            # Bad Dreams and the non-turn player's Lum after it.
            self._end_turn_berries(own_lum_first=True)
            for owner_idx, owner in enumerate(self.players):
                for mon in list(owner.all_in_play()):
                    foe_active = self.players[1-owner_idx].active
                    if (not self.finished and mon.ability == 'bad_dreams'
                            and foe_active and foe_active.status == 'asleep'):
                        self._damage_target(1-owner_idx, foe_active, 20, owner_idx,
                                            source='Darkrai — Bad Dreams')
        # The Stadium applies to the player ending their turn, not its owner.
        if not self.finished and self.stadium and self.stadium.effect == 'hiking_trail':
            before = len(p.hand)
            self.draw(self.current, max(0, 3 - before))
            if len(p.hand) > before:
                self.log.append(f'P{self.current} Hiking Trail: draws {len(p.hand)-before} card(s) to {len(p.hand)}')
        if not self.finished and self.stadium and self.stadium.effect == 'soothing_shore':
            for mon in p.all_in_play():
                if 'water' in mon.energy and mon.damage > 0:
                    healed = min(mon.damage, 20)
                    mon.damage -= healed
                    self.log.append(f'P{self.current} Soothing Shore: heals {healed} from {mon.card.name}')
        # The Barrier expires once its owner's opponent ends their turn.
        if not self.finished:
            owner = 1-self.current
            for mon in self.players[owner].all_in_play():
                if mon.tool and mon.tool.effect == 'metal_core_barrier':
                    self._discard_tool(owner, mon)
                    self.log.append(f'P{owner} Metal Core Barrier: expires on {mon.card.name}')
        if not self.finished:
            owner_idx = 1-self.current
            owner = self.players[owner_idx]
            active = owner.active
            if active is not None and active.ability == 'quick_growth':
                candidates = self._deck_evolution_candidates(owner, active)
                if candidates:
                    self._evolve_from_deck(owner_idx, active, candidates, 'Quick Growth')
        if not self.finished:
            self._refresh_soothing_wind(0)
            self._refresh_soothing_wind(1)
        if not self.finished:
            self._end_turn_berries()
        # Pokémon Checkup takes place between both players' turns. Snapshot
        # both Glaceon effects, Poison and Burn; resolve simultaneous
        # Checkup KOs together, never as attack damage (no Eviolite/Fur Coat).
        if not self.finished:
            snowy = [idx for idx,owner in enumerate(self.players)
                     if owner.active and owner.active.ability == 'snowy_terrain']
            for owner_idx in snowy:
                victim = self.players[1-owner_idx].active
                if victim is not None:
                    victim.damage += 10
                    self.log.append(f'Pokémon Checkup: P{owner_idx} Snowy Terrain -> P{1-owner_idx} Active +10')
            # Freeze both Active abilities before KO removal so a surviving
            # board and both players' points are evaluated in the same Checkup.
            sand_users = [idx for idx, owner in enumerate(self.players)
                          if owner.active and owner.active.ability == 'sand_slammer']
            for idx in sand_users:
                opponent = self.players[1-idx]
                for target in opponent.all_in_play():
                    if self._bench_shield(opponent, target):
                        self.log.append(f'P{1-idx} {self._bench_shield(opponent, target)}: prevents Sand Slammer on {target.card.name}')
                    else:
                        target.damage += 10
                        self.log.append(f'Pokémon Checkup: P{idx} Sand Slammer -> P{1-idx} {target.card.name} +10')
            poisoned = [(idx, owner.active) for idx, owner in enumerate(self.players)
                        if owner.active is not None and owner.active.poisoned]
            for idx, victim in poisoned:
                victim.damage += 10
                self.log.append(f'Pokémon Checkup: Poison -> P{idx} Active {victim.card.name} +10')
            burned = [(idx, owner.active) for idx, owner in enumerate(self.players)
                      if owner.active is not None and owner.active.burned]
            for idx, victim in burned:
                victim.damage += 20
                self.log.append(f'Pokémon Checkup: Burn -> P{idx} Active {victim.card.name} +20')
            if (snowy or sand_users or poisoned or burned) and any(
                    mon.damage >= mon.max_hp
                    for owner in self.players for mon in owner.all_in_play()):
                self._resolve_attack_knockouts(from_attack=False)
            # No recovery flip for a Pokémon already knocked out by Checkup.
            if not self.finished:
                for idx, victim in burned:
                    if self.players[idx].active is victim:
                        if self.rng.choice((True, False)):
                            victim.burned = False
                            self.log.append(f'P{idx} recovers from Burn')
                        else:
                            self.log.append(f'P{idx} remains Burned')
        defended = self.players[1-self.current]
        defended.next_turn_defense[:] = [(t, e) for t, e in defended.next_turn_defense if t > self.turn]
        for mon in defended.all_in_play():
            mon.stiffened = False
            mon.diving = False
            mon.scorching_guard = False
            if mon.cursed_jewel_turn == self.turn:
                mon.cursed_jewel_turn = -1
        # Mirror Shot's restriction ends with the defending player's turn.
        for mon in self.players[self.current].all_in_play():
            if mon.slash_turn < self.turn:
                mon.slash_locked = False
            mon.mirror_shot_pending = False
            mon.retreat_locked = False
            mon.goozooka_retreat_tax = 0
            mon.stompy_jammed = False
            mon.teary_reduction = False
            if mon.insatiable_striking_turn == self.turn:
                mon.insatiable_striking_turn = -1
            if mon.status == 'paralyzed':
                mon.set_special_status('')
                self.log.append(f'P{self.current} recovers from Paralysis')
        # Checkup uses rule coins (not attack-effect coins and never Will).
        # Ordinary Sleep asks for one head; Soothing Lullaby asks for two at
        # every check until this particular application of Sleep is removed.
        if not self.finished:
            for player_idx, owner in enumerate(self.players):
                mon = owner.active
                if mon and mon.status == 'asleep':
                    rolls = [self.rng.choice((True, False)) for _ in range(mon.sleep_coins)]
                    wakes = all(rolls)
                    if mon.sleep_coins == 2:
                        outcomes = ', '.join('heads' if heads else 'tails' for heads in rolls)
                        result = 'wakes from Asleep' if wakes else 'remains Asleep'
                        self.log.append(f'P{player_idx} Soothing Lullaby check: {outcomes}; {result}')
                    else:
                        self.log.append(f'P{player_idx} {"wakes from Asleep" if wakes else "remains Asleep"}')
                    if wakes:
                        mon.set_special_status('')
        # A Chingling lock lasts through this player's turn only.
        self.players[self.current].item_locked = False
        self.players[self.current].trainer_locked = False
        self.players[self.current].will_pending = False
        self.players[self.current].korrina_boost = False
        self.players[self.current].active_damage_supporter = ''
        self.players[self.current].clemont_damage_bonus = 0
        self._in_turn = False
        self.turn += 1
        if not self.finished and self.turn >= MAX_TURNS:
            self.finished = True
            self.winner = None
        elif not self.finished:
            self.current = 1-self.current


class RuleAgent:
    """A transparent baseline policy, not an optimal or learned player."""
    def __init__(self, line_map=None):
        self.line_map = line_map or {}

    @staticmethod
    def attack_utility(attacker: InPlay, opponent: InPlay, bench: list[InPlay],
                       attack: Attack) -> float:
        """Transparent heuristic: prioritize KOs, damage, and immediate tactical effects.

        Does not look into the other player's hand or future deck order. It is
        a baseline policy for debugging, not a strong/optimal player.
        """
        if attack.effect == 'psychic_blaster':
            damage, ko = Battle.psychic_blaster_forecast(attacker, opponent)
            return damage + ko * (160 + 30 * opponent.card.points)
        if attack.effect == 'slam_20_twice':
            damage, chance_ko = Battle.slam_forecast(attacker, opponent)
            return damage + chance_ko * (160 + 30 * opponent.card.points)
        if attack.effect in ('rabbit_jumping', 'continuous_steps'):
            damage, ko = (Battle.rabbit_jump_forecast(attacker, opponent, attack, [attacker, *bench])
                          if attack.effect == 'rabbit_jumping'
                          else Battle.continuous_steps_forecast(attacker, opponent, attack))
            return damage + ko * (160 + 30 * opponent.card.points)
        damage = attack.damage + attacker.insatiable_striking_bonus(attack)
        if attack.effect == 'shredding_claw':
            damage += 50  # Expected value of a geometric heads run.
        if attack.effect == 'opponent_ability_plus_40' and opponent.ability:
            damage += 40
        if attack.effect == 'own_tools_times_40':
            damage = 40 * sum(mon.tool is not None for mon in (attacker, *bench))
        if attack.effect == 'opponent_energy_plus_30':
            damage += 30 * len(opponent.energy)
        if attack.effect == 'lightning_each_plus_20':
            damage += 20 * attacker.energy.count('lightning')
        if attack.effect == 'basic_plus_50' and opponent.card.stage == 0:
            damage += 50
        if attack.effect == 'evolution_plus_80' and opponent.card.stage > 0:
            damage += 80
        if attack.effect == 'bench_plus_30':
            damage += 30 * len(bench)
        if attack.effect == 'merciless_strike' and opponent.damage > 0:
            damage += 50
        if attack.effect in ('both_benches_times_20', 'frenzied_blade'):
            # Opponent Bench size isn't exposed to this utility; score is a
            # conservative minimum, while actual damage is computed by Battle.
            damage = (damage if attack.effect == 'frenzied_blade' else 0) + 20 * len(bench)
        if attack.effect == 'fire_extra_2_plus_60' and Counter(attacker.energy)['fire'] >= 4:
            damage += 60
        if attack.effect == 'both_active_energy_5' and len(attacker.energy) + len(opponent.energy) >= 5:
            damage += 60
        if attack.effect == 'three_coins_20_each':
            damage += 10  # mean 30 before weakness/defenses
        if attack.effect == 'mega_burst':
            damage = attack.damage * sum(e in ('fire', 'lightning') for e in attacker.energy)
        if attack.effect == 'tail_strike':
            damage += 10
        if attack.effect == 'coin_bonus_30':
            damage += 15  # expected value of one fair 30-damage coin flip
        if attack.effect == 'feisty_flames' and attacker.damage > 0:
            damage += 70
        if attack.effect == 'enhanced_blade' and attacker.tool is not None:
            damage += 30
        if attack.effect == 'exciting_voltage' and attacker.energy.count('lightning') >= attack.cost.count('lightning') + 2:
            damage += 80
        if attack.effect == 'power_press_fighting' and attacker.energy.count('fighting') >= 4:
            damage += 60
        if attack.effect == 'scar_charged_smash' and attacker.damage > 0:
            damage += 60
        if attack.effect == 'gold_breaker' and opponent.card.is_ex:
            damage += 90
        if attack.effect == 'against_ex_plus_30' and opponent.card.is_ex:
            damage += 30
        if attack.effect == 'extra_fighting_plus_50' and attacker.energy.count('fighting') >= 3:
            damage += 50
        if attacker.teary_reduction:
            damage = max(0, damage - 30)
        if damage > 0 and attacker.card.has_type(opponent.card.weakness):
            damage += 20
        if attack.effect != 'brick_break':
            if opponent.stiffened:
                damage = max(0, damage - 20)
            if opponent.scorching_guard:
                damage = max(0, damage - 30)
        strip_disguise = attack.effect != 'brick_break' and opponent.disguise_ready and damage > 0
        if strip_disguise:
            damage = 0
        ko = damage >= opponent.max_hp - opponent.damage
        score = float(damage + (160 + 30 * opponent.card.points if ko else 0))
        if attack.effect in TYPED_SELF_DISCARD:
            # Don't spend Energy just for overkill when a cheaper KO exists.
            score -= max(0, damage - (opponent.max_hp - opponent.damage))
            score -= 14 * TYPED_SELF_DISCARD[attack.effect][1]
        if strip_disguise:
            score += 16  # Opportunity to land a subsequent hit, not HP damage.
        if attack.effect == 'water_snipe_130_discard':
            score += 100  # 130 targeted damage minus all Water Energy discarded
        if attack.effect == 'snipe_20_bench':
            score += 15  # extra damage to Bench, no weakness
        if attack.effect == 'earthquake':
            score -= Battle.earthquake_bench_penalty(attacker, bench)
        if attack.effect == 'world_wrecker':
            score -= 3
        if attack.effect == 'lock_retreat' and not Battle.clear_veil_applies(opponent) and not ko:
            score += 9
        if attack.effect == 'severe_gas' and not Battle.clear_veil_applies(opponent) and not opponent.poisoned:
            score += 18
        if attack.effect == 'stompy_jammer' and not Battle.clear_veil_applies(opponent) and not ko:
            score += 12
        if attack.effect == 'teary_attack' and not Battle.clear_veil_applies(opponent):
            score += 20
        if attack.effect == 'prickly_powder' and not Battle.clear_veil_applies(opponent) and opponent.ability and not ko:
            score += 20
        if attack.effect == 'confuse_active' and not Battle.clear_veil_applies(opponent) and opponent.status != 'confused':
            score += 18
        if attack.effect == 'fantasia_force':
            score += 36
        if attack.effect in ('search_rockruff_evolution','search_eevee_evolution'):
            score += 24
        if attack.effect == 'find_friend_any':
            score += 18
        if attack.effect == 'call_family_basic' and len(bench) < 3:
            score += 32
        if attack.effect == 'stiffen':
            score += 12
        if attack.effect == 'sunny_wind':
            score += 0.5 * min(20, attacker.damage)
        if attack.effect == 'heal_self_30':
            score += 0.75 * min(attacker.damage, 30)
        if attack.effect == 'amass_metal_1':
            score += max(2, 34 - 10*len(attacker.energy))
        if attack.effect in ('growth_spurt','synthesis'):
            score += max(2, (56 if attack.effect == 'synthesis' else 36) - 11*len(attacker.energy))
        if attack.effect == 'long_neck_hammering':
            score += 24
        if attack.effect == 'amass_fighting_2':
            score += max(3, 50 - 10*len(attacker.energy))
        if attack.effect == 'draw_1':
            score += 25
        if attack.effect == 'discard_grass_1_poison':
            score += 6 if not opponent.poisoned and not Battle.clear_veil_applies(opponent) else -10
        if attack.effect == 'discard_fire_1_burn':
            score += 13 if not opponent.burned and not Battle.clear_veil_applies(opponent) else -10
        if attack.effect in ('crackly_toss', 'splashy_toss', 'toasty_toss'):
            score += 35 if any(mon.card.stage == 0 for mon in bench) else 0
        if attack.effect == 'skys_blessing':
            score += 62 if not any(Battle.can_pay_energy(attacker, a) for a in attacker.available_attacks
                                   if a.effect in ('draco_meteor', 'draconic_meteor')) else 8
        if attack.effect in METEOR_PROFILES:
            selections, damage_per = METEOR_PROFILES[attack.effect]
            score += max(120, min(142, 0.6 * selections * damage_per))
        if attack.effect == 'psychic_board_plus_20':
            score += 20 * sum(mon.energy.count('psychic') for mon in [attacker, *bench])
        if attack.effect in ('zone_water_one_bench','turbo_shark') and bench:
            score += 30
        if attack.effect in ('zone_water_to_two_bench', 'zone_psychic_to_two_bench'):
            score += 30 * min(2,len(bench))
        if attack.effect == 'secret_guidance':
            score += Battle.secret_guidance_value(bench)
        if attack.effect == 'puppy_pile':
            score += 20 * sum(Battle.has_puppy_pile(m.card) for m in bench)
        if attack.effect == 'coin_paralyze' and not Battle.clear_veil_applies(opponent):
            score += 10
        if attack.effect == 'fire_fang_incineroar' and not Battle.clear_veil_applies(opponent) and not opponent.burned and opponent.ability != 'immunity':
            score += 15
        if attack.effect == 'soothing_lullaby' and not Battle.clear_veil_applies(opponent) and opponent.ability != 'immunity':
            score += 24
        if attack.effect == 'supernatural_feather':
            score -= 12
        if attack.effect == 'sleep_active' and not Battle.clear_veil_applies(opponent):
            score += 12
        if attack.effect == 'item_lock_next_turn':
            score += 10
        if attack.effect == 'discard_opponent_supporter':
            score += 10
        if attack.effect in ('discard_1_self_random', 'discard_2_self_random'):
            score -= 12 if attack.effect == 'discard_1_self_random' else 24
        if attack.effect == 'discard_2_global_random':
            score += 5  # may affect both sides; rough small value
        if attack.effect in ('recoil_10', 'recoil_20', 'recoil_50') or (attack.effect == 'head_smash_recoil' and ko):
            recoil = 50 if attack.effect == 'head_smash_recoil' else int(attack.effect.rsplit('_',1)[1])
            score -= recoil
            if attacker.damage + recoil >= attacker.max_hp and not ko:
                score -= 250  # avoid self-KO unless it also secures a KO
        return score

    @staticmethod
    def _mixed_energy_target(player: Player, offered: str | None = None) -> InPlay | None:
        color = offered or player.zone_energy
        if color is None:
            return None
        scores = []
        for j, mon in enumerate(player.all_in_play()):
            own = Counter(mon.energy)
            trial = own.copy()
            trial[color] += 1
            attacks = [(a, 0) for a in Battle.available_attacks(mon, player.all_in_play())]
            for evo in player.hand:
                if evo.kind == 'pokemon' and evo.stage == mon.card.stage + 1 and evo.evolves_from.casefold() == mon.card.name.casefold():
                    attacks.extend((a, 1) for a in evo.attacks)
            for atk, steps in attacks:
                need = Counter(t for t in atk.cost if t != 'colorless')
                if any(t not in player.energy_types and own[t] < n for t, n in need.items()):
                    continue
                before = max(len(atk.cost) - len(mon.energy), sum((need - own).values()))
                after = max(len(atk.cost) - len(mon.energy) - 1, sum((need - trial).values()))
                if before <= after:
                    continue
                score = (atk.damage * .55 + 28 * (need[color] > own[color])
                         + 42 * (after == 0) + 16 * (mon is player.active)
                         - 16 * steps - 20 * after - 20 * (mon.max_hp-mon.damage <= 30))
                scores.append((score, -j, mon))
        return max(scores, key=lambda row: row[:2])[2] if scores else None

    def _rainbow_when_useful(self, battle: Battle):
        p = battle.players[battle.current]
        if (battle.stadium and battle.stadium.effect == 'rainbow_cave'
                and len(p.energy_types) > 1 and not p.energy_used and not p.stadium_action_used
                and p.zone_energy and p.zone_next != p.zone_energy
                and self._mixed_energy_target(p) is None
                and self._mixed_energy_target(p, p.zone_next) is not None):
            battle.use_stadium()

    @staticmethod
    def select_energy_target(player: Player) -> InPlay | None:
        """Avoid charging a dead-end attack for a single-type Energy Zone.

        This is a lightweight heuristic, not optimal play. If every Pokémon
        currently in play lacks a usable attack we fall back to Active because
        it may evolve in a later turn.
        """
        if len(player.energy_types) != 1:
            return RuleAgent._mixed_energy_target(player)
        if not player.active:
            return player.bench[0] if player.bench else None
        element = player.energy_types[0]
        preferred = []
        for pokemon in player.all_in_play():
            attacks = [a for a in pokemon.available_attacks
                       if a.cost and all(t in (element, 'colorless') or t in pokemon.energy for t in a.cost)]
            pending = [a for a in attacks if len(pokemon.energy) < len(a.cost)]
            if not pending:
                continue
            # Damage comes first; Active wins a tie to reduce unnecessary stall.
            strongest = max(a.damage + 30 * (a.effect == 'bench_plus_30')
                            + 105 * (a.effect == 'water_snipe_130_discard') for a in pending)
            score = (strongest, pokemon is player.active, pokemon.card.stage,
                     -len(pokemon.energy))
            preferred.append((score, pokemon))
        return max(preferred, key=lambda x:x[0])[1] if preferred else player.active

    @staticmethod
    def _elegant_cape_when_useful(battle: Battle):
        p = battle.players[battle.current]
        candidates = [m for m in p.all_in_play() if m.card.stage == 1 and m.tool is None]
        cape = next((c for c in p.playable_hand() if c.effect == 'elegant_cape'), None)
        if candidates and cape is not None:
            # Equip after evolution. Prefer the Mega, then the upcoming attacker.
            target = max(candidates, key=lambda m: (
                m.card.points, m is p.active, len(m.energy), m.max_hp - m.damage))
            battle.try_equip(cape, target)

    @staticmethod
    def _stadium_is_worth_playing(battle: Battle, stadium: Card) -> bool:
        if stadium.effect != 'bounded_field':
            return True
        i = battle.current
        sides = battle.players
        def gain(attacker, defender, owner):
            if attacker is None or defender is None or not attacker.can_attack:
                return 0, False
            remaining = defender.max_hp - defender.damage
            delta = 0
            new_ko = False
            for a in battle.available_attacks(attacker, owner.all_in_play()):
                if a.damage <= 0 or not battle.can_pay_energy(attacker, a, defender):
                    continue
                nominal = max(0, a.damage - 30 * attacker.teary_reduction)
                base = battle.weakness_damage(nominal, attacker.card, defender.card, battle.stadium)
                doubled = battle.weakness_damage(nominal, attacker.card, defender.card, stadium)
                if doubled <= base:
                    continue
                before = battle.attack_damage_after_tool(defender, base, attacker.card)
                after = battle.attack_damage_after_tool(defender, doubled, attacker.card)
                delta = max(delta, min(after, remaining) - min(before, remaining))
                new_ko |= before < remaining <= after
            return delta, new_ko

        own, foe = sides[i], sides[1-i]
        benefit, finishes = gain(own.active, foe.active, own)
        counter, counter_ko = gain(foe.active, own.active, foe)
        return benefit > 0 and (finishes or (not counter_ko and benefit >= counter))

    @staticmethod
    def _clemonts_backpack_when_useful(battle: Battle):
        p = battle.players[battle.current]
        if (p.active is not None and p.active.can_attack and not p.item_locked
                and p.active.card.name in ('Magneton', 'Heliolisk')
                and any(battle.can_pay_energy(p.active, a) for a in p.active.available_attacks)):
            for card in list(p.playable_hand()):
                if card.effect == 'clemonts_backpack':
                    battle.play_trainer(card)

    @staticmethod
    def _korrina_when_useful(battle: Battle):
        p, foe = battle.players[battle.current], battle.players[1-battle.current]
        if (p.supporter_used or not p.active or not p.active.can_attack
                or not p.active.card.has_type('fighting') or not foe.active or not foe.active.card.is_ex):
            return
        card = next((c for c in p.playable_hand() if c.effect == 'korrina'), None)
        if card and any(a.damage > 0 and battle.can_pay_energy(p.active, a) for a in p.active.available_attacks):
            battle.play_trainer(card)

    @staticmethod
    def _metal_barrier_when_useful(battle: Battle):
        p = battle.players[battle.current]
        if not p.active or p.active.tool or not p.active.card.has_type('metal'):
            return
        barrier = next((c for c in p.playable_hand() if c.effect == 'metal_core_barrier'), None)
        if barrier is not None:
            battle.try_equip(barrier, p.active)

    def _rising_road_when_useful(self, battle: Battle):
        p, foe = battle.players[battle.current], battle.players[1-battle.current]
        if not p.active or not foe.active:
            return
        def value(mon):
            if not mon.can_attack:
                return -1
            projected_bench = [m for m in p.all_in_play() if m is not mon]
            return max((self.attack_utility(mon, foe.active, projected_bench, atk)
                        for atk in mon.available_attacks if battle.can_pay_energy(mon, atk)), default=0)
        best = max((m for m in p.bench if m.ability == 'rising_road' and m.ability_used_turn != battle.turn),
                   key=value, default=None)
        if best is not None and value(best) > 0 and value(best) > value(p.active) + 8:
            battle.use_ability(best)

    def _shifting_stream_when_useful(self, battle: Battle):
        p, foe = battle.players[battle.current], battle.players[1-battle.current]
        if not p.active or not p.active.card.has_type('water') or not p.bench or not foe.active:
            return
        user = next((m for m in p.all_in_play() if m.ability == 'shifting_stream'
                     and m.ability_used_turn != battle.turn), None)
        if user is None:
            return
        def value(mon):
            if not mon.can_attack:
                return 0
            projected_bench = p.bench if mon is p.active else [m for m in p.bench if m is not mon] + [p.active]
            return max((self.attack_utility(mon, foe.active, projected_bench, atk)
                        for atk in mon.available_attacks if battle.can_pay_energy(mon, atk)), default=0)
        chosen = max(p.bench, key=value)
        if value(chosen) > value(p.active) + 8:
            battle.use_ability(user, chosen)

    def _dark_chase_when_useful(self, battle: Battle):
        p, foe = battle.players[battle.current], battle.players[1-battle.current]
        if (not p.active or not foe.active or p.active.ability != 'dark_chase'
                or p.active.ability_used_turn == battle.turn or not p.active.can_attack):
            return
        attackers = [atk for atk in p.active.available_attacks if battle.can_pay_energy(p.active, atk)]
        wounded = [mon for mon in foe.bench if mon.damage > 0]
        if not attackers or not wounded:
            return
        def value(victim):
            return max(self.attack_utility(p.active, victim, p.bench, atk) for atk in attackers)
        chosen = max(wounded, key=value)
        if value(chosen) > value(foe.active):
            battle.use_ability(p.active, chosen)

    @staticmethod
    def _electric_generator_when_useful(battle: Battle):
        p = battle.players[battle.current]
        if p.item_locked or p.trainer_locked:
            return
        for item in list(p.playable_hand()):
            if item.effect != 'electric_generator' or battle.finished:
                continue
            options = []
            for slot, mon in enumerate(p.bench):
                if not mon.card.has_type('lightning'):
                    continue
                known = [(a, 0) for a in battle.available_attacks(mon, p.all_in_play())]
                for evo in p.hand:
                    if (evo.kind == 'pokemon' and evo.stage == mon.card.stage + 1
                            and evo.evolves_from.casefold() == mon.card.name.casefold()):
                        known.extend((a, 1) for a in evo.attacks)
                for atk, steps in known:
                    owned = Counter(mon.energy)
                    need = Counter(e for e in atk.cost if e != 'colorless')
                    if any(kind not in p.energy_types and kind != 'lightning' for kind in need - owned):
                        continue
                    trial = owned.copy(); trial['lightning'] += 1
                    before = max(len(atk.cost) - len(mon.energy), sum((need - owned).values()))
                    after = max(len(atk.cost) - len(mon.energy) - 1, sum((need - trial).values()))
                    if before > after:
                        options.append((after == 0, atk.damage - 18 * steps, -after, -slot, mon))
            if options:
                target = max(options, key=lambda row: row[:-1])[-1]
                battle.play_trainer(item, target=target)

    @staticmethod
    def _elemental_switch_when_useful(battle: Battle):
        p, foe = battle.players[battle.current], battle.players[1-battle.current]
        if p.item_locked or p.trainer_locked or not p.active or not p.active.can_attack:
            return
        item = next((c for c in p.playable_hand() if c.effect == 'elemental_switch'), None)
        if item is None:
            return
        moves = battle.available_attacks(p.active, p.all_in_play())
        before = max((a.damage for a in moves if battle.can_pay_energy(p.active, a, foe.active)), default=-1)
        picks = []
        for slot, donor in enumerate(p.bench):
            for kind in dict.fromkeys(donor.energy):
                if kind not in {'fire', 'water', 'lightning'}:
                    continue
                trial = InPlay(p.active.card, energy=[*p.active.energy, kind])
                after = max((a.damage for a in moves if battle.can_pay_energy(trial, a, foe.active)), default=-1)
                if after > before:
                    # Prefer not to take the only Energy reserved for a backup attacker.
                    preserve = any(battle.can_pay_energy(donor, atk) for atk in donor.available_attacks)
                    picks.append((after, -int(preserve), len(donor.energy), -slot, donor, kind))
        if picks:
            *_, donor, kind = max(picks, key=lambda row: row[:4])
            battle.play_trainer(item, target=donor, option=kind)

    @staticmethod
    def _kids_room_when_useful(battle: Battle):
        p = battle.players[battle.current]
        if not battle.stadium or battle.stadium.effect != 'kids_room' or p.kids_room_used:
            return
        roster_tools = [card for card in p.starting_roster if card.kind == 'tool']
        occupied = [*p.discarded_tools, *(m.tool for m in p.all_in_play() if m.tool),
                    *(c for c in p.hand if c.kind == 'tool')]
        remaining = Counter(c.id for c in roster_tools) - Counter(c.id for c in occupied)
        options = [c for c in roster_tools if remaining[c.id] > 0]
        if not options or not any(c.kind == 'tool' for c in p.deck):  # legality only
            return
        open_slots = [m for m in p.all_in_play() if not m.tool]
        def usable(tool, mon):
            if tool.effect in ('clear_veil', 'lucky_mittens'):
                return RuleAgent._new_tool_target(battle, tool.effect) is mon
            card = mon.card
            if tool.effect == 'heavy_helmet':
                return battle.retreat_cost(mon, p.bench if mon is p.active else [], stadium=battle.stadium) >= 3
            if tool.effect == 'elegant_cape':
                return card.stage == 1
            if tool.effect == 'eviolite' or tool.effect == 'small_balloon':
                return card.stage == 0
            if tool.effect in ('metal_core_barrier', 'steel_apron'):
                return card.has_type('metal')
            if tool.effect == 'leaf_cape':
                return card.has_type('grass')
            if tool.effect == 'big_air_balloon':
                return mon.card.stage == 2
            if tool.effect == 'light_ball':
                return card.name == 'Pikachu ex'
            if tool.effect == 'ancient_booster_capsule':
                return 'ancient' in card.tags
            if tool.effect == 'inflatable_boat':
                return card.has_type('water')
            if tool.effect == 'deceptive_needle':
                return card.has_type('darkness')
            if tool.effect == 'memory_light':
                return bool(mon.pre_evolutions)
            if tool.effect == 'protective_poncho':
                return mon is not p.active
            return True
        if not (open_slots and any(any(usable(c, m) for m in open_slots) for c in options)):
            return
        hand = p.playable_hand()
        if any(c.kind == 'tool' and any(usable(c, m) for m in open_slots) for c in hand):
            return
        copies = Counter(c.name for c in hand)
        offers = [c for c in hand if c.kind != 'tool' and (
                  copies[c.name] > 1 or (c.kind == 'stadium' and c.name == battle.stadium.name)
                  or (c.effect == 'pokeball' and len(p.bench) == 3)
                  or (c.kind == 'pokemon' and c.stage == 0 and len(p.bench) == 3))]
        if offers:
            chosen = min(offers, key=lambda c: (c.kind == 'pokemon', c.effect in ('rare_candy', 'research'), c.name))
            battle.use_stadium(selected_card=chosen)

    @staticmethod
    def _draw_stadium_when_useful(battle: Battle):
        p = battle.players[battle.current]
        if not battle.stadium or battle.stadium.effect in p.draw_stadiums_used:
            return
        effect = battle.stadium.effect
        if effect == 'abandoned_station' or effect == 'arcade':
            limit = 10 if effect == 'abandoned_station' else 7
            if p.deck and len(p.hand) < limit and not p.will_pending:
                battle.use_stadium()
        elif effect == 'area_zero':
            # Cycle only excess Basics, not a live setup or evolution line.
            basics = [c for c in p.hand if c.kind == 'pokemon' and c.stage == 0]
            counts = Counter(c.name for c in basics)
            in_play = {m.card.name for m in p.all_in_play()}
            offers = [c for c in basics if counts[c.name] > 1 or
                      (len(p.bench) == 3 and (c.name in in_play or len(p.hand) >= 6))]
            if offers:
                selected = min(offers, key=lambda c: (c.ability != '', c.points, c.hp))
                battle.use_stadium(selected_card=selected)

    @staticmethod
    def _mesagoza_when_useful(battle: Battle):
        p = battle.players[battle.current]
        if (battle.stadium and battle.stadium.effect == 'mesagoza'
                and not p.mesagoza_used and p.deck and len(p.hand) < 10):
            battle.use_stadium()

    @staticmethod
    def _draw_refresh_when_useful(battle: Battle, *, merchant_only: bool = False) -> None:
        p = battle.players[battle.current]
        if p.supporter_used or p.trainer_locked or not p.deck:
            return

        # A deck owner knows their own remaining card composition, not the order.
        # Expected Tool hits use the unordered total; the resolver alone reads top 4.
        hand = p.playable_hand()
        merchant = next((c for c in hand if c.effect == 'traveling_merchant'), None)
        tools_in_hand = sum(c.kind == 'tool' for c in hand)
        open_slots = sum(m.tool is None for m in p.all_in_play())
        draws = min(4, len(p.deck))
        if merchant is not None and open_slots > tools_in_hand and len(p.hand) <= 9:
            tools_in_deck = sum(c.kind == 'tool' for c in p.deck)
            if draws * tools_in_deck >= len(p.deck):  # at least one Tool in expectation
                battle.play_trainer(merchant)
                return

        if merchant_only:
            return
        iono = next((c for c in hand if c.effect == 'iono'), None)
        if iono is None or len(hand) < 3:
            return
        own = p.all_in_play()

        def useful(card):
            if card.kind == 'pokemon':
                if card.stage == 0:
                    return len(p.bench) < 3
                return any(m.card.name.casefold() == (card.evolves_from or '').casefold() for m in own)
            if card.kind == 'tool':
                return open_slots > 0
            if card.kind == 'item':
                return not p.item_locked
            return card.effect not in ('iono', 'traveling_merchant')

        # Retain a useful evolution, Item or different Supporter rather than
        # replacing a live hand. This decision doesn't inspect the opponent.
        if not any(useful(c) for c in hand if c is not iono) and any(useful(c) for c in p.deck):
            battle.play_trainer(iono)

    @staticmethod
    def _hand_items_when_useful(battle: Battle):
        p, foe = battle.players[battle.current], battle.players[1-battle.current]
        if p.item_locked or p.trainer_locked:
            return
        hand = p.playable_hand()
        spinner = next((c for c in hand if c.effect == 'prank_spinner'), None)
        maintenance = next((c for c in hand if c.effect == 'maintenance'), None)
        # A strong public odds advantage is enough; never inspect opposing
        # card identities. An otherwise empty own hand guarantees their side.
        if spinner and len(foe.hand) >= max(1, 3 * (len(hand)-1)):
            battle.play_trainer(spinner)
        elif maintenance:
            choices = list(hand)
            choices.remove(maintenance)
            copies = Counter(c.name for c in choices)
            board = p.all_in_play()
            def excess(c):
                return (copies[c.name] > 1 or (c.kind == 'pokemon' and c.stage > 0
                           and not any(mon.card.name.casefold() == c.evolves_from.casefold()
                                       for mon in board)))
            fodder = [c for c in choices if excess(c)]
            if len(fodder) >= 2:
                # Don't return the only two copies of the same needed card.
                pair = next(((a, b) for j, a in enumerate(fodder) for b in fodder[j+1:]
                            if a.name != b.name or copies[a.name] >= 3
                            or (a.kind == 'pokemon' and a.stage > 0 and
                                not any(mon.card.name.casefold() == a.evolves_from.casefold()
                                        for mon in board))), None)
                if pair is not None:
                    battle.play_trainer(maintenance, maintenance_cards=pair)
        hand = p.playable_hand()
        scope = next((c for c in hand if c.effect == 'hand_scope'), None)
        notice = next((c for c in hand if c.effect == 'nasty_notice'), None)
        red = next((c for c in hand if c.effect == 'red_card'), None)
        if notice and len(foe.hand) > 4 and (not red or len(foe.hand) >= 6):
            battle.play_trainer(notice)
        elif scope and red and len(foe.hand) in (3, 4):
            # Use only the legally revealed snapshot and only immediately.
            revealed = battle.play_trainer(scope)
            if (any(c.effect == 'cyrus' for c in revealed) and any(m.damage for m in p.bench)
                    or any(c.stage > 0 and any(m.card.name.casefold() == c.evolves_from.casefold()
                                             for m in foe.all_in_play()) for c in revealed)):
                battle.play_trainer(red)

    @staticmethod
    def _red_card_when_useful(battle: Battle):
        p, foe = battle.players[battle.current], battle.players[1-battle.current]
        # Only hand size and the available deck count are public. Never see
        # the contents or give an opponent cards when they are short on options.
        if p.item_locked or p.trainer_locked or len(foe.hand) < 5:
            return
        item = next((c for c in p.playable_hand() if c.effect == 'red_card'), None)
        if item:
            battle.play_trainer(item)

    @staticmethod
    def _dawn_when_useful(battle: Battle):
        p = battle.players[battle.current]
        if p.supporter_used or not p.active or not p.active.can_attack:
            return
        dawn = next((card for card in p.playable_hand() if card.effect == 'dawn_move_energy'), None)
        if dawn is None:
            return
        current = max((atk.damage for atk in p.active.available_attacks
                       if battle.can_pay_energy(p.active, atk)), default=-20)
        options = []
        for donor in p.bench:
            for energy in dict.fromkeys(donor.energy):
                trial = InPlay(p.active.card, energy=[*p.active.energy, energy])
                after = max((atk.damage for atk in trial.available_attacks
                             if battle.can_pay_energy(trial, atk)), default=-20)
                if after > current:
                    options.append((after, len(donor.energy), donor, energy))
        if options:
            _, _, donor, energy = max(options, key=lambda x: x[:2])
            battle.play_trainer(dawn, target=donor, option=energy)

    def _bench_fossils_when_useful(self, battle: Battle):
        p = battle.players[battle.current]
        if battle.finished or p.item_locked or len(p.bench) >= 3:
            return
        for fossil in p.playable_hand():
            if fossil.effect != 'fossil':
                continue
            has_evolution = any(c.kind == 'pokemon' and c.stage == 1
                                and c.evolves_from.casefold() == fossil.name.casefold()
                                for c in p.starting_roster)
            candy_line = any(c.kind == 'pokemon' and c.stage == 2
                             and self.line_map.get(c.evolves_from.casefold(), '').casefold() == fossil.name.casefold()
                             for c in p.starting_roster)
            same_waiting = any(mon.card.name == fossil.name for mon in p.all_in_play())
            if not p.bench or ((has_evolution or candy_line) and not same_waiting):
                battle.play_trainer(fossil)
                if len(p.bench) >= 3:
                    break

    @staticmethod
    def _discard_fossil_when_useful(battle: Battle):
        own, foe = battle.players[battle.current], battle.players[1-battle.current]
        if battle.finished or own.active is None or own.active.card.effect != 'fossil' or not own.bench:
            return
        def score(mon):
            ready = [a.damage for a in battle.available_attacks(mon, own.all_in_play())
                     if battle.can_pay_energy(mon, a, foe.active) and battle.has_attack_resources(own, a)
                     and (a.effect != 'hexing_flight' or mon is not own.active)]
            return (mon.card.effect != 'fossil', bool(ready), max(ready, default=0),
                    len(mon.energy), mon.max_hp - mon.damage)
        incoming = max(own.bench, key=score)
        if incoming.card.effect != 'fossil' and (score(incoming)[1] or own.active.damage > 0):
            battle.discard_fossil(own.active, replacement=incoming)

    @staticmethod
    def _quick_grow_when_useful(battle: Battle):
        p = battle.players[battle.current]
        # Rank public targets; the engine samples the actual evolution, not the agent.
        for card in list(p.playable_hand()):
            if card.effect != 'quick_grow_extract' or battle.finished:
                continue
            targets = battle.quick_grow_extract_targets(battle.current)
            if targets:
                target = max(targets, key=lambda mon: (
                    mon is p.active, bool(mon.energy), mon.card.stage, -mon.damage))
                battle.play_trainer(card, target=target)

    @staticmethod
    def _grass_healing_when_useful(battle: Battle):
        p = battle.players[battle.current]
        for mon in p.all_in_play():
            if mon.ability_used_turn == battle.turn:
                continue
            if mon.ability == 'sunny_heal' and p.active and p.active.damage >= 10:
                battle.use_ability(mon)
            elif (mon.ability == 'honey_gather' and len(p.hand) < 10 and not p.trainer_locked
                  and not p.item_locked and any(target.damage >= 20 for target in p.all_in_play())):
                battle.use_ability(mon)
        if p.item_locked:
            return
        for item in list(p.playable_hand()):
            if item.effect != 'sweet_honey':
                continue
            targets = [mon for mon in p.all_in_play() if mon.damage >= 20]
            if targets:
                battle.play_trainer(item, target=max(targets, key=lambda mon: (mon is p.active,mon.damage)))

    @staticmethod
    def _defensive_trainers_when_useful(battle: Battle):
        p, foe = battle.players[battle.current], battle.players[1-battle.current]
        if not p.active or not foe.active:
            return
        for card in list(p.playable_hand()):
            effect = card.effect
            if (effect not in battle.DEFENSIVE_TRAINERS or
                    (card.kind == 'supporter' and p.supporter_used) or
                    (effect == 'beast_wall_defense' and (p.item_locked or foe.points))):
                continue
            if not battle.defensive_trainer_applies(effect, p.active.card, foe.active.card):
                continue
            threats = [a for a in battle.available_attacks(foe.active, foe.all_in_play())
                       if a.damage and a.effect != 'brick_break'
                       and battle.can_pay_energy(foe.active, a, p.active)
                       and battle.has_attack_resources(foe, a)]
            if not threats:
                continue
            incoming = max(battle.attack_damage_after_tool(p.active,
                           battle.weakness_damage(a.damage, foe.active.card, p.active.card, battle.stadium),
                           foe.active.card) for a in threats)
            already = sum(battle.DEFENSIVE_TRAINERS[e][1] for t,e in p.next_turn_defense
                          if t == battle.turn + 1
                          and battle.defensive_trainer_applies(e, p.active.card, foe.active.card))
            incoming = max(0, incoming - already)
            hp = p.active.max_hp - p.active.damage
            reduction = battle.DEFENSIVE_TRAINERS[effect][1]
            if (incoming >= hp and (effect == 'hala_defense' or incoming - reduction < hp)
                    or incoming > 0 and reduction > 0 and (card.kind == 'item' or reduction >= 50)):
                battle.play_trainer(card)

    @staticmethod
    def _full_heal_when_useful(battle: Battle):
        p, foe = battle.players[battle.current], battle.players[1-battle.current]
        active = p.active
        if p.item_locked or not active or not active.has_special_condition:
            return
        card = next((c for c in p.playable_hand() if c.effect == 'full_heal'), None)
        if card is None:
            return
        available = any(
            battle.can_pay_energy(active, a, foe.active)
            and (a.effect != 'hexing_flight' or active.entered_active_at == battle.turn)
            for a in battle.available_attacks(active, p.all_in_play())
        )
        threatened = active.max_hp - active.damage
        tick = 10*active.poisoned + 20*active.burned
        retreat_needed = (active.status in ('asleep','paralyzed') and p.bench and not p.retreated
                          and not active.retreat_locked
                          and len(active.energy) >= battle.retreat_cost(active,p.bench,p.retreat_discount,battle.stadium)
                          and any(battle.can_pay_energy(m,a,foe.active)
                                  for m in p.bench for a in m.available_attacks))
        # Paralysis expires between turns; don't spend the Item solely for that.
        # Prioritize a blocked attack/retreat, an imminent tick KO, or stacked damage.
        if (active.status and available) or retreat_needed or (tick and threatened <= tick + 20) or tick >= 30:
            battle.play_trainer(card, target=active)

    @staticmethod
    def _new_tool_target(battle: Battle, effect: str) -> InPlay | None:
        i = battle.current
        p, foe = battle.players[i], battle.players[1-i]
        legal = [mon for mon in p.all_in_play() if mon.tool is None]
        if effect == 'clear_veil':
            if foe.active is None:
                return None
            threats = Battle.available_attacks(foe.active, foe.all_in_play())
            if any(a.effect in Battle.VEIL_ACTIVE_ATTACK_EFFECTS for a in threats):
                return next((m for m in legal if m is p.active), None)
            if any(a.effect == 'discard_2_global_random' for a in threats):
                return max((m for m in legal if m.energy), key=lambda m: (len(m.energy), m is p.active),
                           default=None)
            return None
        if effect == 'lucky_mittens':
            if foe.active is None or not p.deck or len(p.hand) >= 10:
                return None
            # Prefer the active attacker; do not occupy a setup-only Pokémon's Tool slot.
            return max((m for m in legal if any(
                a.damage > 0 or a.effect in ('bench_only_30', 'bench_only_50', 'draco_meteor', 'draconic_meteor')
                for a in Battle.available_attacks(m, p.all_in_play()))),
                key=lambda m: (m is p.active, any(Battle.can_pay_energy(m, a) and a.damage > 0
                    for a in Battle.available_attacks(m, p.all_in_play())), len(m.energy)),
                default=None)
        if effect == 'big_air_balloon':
            return max((m for m in legal if m.card.stage == 2 and m.card.retreat > 0),
                       key=lambda m: (m is p.active, m.card.retreat, -len(m.energy)), default=None)
        if effect == 'poison_barb':
            if (any(m is p.active for m in legal) and foe.active and
                    not battle._special_condition_shield(foe, foe.active)):
                return p.active
            return None
        if len(p.hand) >= 10:
            return None
        return max(legal, key=lambda m: (m is p.active, len(m.pre_evolutions), bool(m.ability)),
                   default=None)

    @staticmethod
    def _berry_target(battle: Battle, effect: str) -> InPlay | None:
        i = battle.current
        p, foe = battle.players[i], battle.players[1-i]
        legal = [mon for mon in p.all_in_play() if mon.tool is None]
        if effect == 'lum_berry':
            afflicted = [mon for mon in legal if mon.has_special_condition]
            if afflicted:
                return max(afflicted, key=lambda mon: (mon is p.active, len(mon.energy)))
            threats = ('sleep_active','soothing_lullaby','poison_and_sleep','coin_paralyze',
                       'confuse_active','rapid_smashers','discard_grass_1_poison',
                       'discard_fire_1_burn','burn_if_stadium','severe_gas')
            if (p.active is not None and any(mon is p.active for mon in legal)
                    and not battle._special_condition_shield(p,p.active)
                    and any(a.effect in threats for mon in foe.all_in_play() for a in mon.card.attacks)):
                return p.active
            return None
        return max(legal, default=None, key=lambda mon: (
            2 * (mon.max_hp - mon.damage) <= mon.max_hp,
            mon is p.active and mon.max_hp >= 80, bool(mon.damage),
            mon.max_hp, len(mon.energy)))

    @staticmethod
    def _malasada_when_useful(battle: Battle):
        p = battle.players[battle.current]
        active = p.active
        if p.item_locked or active is None:
            return
        item = next((c for c in p.playable_hand() if c.effect == 'big_malasada'), None)
        if item is None:
            return
        if active.has_special_condition:
            battle.play_trainer(item)
        elif (active.damage >= 10 and active.max_hp - active.damage <= 60
              and not any(c.effect in ('potion', 'super_potion') for c in p.playable_hand())):
            battle.play_trainer(item)

    @staticmethod
    def _super_potion_when_useful(battle: Battle):
        p, foe = battle.players[battle.current], battle.players[1-battle.current]
        if p.item_locked:
            return
        item = next((c for c in p.playable_hand() if c.effect == 'super_potion'), None)
        if item is None:
            return
        candidates = []
        for mon in p.all_in_play():
            if mon.damage <= 0 or not mon.energy:
                continue
            hp = mon.max_hp - mon.damage
            heal = min(40,mon.damage)
            tick = (10 * mon.poisoned + 20 * mon.burned) if mon is p.active else 0
            saves = hp <= tick < hp + heal
            attacks = [a for a in mon.available_attacks if battle.can_pay_energy(mon,a,foe.active)]
            if attacks:
                safe = True
                for kind in set(mon.energy):
                    after = InPlay(mon.card,energy=list(mon.energy))
                    after.energy.remove(kind)
                    if not any(battle.can_pay_energy(after,a,foe.active) for a in attacks):
                        safe = False
                        break
            else:
                safe = len(mon.energy) > 1
            if saves or (safe and heal >= 30 and (mon is p.active or mon.card.points >= 2)):
                candidates.append((saves,mon is p.active,heal,mon.card.points,mon))
        if candidates:
            battle.play_trainer(item,target=max(candidates,key=lambda row:row[:-1])[-1])

    @staticmethod
    def _potion_when_useful(battle: Battle):
        p = battle.players[battle.current]
        if p.item_locked:
            return
        for item in list(p.playable_hand()):
            if item.effect != 'potion':
                continue
            def rank(mon):
                remaining = mon.max_hp - mon.damage
                tick = 10*mon.poisoned + 20*mon.burned
                saves = (mon is p.active and remaining <= tick < remaining + min(20,mon.damage))
                return saves, mon is p.active, mon.card.points, len(mon.energy), min(20,mon.damage)
            choices = [mon for mon in p.all_in_play() if mon.damage and
                       (rank(mon)[0] or (mon.damage >= 20 and
                        (mon is p.active or mon.card.points >= 2 or len(mon.energy) >= 2)))]
            if choices:
                battle.play_trainer(item, target=max(choices,key=rank))

    @staticmethod
    def _erika_when_useful(battle: Battle):
        p = battle.players[battle.current]
        if p.supporter_used:
            return
        targets = [mon for mon in p.all_in_play() if mon.card.has_type('grass') and mon.damage >= 30]
        erika = next((c for c in p.playable_hand() if c.effect == 'erika'), None)
        if erika and targets:
            target = max(targets, key=lambda mon: (mon is p.active, min(50, mon.damage)))
            battle.play_trainer(erika, target=target)

    @staticmethod
    def _fragrant_forest_when_useful(battle: Battle):
        p = battle.players[battle.current]
        if (battle.stadium and battle.stadium.effect == 'fragrant_forest'
                and not p.fragrant_forest_used and len(p.hand) < 10 and len(p.bench) < 3
                and any(c.kind == 'pokemon' and c.stage == 0 and c.has_type('grass') for c in p.deck)):
            battle.use_stadium()
            found = p.hand[-1]
            battle.bench_basic(found)

    @staticmethod
    def _chase_order_sacrifice(battle: Battle, attack: Attack) -> InPlay | None:
        if attack.effect != 'chase_order':
            return None
        i = battle.current
        own, foe = battle.players[i], battle.players[1-i]
        if not own.active or not foe.active:
            return None
        base = attack.damage + (10 if battle.stadium and battle.stadium.effect == 'training_area'
                                and own.active.card.stage == 1 else 0)
        def estimated_damage(raw):
            if own.active.teary_reduction:
                raw = max(0, raw - 30)
            raw = battle.weakness_damage(raw, own.active.card, foe.active.card, battle.stadium)
            raw = battle.attack_damage_after_tool(foe.active, raw, own.active.card,
                effective_retreat=battle.retreat_cost(foe.active, foe.bench))
            if foe.active.card.has_type('metal') and any(m.ability == 'metal_scrum' for m in foe.all_in_play()):
                raw = max(0, raw-20)
            return raw
        normal, boosted = estimated_damage(base), estimated_damage(base+70)
        if not (normal < foe.active.max_hp - foe.active.damage <= boosted):
            return None
        winning = own.points + foe.active.card.points >= 3 or not foe.bench
        candidates = [m for m in own.bench if m.card.stage == 0 and m.card.has_type('grass')
                      and (winning or (not m.card.is_ex and not m.energy
                                      and m.tool is None and m.ability != 'soothing_wind'))]
        return min(candidates, key=lambda m: (
            m.ability == 'soothing_wind', m.card.points, len(m.energy), m.tool is not None),
            default=None)

    @staticmethod
    def _celestic_town_elder_when_useful(battle: Battle):
        p = battle.players[battle.current]
        if p.supporter_used or len(p.bench) >= 3 or not any(c.stage == 0 for c in p.discarded_pokemon):
            return
        elder = next((c for c in p.playable_hand() if c.effect == 'celestic_town_elder'), None)
        if elder is not None:
            battle.play_trainer(elder)

    @staticmethod
    def _shear_when_useful(battle: Battle, mon: InPlay) -> bool:
        player = battle.players[battle.current]
        if not player.deck or mon.ability_used_turn == battle.turn:
            return False
        # Use known hand cards only. Preserve crucial first copies of
        # evolution/search cards; trade a redundant or temporarily dead card.
        copies = Counter(card.name for card in player.hand)
        choices = [c for c in player.playable_hand()
                   if copies[c.name] > 1 or (c.kind == 'stadium' and battle.stadium and c.name == battle.stadium.name)
                   or (c.effect == 'pokeball' and len(player.bench) == 3)]
        if not choices:
            return False
        chosen = min(choices, key=lambda c: (c.kind == 'pokemon', c.effect == 'rare_candy', c.effect == 'research'))
        battle.use_ability(mon, chosen)
        return True

    @staticmethod
    def _search_roster_unaccounted(player: Player) -> list[Card]:
        # The pile contents and order are deliberately not consulted here.
        visible = Counter(c.id for c in [*player.hand, *player.discarded_pokemon,
                          *(c for mon in player.all_in_play() for c in [mon.card, *mon.pre_evolutions])])
        remaining = []
        for c in player.starting_roster:
            if visible[c.id]:
                visible[c.id] -= 1
            else:
                remaining.append(c)
        return remaining

    @classmethod
    def _four_trainer_items_when_useful(cls, battle: Battle):
        p = battle.players[battle.current]
        if p.item_locked or p.trainer_locked:
            return
        for card in list(p.playable_hand()):
            if card.effect == 'mythical_slab' and p.deck and any(
                c.kind == 'pokemon' and c.has_type('psychic') for c in cls._search_roster_unaccounted(p)
            ):
                battle.play_trainer(card)
            elif (card.effect == 'fishing_net' and len(p.bench) < 3
                  and not any(c.kind == 'pokemon' and c.stage == 0 for c in p.hand)
                  and any(battle.fishing_net_matches(c) for c in p.discarded_pokemon)):
                battle.play_trainer(card)

    @classmethod
    def _researcher_and_puppies_when_useful(cls, battle: Battle):
        p = battle.players[battle.current]
        if p.supporter_used or p.trainer_locked or not p.deck:
            return
        available = p.playable_hand()
        remaining = cls._search_roster_unaccounted(p)
        puppies = next((c for c in available if c.effect == 'puppy_loving_girl'), None)
        researcher = next((c for c in available if c.effect == 'rocket_researcher'), None)
        if puppies is not None and any(battle.has_puppy_pile(c) for c in remaining):
            battle.play_trainer(puppies)
        elif (researcher is not None and any(battle.rocket_researcher_matches(c) for c in remaining)
              and (p.will_pending or not any(c.effect == 'research' for c in available))):
            battle.play_trainer(researcher)

    @staticmethod
    def _deck_view_items_when_useful(battle: Battle):
        p = battle.players[battle.current]
        if p.item_locked or p.trainer_locked or not p.deck:
            return
        available = p.playable_hand()
        rotom = next((c for c in available if c.effect == 'rotom_dex'), None)
        dex = next((c for c in available if c.effect == 'pokedex'), None)
        # Pokédex supplies genuine private information; without a follow-up
        # shuffle option, spend it only to free space near the hand cap.
        preview = battle.play_trainer(dex) if dex is not None and (rotom is not None or len(p.hand) >= 8) else ()
        if rotom is None or len(p.deck) <= 1:
            return
        board = tuple(m.card for m in p.all_in_play())
        known_hand = tuple(p.hand)
        current_names = {c.name for c in (*board, *known_hand)}
        def rating(card):
            if card.kind == 'pokemon':
                if card.stage == 0:
                    return 3 if len(p.bench) < 2 and card.name not in current_names else 1
                return 3 if card.evolves_from in current_names else 0
            return 2 if card.effect in ('research','pokeball','rare_candy') else 1
        # The top card is first seen *after* Rotom Dex is committed. Any
        # info about lower cards comes solely from a just-played Pokédex.
        battle.play_trainer(rotom, choose_rotom_shuffle=lambda top:
                            rating(top) == 0 and not any(rating(c) >= 3 for c in preview[1:]))

    @classmethod
    def _gladion_when_useful(cls, battle: Battle):
        p = battle.players[battle.current]
        if p.supporter_used or p.trainer_locked or not p.deck:
            return
        gladion = next((c for c in p.playable_hand() if c.effect == 'gladion'), None)
        if gladion is None:
            return
        if any(c.effect == 'research' for c in p.hand) and len(p.hand) >= 5:
            return
        candidates = [c for c in cls._search_roster_unaccounted(p) if battle.gladion_matches(c)]
        if not candidates:
            return
        board = [m.card for m in p.all_in_play()]
        has_base = any(c.name == 'Type: Null' for c in (*board, *p.hand))
        has_evo = any(c.name == 'Silvally' for c in p.hand)
        useful = len(p.bench) < 3 and not has_base and any(c.name == 'Type: Null' for c in candidates)
        useful |= has_base and not has_evo and any(c.name == 'Silvally' for c in candidates)
        if useful:
            battle.play_trainer(gladion)

    @staticmethod
    def _skyla_when_useful(battle: Battle):
        p, foe = battle.players[battle.current], battle.players[1-battle.current]
        if (p.supporter_used or p.trainer_locked or p.active is None or p.active.card.stage != 1
                or foe.active is None or not p.bench):
            return
        skyla = next((c for c in p.playable_hand() if c.effect == 'skyla'), None)
        if skyla is None:
            return
        def attack_score(mon, promoted):
            if not mon.can_attack:
                return 0
            return max((a.damage + (20 if a.damage > 0 and mon.card.has_type(foe.active.card.weakness) else 0)
                        for a in battle.available_attacks(mon,p.all_in_play())
                        if battle.can_pay_energy(mon, a, foe.active)
                        and (a.effect != 'hexing_flight' or promoted or mon.entered_active_at == battle.turn)), default=0)
        active = p.active
        new = max(p.bench, key=lambda mon: (attack_score(mon, True), mon.max_hp - mon.damage))
        old_power, new_power = attack_score(active, False), attack_score(new, True)
        free_retreat = (active.can_retreat and not p.retreated and
                        battle.retreat_cost(active,p.bench,p.retreat_discount,battle.stadium) == 0)
        if not free_retreat and (new_power >= old_power + 25 or (active.max_hp-active.damage <= 30
                and new.max_hp-new.damage >= 70 and new_power >= old_power)):
            battle.play_trainer(skyla, target=new)

    @staticmethod
    def _watch_over_when_useful(battle: Battle):
        p = battle.players[battle.current]
        for user in p.all_in_play():
            if (p.active and p.active.damage > 0 and user.ability == 'watch_over'
                    and user.ability_used_turn != battle.turn):
                battle.use_ability(user)

    @staticmethod
    def _random_trainer_search_when_useful(battle: Battle):
        # Use only hand, visible board and pile size, never the next card.
        p = battle.players[battle.current]
        if not p.deck:
            return
        visible = p.playable_hand()
        pads = [card for card in visible if card.effect == 'order_pad']
        other_items = sum(card.kind == 'item' and card.effect != 'order_pad' for card in visible)
        if pads and not p.item_locked and (p.will_pending or other_items <= 1):
            battle.play_trainer(pads[0])
        # In a small hand without a competing Supporter, Arven is a
        # reasonable fallback; preserve Will, Research and other alternatives.
        visible = p.playable_hand()
        supporters = [card for card in visible if card.kind == 'supporter']
        arven = next((card for card in supporters if card.effect == 'arven'), None)
        if (p.deck and arven is not None and not p.supporter_used and len(p.hand) <= 5
                and all(card.effect == 'arven' for card in supporters)
                and (other_items <= 1 or any(mon.tool is None for mon in p.all_in_play()))):
            battle.play_trainer(arven)

    @staticmethod
    def _disruption_when_useful(battle: Battle):
        """Use visible attachments, threats and escape routes; never peek at hands or coins."""
        if battle.finished:
            return
        p, opp = battle.players[battle.current], battle.players[1-battle.current]
        mon = opp.active
        if not mon or not p.active or p.trainer_locked:
            return
        hand = p.playable_hand()
        effects = ('goozooka', 'squirt_bottle', 'hitting_hammer', 'team_rocket_grunt')
        held = {card.effect: card for card in hand if card.effect in effects}
        if not held:
            return
        own_damage = max((attack.damage + p.active.insatiable_striking_bonus(attack, battle.turn)
                          for attack in battle.available_attacks(p.active, p.all_in_play())
                          if p.active.can_attack and battle.can_pay_energy(p.active, attack, mon)), default=0)
        if battle._attack_damage_to(1-battle.current, mon, own_damage, p.active.card,
                                    apply_weakness=True, preview=True) >= mon.max_hp - mon.damage:
            return
        def power(target, attachments=None):
            trial = target if attachments is None else InPlay(target.card, energy=attachments,
                                                               stompy_jammed=target.stompy_jammed)
            return max((attack.damage for attack in battle.available_attacks(target, opp.all_in_play())
                        if target.can_attack and battle.can_pay_energy(trial, attack, p.active)), default=0)
        fire = held.get('squirt_bottle')
        hammer = held.get('hitting_hammer')
        grunt = held.get('team_rocket_grunt')
        goo = held.get('goozooka')
        if fire and not p.item_locked and 'fire' in mon.energy:
            without_fire = list(mon.energy)
            without_fire.remove('fire')
            if power(mon) > power(mon, without_fire) or len(mon.energy) <= 2:
                battle.play_trainer(fire)
        if hammer and not p.item_locked and mon.energy and (power(mon) > 0 or len(mon.energy) <= 2):
            battle.play_trainer(hammer)
        # Do not spend the Supporter slot for a low-certainty discard when we
        # have an alternative or the board does not present a serious threat.
        if (grunt and mon.energy and not p.supporter_used
                and not any(c.kind == 'supporter' and c.effect != 'team_rocket_grunt' for c in hand)
                and power(mon) >= 50):
            battle.play_trainer(grunt)
        if goo and not p.item_locked and opp.bench and mon.can_retreat:
            cost = battle.retreat_cost(mon, opp.bench, stadium=battle.stadium)
            available = len(mon.energy)
            bench_power = max((power(other) for other in opp.bench), default=0)
            if cost <= available + 1 and (bench_power > power(mon) + 20 or
                                          (own_damage > 0 and mon.max_hp - mon.damage <= 2 * own_damage)):
                battle.play_trainer(goo)

    @staticmethod
    def _damage_supporter_ko(battle: Battle, viable: list[Attack] | None = None, *, allow_tempo: bool = False):
        i = battle.current
        p, foe = battle.players[i], battle.players[1-i]
        attacker, defender = p.active, foe.active
        if (p.supporter_used or p.trainer_locked or attacker is None or defender is None or not attacker.can_attack
                or attacker.status == 'confused' or attacker.mirror_shot_pending):
            return None
        cards = sorted((c for c in p.playable_hand() if c.kind == 'supporter'
                        and battle.damage_supporter_bonus(c.effect, defender, attacker.card)),
                       key=lambda c: battle.damage_supporter_bonus(c.effect, defender, attacker.card))
        if not cards:
            return None
        if viable is None:
            viable = [a for a in battle.available_attacks(attacker, p.all_in_play())
                      if battle.can_pay_energy(attacker, a, defender)]
        remain = defender.max_hp - defender.damage
        candidates = []
        tempo = []
        best_base = max((attack.damage for attack in viable), default=0)
        for attack in viable:
            effect = attack.effect
            amount = attack.damage + attacker.insatiable_striking_bonus(attack, battle.turn)
            if effect == 'water_snipe_130_discard':
                if min(foe.all_in_play(), key=lambda m:(m.max_hp-m.damage,m.card.points)) is not defender:
                    continue
                amount = 130
            elif effect == 'ice_blade':
                if foe.bench:
                    continue  # target-aware Lorelei considers these choices separately
            else:
                if effect == 'bench_plus_30':
                    amount += 30 * len(p.bench)
                elif effect in ('both_benches_times_20', 'frenzied_blade'):
                    amount = (amount if effect == 'frenzied_blade' else 0) + 20 * (len(p.bench) + len(foe.bench))
                elif effect == 'merciless_strike':
                    amount += 50 if defender.damage else 0
                elif effect == 'against_ex_plus_30':
                    amount += 30 * defender.card.is_ex
                elif effect == 'stadium_plus_40':
                    amount += 40 * (battle.stadium is not None)
                elif effect == 'evolution_plus_80':
                    amount += 80 * (defender.card.stage > 0)
                elif effect == 'basic_plus_50':
                    amount += 50 * (defender.card.stage == 0)
                elif effect == 'own_point_bonus_30':
                    amount += 30 * p.points
                elif effect == 'scar_charged_smash':
                    amount += 60 if attacker.damage > 0 else 0
                elif effect not in ('', 'heal_self_30', 'sunny_wind', 'snipe_10_bench', 'snipe_20_bench',
                                    *ALL_BENCH_HIT,
                                    'discard_1_self_random', 'discard_2_self_random', 'discard_2_lightning',
                                    *TYPED_SELF_DISCARD,
                                    'discard_all_self_energy', 'draw_1', 'coin_paralyze', 'sleep_active',
                                    'confuse_active', 'stiffen', 'lock_retreat', 'mirror_shot',
                                    'brick_break', 'stompy_jammer', 'fire_fang_incineroar',
                                    'trainer_lock_next_turn', 'item_lock_next_turn'):
                    continue
                if p.eevee_attack_bonus and attacker.card.evolves_from.casefold() == 'eevee':
                    amount += p.eevee_attack_bonus
                if battle.stadium and battle.stadium.effect == 'training_area' and attacker.card.stage == 1 and amount > 0:
                    amount += 10
                if amount > 0 and attacker.card.name in ('Magneton', 'Heliolisk'):
                    amount += p.clemont_damage_bonus
                amount = battle.light_ball_damage(attacker, amount)
                if amount > 0:
                    amount += sum(n for _,n in battle.fighting_attack_bonuses(attacker, defender, p))
            if amount <= 0:
                continue
            def dealt(supporter):
                return battle._attack_damage_to(1-i, defender, amount, attacker.card, apply_weakness=True,
                                                preview=True, damage_supporter=supporter,
                                                ignore_defender_effects=attack.effect == 'brick_break')
            if dealt('') >= remain:
                return None  # Don't spend a Supporter when a known attack already secures it.
            for card in cards:
                damage = dealt(card.effect)
                if damage >= remain:
                    candidates.append((len(attack.cost), cards.index(card), attack, card))
                    break
                if allow_tempo and card.effect in NAMED_DAMAGE_SUPPORTERS:
                    plain = dealt('')
                    if damage >= best_base and damage - plain >= 30 and damage >= 60:
                        tempo.append((damage, -len(attack.cost), attack, card))
        if candidates:
            _, _, attack, card = min(candidates, key=lambda option: option[:2])
            return attack, card
        if tempo:
            _, _, attack, card = max(tempo, key=lambda option: option[:2])
            return attack, card
        return None

    @staticmethod
    def _lorelei_target_ko(battle: Battle, viable: list[Attack] | None = None):
        i = battle.current
        own, foe = battle.players[i], battle.players[1-i]
        mon, defender = own.active, foe.active
        if (own.supporter_used or own.trainer_locked or not foe.bench or not mon
                or not defender or not mon.can_attack or mon.status == 'confused' or mon.mirror_shot_pending
                or not battle.damage_supporter_bonus('lorelei', defender, mon.card)):
            return None
        trainer = next((c for c in own.playable_hand() if c.kind == 'supporter' and c.effect == 'lorelei'), None)
        if trainer is None:
            return None
        if viable is None:
            viable = [a for a in battle.available_attacks(mon, own.all_in_play())
                      if battle.can_pay_energy(mon, a, defender) and battle.has_attack_resources(own, a)]

        def score(hits, supporter):
            knocked = [victim for victim, base in hits if battle._attack_damage_to(
                1-i, victim, base, mon.card, apply_weakness=victim is defender, preview=True,
                damage_supporter=supporter) >= victim.max_hp-victim.damage]
            points = sum(target.card.points for target in knocked)
            win = own.points + points >= 3 or len(knocked) == len(foe.all_in_play())
            return win, points

        candidates = []
        unboosted_best = (False, 0)
        for atk in viable:
            # Exact deterministic Splash and single-snipe moves, not random
            # damage or status effects. No look at either hidden hand/deck.
            if atk.effect in ALL_BENCH_HIT:
                hits = [(defender, atk.damage), *((b, ALL_BENCH_HIT[atk.effect]) for b in foe.bench)]
                plays = [(None, hits)]
            elif atk.effect in ('snipe_10_bench', 'snipe_20_bench'):
                base = 10 if atk.effect == 'snipe_10_bench' else 20
                plays = [(b, [(defender, atk.damage), (b, base)]) for b in foe.bench]
            elif atk.effect in ('bench_only_30', 'bench_only_50', 'water_snipe_130_discard', 'ice_blade'):
                base = {'bench_only_30': 30, 'bench_only_50': 50, 'water_snipe_130_discard': 130,
                        'ice_blade': atk.damage}[atk.effect]
                targets = foe.all_in_play() if atk.effect in ('water_snipe_130_discard', 'ice_blade') else foe.bench
                plays = [(b, [(b, base)]) for b in targets]
            elif not atk.effect:
                plays = [(None, [(defender, atk.damage)])]
            else:
                continue
            for chosen, hits in plays:
                before = score(hits, '')
                unboosted_best = max(unboosted_best, before)
                if atk.effect != 'ice_blade' and all(victim is defender for victim, _ in hits):
                    continue
                boosted = score(hits, 'lorelei')
                if boosted > before:
                    candidates.append((boosted, -len(atk.cost), atk, chosen))
        if candidates:
            benefit, _, atk, chosen = max(candidates, key=lambda c: c[:2])
            if benefit > unboosted_best:
                return atk, trainer, chosen
        return None

    @classmethod
    def _barry_attack(cls, battle: Battle):
        p, foe = battle.players[battle.current], battle.players[1-battle.current]
        attacker, defender = p.active, foe.active
        if (p.supporter_used or p.trainer_locked or attacker is None or defender is None or
                attacker.card.name not in BARRY_ATTACKERS or not attacker.can_attack or
                attacker.status == 'confused' or attacker.mirror_shot_pending):
            return None
        supporter = next((c for c in p.playable_hand() if c.effect == 'barry' and c.kind == 'supporter'), None)
        if supporter is None:
            return None
        attacks = [a for a in battle.available_attacks(attacker, p.all_in_play())
                   if battle.has_attack_resources(p, a)]
        ready = [a for a in attacks if battle.can_pay_energy(attacker, a, defender)]
        if any(not a.effect and a.damage > 0 and
               battle._attack_damage_to(1-battle.current, defender, a.damage, attacker.card,
                                        apply_weakness=True, preview=True) >= defender.max_hp - defender.damage
               for a in ready):
            return None
        current = max((cls.attack_utility(attacker, defender, p.bench, a) for a in ready), default=0)
        options = [a for a in attacks if a not in ready and a.damage > 0 and
                   battle.can_pay_energy(attacker, a, defender, attack_supporter='barry')]
        if not options:
            return None
        attack = max(options, key=lambda a: cls.attack_utility(attacker, defender, p.bench, a))
        if cls.attack_utility(attacker, defender, p.bench, attack) < current + 35:
            return None
        return attack, supporter

    @staticmethod
    def _genome_plan(battle: Battle, *, consider_will: bool = True) -> InPlay | None:
        i = battle.current
        p, foe = battle.players[i], battle.players[1-i]
        active, defending = p.active, foe.active
        if (battle.finished or p.item_locked or active is None or defending is None
                or not active.can_attack or active.status == 'confused' or active.mirror_shot_pending
                or not any(c.effect == 'genome_converter_y' for c in p.playable_hand())):
            return None
        donors = battle.genome_converter_donors(p)
        n = active.energy.count('psychic')
        will = p.will_pending or (consider_will and not p.supporter_used
                                 and any(c.effect == 'will' for c in p.playable_hand()))
        def forecast(count):
            return battle.psychic_blaster_forecast(active, defending, psychic=count, will=will,
                defense_bench=tuple(foe.bench), stadium=battle.stadium, supporter=p.active_damage_supporter)
        baseline_damage, baseline_ko = forecast(n)
        best, best_gain = None, 0.0
        for donor in donors:
            after_count = n + donor.energy.count('psychic')
            if after_count < 2:
                continue
            new_damage, new_ko = forecast(after_count)
            # Judge full-donor loss, not merely the individual orb needed to pay.
            old_payable = max((a.damage for a in donor.available_attacks
                               if battle.can_pay_energy(donor, a, defending)), default=0)
            empty_psychic = InPlay(donor.card, energy=[e for e in donor.energy if e != 'psychic'],
                                  pre_evolutions=donor.pre_evolutions, tool=donor.tool)
            new_payable = max((a.damage for a in donor.available_attacks
                               if battle.can_pay_energy(empty_psychic, a, defending)), default=0)
            cost = 18 + 0.30 * max(0, old_payable-new_payable)
            if n < 2 and new_damage > 0:
                cost *= 0.5
            gain = (new_damage - baseline_damage + 180 * (new_ko - baseline_ko) - cost)
            if gain > best_gain:
                best, best_gain = donor, gain
        return best

    @classmethod
    def _genome_converter_when_useful(cls, battle: Battle):
        donor = cls._genome_plan(battle)
        if donor is not None:
            owner = battle.players[battle.current]
            card = next(c for c in owner.playable_hand() if c.effect == 'genome_converter_y')
            battle.play_trainer(card, target=donor)

    @classmethod
    def _reserve_will_for_psychic_blaster(cls, battle: Battle) -> bool:
        p, foe = battle.players[battle.current], battle.players[1-battle.current]
        active, defending = p.active, foe.active
        if (p.supporter_used or active is None or defending is None or not active.can_attack
                or active.status == 'confused' or active.mirror_shot_pending
                or not any(a.effect == 'psychic_blaster' for a in active.available_attacks)
                or not any(c.effect == 'will' for c in p.playable_hand())):
            return False
        donor = cls._genome_plan(battle)
        count = active.energy.count('psychic') + (donor.energy.count('psychic') if donor is not None else 0)
        common = dict(psychic=count, defense_bench=tuple(foe.bench), stadium=battle.stadium,
                      supporter=p.active_damage_supporter)
        e, k = battle.psychic_blaster_forecast(active, defending, **common)
        ew, kw = battle.psychic_blaster_forecast(active, defending, will=True, **common)
        return kw > k or ew-e >= 15

    @classmethod
    def _psychic_blaster_energy_target(cls, battle: Battle) -> InPlay | None:
        p, foe = battle.players[battle.current], battle.players[1-battle.current]
        active, defending = p.active, foe.active
        if (p.selected_energy != 'psychic' or active is None or defending is None
                or not active.can_attack or active.status == 'confused' or active.mirror_shot_pending
                or not any(a.effect == 'psychic_blaster' for a in active.available_attacks)):
            return None
        n = active.energy.count('psychic')
        if n < 2:  # The regular attachment policy already charges unpaid attacks.
            return None
        options = dict(will=p.will_pending or cls._reserve_will_for_psychic_blaster(battle),
                       defense_bench=tuple(foe.bench), stadium=battle.stadium, supporter=p.active_damage_supporter)
        before, kb = battle.psychic_blaster_forecast(active, defending, **options)
        after, ka = battle.psychic_blaster_forecast(active, defending, psychic=n+1, **options)
        return active if ka-kb >= 0.18 or after-before >= 20 else None

    @staticmethod
    def _iris_drayden_when_useful(battle: Battle, attack: Attack):
        i = battle.current
        own, foe = battle.players[i], battle.players[1-i]
        if (own.supporter_used or own.trainer_locked or not own.active or not foe.active
                or not own.active.can_attack or own.active.status == 'confused' or own.active.mirror_shot_pending):
            return
        if own.active.card.name == 'Haxorus' and attack.effect == 'frenzied_blade':
            supporter = next((c for c in own.playable_hand() if c.effect == 'iris'), None)
            base = attack.damage + 20 * (len(own.bench) + len(foe.bench))
            if (supporter and foe.bench and own.points + foe.active.card.points < 3
                    and battle._attack_damage_to(1-i, foe.active, base, own.active.card,
                                                 apply_weakness=True, preview=True) >= foe.active.max_hp-foe.active.damage):
                battle.play_trainer(supporter)
        if attack.name == 'Draco Meteor' and attack.effect in METEOR_PROFILES:
            supporter = next((c for c in own.playable_hand() if c.effect == 'drayden'), None)
            rolls, damage = METEOR_PROFILES[attack.effect]
            if (supporter and (foe.bench or battle._attack_damage_to(1-i, foe.active, rolls * damage,
                                                                   own.active.card, apply_weakness=True,
                                                                   preview=True) < foe.active.max_hp - foe.active.damage)):
                battle.play_trainer(supporter)

    @staticmethod
    def _attach_attack_tools_when_useful(battle: Battle):
        p = battle.players[battle.current]
        for tool in list(p.playable_hand()):
            if tool.effect == 'electrical_cord':
                candidates = [m for m in p.all_in_play() if m.card.has_type('lightning') and p.bench]
            elif tool.effect == 'beastite':
                candidates = [m for m in p.all_in_play() if 'ultra_beasts' in m.card.tags]
            elif tool.effect == 'future_booster_energy_capsule':
                candidates = [m for m in p.all_in_play() if 'future' in m.card.tags]
            else:
                continue
            candidates = [m for m in candidates if not m.tool
                          and (tool.effect != 'electrical_cord' or m is p.active)]
            if candidates:
                battle.try_equip(tool, max(candidates, key=lambda m: (m is p.active, len(m.energy))))

    @staticmethod
    def _will_when_useful(battle: Battle, attack: Attack):
        p = battle.players[battle.current]
        if p.supporter_used or not p.active or not p.active.can_attack:
            return
        if attack.effect not in ('rapid_smashers', 'rabbit_jumping', 'two_coins_30_each', 'three_coins_20_each',
                                 'coin_bonus_30', 'tail_strike', 'coin_paralyze', 'astonish_shuffle', 'continuous_steps', 'secret_guidance',
                                 'slam_20_twice', 'shredding_claw', 'psychic_blaster'):
            return
        if attack.effect == 'psychic_blaster' and not RuleAgent._reserve_will_for_psychic_blaster(battle):
            return
        will = next((c for c in p.playable_hand() if c.effect == 'will'), None)
        if will is not None:
            battle.play_trainer(will)

    @staticmethod
    def _wallace_when_useful(battle: Battle):
        i = battle.current
        own = battle.players[i]
        if own.supporter_used or battle.finished:
            return
        card = next((c for c in own.playable_hand() if c.effect == 'wallace'), None)
        targets = battle.wallace_targets(i) if card else []
        if targets:
            def value(mon):
                candidates = [own.deck[j] for j in battle._deck_evolution_candidates(own, mon, 'water')]
                mean_hp = sum(c.hp for c in candidates) / len(candidates)
                return (mean_hp - mon.max_hp + 18 * (mon is own.active) + 8 * len(mon.energy), mon.damage)
            battle.play_trainer(card, target=max(targets, key=value))

    def _thieving_machine_when_useful(self, battle: Battle):
        p, foe = battle.players[battle.current], battle.players[1-battle.current]
        if p.trainer_locked or p.item_locked or not battle.thieving_machine_slots(foe):
            return
        card = next((c for c in p.hand if c.effect == 'thieving_machine'), None)
        if card is not None:
            battle.play_trainer(card)

    def _complex_supporters_when_useful(self, battle: Battle, *, urgent: bool = False):
        i = battle.current
        own, foe = battle.players[i], battle.players[1-i]
        if battle.finished or own.trainer_locked or own.supporter_used:
            return
        opts = {card.effect: card for card in own.hand if card.kind == 'supporter'}
        for effect in ('elesa', 'parasol_lady'):
            if effect not in opts:
                continue
            if effect == 'elesa' and (any(mon.tool and mon.damage >= mon.hp_without_tool for mon in foe.all_in_play())
                    and not any(mon.tool and mon.damage >= mon.hp_without_tool for mon in own.all_in_play())):
                battle.play_trainer(opts[effect])
                return
            if effect == 'parasol_lady':
                candidates = [mon for mon in battle.return_supporter_targets(own, effect)
                              if mon.damage >= max(30, mon.max_hp * .55) and
                              (not mon.energy or (mon is own.active and
                               any(Battle.can_pay_energy(backup, a)
                                   for backup in own.bench for a in backup.available_attacks if a.damage > 0)))]
                pick = max(candidates, key=lambda mon: (mon.damage / mon.max_hp, -len(mon.energy)), default=None)
                if pick is not None:
                    battle.play_trainer(opts[effect], target=pick)
                    return
        if urgent or self._damage_supporter_ko(battle) is not None or self._lorelei_target_ko(battle) is not None:
            return
        for effect in ('hiker', 'morty', 'penny', 'looker'):
            if effect not in opts:
                continue
            if ((effect == 'hiker' and len(own.deck) >= 2 and battle.top_reorder_count(own, effect) >= 2)
                or (effect == 'morty' and len(foe.deck) >= 2 and battle.top_reorder_count(own, effect) >= 2)
                or (effect == 'penny' and bool(foe.deck))
                or (effect == 'looker' and foe.deck and not own.looker_used)):
                battle.play_trainer(opts[effect])
                return

    @staticmethod
    def _recovery_supporters_when_useful(battle: Battle):
        i = battle.current
        own, foe = battle.players[i], battle.players[1-i]
        if own.supporter_used or battle.finished:
            return
        def best_payable(mon, energy):
            draft = InPlay(mon.card, energy=list(energy), pre_evolutions=mon.pre_evolutions, tool=mon.tool)
            return max((max(10, a.damage) for a in battle.available_attacks(draft, own.all_in_play())
                        if battle.can_pay_energy(draft, a, foe.active)), default=0)
        for card in own.playable_hand():
            if card.effect == 'lt_surge':
                n = battle.surge_energy_count(own)
                if n:
                    active = own.active
                    before = best_payable(active, active.energy)
                    after = best_payable(active, [*active.energy, *(['lightning'] * n)])
                    detriment = max((best_payable(m, m.energy) - best_payable(m, [e for e in m.energy if e != 'lightning'])
                                     for m in own.bench), default=0)
                    if active.can_attack and after > before and (before == 0 or after - before > 0.5 * detriment):
                        battle.play_trainer(card)
                        return
            elif card.effect in ('lusamine', 'volkner'):
                targets = battle.recovery_supporter_targets(card.effect, own, foe)
                if not targets:
                    continue
                if card.effect == 'volkner':
                    options = [tuple(['lightning'] * min(2, own.energy_discard['lightning']))]
                else:
                    from itertools import combinations
                    pool = sorted(kind for kind, count in own.energy_discard.items() for _ in range(min(2, max(0, count))))
                    # Evaluate possible typed awards before the real random draw;
                    # no access to or speculative consumption of Battle.rng.
                    options = sorted(set(combinations(pool, min(2, len(pool)))))
                def value(mon):
                    before = best_payable(mon, mon.energy)
                    benefits = [best_payable(mon, [*mon.energy, *types]) - before for types in options]
                    growth = max((min(len(a.cost), len(mon.energy)+len(options[0])) - min(len(a.cost),len(mon.energy))
                                  for a in mon.available_attacks if a.damage > before), default=0)
                    return sum(benefits) / len(benefits) + 6 * growth + 8 * (mon is own.active and max(benefits) > 0)
                best = max(targets, key=value)
                if value(best) > 0:
                    battle.play_trainer(card, target=best)
                    return

    @staticmethod
    def _sada_when_useful(battle: Battle):
        if battle.finished:
            return
        p = battle.players[battle.current]
        trainer = next((c for c in p.playable_hand() if c.effect == 'professor_sada'), None)
        if trainer is None or p.supporter_used:
            return
        allocations = battle.sada_allocations(p)
        if allocations:
            battle.play_trainer(trainer, energy_allocations=allocations)

    @staticmethod
    def _diantha_when_useful(battle: Battle) -> None:
        p = battle.players[battle.current]
        if p.supporter_used:
            return
        diantha = next((c for c in p.playable_hand() if c.effect == 'diantha'), None)
        if diantha is None:
            return
        targets = [m for m in p.all_in_play() if m.card.has_type('psychic')
                   and m.energy.count('psychic') >= 2 and m.damage >= 60]
        if targets:
            battle.play_trainer(diantha, target=max(targets, key=lambda m:
                (m.max_hp - m.damage <= 80, min(90, m.damage), m is p.active, len(m.energy))))

    def _rika_when_useful(self, battle: Battle) -> None:
        p = battle.players[battle.current]
        if p.supporter_used:
            return
        card = next((c for c in p.playable_hand() if c.effect == 'rika'), None)
        if card is None:
            return
        needs = []
        for mon in battle.rika_candidates(p):
            trial = InPlay(mon.card, energy=[*mon.energy, 'fighting', 'fighting'])
            manual = not p.energy_used and p.selected_energy == 'fighting'
            if manual:
                trial.energy.append('fighting')
            for attack in mon.available_attacks:
                if not battle.can_pay_energy(mon, attack):
                    needs.append((battle.can_pay_energy(trial, attack), mon is p.active,
                                  attack.damage, mon.max_hp - mon.damage, mon))
        if needs:
            battle.play_trainer(card, target=max(needs, key=lambda value: value[:-1])[-1])

    @staticmethod
    def _dragon_blessing_when_useful(battle: Battle):
        p = battle.players[battle.current]
        if p.active is None or not p.active.card.has_type('dragon'):
            return
        for mon in list(p.bench):
            if (mon.ability == 'dragon_blessing' and mon.ability_used_turn != battle.turn
                    and any(count > 0 for count in p.energy_discard.values())):
                battle.use_ability(mon)

    @staticmethod
    def _broken_bellow_before_pass(battle: Battle) -> bool:
        p = battle.players[battle.current]
        for mon in p.all_in_play():
            if (mon.ability == 'broken_space_bellow' and mon.ability_used_turn != battle.turn
                    and any(a.cost.count('psychic') > mon.energy.count('psychic') for a in mon.available_attacks)):
                battle.use_ability(mon)  # immediately ends the current turn
                return True
        return False

    def _targeted_search_supporter_when_useful(self, battle: Battle):
        """Evaluate possible results from own roster and visible cards, not deck contents."""
        p = battle.players[battle.current]
        if p.supporter_used or p.trainer_locked:
            return

        hand = p.playable_hand()
        effects = ('juliana_stage2_search', 'cabbie_stadium_search')
        supporters = {c.effect: c for c in hand if c.effect in effects}
        if not supporters:
            return
        team = p.all_in_play()
        visible = Counter(c.id for c in [*hand, *p.discarded_pokemon,
                          *(c for mon in team for c in [mon.card, *mon.pre_evolutions])])
        unaccounted = []
        for copy in p.starting_roster:
            if visible[copy.id]:
                visible[copy.id] -= 1
            else:
                unaccounted.append(copy)

        def stadium_available(card):
            return card.kind == 'stadium' and (not battle.stadium or battle.stadium.name != card.name)

        candy_available = not p.item_locked and any(c.effect == 'rare_candy' for c in hand)
        ready = [mon.card for mon in team if p.turns_taken > 1 and
                 mon.entered_at != battle.turn and mon.evolved_at != battle.turn]

        def serves(evolution, base):
            parent = evolution.evolves_from.casefold()
            base_name = base.name.casefold()
            return (bool(parent) and
                    ((base.stage == 1 and parent == base_name) or
                     (base.stage == 0 and candy_available
                      and self.line_map.get(parent, '').casefold() == base_name)))

        missing = [base for base in ready if not any(
            c.kind == 'pokemon' and c.stage == 2 and serves(c, base) for c in hand)]

        # Prioritize the evolution that can be used now if both searches qualify.
        for effect in effects:
            supporter = supporters.get(effect)
            if not supporter:
                continue
            candidates = [c for c in unaccounted if battle.targeted_search_matches(effect, c)]
            if not candidates:
                continue
            if effect == 'juliana_stage2_search':
                useful = all(any(serves(c, base) for base in missing) for c in candidates)
            else:
                useful = (not p.stadium_used and not any(stadium_available(c) for c in hand)
                          and all(stadium_available(c) for c in candidates))
            if useful and battle.targeted_search_possible(supporter):
                battle.play_trainer(supporter)
                return

    @staticmethod
    def _energy_plunder_when_useful(battle: Battle):
        own, foe = battle.players[battle.current], battle.players[1-battle.current]
        user = own.active
        if (user is None or user.ability != 'energy_plunder' or user.ability_used_turn == battle.turn
                or not user.can_attack):
            return
        available = sum(mon.energy.count('darkness') for mon in own.bench)
        if not available:
            return
        attacks = battle.available_attacks(user, own.all_in_play())
        trial = InPlay(user.card, energy=[*user.energy, *(['darkness'] * available)])
        def value(mon):
            return max((atk.damage for atk in attacks if battle.can_pay_energy(mon, atk, foe.active)), default=0)
        if value(trial) > value(user):
            battle.use_ability(user)

    @staticmethod
    def _dragon_supporters_when_useful(battle: Battle):
        p = battle.players[battle.current]
        if p.supporter_used:
            return
        for card in list(p.playable_hand()):
            if card.effect == 'irida' and sum(min(40,m.damage) for m in p.all_in_play() if 'water' in m.energy) >= 30:
                battle.play_trainer(card)
                return
            if card.effect == 'lyra' and p.active and p.active.damage >= 10 and p.bench:
                def attack_value(mon):
                    return max((a.damage + (150 if a.effect in ('draco_meteor','draconic_meteor') else 0)
                                for a in mon.available_attacks if mon.can_attack and battle.can_pay_energy(mon,a)), default=0)
                target = max(p.bench, key=attack_value)
                if attack_value(target) > attack_value(p.active) + 25:
                    battle.play_trainer(card,target)
                    return

    @staticmethod
    def _guzma_when_useful(battle: Battle, *, urgent_only=False):
        p, foe = battle.players[battle.current], battle.players[1-battle.current]
        if p.supporter_used:
            return
        guzma = next((c for c in p.playable_hand() if c.effect == 'guzma'), None)
        opposing_tools = [mon for mon in foe.all_in_play() if mon.tool is not None]
        if guzma is None or not opposing_tools:
            return
        knockout = any(mon.damage >= mon.hp_without_tool for mon in opposing_tools)
        valuable = any(mon is foe.active and mon.tool.effect in {
            'giant_cape', 'elegant_cape', 'leaf_cape', 'ancient_booster_capsule',
            'heavy_helmet', 'steel_apron', 'metal_core_barrier',
            'rocky_helmet', 'poison_barb', 'lucky_egg', 'leftovers',
        } for mon in opposing_tools)
        if knockout or (not urgent_only and (valuable or len(opposing_tools) >= 2)):
            battle.play_trainer(guzma)

    @staticmethod
    def _max_repel_when_useful(battle: Battle):
        p, foe = battle.players[battle.current], battle.players[1-battle.current]
        old = foe.active
        if p.item_locked or not old or old.card.stage != 2 or not foe.bench:
            return
        item = next((c for c in p.playable_hand() if c.effect == 'max_repel'), None)
        if item is None:
            return
        incoming = battle.max_repel_replacement(foe, p.active)
        def attack_ready(mon):
            return mon.can_attack and any(battle.can_pay_energy(mon, a, p.active)
              for a in battle.available_attacks(mon, foe.all_in_play()))
        if p.active and p.active.can_attack:
            def straightforward_ko(target):
                return any(
                    a.effect == '' and battle.can_pay_energy(p.active, a, target) and
                    battle.attack_damage_after_tool(
                        target, a.damage + 20 * p.active.card.has_type(target.card.weakness),
                        p.active.card, effective_retreat=battle.retreat_cost(target, foe.bench,
                                                                          stadium=battle.stadium)
                    ) >= target.max_hp - target.damage
                    for a in battle.available_attacks(p.active, p.all_in_play())
                )
            if straightforward_ko(incoming) and not straightforward_ko(old):
                battle.play_trainer(item)
                return
        if (attack_ready(old) and not attack_ready(incoming)
                and (battle.retreat_cost(incoming, foe.bench, stadium=battle.stadium) > len(incoming.energy)
                     or len(incoming.energy) < len(old.energy))):
            battle.play_trainer(item)

    @staticmethod
    def _pokemon_flute_when_useful(battle: Battle):
        p, foe = battle.players[battle.current], battle.players[1-battle.current]
        if (p.item_locked or not p.active or not p.active.can_attack or not foe.active
                or len(foe.bench) >= 3):
            return
        item = next((c for c in p.playable_hand() if c.effect == 'pokemon_flute'), None)
        if item is None:
            return
        available = [a for a in battle.available_attacks(p.active, p.all_in_play())
                     if battle.can_pay_energy(p.active, a, foe.active)
                     and battle.has_attack_resources(p, a)]
        stadium_hp = 20 if battle.stadium and battle.stadium.effect == 'starting_plains' else 0
        discarded = sorted((c for c in foe.discarded_pokemon
                            if c.kind == 'pokemon' and c.stage == 0),
                           key=lambda c: (c.hp, max((a.damage for a in c.attacks), default=0)))
        if not discarded:
            return
        # A fresh public target can convert Suicune's extra 20 into an
        # immediate KO, or give Chien-Pao a reliably cheaper target.
        if any(a.effect == 'both_benches_times_20' for a in available):
            damage = 20 * (len(p.bench) + len(foe.bench))
            weakness = 20 * p.active.card.has_type(foe.active.card.weakness)
            threshold = foe.active.max_hp - foe.active.damage
            adjust = lambda n: battle.attack_damage_after_tool(foe.active, n + weakness, p.active.card)
            if adjust(damage) < threshold <= adjust(damage + 20):
                battle.play_trainer(item, selected_card=discarded[0])
                return
        if any(a.effect == 'water_snipe_130_discard' for a in available):
            if all(m.max_hp - m.damage > 130 for m in foe.all_in_play()):
                chosen = next((c for c in discarded if c.hp + stadium_hp <= 130
                               and c.ability != 'safeguard_ex'), None)
                if chosen is not None:
                    battle.play_trainer(item, selected_card=chosen)
                    return
        # Hoopa: do not hand the opponent free setup unless we can create
        # a target for Shadow Bullet and already hold Cyrus to pull it.
        if (not foe.bench and any(a.effect == 'snipe_20_bench' for a in available)
                and any(c.effect == 'cyrus' for c in p.playable_hand())):
            chosen = next((c for c in discarded if c.hp + stadium_hp <= 100
                           and c.ability != 'safeguard_ex'), None)
            if chosen is not None:
                battle.play_trainer(item, selected_card=chosen)

    @staticmethod
    def _poke_mart_guy_when_useful(battle: Battle):
        p, foe = battle.players[battle.current], battle.players[1-battle.current]
        if p.supporter_used or p.item_locked or len(p.hand) >= 9:
            return
        hand = p.playable_hand()
        supporter = next((c for c in hand if c.effect == 'poke_mart_guy'), None)
        if supporter is None or any(c.kind == 'supporter' and c.effect != 'poke_mart_guy' for c in hand):
            return
        necessities = set()
        if p.active and p.active.has_special_condition:
            necessities.add('Full Heal')
        if p.active and p.active.energy and p.active.damage >= 30:
            necessities.add('Super Potion')
        if foe.active and foe.active.card.stage == 2 and foe.bench:
            necessities.add('Max Repel')
        # Use the starting recipe and the hands' visible resources to decide,
        # then check only whether there is any legal search result.
        useful = necessities - {c.name for c in hand}
        on_recipe = any(c.name in useful and battle.targeted_search_matches('poke_mart_guy', c)
                        for c in p.starting_roster)
        supplies = sum(battle.targeted_search_matches('poke_mart_guy', c) for c in hand)
        if ((on_recipe or (len(hand) <= 4 and not supplies))
                and battle.targeted_search_possible(supporter)):
            battle.play_trainer(supporter)

    @staticmethod
    def _rocket_boss_when_useful(battle: Battle):
        p, foe = battle.players[battle.current], battle.players[1-battle.current]
        if (p.supporter_used or not p.active or not p.active.can_attack or not foe.active
                or len(foe.bench) >= 3 or not foe.hand):
            return
        boss = next((c for c in p.playable_hand() if c.effect == 'team_rockets_boss'), None)
        if boss is None:
            return
        viable = [a for a in battle.available_attacks(p.active, p.all_in_play())
                  if battle.can_pay_energy(p.active, a, foe.active)]
        widen = any(a.effect == 'both_benches_times_20' for a in viable)
        snipe = any(a.effect == 'water_snipe_130_discard' for a in viable)
        # Hoopa can mark a new target for the next turn's Cyrus. Do not
        # give the opponent free setup without a visible follow-up in hand.
        seed_bench = (not foe.bench and any(c.effect == 'cyrus' for c in p.playable_hand())
                      and any(a.effect == 'snipe_20_bench' for a in viable))
        if not (widen or snipe or seed_bench):
            return
        def choose(hand, capacity):
            eligible = [j for j, c in enumerate(hand) if c.kind == 'pokemon' and c.stage == 0]
            eligible.sort(key=lambda j: (hand[j].hp,
                                         max((a.damage for a in hand[j].attacks), default=0), j))
            if widen:
                return tuple(eligible[:capacity])
            if seed_bench:
                stadium_hp = 20 if battle.stadium and battle.stadium.effect == 'starting_plains' else 0
                return tuple(j for j in eligible if hand[j].hp + stadium_hp <= 100
                             and hand[j].ability != 'safeguard_ex')[:1]
            current_min = min(m.max_hp - m.damage for m in foe.all_in_play())
            # A cheaper KO target for Chien-Pao, not free setup for the foe.
            stadium_bonus = 20 if battle.stadium and battle.stadium.effect == 'starting_plains' else 0
            return tuple(j for j in eligible[:1]
                         if hand[j].hp + stadium_bonus <= 130 < current_min)

        battle.play_trainer(boss, choose_rocket_basics=choose)

    @staticmethod
    def _silver_when_useful(battle: Battle):
        p, foe = battle.players[battle.current], battle.players[1-battle.current]
        if p.supporter_used:
            return
        silver = next((c for c in p.playable_hand() if c.effect == 'silver'), None)
        count = len(foe.hand)  # only the opponent's public hand size
        if silver is None or not (count >= 2 or (count and foe.points >= 2)):
            return

        def choose(revealed):
            def priority(card):
                if card.effect == 'cyrus' and foe.points >= 1 and any(m.damage for m in p.bench):
                    return 10
                if card.effect in ('research', 'copycat') and count <= 4:
                    return 8
                if card.effect in ('serena_mega_search', 'lyra', 'mars', 'sabrina'):
                    return 6
                return 3
            return max((c for c in revealed if c.kind == 'supporter'), key=priority)

        battle.play_trainer(silver, choose_revealed_supporter=choose)

    def _switch_attack_value(self, battle: Battle, mon: InPlay, *, replacing: bool = False,
                             returns: bool = False) -> float:
        p, foe = battle.players[battle.current], battle.players[1-battle.current]
        if foe.active is None or not mon.can_attack:
            return 0
        bench = list(p.bench)
        if replacing:
            bench = [m for m in bench if m is not mon]
            if not returns and p.active is not None:
                bench.append(p.active)
        return max((self.attack_utility(mon, foe.active, bench, a)
                    for a in battle.available_attacks(mon, [mon, *bench])
                    if battle.can_pay_energy(mon, a, foe.active)
                    and (a.effect != 'hexing_flight' or replacing
                         or mon.entered_active_at == battle.turn)), default=0)

    def _team_supporters_when_useful(self, battle: Battle, *, urgent_only: bool = False):
        p, foe = battle.players[battle.current], battle.players[1-battle.current]
        if p.supporter_used or p.trainer_locked or not p.active or not foe.active or battle.finished:
            return
        options = [c for c in p.playable_hand() if c.effect in ('acerola', 'koga', 'ilima')]
        if not options:
            return
        remain = foe.active.max_hp - foe.active.damage
        old_value = self._switch_attack_value(battle, p.active)
        acerola = next((c for c in options if c.effect == 'acerola'), None)
        if acerola:
            target = max(battle.acerola_targets(p), default=None, key=lambda mon: (
                min(40, mon.damage), mon is p.active, -(mon.max_hp - mon.damage)))
            if target is not None:
                amount = min(40, target.damage)
                if amount >= remain or (not urgent_only and old_value < 190 and
                        (amount >= 30 or (target is p.active and
                         target.max_hp - target.damage <= 30))):
                    battle.play_trainer(acerola, target=target)
                    return
        if old_value >= 190:
            return  # Keep the current guaranteed attack instead of spending a Supporter to switch.
        for card in options:
            if card.effect == 'acerola':
                continue
            for target in battle.return_supporter_targets(p, card.effect):
                left = target.max_hp - target.damage
                if target is not p.active:
                    if not urgent_only and target.damage >= 50 and left <= 30 and len(target.energy) <= 1:
                        battle.play_trainer(card, target=target)
                        return
                    continue
                replacement = max(p.bench, key=lambda mon: (
                    self._switch_attack_value(battle, mon, replacing=True, returns=True), mon.max_hp-mon.damage))
                after = self._switch_attack_value(battle, replacement, replacing=True, returns=True)
                threat = max((battle._attack_damage_to(battle.current, target, a.damage, foe.active.card,
                                                       apply_weakness=True, preview=True)
                              for a in foe.active.available_attacks if not a.effect and foe.active.can_attack
                              and battle.can_pay_energy(foe.active, a, target)), default=0)
                emergency = target.damage >= 30 and (left <= max(30, threat,
                            10 * target.poisoned + 20 * target.burned))
                can_retreat = (target.can_retreat and not p.retreated and
                               len(target.energy) >= battle.retreat_cost(target,p.bench,p.retreat_discount,battle.stadium))
                if (emergency and after >= max(0, old_value-25)) or (
                        not urgent_only and not can_retreat and after >= old_value+55 and len(target.energy) <= 1):
                    battle.play_trainer(card, target=target, replacement=replacement)
                    return

    def _budding_expeditioner_when_useful(self, battle: Battle):
        p, foe = battle.players[battle.current], battle.players[1-battle.current]
        mew = p.active
        if (p.supporter_used or not mew or not mew.card.is_ex or mew.card.name != 'Mew ex'
                or mew.card.stage != 0 or not p.bench):
            return
        card = next((c for c in p.playable_hand() if c.effect == 'budding_expeditioner'), None)
        if card is None:
            return
        remaining = mew.max_hp - mew.damage
        opposing_damage = max((a.damage + 20 * foe.active.card.has_type(mew.card.weakness)
                               for a in foe.active.available_attacks
                               if foe.active.can_attack and battle.can_pay_energy(foe.active, a, mew)),
                              default=0) if foe.active else 0
        threat = remaining <= opposing_damage or remaining <= 10 * mew.poisoned + 20 * mew.burned
        old_value = self._switch_attack_value(battle, mew)
        candidate = max(p.bench, key=lambda m: (self._switch_attack_value(battle, m, replacing=True, returns=True),
                                                m.max_hp - m.damage, len(m.energy)))
        next_value = self._switch_attack_value(battle, candidate, replacing=True, returns=True)
        can_hide_by_retreat = (mew.can_retreat and not p.retreated and len(mew.energy) >=
                              battle.retreat_cost(mew, p.bench, p.retreat_discount, battle.stadium))
        if (old_value < 190 and ((mew.damage >= 40 and (threat or remaining <= 40))
                or (not can_hide_by_retreat and len(mew.energy) <= 1 and next_value >= old_value + 55))):
            battle.play_trainer(card, replacement=candidate)

    def _leaf_retreat_when_useful(self, battle: Battle):
        p, foe = battle.players[battle.current], battle.players[1-battle.current]
        active = p.active
        if (p.supporter_used or not active or not active.can_retreat or p.retreated
                or not p.bench or foe.active is None):
            return
        card = next((c for c in p.playable_hand() if c.effect == 'leaf'), None)
        if card is None:
            return
        cost = battle.retreat_cost(active, p.bench, p.retreat_discount, battle.stadium)
        if cost <= len(active.energy):
            return
        speed = (not p.item_locked and next((c for c in p.playable_hand() if c.effect == 'x_speed'), None))
        if speed and cost <= len(active.energy) + 1:
            return  # use the Item first if it suffices
        with_leaf = battle.retreat_cost(active, p.bench, p.retreat_discount + 2, battle.stadium)
        add_speed = with_leaf > len(active.energy)
        if add_speed and (not speed or with_leaf - 1 > len(active.energy)):
            return
        old = self._switch_attack_value(battle, active)
        target = max(p.bench, key=lambda mon: self._switch_attack_value(battle, mon, replacing=True))
        new = self._switch_attack_value(battle, target, replacing=True)
        if new >= max(30, old + 26):
            battle.play_trainer(card)
            if add_speed:
                battle.play_trainer(speed)
            battle.retreat(target)

    def play_turn(self, battle: Battle, *, already_started: bool = False):
        i = battle.current
        p = battle.players[i]
        if already_started:
            if battle.finished or not battle._in_turn:
                raise RuleError('Cannot resume an inactive turn')
        else:
            battle.begin_turn()
        battle.play_c2_actions()
        if battle.finished:
            battle.end_turn()
            return
        self._guzma_when_useful(battle, urgent_only=True)
        if battle.finished:
            battle.end_turn()
            return
        self._thieving_machine_when_useful(battle)
        self._celestic_town_elder_when_useful(battle)
        self._four_trainer_items_when_useful(battle)
        self._researcher_and_puppies_when_useful(battle)
        self._deck_view_items_when_useful(battle)
        self._gladion_when_useful(battle)
        self._random_trainer_search_when_useful(battle)
        # Items before evolution, prioritizing search for a basic.
        for c in list(p.playable_hand()):
            if c.effect == 'pokeball' and not p.item_locked and len(p.bench) < 3 and any(x.kind=='pokemon' and x.stage==0 for x in p.deck):
                battle.play_trainer(c)
        for c in list(p.playable_hand()):
            if c.kind == 'pokemon' and c.stage == 0 and len(p.bench) < 3:
                battle.bench_basic(c, trigger_bench_ability=(c.ability == 'legendary_drive' and sum(len(x.energy) for x in p.all_in_play()) >= 2))
        from remaining_supporters import choose_remaining
        choose_remaining(self, battle, phase='search')
        self._targeted_search_supporter_when_useful(battle)
        for card in list(p.playable_hand()):
            if (card.kind == 'stadium' and not p.stadium_used and (not battle.stadium or battle.stadium.name != card.name)
                    and self._stadium_is_worth_playing(battle, card)):
                battle.play_stadium(card)
                if battle.finished:
                    battle.end_turn()
                    return
                break
        self._fragrant_forest_when_useful(battle)
        self._mesagoza_when_useful(battle)
        self._draw_stadium_when_useful(battle)
        self._kids_room_when_useful(battle)
        # Apply field-blower only if the opponent has a useful Tool to remove.
        for c in list(p.playable_hand()):
            if c.effect == 'field_blower' and not p.item_locked and any(x.tool for x in battle.players[1-i].all_in_play()):
                battle.play_trainer(c)
                if battle.finished:
                    battle.end_turn()
                    return
        self._draw_refresh_when_useful(battle, merchant_only=True)
        for tool in [c for c in list(p.playable_hand()) if c.kind=='tool' and c.effect not in ('metal_core_barrier', 'electrical_cord', 'beastite', 'future_booster_energy_capsule')]:
            candidates = [m for m in p.all_in_play() if m.tool is None]
            if tool.effect == 'dark_pendant':
                candidates = [m for m in candidates if m.card.has_type('darkness')]
            elif tool.effect == 'ancient_booster_capsule':
                candidates = [m for m in candidates if 'ancient' in m.card.tags]
            elif tool.effect == 'steel_apron':
                candidates = [m for m in candidates if m.card.has_type('metal')]
            elif tool.effect == 'protective_poncho':
                candidates = [m for m in p.bench if m.tool is None]
            if tool.effect in ('poison_barb', 'rescue_scarf', 'big_air_balloon', 'clear_veil', 'lucky_mittens'):
                beneficiary = self._new_tool_target(battle, tool.effect)
                if beneficiary is not None:
                    battle.try_equip(tool, beneficiary)
                continue
            if tool.effect in ('lum_berry', 'sitrus_berry'):
                beneficiary = self._berry_target(battle, tool.effect)
                if beneficiary is not None:
                    battle.try_equip(tool, beneficiary)
                continue
            if tool.effect == 'leaf_cape':
                candidates = [m for m in candidates if m.card.has_type('grass')]
            if tool.effect == 'heavy_helmet':
                candidates = [m for m in candidates if m.card.retreat >= 3]
            target = candidates[0] if candidates else None
            if target:
                battle.try_equip(tool,target)
        self._bench_fossils_when_useful(battle)
        # Candy first, if the corresponding Stage 1 -> Basic lineage is known.
        for candy in [c for c in p.playable_hand() if c.effect == 'rare_candy' and not p.item_locked]:
            matched = None
            for target in p.all_in_play():
                for evo in p.playable_hand():
                    if (evo.stage == 2 and self.line_map.get(evo.evolves_from.casefold(), '').casefold() == target.card.name.casefold()
                        and p.turns_taken > 1 and target.entered_at != battle.turn and target.evolved_at != battle.turn):
                        matched = (target,evo)
                        break
                if matched:
                    break
            if matched:
                battle.rare_candy(candy,*matched,self.line_map)
        # Regular evolutions, highest stage first.
        for evo in sorted(list(p.playable_hand()),key=lambda x: x.stage,reverse=True):
            for target in p.all_in_play():
                if (evo.stage in (1,2) and evo.stage == target.card.stage+1 and
                    evo.evolves_from.casefold() == target.hand_parent() and
                    ((p.turns_taken > 1 and target.entered_at != battle.turn) or (target is p.active and target.ability == 'boosted_evolution'))
                    and target.evolved_at != battle.turn):
                    battle.evolve(target,evo)
                    break
        self._quick_grow_when_useful(battle)
        self._wallace_when_useful(battle)
        if battle.finished:
            battle.end_turn()
            return
        # Use recovered Fire Energy on Active Fire attackers without treating it
        # as Energy-Zone attachment (Flame Aura must NOT activate).
        for c in list(p.playable_hand()):
            if (c.effect == 'flame_patch' and not p.item_locked and p.active
                    and p.active.card.has_type('fire') and p.energy_discard['fire'] > 0):
                battle.play_trainer(c)
        for tool in [c for c in p.playable_hand() if c.effect == 'light_ball']:
            target = next((m for m in p.all_in_play() if m.card.name == 'Pikachu ex' and not m.tool), None)
            if target is not None:
                battle.try_equip(tool, target)
        # Water-transfer abilities are repeatable; use public bench energy to
        # bring the Active closer to a legal attack before manual attachment.
        if p.active and p.active.card.has_type('water') and any(
                mon.ability == 'wash_out' for mon in p.all_in_play()):
            for _ in range(sum(mon.energy.count('water') for mon in p.bench)):
                candidates = [mon for mon in p.bench if mon.card.has_type('water')
                              and 'water' in mon.energy]
                if not candidates or any(battle.can_pay_energy(p.active,atk)
                                          for atk in p.active.available_attacks):
                    break
                donor=max(candidates,key=lambda m:(m.energy.count('water'),len(m.energy)))
                source=next(mon for mon in p.all_in_play() if mon.ability=='wash_out')
                battle.use_ability(source,donor)
        # Activated abilities: energy acceleration and Water Shuriken.
        for pokemon in list(p.all_in_play()):
            if pokemon.ability_used_turn == battle.turn:
                continue
            if pokemon.ability == 'water_shuriken':
                enemy = battle.players[1-i]
                targets = [m for m in enemy.all_in_play() if not battle._bench_shield(enemy, m)]
                if targets:
                    victim = min(targets, key=lambda x: x.max_hp - x.damage)
                    battle.use_ability(pokemon, victim)
                    if battle.finished:
                        battle.end_turn()
                        return
            elif pokemon.ability == 'reckless_shearing':
                self._shear_when_useful(battle, pokemon)
            elif (pokemon.ability == 'volt_charge' and 'lightning' in p.energy_types):
                battle.use_ability(pokemon)
            elif pokemon.ability == 'frozen_flow' and battle.frozen_flow_useful(pokemon):
                battle.use_ability(pokemon)
            elif pokemon.ability == 'aqua_charge' and 'water' in p.energy_types:
                battle.use_ability(pokemon)
            elif (pokemon.ability == 'electrocreation' and 'lightning' in p.energy_types
                  and p.active and p.active.card.has_type('lightning')):
                battle.use_ability(pokemon)
            elif (pokemon.ability == 'ice_maker' and 'water' in p.energy_types
                  and p.active and p.active.card.has_type('water')):
                battle.use_ability(pokemon)
            elif (pokemon.ability == 'roar_in_unison' and 'darkness' in p.energy_types
                  and pokemon.damage + 30 < pokemon.max_hp):
                battle.use_ability(pokemon)
        # New source-aligned Trainers: exchange a redundant Pokémon, power a
        # Water attacker with Misty, and reserve Eevee Bag until attack phase.
        if not p.item_locked:
            for c in list(p.playable_hand()):
                if (c.effect=='pokemon_communication' and
                        any(x.kind=='pokemon' for x in p.playable_hand() if x is not c) and
                        any(x.kind=='pokemon' for x in p.deck)):
                    battle.play_trainer(c)
                    break
        if not p.supporter_used and p.energy_types==('water',):
            misty=next((c for c in p.playable_hand() if c.effect=='misty'),None)
            if misty:
                water=[x for x in p.all_in_play() if x.card.has_type('water')]
                if water:
                    target=max(water,key=lambda mon:(mon is p.active,
                        max((a.damage for a in mon.available_attacks),default=0)-15*len(mon.energy)))
                    if not any(battle.can_pay_energy(target,a) for a in target.available_attacks):
                        battle.play_trainer(misty,target)
        self._diantha_when_useful(battle)
        self._rika_when_useful(battle)
        self._sada_when_useful(battle)
        self._recovery_supporters_when_useful(battle)
        # Supporters with specific eligibility: only spend them when useful.
        # Wally accelerates Stage 2 Pokémon with genuine Colorless Energy.
        if not p.supporter_used:
            wally = next((c for c in p.playable_hand() if c.effect == 'wally_colorless'), None)
            stage2 = [mon for mon in p.all_in_play() if mon.card.stage == 2]
            if wally and stage2:
                target = max(stage2, key=lambda mon:(mon is p.active, -len(mon.energy)))
                battle.play_trainer(wally, target=target)
        self._complex_supporters_when_useful(battle, urgent=True)
        self._team_supporters_when_useful(battle, urgent_only=True)
        if battle.finished:
            battle.end_turn()
            return
        self._budding_expeditioner_when_useful(battle)
        self._leaf_retreat_when_useful(battle)
        # Turo recycles a badly damaged Future Pokémon (no points awarded).
        if not p.supporter_used:
            turo = next((c for c in p.playable_hand() if c.effect == 'professor_turo'), None)
            candidates = [mon for mon in p.bench if 'future' in mon.card.tags
                          and mon.damage >= max(30, mon.max_hp // 2)]
            if turo and candidates:
                target = max(candidates,key=lambda mon:(mon.damage / mon.max_hp, -len(mon.energy)))
                battle.play_trainer(turo, target=target)
        for c in list(p.playable_hand()):
            if (c.effect == 'research' and not p.supporter_used and len(p.hand) <= 8 and p.deck
                    and self._damage_supporter_ko(battle) is None and self._barry_attack(battle) is None
                    and not self._reserve_will_for_psychic_blaster(battle)
                    and self._lorelei_target_ko(battle) is None):
                battle.play_trainer(c)
                break
        for c in list(p.playable_hand()):
            if c.effect == 'sightseer' and not p.supporter_used and any(
                    card.kind == 'pokemon' and card.stage == 1 for card in p.deck):
                battle.play_trainer(c)
                break
        for c in list(p.playable_hand()):
            if (c.effect == 'serena_mega_search' and not p.supporter_used
                    and any(candidate.is_mega_ex for candidate in p.deck)):
                battle.play_trainer(c)
                break
        for c in list(p.playable_hand()):
            if c.effect == 'serenas_choice' and not p.supporter_used and p.deck:
                battle.play_trainer(c)
                break
        for c in list(p.playable_hand()):
            if c.effect in ('lisia','clemont','may') and not p.supporter_used and p.deck:
                match = {'lisia': lambda x: x.kind=='pokemon' and x.stage==0 and x.hp<=50,
                         'clemont': lambda x: x.name in ('Magneton','Heliolisk',"Clemont's Backpack"),
                         'may': lambda x: x.kind=='pokemon'}[c.effect]
                if any(match(x) for x in p.deck):
                    battle.play_trainer(c)
                    break
        # A conservative baseline for other supported Supporters and healing items.
        for c in list(p.playable_hand()):
            if c.effect == 'cyrus' and not p.supporter_used and any(x.damage for x in battle.players[1-i].bench):
                battle.play_trainer(c)
                break
        for c in list(p.playable_hand()):
            if c.effect == 'blues_provocation' and not p.supporter_used and battle.players[1-i].bench \
                    and any(mon.card.name in ('Venusaur','Charizard','Blastoise','Pidgeot') for mon in p.all_in_play()):
                target = min(battle.players[1-i].bench, key=lambda x:x.max_hp-x.damage)
                if p.active and any(battle.can_pay_energy(p.active,a) and a.damage >= target.max_hp-target.damage for a in p.active.available_attacks):
                    battle.play_trainer(c,target=target)
                    break
        for c in list(p.playable_hand()):
            if c.effect == 'sabrina' and not p.supporter_used and battle.players[1-i].bench and battle.players[1-i].active:
                foe=battle.players[1-i]
                if len(foe.active.energy)>=2 and max(len(x.energy) for x in foe.bench)<len(foe.active.energy):
                    battle.play_trainer(c)
                    break
        for c in list(p.playable_hand()):
            if c.effect == 'copycat' and not p.supporter_used and len(p.hand) <= 3 and len(battle.players[1-i].hand) > len(p.hand):
                battle.play_trainer(c)
                break
        self._grass_healing_when_useful(battle)
        self._erika_when_useful(battle)
        for c in list(p.playable_hand()):
            if c.effect == 'lillie' and not p.supporter_used and any(
                    m.card.stage == 2 and m.damage >= 30 for m in p.all_in_play()):
                battle.play_trainer(c)
                break
        for c in list(p.playable_hand()):
            if c.effect == 'center_lady' and not p.supporter_used and any(x.damage >= 30 or x.has_special_condition for x in p.all_in_play()):
                battle.play_trainer(c)
                break
        for c in list(p.playable_hand()):
            if c.effect == 'lucky_ice_pop' and not p.item_locked and p.active and p.active.damage >= 20:
                battle.play_trainer(c)
                break
        # New basics obtained after draw.
        for c in list(p.playable_hand()):
            if c.kind == 'pokemon' and c.stage == 0 and len(p.bench) < 3:
                battle.bench_basic(c, trigger_bench_ability=(c.ability == 'legendary_drive' and sum(len(x.energy) for x in p.all_in_play()) >= 2))
        self._bench_fossils_when_useful(battle)
        self._electric_generator_when_useful(battle)
        if battle.finished:
            battle.end_turn()
            return
        self._rainbow_when_useful(battle)
        if not p.energy_used and not (battle.turn == 0 and battle.first == i):
            # Single-type energy policy: favor a Pokémon with a payable attack.
            target = self._psychic_blaster_energy_target(battle) or self.select_energy_target(p)
            if target:
                battle.attach(target)
                if battle.finished:
                    battle.end_turn()
                    return
        if not p.item_locked:
            for c in list(p.playable_hand()):
                if c.effect=='eevee_bag':
                    evolved=[mon for mon in p.all_in_play() if mon.card.evolves_from.casefold()=='eevee']
                    injured=sum(min(20,mon.damage) for mon in evolved)
                    if injured >= 20:
                        battle.play_trainer(c,option='heal')
                    elif (p.active in evolved and not p.eevee_attack_bonus and
                          any(battle.can_pay_energy(p.active,a) for a in p.active.available_attacks)):
                        battle.play_trainer(c,option='boost')
        self._elegant_cape_when_useful(battle)
        self._rising_road_when_useful(battle)
        self._shifting_stream_when_useful(battle)
        self._metal_barrier_when_useful(battle)
        self._watch_over_when_useful(battle)
        self._clemonts_backpack_when_useful(battle)
        self._korrina_when_useful(battle)
        self._skyla_when_useful(battle)
        self._dragon_supporters_when_useful(battle)
        self._dragon_blessing_when_useful(battle)
        self._kids_room_when_useful(battle)
        self._energy_plunder_when_useful(battle)
        self._elemental_switch_when_useful(battle)
        self._genome_converter_when_useful(battle)
        self._dawn_when_useful(battle)
        choose_remaining(self, battle, phase='board')
        if not battle._in_turn:
            # Kiawe performs Checkup and passes the turn immediately.
            return
        self._guzma_when_useful(battle)
        if battle.finished:
            battle.end_turn()
            return
        self._poke_mart_guy_when_useful(battle)
        self._max_repel_when_useful(battle)
        self._pokemon_flute_when_useful(battle)
        self._rocket_boss_when_useful(battle)
        self._hand_items_when_useful(battle)
        self._red_card_when_useful(battle)
        self._silver_when_useful(battle)
        self._dark_chase_when_useful(battle)
        self._team_supporters_when_useful(battle)
        self._complex_supporters_when_useful(battle)
        if battle.finished:
            battle.end_turn()
            return
        if battle.finished:
            battle.end_turn()
            return
        self._disruption_when_useful(battle)
        self._full_heal_when_useful(battle)
        self._malasada_when_useful(battle)
        self._potion_when_useful(battle)
        self._super_potion_when_useful(battle)
        self._defensive_trainers_when_useful(battle)
        self._draw_refresh_when_useful(battle)
        self._draw_stadium_when_useful(battle)
        self._discard_fossil_when_useful(battle)
        self._budding_expeditioner_when_useful(battle)
        self._leaf_retreat_when_useful(battle)
        self._attach_attack_tools_when_useful(battle)
        if p.active:
            options = [a for a in battle.available_attacks(p.active, p.all_in_play())
                       if battle.can_pay_energy(p.active, a, battle.players[1-i].active,
                                                attack_supporter=p.active_damage_supporter)
                       and battle.has_attack_resources(p,a)
                       and (a.effect != 'hexing_flight' or p.active.entered_active_at == battle.turn)]
            if p.active.can_attack:
                lorelei = self._lorelei_target_ko(battle, options)
                if lorelei:
                    attack, card, target = lorelei
                    battle.play_trainer(card)
                    battle.attack(attack, target=target)
                    return
                boosted = self._damage_supporter_ko(battle, options, allow_tempo=True) or self._barry_attack(battle)
                if boosted:
                    selected, card = boosted
                    battle.play_trainer(card)
                elif options:
                    selected = max(options,key=lambda a:self.attack_utility(p.active,battle.players[1-i].active,p.bench,a))
                else:
                    selected = None
                if selected is None:
                    if not self._broken_bellow_before_pass(battle):
                        battle.end_turn()
                    return
                self._iris_drayden_when_useful(battle, selected)
                self._will_when_useful(battle, selected)
                sacrifice = self._chase_order_sacrifice(battle, selected)
                if sacrifice is None:
                    battle.attack(selected)
                else:
                    battle.attack(selected, sacrifice=sacrifice)
                return
        if not self._broken_bellow_before_pass(battle):
            battle.end_turn()


def play_fixture_match(left, right, seed=0, energy_left=('water',), energy_right=('water',),
                       line_map=None, force_first=None, battle_cls=Battle, agent_cls=None):
    battle = battle_cls(left, right, energy_left, energy_right, seed, force_first=force_first)
    agent = (agent_cls or RuleAgent)(line_map)
    while not battle.finished:
        if hasattr(agent,'configure_own_deck'):
            agent.configure_own_deck(left if battle.current==0 else right)
        agent.play_turn(battle)
    return battle

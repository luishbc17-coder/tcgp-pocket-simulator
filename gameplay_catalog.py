"""Audit and conservative adapter for PocketDecks v5 gameplay payload.

The provider documents this as a community data source, NOT an official game
rules engine. We only compile explicitly supported text into executable cards.
"""
from __future__ import annotations
from collections import Counter
import re
import unicodedata
from typing import Iterable
from battle_engine import Attack, Card, UnsupportedEffect, parse_cost, RuleError
from remaining_supporters import TEXTS as REMAINING_SUPPORTERS

GAMEPLAY_URL = (
    'https://raw.githubusercontent.com/PocketDecks/pokemon-tcg-pocket-cards/'
    'refs/heads/main/data/v5/cards.gameplay.min.json'
)


def audit_core_cards(cards: list[dict]) -> dict:
    ids = [str(c.get('id', '')) for c in cards]
    stages = Counter(c.get('stage') or 'N/A' for c in cards)
    sets = Counter(c.get('set') for c in cards if c.get('set'))
    issues = []
    duplicate_count = len(ids) - len(set(ids))
    if duplicate_count:
        issues.append(f'{duplicate_count} IDs repetidos')
    if any(not c.get('name') or not c.get('id') for c in cards):
        issues.append('Cartas sem nome ou ID')
    if not sets:
        issues.append('Nenhuma expansão identificada (set_code ausente?)')
    return {
        'records': len(cards),
        'unique_ids': len(set(ids)),
        'duplicates': duplicate_count,
        'expansions': len(sets),
        'by_stage': dict(stages),
        'missing_images': sum(not c.get('image') for c in cards),
        'issues': issues,
    }


def audit_gameplay_records(gameplay: list[dict], core: list[dict] | None = None) -> dict:
    if not isinstance(gameplay, list):
        raise ValueError('O gameplay precisa ser uma lista JSON')
    ids = [r.get('id') for r in gameplay]
    duplicates = len(ids) - len(set(ids))
    pokemon = [r for r in gameplay if r.get('type') == 'Pokémon']
    trainers = [r for r in gameplay if r.get('type') == 'Trainer']
    issues = []
    if duplicates:
        issues.append(f'{duplicates} IDs repetidos no gameplay')
    if len(gameplay) < 100:
        issues.append('Gameplay com menos de 100 registros; provável falha de carga')
    if any('set_code' not in r for r in gameplay):
        issues.append('Há cartas sem set_code')
    if any(not isinstance(r.get('health'), int) or not isinstance(r.get('attacks'), dict)
           for r in pokemon):
        issues.append('Pokémon com atributos de batalha incompletos')
    if any(not isinstance(r.get('card_text'), str) for r in trainers
           if not r.get('stage')):
        issues.append('Treinador sem texto mecânico')
    core_ids = set(x['id'] for x in (core or []) if x.get('id'))
    game_ids = set(ids)
    if core is not None and core_ids != game_ids:
        issues.append(f'IDs divergentes: {len(core_ids - game_ids)} só no core, '
                      f'{len(game_ids - core_ids)} só no gameplay')
    return {'records': len(gameplay), 'pokemon': len(pokemon),
            'trainers': len(trainers), 'unique_ids': len(game_ids),
            'duplicates': duplicates,
            'missing_from_gameplay': len(core_ids - game_ids),
            'extra_gameplay_ids': len(game_ids - core_ids) if core is not None else None,
            'issues': issues}


def _text(s):
    """Canonical English card text: ignore typography, not the mechanical words.

    OCR, JSON newlines and typographic apostrophes can vary between source
    versions. Entire texts are still compared with known reference sentences;
    unexpected mechanics never match merely because a familiar name is present.
    """
    text = unicodedata.normalize('NFKC', str(s or '')).casefold()
    text = (text.replace('’', "'").replace('‘', "'")
                .replace('—', '-').replace('–', '-').replace('−', '-')
                .replace('pokémon', 'pokemon'))
    text = re.sub(r'\s+', ' ', text).strip()
    return text.rstrip(' .')


def _same_text(source, reference):
    """Strict equality after removing nonsemantic formatting variations."""
    def canon(x):
        x = _text(x)
        # Some data revisions differ in comma spacing, full stops and bracket spacing.
        x = re.sub(r'\s*([,.!?()[\]])\s*', r'\1', x)
        x = re.sub(r'\[\s*([a-z])\s*\]', r'[\1]', x)
        return x
    return canon(source) == canon(reference)


def _is_one_of(source, *references):
    return any(_same_text(source, reference) for reference in references)


# Explicit reference transcriptions of the PocketDecks v5 English game text.
# Multiple entries are accepted only where the wording is mechanically identical.
TRAINER_EFFECTS = {
    'Sophocles': ('sophocles', (
        "During this turn, attacks used by your Alolan Golem, Vikavolt, or Togedemaru do +30 damage to your opponent's Active Pokémon.",
    )),
    'Iris': ('iris', (
        "During this turn, if your opponent's Active Pokémon is Knocked Out by damage from an attack used by your Haxorus, you get 1 more point.",
    )),
    'Drayden': ('drayden', (
        "During this turn, 1 of your opponent's Pokémon is chosen 1 more time for the Draco Meteor attack used by your Pokémon.",
    )),
    'Penny': ('penny', (
        "Look at a random Supporter card that's not Penny from your opponent's deck and shuffle it back into their deck. Use the effect of that card as the effect of this card.",
    )),
    'Hiker': ('hiker', (
        'For each of your [F] Pokémon in play, look at that many cards from the top of your deck and put them back in any order.',
    )),
    'Morty': ('morty', (
        "For each of your [P] Pokémon in play, look at that many cards from the top of your opponent's deck and put them back in any order.",
    )),
    'Looker': ('looker', ("Your opponent reveals all of the Supporter cards in their deck.",)),
    'Parasol Lady': ('parasol_lady', (
        'Put 1 of your [W] Pokémon in play, except any Pokémon ex, into your hand.',
    )),
    'Elesa': ('elesa', (
        "Return all Pokémon Tools attached to each Pokémon (both yours and your opponent's) to their owner's hand.",
    )),
    "Team Rocket's Thieving Machine": ('thieving_machine', (
        "Put a random Item card, except any Team Rocket's Thieving Machine, from your opponent's discard pile into your hand.",
    )),

    'Genome Converter Y': ('genome_converter_y', (
        'Move all [P] Energy from 1 of your Benched [P] Pokémon to your Mega Mewtwo Y ex in the Active Spot.',
    )),

    'Lusamine': ('lusamine', (
        'You can use this card only if your opponent has gotten at least 1 point. Choose 1 of your Ultra Beasts. Attach 2 random Energy from your discard pile to that Pokémon.',
    )),
    'Volkner': ('volkner', (
        'Choose 1 of your Electivire or Luxray. Attach 2 [L] Energy from your discard pile to that Pokémon.',
    )),
    'Lt. Surge': ('lt_surge', (
        'Move all [L] Energy from your Benched Pokémon to your Raichu, Electrode, or Electabuzz in the Active Spot.',
    )),
    'Wallace': ('wallace', (
        'Choose 1 of your [W] Pokémon in play with a maximum HP of 50 or less. Put a random [W] Pokémon from your deck that evolves from that Pokémon onto that Pokémon to evolve it.',
    )),

    "Team Rocket's Researcher": ('rocket_researcher', (
        'Flip a coin until you get tails. For each heads, put a random Pokémon that has “Team Rocket” in its name from your deck into your hand.',
    )),
    'Puppy-Loving Girl': ('puppy_loving_girl', (
        'Look at the top 4 cards of your deck. Put all Pokémon you find there that have the Puppy Pile attack into your hand. Shuffle the other cards back into your deck.',
    )),
    'Rotom Dex': ('rotom_dex', (
        'Look at the top card of your deck. Then, you may shuffle your deck.',
    )),
    'Pokédex': ('pokedex', (
        'Look at the top 3 cards of your deck.',
    )),
    'Skyla': ('skyla', (
        'Switch your Active Stage 1 Pokémon with 1 of your Benched Pokémon.',
    )),
    'Gladion': ('gladion', (
        'Put 1 random Type: Null or Silvally from your deck into your hand.',
    )),
    'Mythical Slab': ('mythical_slab', (
        'Look at the top card of your deck. If that card is a [ P ] Pokémon, put it into your hand. If it is not a [ P ] Pokémon, put it on the bottom of your deck.',
    )),
    'Fishing Net': ('fishing_net', (
        'Put a random Basic [ W ] Pokémon from your discard pile into your hand.',
    )),
    'Pokémon Flute': ('pokemon_flute', (
        "Put a Basic Pokémon from your opponent's discard pile onto their Bench.",
    )),
    'Poké Mart Guy': ('poke_mart_guy', (
        'Put 2 random cards from among Super Potion, Max Repel, and Full Heal from your deck into your hand.',
    )),
    'Order Pad': ('order_pad', (
        'Flip a coin. If heads, put a random Item card from your deck into your hand.',
    )),
    'Arven': ('arven', (
        'Flip a coin. If heads, put a random Item card from your deck into your hand. If tails, put a random Pokémon Tool card from your deck into your hand.',
    )),
    "Team Rocket's Goo-zooka": ('goozooka', (
        "Until the end of your opponent's next turn, your opponent's Active Pokémon's Retreat Cost is 1 more.",
    )),
    'Squirt Bottle': ('squirt_bottle', (
        "Discard a [R] Energy from your opponent's Active Pokémon.",
    )),
    'Hitting Hammer': ('hitting_hammer', (
        "Flip 2 coins. If both of them are heads, discard a random Energy from your opponent's Active Pokémon.",
        "Flip 2 coins. If all of them are heads, discard a random Energy from your opponent's Active Pokémon.",
    )),
    'Team Rocket Grunt': ('team_rocket_grunt', (
        "Flip a coin until you get tails. For each heads, discard a random Energy from your opponent's Active Pokémon.",
    )),
    'Electric Generator': ('electric_generator', (
        'Flip a coin. If heads, take a [L] Energy from your Energy Zone and attach it to 1 of your Benched [L] Pokémon.',
    )),
    'Elemental Switch': ('elemental_switch', (
        'Move a [R], [W], or [L] Energy from 1 of your Benched Pokémon to your Active Pokémon.',
    )),
    'Nemona': ('nemona', (
        "During this turn, attacks used by your Pawmot do +80 damage to your opponent's Active Pokémon ex.",
    )),
    'Koga': ('koga', (
        'Put your Muk or Weezing in the Active Spot into your hand.',
    )),
    'Acerola': ('acerola', (
        "Choose 1 of your Palossand or Mimikyu that has damage on it, and move 40 of its damage to your opponent's Active Pokémon.",
    )),
    'Ilima': ('ilima', (
        'Put 1 of your [C] Pokémon that has damage on it into your hand.',
    )),
    'Lorelei': ('lorelei', (
        "During this turn, attacks used by your Dewgong, Cloyster, or Lapras do +30 damage to your opponent's Pokémon.",
    )),
    'Blaine': ('blaine', (
        "During this turn, attacks used by your Ninetales, Rapidash, or Magmar do +30 damage to your opponent's Active Pokémon.",
    )),
    'Cynthia': ('cynthia', (
        "During this turn, attacks used by your Garchomp or Togekiss do +50 damage to your opponent's Active Pokémon.",
    )),
    'Barry': ('barry', (
        "During this turn, attacks used by your Snorlax, Heracross, and Staraptor cost 2 less [C] Energy.",
    )),
    'Hau': ('hau', (
        "During this turn, attacks used by your Decidueye ex, Incineroar ex, or Primarina ex do +30 damage to your opponent's Active Pokémon.",
    )),
    'Giovanni': ('giovanni', (
        "During this turn, attacks used by your Pokémon do +10 damage to your opponent's Active Pokémon.",
    )),
    'Red': ('red_supporter', (
        "During this turn, attacks used by your Pokémon do +20 damage to your opponent's Active Pokémon ex.",
    )),
    'Red Card': ('red_card', (
        "Your opponent shuffles their hand into their deck and draws 3 cards.",
    )),
    'Irida': ('irida', ('Heal 40 damage from each of your Pokémon that has any [W] Energy attached.',)),
    'Lyra': ('lyra', ('Switch your Active Pokémon that has damage on it with 1 of your Benched Pokémon.',)),
    'Professor Sada': ('professor_sada', (
        'Attach 3 different types of Energy from your discard pile to your Ancient Pokémon in any way you like.',
    )),
    'Will': ('will', (
        'The next time you flip any number of coins for the effect of an attack, Ability, or Trainer card after using this card on this turn, the first coin flip will definitely be heads.',
    )),
    'Sweet Honey': ('sweet_honey', (
        'Choose 1 of your Pokémon, and then flip a coin until you get tails. For each heads, heal 20 damage from that Pokémon.',
    )),
    'Celestic Town Elder': ('celestic_town_elder', (
        'Put 1 random Basic Pokémon from your discard pile into your hand.',
    )),
    "Clemont's Backpack": ('clemonts_backpack', (
        "During this turn, attacks used by your Magneton or Heliolisk do +20 damage to your opponent's Pokémon.",
    )),
    'Korrina': ('korrina', (
        "During this turn, attacks used by your [F] Pokémon do +30 damage to your opponent's Active Pokémon ex.",
    )),
    'Dawn': ('dawn_move_energy', (
        'Move an Energy from 1 of your Benched Pokémon to your Active Pokémon.',
    )),
    'Diantha': ('diantha', (
        'Heal 90 damage from 1 of your [P] Pokémon that has 2 or more [P] Energy attached. If you healed any damage in this way, discard 2 [P] Energy from that Pokémon.',
    )),
    'Rika': ('rika', (
        'Produce 2 [F] Energy from your Energy Zone, and attach it to 1 of your Whiscash or Paldean Clodsire.',
    )),
    'Misty': ('misty', (
        'Choose 1 of your [ W ] Pokémon, and flip a coin until you get tails. For each heads, take a [ W ] Energy from your Energy Zone and attach it to that Pokémon.',
    )),
    'Pokémon Communication': ('pokemon_communication', (
        'Choose a Pokémon in your hand and switch it with a random Pokémon in your deck.',
    )),
    'Eevee Bag': ('eevee_bag', (
        "Choose 1: ① During this turn, attacks used by your Pokémon that evolve from Eevee do +10 damage to your opponent's Active Pokémon. ② Heal 20 damage from each of your Pokémon that evolves from Eevee.",
    )),
    'Sightseer': ('sightseer', (
        'Look at the top 4 cards of your deck. Put all Stage 1 Pokémon you find there into your hand. Shuffle the other cards back into your deck.',
    )),
    'Serena': ('serena_mega_search', (
        'Put a random Mega Evolution Pokémon ex from your deck into your hand.',
    )),
    "Serena's Choice": ('serenas_choice', (
        'Look at the top 3 cards of your deck and put 1 of them into your hand. Shuffle back into your deck.',
    )),
    "Professor's Research": ('research', (
        'Draw 2 cards.',
    )),
    'Cabbie': ('cabbie_stadium_search', (
        'Put a random Stadium card from your deck into your hand.',
    )),
    'Juliana': ('juliana_stage2_search', (
        'Put a random Stage 2 Pokémon from your deck into your hand.',
    )),
    'Poké Ball': ('pokeball', (
        'Put 1 random Basic Pokémon from your deck into your hand.',
    )),
    'Rare Candy': ('rare_candy', (
        "Choose 1 of your Basic Pokémon in play. If you have a Stage 2 card in your hand that evolves from that Pokémon, put that card on the Basic Pokémon to evolve it, skipping the Stage 1. You can't use this card during your first turn or on a Basic Pokémon that was put into play this turn.",
    )),
    'Iono': ('iono', (
        'Each player shuffles the cards in their hand into their deck, then draws that many cards.',
    )),
    'Traveling Merchant': ('traveling_merchant', (
        'Look at the top 4 cards of your deck. Put all Pokémon Tool cards you find there into your hand. Shuffle the other cards back into your deck.',
    )),
    'Copycat': ('copycat', (
        "Shuffle your hand into your deck. Draw a card for each card in your opponent's hand.",
    )),
    'Full Heal': ('full_heal', (
        'Your Active Pokémon recovers from all Special Conditions.',
    )),
    'Big Malasada': ('big_malasada', (
        'Heal 10 damage and remove a random Special Condition from your Active Pokémon.',
    )),
    'Super Potion': ('super_potion', (
        'Heal 40 damage from 1 of your Pokémon that has any Energy attached. If you healed any damage in this way, discard a random Energy from that Pokémon.',
    )),
    'Potion': ('potion', (
        'Heal 20 damage from 1 of your Pokémon.',
    )),
    'Erika': ('erika', (
        'Heal 50 damage from 1 of your [G] Pokémon.',
    )),
    'Quick-Grow Extract': ('quick_grow_extract', (
        "Choose 1 of your [G] Pokémon in play. Put a random [G] Pokémon from your deck that evolves from that Pokémon onto that Pokémon to evolve it. You can't use this card during your first turn or on a Pokémon that was put into play this turn.",
    )),
    'Lillie': ('lillie', (
        'Heal 60 damage from 1 of your Stage 2 Pokémon.',
        'Heal 60 damage from 1 of your Stage 2 Pokemon.',
    )),
    'Pokémon Center Lady': ('center_lady', (
        'Heal 30 damage from 1 of your Pokémon, and it recovers from all Special Conditions.',
    )),
    'Repel': ('repel', (
        "Switch out your opponent's Active Basic Pokémon to the Bench. (Your opponent chooses the new Active Pokémon.)",
    )),
    'Max Repel': ('max_repel', (
        "Switch out your opponent's Active Stage 2 Pokémon to the Bench. (Your opponent chooses the new Active Pokémon.)",
    )),
    "Team Rocket's Boss": ('team_rockets_boss', (
        "Look at your opponent's hand and put any number of Basic Pokémon you find there onto your opponent's Bench.",
    )),
    'Cyrus': ('cyrus', (
        "Switch in 1 of your opponent's Benched Pokémon that has damage on it to the Active Spot.",
    )),
    'Prank Spinner': ('prank_spinner', (
        "A card from among both player's hands is chosen at random, revealed to the other player, and shuffled into its owner's deck.",
        "A card from among both players' hands is chosen at random, revealed to the other player, and shuffled into its owner's deck.",
    )),
    'Maintenance': ('maintenance', (
        "Shuffle 2 cards from your hand into your deck. Draw a card. If you can't shuffle in 2 cards, you can't use this card.",
    )),
    'Blue': ('blue_defense', ("During your opponent's next turn, all of your Pokémon take −10 damage from attacks from your opponent's Pokémon.",)),
    'Adaman': ('adaman_defense', ("During your opponent's next turn, all of your [ M ] Pokémon take −20 damage from attacks from your opponent's Pokémon.",)),
    'Beast Wall': ('beast_wall_defense', ("You can use this card only if your opponent hasn't gotten any points. During your opponent's next turn, all of your Ultra Beasts take −20 damage from attacks from your opponent's Pokémon.",)),
    'Jasmine': ('jasmine_defense', ("During your opponent's next turn, all of your Steelix and Skarmory ex take −50 damage from attacks from your opponent's Pokémon.",)),
    'Hala': ('hala_defense', ("During your opponent's next turn, if your Hariyama or Crabominable would be Knocked Out by damage from an attack, it is not Knocked Out and its remaining HP becomes 10.",)),
    'Cheren': ('cheren_defense', ("During your opponent's next turn, all of your Watchog and Stoutland take −100 damage from attacks from your opponent's Pokémon ex.",)),
    'Hand Scope': ('hand_scope', ('Your opponent reveals their hand.',)),
    'Nasty Notice': ('nasty_notice', ('Your opponent discards cards from their hand until they have 4 cards in their hand.',)),
    'Mars': ('mars', (
        "Your opponent shuffles their hand into their deck and draws a card for each of their remaining points needed to win.",
    )),
    'Guzma': ('guzma', (
        "Discard all Pokémon Tool cards attached to each of your opponent's Pokémon.",
    )),
    'Silver': ('silver', (
        "Your opponent reveals their hand. Choose a Supporter card you find there and shuffle it into your opponent's deck.",
    )),
    'Budding Expeditioner': ('budding_expeditioner', (
        'Put your Mew ex in the Active Spot into your hand.',
    )),
    'Leaf': ('leaf', (
        'During this turn, the Retreat Cost of your Active Pokémon is 2 less.',
    )),
    'X Speed': ('x_speed', (
        'During this turn, the Retreat Cost of your Active Pokémon is 1 less.',
    )),
    'Field Blower': ('field_blower', (
        "Discard a Pokémon Tool card from a Pokémon (yours or your opponent's) , or discard a Stadium card in play.",
    )),
    'Wally': ('wally_colorless', (
        'Take a [ C ] Energy from your Energy Zone and attach it to 1 of your Stage 2 Pokémon.',
    )),
    'Professor Turo': ('professor_turo', (
        'Shuffle 1 of your Future Pokémon in play into your deck.',
    )),
    'Flame Patch': ('flame_patch', (
        'Attach a [ R ] Energy from your discard pile to your Active [ R ] Pokémon.',
    )),
    'Sabrina': ('sabrina', (
        "Switch out your opponent's Active Pokémon to the Bench. (Your opponent chooses the new Active Pokémon.)",
    )),
    'Blue\'s Provocation': ('blues_provocation', (
        "You can use this card only if you have Venusaur, Charizard, Blastoise, or Pidgeot in play. Switch in 1 of your opponent's Benched Pokémon to the Active Spot.",
    )),
    'May': ('may', (
        'Put 2 random Pokémon from your deck into your hand. For each Pokémon you put into your hand in this way, choose a Pokémon to shuffle from your hand into your deck.',
    )),
    'Lisia': ('lisia', (
        'Put 2 random Basic Pokémon with 50 HP or less from your deck into your hand.',
    )),
    'Clemont': ('clemont', (
        "Put 2 random cards from among Magneton, Heliolisk, and Clemont's Backpack from your deck into your hand.",
    )),
    'Lucky Ice Pop': ('lucky_ice_pop', (
        'Heal 20 damage from your Active Pokémon. If you healed any damage in this way, flip a coin. If heads, put this Lucky Ice Pop into your hand instead of discarding it.',
        'Heal 20 damage from your Active Pokémon. If you healed any damage in this way, flip a coin. If heads, put this Lucky Ice Pop into your hand instead of the discard pile.',
    )),
}


def _recognize_trainer(r: dict):
    name = r['name']
    if name == 'Team Rocket’s Thieving Machine':
        name = "Team Rocket's Thieving Machine"
    text = r.get('card_text')
    if name in ("Iono", "Traveling Merchant") and str(r.get("subtype", "")).casefold() != "supporter":
        raise UnsupportedEffect(f"{name}: subtipo deve ser Supporter")
    if name == 'Rare Candy':
        # PocketDecks' Rare Candy has two known generations of the same English
        # effect. Both must contain all three restrictions and the Stage 2 jump.
        t = _text(text)
        if (t.startswith('choose 1 of your basic pokemon in play')
            and ('stage 2' in t and 'skipping the stage 1' in t)
            and ("can't use this card during your first turn" in t)
            and ('put into play this turn' in t or 'on the same turn it came into play' in t)
            and not ('except ' in t or 'unless ' in t)):
            return 'rare_candy'
        raise UnsupportedEffect(f'{name}: texto do Doce Raro divergente')
    if name in ('Full Heal', 'Potion') and str(r.get('subtype', '')).casefold() != 'item':
        raise UnsupportedEffect(f'{name}: categoria de Item divergente')
    if name in ('Cabbie', 'Juliana') and str(r.get('subtype', '')).lower() != 'supporter':
        raise UnsupportedEffect(f'{name}: tipo de treinador divergente')
    if name in ('Giovanni', 'Red') and r.get('subtype') != 'Supporter':
        raise UnsupportedEffect(f'{name}: subtipo deve ser Supporter')
    if name in ('Skyla', 'Gladion', 'Mythical Slab', 'Fishing Net'):
        expected = 'supporter' if name in ('Skyla', 'Gladion') else 'item'
        if str(r.get('subtype', '')).casefold() != expected:
            raise UnsupportedEffect(f'{name}: categoria de treinador divergente')
    if name in ('Lusamine', 'Volkner', 'Lt. Surge', 'Wallace') and str(r.get('subtype', '')).casefold() != 'supporter':
        raise UnsupportedEffect(f'{name}: subtype must be Supporter')
    if name in ("Team Rocket's Researcher", 'Puppy-Loving Girl', 'Rotom Dex', 'Pokédex'):
        expected = 'item' if name in ('Rotom Dex', 'Pokédex') else 'supporter'
        if str(r.get('subtype', '')).casefold() != expected:
            raise UnsupportedEffect(f'{name}: categoria de treinador divergente')
    if name == 'Genome Converter Y' and str(r.get('subtype', '')).casefold() != 'item':
        raise UnsupportedEffect(f'{name}: categoria de Item divergente')
    if name in REMAINING_SUPPORTERS:
        if str(r.get('subtype', '')).casefold() != 'supporter':
            raise UnsupportedEffect(f'{name}: subtipo deve ser Supporter')
        effect, references = REMAINING_SUPPORTERS[name]
        if _is_one_of(text, *references):
            return effect
    entry = TRAINER_EFFECTS.get(name)
    if entry is not None and _is_one_of(text, *entry[1]):
        return entry[0]
    raise UnsupportedEffect(f'{name}: texto de treinador não reconhecido; conferir versão do catálogo')


# Exact C2 printing, name, attack, cost, printed damage, rules text and handler.
_C2_ABILITIES = {
    # Earlier printings used in C2 tournament lists.
    'a3b-056': ('Eevee ex', 'Veevee ’volve',
               "This Pokémon can evolve into any Pokémon that evolves from Eevee if you play it from your hand onto this Pokémon. (This Pokémon can't evolve during your first turn or the turn you play it.)", 'veevee_evolve'),
    'b3-037': ('Vaporeon ex', 'Frozen Flow',
               "Once during your turn, if this Pokémon is in the Active Spot, you may switch out your opponent's Active Pokémon to the Bench. (Your opponent chooses the new Active Pokémon.)", 'frozen_flow'),
    'b3b-015': ('Milotic ex', 'Aqua Charge',
               'Once during your turn, you may take a [W] Energy from your Energy Zone and attach it to this Pokémon.', 'aqua_charge'),
    'c2-005': ('Venomoth', 'Stinging Scales',
               "Once during your turn, you may use this Ability. Do 10 damage to each of your opponent's Pokémon that has damage on it.", 'stinging_scales'),
    'c2-037': ('Stunfisk', 'Body Trap',
               "If this Pokémon is in the Active Spot and is damaged by an attack from your opponent's Pokémon, do 20 damage to the Attacking Pokémon.", 'body_trap'),
    'c2-041': ('Togekiss', 'Cheering Tailwind',
               "As long as this Pokémon is in play, attacks used by your Basic Pokémon do +30 damage to your opponent's Active Pokémon.", 'cheering_tailwind'),
    'c2-056': ('Claydol', 'Seal in Clay',
               "As long as this Pokémon is in play, each player can't attach any Pokémon Tools from their hand.", 'seal_in_clay'),
    'c2-078': ('Pidgeot', 'Mach Draw',
               'Once during your turn, you may use this Ability. Draw a card.', 'mach_draw'),
}

_C2_TRAINERS = {
    'c2-083': ('Silver Feather', 'Item',
               'Attach 2 [ W ] Energy from your discard pile to your Active Lugia ex.', 'silver_feather'),
    'c2-084': ('Giant Bomb', 'Tool',
               "If this card is attached to a Pokémon, discard it at the end of your opponent's turn. If the Pokémon this card is attached to is in the Active Spot and takes 120 or more damage from an attack from your opponent's Pokémon, do 80 damage to the Attacking Pokémon.", 'giant_bomb'),
    'c2-085': ('Canari', 'Supporter',
               'Put 2 random Basic [ L ] Pokémon from your deck into your hand.', 'canari'),
    'c2-086': ('Grimsley', 'Supporter',
               "Flip a coin. If heads, during this turn, attacks used by your Liepard or Bisharp do +100 damage to your opponent's Active Pokémon.", 'grimsley'),
    'c2-087': ('Young Expeditioner', 'Supporter',
               "During your opponent's next turn, all of your Basic Pokémon take −20 damage from attacks from your opponent's Pokémon.", 'young_expeditioner'),
    'c2-088': ('Sunken Temple', 'Stadium',
               "Prevent all damage done to Benched Pokémon (both yours and your opponent's) by the opponent's attacks and Abilities.", 'sunken_temple'),
}

_C2_ATTACKS = {
    # Earlier printings used in C2 tournament lists.
    'b3-105': ('Zorua', 'Ascension', 'D', None,
               'Put a random card from your deck that evolves from this Pokémon onto this Pokémon to evolve it.', 'ascension'),
    'b3-106': ('Zoroark ex', 'Brutal Bash', 'D', 30,
               'This attack does 30 damage for each of your Benched [D] Pokémon.', 'brutal_bash'),
    'b4-058': ('Eelektross', 'Energy Crush', 'LC', 50,
               "This attack does 20 more damage for each Energy attached to all of your opponent's Pokémon.", 'energy_crush'),
    'b4-035': ('Mega Sharpedo ex', 'Turbo Shark', 'W', 70,
               'Take a [W] Energy from your Energy Zone and attach it to 1 of your Benched [W] Pokémon.', 'turbo_shark'),
    'b2-127': ('Mega Kangaskhan ex', 'Double-Punching Family', 'CCC', 80,
               "This attack is used twice in a row. The second attack does 40 damage.(If the first attack Knocks Out your opponent's Active Pokémon, the second attack is used after your opponent chooses a new Active Pokémon.)", 'family_punch'),
    'a4a-021': ('Feebas', 'Leap Out', 'W', None,
               'Switch this Pokémon with 1 of your Benched Pokémon.', 'teleport'),
    'b3b-015': ('Milotic ex', 'Water Pulse', 'WWW', 80,
               "Your opponent's Active Pokémon is now Asleep.", 'sleep_active'),
    'c2-003': ('Bellossom', 'Petal Blizzard', 'GG', None,
               "This attack does 40 damage to each of your opponent's Pokémon.", 'spread_40'),
    'c2-008': ('Golisopod', 'Armor Press', 'GGC', 60,
               "During your opponent's next turn, this Pokémon takes −30 damage from attacks.", 'armor_press'),
    'c2-009': ('Dhelmise', 'Push Down', 'GG', 50,
               "Switch out your opponent's Active Pokémon to the Bench. (Your opponent chooses the new Active Pokémon.)", 'push_down'),
    'c2-013': ('Braixen', 'Alluring Fireball', 'RR', None,
               "Switch in 1 of your opponent's Benched Pokémon to the Active Spot. If you do, this attack does 40 damage to the new Active Pokémon.", 'alluring_fireball'),
    'c2-014': ('Mega Delphox ex', 'Mystic Flare', 'RRC', 110,
               "Your opponent's Active Pokémon is now Burned and Confused.", 'mystic_flare'),
    'c2-019': ('Kingdra', 'Aqua Burst', 'W', 30,
               'This attack does 30 damage for each [W] Energy attached to this Pokémon.', 'aqua_burst'),
    'c2-022': ('Lapras', 'Tornado Shot', 'WW', 40,
               "Discard a [W] Energy from this Pokémon, and this attack also does 30 damage to 1 of your opponent's Benched Pokémon.", 'tornado_shot'),
    'c2-026': ('Wishiwashi', 'Dive', 'W', 40,
               "Flip a coin. If heads, during your opponent's next turn, prevent all damage from—and effects of—attacks done to this Pokémon.", 'dive'),
    'c2-028': ('Toxapex', 'Pin Missile', 'WW', 40,
               'Flip 4 coins. This attack does 40 damage for each heads.', 'pin_missile'),
    'c2-029': ('Pikachu', 'Volt Switch', 'L', 20,
               'Switch this Pokémon with 1 of your Benched [L] Pokémon.', 'volt_switch'),
    'c2-030': ('Alolan Raichu', 'Zip-Zap Surfing', 'LLL', 80,
               "During this turn, if this Pokémon moved from your Bench to the Active Spot, your opponent's Active Pokémon is now Paralyzed.", 'zip_zap'),
    'c2-032': ('Lanturn', 'Aqua Spark', 'LCC', 60,
               'If this Pokémon has any [W] Energy attached, this attack does 60 more damage.', 'aqua_spark'),
    'c2-033': ('Rotom', 'Junk Spark', 'LL', 10,
               'This attack does 10 more damage for each Item card in your discard pile.', 'junk_spark'),
    'c2-042': ('Natu', 'Triple Strike', 'P', 10,
               'Flip 3 coins. This attack does 10 damage for each heads.', 'triple_strike'),
    'c2-043': ('Xatu', 'Psychic', 'PP', 10,
               "This attack does 40 more damage for each Energy attached to your opponent's Active Pokémon.", 'psychic_40'),
    'c2-047': ('Hoopa', 'Devilish Hands', 'PPP', None,
               "1 of your opponent's Pokémon is chosen at random 6 times. For each time a Pokémon was chosen, do 20 damage to it.", 'devilish_hands'),
    'c2-048': ('Sinistea', 'Dual Draw', 'C', None,
               'Each player draws a card.', 'dual_draw'),
    'c2-049': ('Polteageist', 'Poltergeist', 'P', 40,
               "Look at your opponent's hand, and this attack does 40 damage for each Trainer card you find there.", 'poltergeist'),
    'c2-050': ('Machop', 'Training', 'F', None,
               'Take a [F] Energy from your Energy Zone and attach it to this Pokémon.', 'training'),
    'c2-052': ('Machamp', 'Goal-Saving Chop', 'FFFC', 100,
               "During your opponent's next turn, they can't get any points.", 'goal_saving'),
    'c2-057': ('Relicanth', 'Dive', 'CCC', 50,
               "Flip a coin. If heads, during your opponent's next turn, prevent all damage from—and effects of—attacks done to this Pokémon.", 'dive'),
    'c2-061': ('Sharpedo', 'Crunch', 'DDD', 70,
               "Discard a random Energy from your opponent's Active Pokémon.", 'crunch'),
    'c2-065': ('Bisharp', 'Slashing Strike', 'DC', 90,
               "During your next turn, this Pokémon can't use Slashing Strike.", 'slashing_strike'),
    'c2-066': ('Kingambit', 'Slashing Strike', 'DCC', 130,
               "During your next turn, this Pokémon can't use Slashing Strike.", 'slashing_strike'),
    'c2-070': ('Galarian Perrserker ex', 'Scritch-Scratch Nails', 'MC', 70,
               "Flip 2 coins. For each heads, discard a random Energy from your opponent's Active Pokémon.", 'scratch_nails'),
    'c2-071': ('Mawile', 'Surprise Attack', 'M', 60,
               'Flip a coin. If tails, this attack does nothing.', 'surprise_attack'),
    'c2-072': ('Jirachi', 'Doom Desire', 'MC', None,
               "Discard all Energy from this Pokémon. At the end of your opponent's next turn, Knock Out the Defending Pokémon.", 'doom_desire'),
    'c2-075': ('Dragapult', 'Dragon Darts', 'RPC', None,
               "This attack does 60 damage to 2 of your opponent's Pokémon.", 'dragon_darts'),
    'c2-077': ('Pidgeotto', 'Peck Bugs', 'CC', 30,
               "If your opponent's Active Pokémon is a [G] Pokémon, this attack does 40 more damage.", 'peck_bugs'),
    'c2-006': ('Shuckle', 'Double Whip', 'G', 30,
               'Flip 2 coins. This attack does 30 damage for each heads.', 'two_coins_30_each'),
    'c2-011': ('Volcarona', 'Heat Wave', 'CC', 30,
               "Your opponent's Active Pokémon is now Burned.", 'fire_fang_incineroar'),
    'c2-021': ('Mega Starmie ex', 'Galaxy Knuckle', 'WWW', 150,
               'This Pokémon also does 20 damage to itself.', 'recoil_20'),
    'c2-023': ('Wailmer', 'Hold Still', 'CC', None,
               'Heal 30 damage from this Pokémon.', 'heal_self_30'),
    'c2-025': ('Piplup ex', 'Bratty Bubble', 'W', 40,
               'Take a [W] Energy from your Energy Zone and attach it to 1 of your Benched Pokémon.', 'zone_water_one_bench'),
    'c2-034': ('Tynamo', 'Thunder Wave', 'L', 10,
               "Flip a coin. If heads, your opponent's Active Pokémon is now Paralyzed.", 'coin_paralyze'),
    'c2-036': ('Mega Eelektross ex', 'Thunderstrike Cannon', 'LLL', 120,
               'If this Pokémon has at least 2 extra [L] Energy attached, this attack does 80 more damage.', 'exciting_voltage'),
    'c2-044': ('Sigilyph', 'Powerjack', 'C', 10,
               "If your opponent's Active Pokémon has an Ability, this attack does 40 more damage.", 'opponent_ability_plus_40'),
    'c2-053': ('Barboach', 'Slight Intrusion', 'F', 30,
               'This Pokémon also does 10 damage to itself.', 'recoil_10'),
    'c2-054': ('Whiscash', 'Fight Back', 'FF', 40,
               'If this Pokémon has damage on it, this attack does 60 more damage.', 'scar_charged_smash'),
    'c2-063': ('Liepard', 'Spike Draw', 'D', 30,
               'Draw a card.', 'draw_1'),
    'c2-067': ('Skrelp', 'Spit Poison', 'D', None,
               "Your opponent's Active Pokémon is now Poisoned.", 'severe_gas'),
    'c2-068': ('Dragalge', 'Smokescreen', 'D', 40,
               "During your opponent's next turn, if the Defending Pokémon tries to use an attack, your opponent flips a coin. If tails, that attack doesn't happen.", 'mirror_shot'),
    'c2-076': ('Pidgey', 'Quick Attack', 'C', 10,
               'Flip a coin. If heads, this attack does 20 more damage.', 'tail_strike'),
    'c2-079': ('Lugia ex', 'Sea Guardian’s Storm', 'CCCC', 200,
               'Discard all Energy from this Pokémon.', 'discard_all_self_energy'),
    'c2-082': ('Grafaiai', 'Venomous Hit', 'CC', 50,
               "Your opponent's Active Pokémon is now Poisoned.", 'severe_gas'),
}


def _recognize_attack(r: dict, raw_attack: dict):
    name = raw_attack.get('name')
    damage = raw_attack.get('damage')
    effect = raw_attack.get('effect')
    if name is None:
        return None
    cost = parse_cost(raw_attack.get('cost'))
    spec = _C2_ATTACKS.get(r.get('id'))
    if spec and name == spec[1]:
        if ((r['name'], name, raw_attack.get('cost'), damage) != spec[:4]
                or not _same_text(effect, spec[4])):
            raise UnsupportedEffect(f'{name}: dados da expansão C2 divergentes')
        return Attack(name, cost, damage or 0, spec[5])
    if (r['name'] == 'Rampardos' and name == 'Head Smash' and cost == ('fighting',) and damage == 130
            and _same_text(effect, "If your opponent's Pokémon is Knocked Out by damage from this attack, this Pokémon also does 50 damage to itself.")):
        return Attack(name, cost, damage, 'head_smash_recoil')
    if (r['name'] == 'Squirtle' and name == 'Bubble' and cost == ('water',) and damage == 10
            and _same_text(effect, "Flip a coin. If heads, your opponent's Active Pokémon is now Paralyzed.")):
        return Attack(name, cost, damage, 'coin_paralyze')
    if (r['name'] == 'Galarian Obstagoon' and name == 'Merciless Strike' and cost == ('darkness',)*2
            and damage == 70 and _same_text(effect, "If your opponent's Active Pokémon has damage on it, this attack does 50 more damage.")):
        return Attack(name, cost, damage, 'merciless_strike')
    if (r['name'] == 'Mega Mewtwo Y ex' and name == 'Psychic Blaster'
            and cost == ('psychic', 'psychic') and damage == 60 and _same_text(effect,
            'Flip a coin for each [P] Energy attached to this Pokémon. This attack does 60 damage for each heads.')):
        return Attack(name, cost, damage, 'psychic_blaster')
    if (name == 'Puppy Pile' and cost == ('colorless', 'colorless') and damage == 20
            and _same_text(effect, 'Reveal all of your Pokémon in play and in your hand that have the Puppy Pile attack, and this attack does 20 damage for each Pokémon you revealed in this way.')):
        return Attack(name, cost, damage, 'puppy_pile')
    if (r['name'] == 'Incineroar ex' and name == 'Fire Fang' and cost == ('fire',)
            and damage == 30 and _same_text(effect, "Your opponent's Active Pokémon is now Burned.")):
        return Attack(name, cost, damage, 'fire_fang_incineroar')
    if (r['name'] == 'Incineroar ex' and name == 'Scar-Charged Smash'
            and cost == ('fire', 'fire', 'colorless') and damage == 80
            and _same_text(effect, 'If this Pokémon has damage on it, this attack does 60 more damage.')):
        return Attack(name, cost, damage, 'scar_charged_smash')
    if (r['name'] == 'Silvally' and name == 'Brave Buddies' and cost == ('colorless', 'colorless')
            and damage == 50 and _same_text(effect,
            'If you played a Supporter card from your hand during this turn, this attack does 50 more damage.')):
        return Attack(name, cost, damage, 'brave_buddies')
    if (r['name'] == 'Silvally' and name == 'Gold Breaker' and cost == ('colorless',)*3
            and damage == 60 and _same_text(effect,
            "If your opponent's Active Pokémon is a Pokémon ex, this attack does 90 more damage.")):
        return Attack(name, cost, damage, 'gold_breaker')
    if (r['name'] == 'Morpeko' and name == 'Energizer Wheel' and cost == ('darkness', 'darkness')
            and damage == 50 and _same_text(effect,
                'Move 2 [D] Energy from this Pokémon to 1 of your Benched Pokémon.')):
        return Attack(name, cost, damage, 'energizer_wheel')
    if (r['name'] == 'Jigglypuff' and name == 'Soothing Lullaby' and cost == ('psychic', 'psychic')
            and damage == 30 and _same_text(effect,
            "Your opponent's Active Pokémon is now Asleep. Your opponent flips 2 coins for this Special Condition, and if either of them is tails, that Pokémon is still Asleep.")):
        return Attack(name, cost, damage, 'soothing_lullaby')
    if (r['name'] == 'Oricorio' and name == 'Supernatural Feather' and cost == ('psychic',)
            and damage == 50 and _same_text(effect,
            "Discard a card from your hand. If you can't, this attack does nothing.")):
        return Attack(name, cost, damage, 'supernatural_feather')
    if (r['name'] == 'Sawk' and name == 'Brick Break' and cost == ('fighting',) and damage == 30
            and _same_text(effect, "This attack's damage isn't affected by any effects on your opponent's Active Pokémon.")):
        return Attack(name, cost, damage, 'brick_break')
    if (r['name'] == 'Wynaut' and name == 'Stompy Jammer' and cost == () and damage == 10
            and _same_text(effect, "During your opponent's next turn, attacks used by the Defending Pokémon cost 1 [C] more.")):
        return Attack(name, cost, damage, 'stompy_jammer')
    if (r['name'] == 'Gastly' and name == 'Severe Gas' and cost == ('darkness',)
            and damage in (None,0) and _same_text(effect, "Your opponent's Active Pokémon is now Poisoned.")):
        return Attack(name, cost, 0, 'severe_gas')
    if (r['name'] == 'Budew' and name == 'Prickly Powder' and not cost and damage == 10
            and _same_text(effect, 'The Defending Pokémon loses all Abilities. This effect lasts until the Defending Pokémon leaves the Active Spot.')):
        return Attack(name, cost, damage, 'prickly_powder')
    if (r['name'] == 'Crabominable ex' and name == 'Insatiable Striking' and cost == ('water',)
            and damage == 40 and _same_text(effect, "During your next turn, this Pokémon's Insatiable Striking attack does +40 damage.")):
        return Attack(name, cost, damage, 'insatiable_striking')
    if (r['name'] == 'Gardevoir' and name == 'Psy Turbo' and cost == ('psychic', 'psychic')
            and damage == 60 and _same_text(effect,
             'Take 2 [P] Energy from your Energy Zone and attach it to 1 of your Benched [P] Pokémon.')):
        return Attack(name, cost, damage, 'psy_turbo_one_psychic')
    if (r['name'] == 'Pikachu ex' and name == 'Thunderbolt' and cost == ('lightning',)*3
            and damage == 150 and _same_text(effect, 'Discard all Energy from this Pokémon.')):
        return Attack(name, cost, damage, 'discard_all_self_energy')
    if (r['name'] == 'Electabuzz' and name == 'Charge' and cost == ('lightning',)
            and damage in (None, 0) and _same_text(effect,
             'Take a [L] Energy from your Energy Zone and attach it to this Pokémon.')):
        return Attack(name, cost, 0, 'zone_lightning_to_self')
    if (r['name'] == 'Electivire' and name == 'Exciting Voltage'
            and cost == ('lightning', 'lightning') and damage == 40 and _same_text(effect,
             'If this Pokémon has at least 2 extra [L] Energy attached, this attack does 80 more damage.')):
        return Attack(name, cost, damage, 'exciting_voltage')
    if (r['name'] == 'Mimikyu' and name == 'Dress Up' and cost == ('psychic',) and damage == 20
            and _same_text(effect, 'If this Pokémon has a Pokémon Tool attached, this attack does 30 more damage.')):
        return Attack(name, cost, damage, 'enhanced_blade')
    if (r['name'] == 'Whiscash' and name == 'Power Press' and cost == ('fighting',) and damage == 40
            and _same_text(effect, 'If this Pokémon has at least 3 extra [F] Energy attached, this attack does 60 more damage.')):
        return Attack(name, cost, damage, 'power_press_fighting')
    if (r['name'] == 'Wigglytuff' and name == 'Do the Wave' and cost == ('psychic', 'psychic') and damage in (None, 0, 30)
            and _same_text(effect, 'This attack does 30 damage for each of your Benched Pokémon.')):
        return Attack(name, cost, 0, 'bench_plus_30')
    if (r['name'] == 'Exeggcute' and name == 'Nap' and cost == ('colorless',) and damage in (None, 0)
            and _same_text(effect, 'Heal 20 damage from this Pokémon.')):
        return Attack(name, cost, 0, 'sunny_wind')
    if (r['name'] == 'Eevee' and name == 'Signs of Evolution' and cost == ('colorless',) and damage in (None, 0)
            and _same_text(effect, 'Put a random card that evolves from Eevee from your deck into your hand.')):
        return Attack(name, cost, 0, 'search_eevee_evolution')
    if (r['name'] == 'Vespiquen' and name == 'Honey Rush' and cost == ('grass', 'grass') and damage in (None, 0, 50)
            and _same_text(effect, 'Reveal all of the Sweet Honey in your hand, and this attack does 50 damage for each card you revealed in this way.')):
        return Attack(name, cost, 0, 'honey_rush')
    if (r['name'] == 'Type: Null' and name == 'Quick Blow' and cost == ('colorless',)
            and damage == 20 and _same_text(effect,'Flip a coin. If heads, this attack does 20 more damage.')):
        return Attack(name, cost, damage, 'tail_strike')
    if (r['name'] == 'Fuecoco ex' and name == 'Feisty Flames' and cost == ('fire', 'colorless')
            and damage == 50 and _same_text(effect, 'If this Pokémon has damage on it, this attack does 70 more damage.')):
        return Attack(name, cost, damage, 'feisty_flames')
    if (r['name'] == 'Absol' and name == 'Enhanced Blade' and cost == ('darkness',)
            and damage == 20 and _same_text(effect, 'If this Pokémon has a Pokémon Tool attached, this attack does 30 more damage.')):
        return Attack(name, cost, damage, 'enhanced_blade')
    if (r['name'] == 'Dratini' and name == 'Tail Strike' and cost == ('colorless',)
            and damage == 10 and _same_text(effect,
            'Flip a coin. If heads, this attack does 20 more damage.')):
        return Attack(name, cost, damage, 'tail_strike')
    if (r['name'] == 'Gouging Fire' and name == 'Scorching Interruption'
            and cost == ('fire', 'lightning', 'colorless') and damage == 100
            and _same_text(effect, "Discard 2 Energy from this Pokémon. During your opponent's next turn, this Pokémon takes −30 damage from attacks.")):
        return Attack(name, cost, damage, 'scorching_interruption')
    if (r['name'] == 'Mega Rayquaza ex' and name == 'Mega Burst'
            and cost == ('fire', 'lightning') and damage == 50
            and _same_text(effect, 'Discard all [R] and [L] Energy from this Pokémon, and this attack does 50 damage for each Energy you discarded in this way.')):
        return Attack(name, cost, damage, 'mega_burst')
    if (r['name'] == 'Exeggcute' and name == 'Growth Spurt' and cost == ('colorless',)
            and damage in (None,0) and _same_text(effect,
            'Take a [G] Energy from your Energy Zone and attach it to this Pokémon.')):
        return Attack(name, cost, 0, 'growth_spurt')
    if (r['name'] == 'Alolan Exeggutor ex' and name == 'Long-Neck Hammering'
            and cost == ('grass','grass','grass') and damage == 100 and _same_text(effect,
            "1 of your opponent's Benched Pokémon is chosen at random. This attack also does 50 damage to it.")):
        return Attack(name, cost, damage, 'long_neck_hammering')
    if (r['name'] == 'Ivysaur' and name == 'Synthesis' and cost == ('grass',)
            and damage in (None,0) and _same_text(effect,
            'Take 2 [G] Energy from your Energy Zone and attach it to this Pokémon.')):
        return Attack(name, cost, 0, 'synthesis')
    if (r['name'] == 'Mega Venusaur ex' and name == 'Critical Bloom'
            and cost == ('grass','grass','colorless','colorless') and damage == 120 and _same_text(effect,
            "Your opponent's Active Pokémon is now Poisoned and Asleep.")):
        return Attack(name, cost, damage, 'poison_and_sleep')
    if (r['name'] == 'Riolu' and name == 'Fighting Fist' and cost == ('fighting',) and damage == 10
            and _same_text(effect, "If your opponent's Active Pokémon is a Pokémon ex, this attack does 30 more damage.")):
        return Attack(name, cost, damage, 'against_ex_plus_30')
    if (r['name'] == 'Mega Lucario ex' and name == 'Fighting Pulse' and cost == ('fighting','fighting')
            and damage == 90 and _same_text(effect, 'If this Pokémon has at least 1 extra [F] Energy attached, this attack does 50 more damage.')):
        return Attack(name, cost, damage, 'extra_fighting_plus_50')
    if (r['name'] == 'Hitmonlee' and name == 'Stretch Kick' and cost == ('fighting',)
            and damage in (None,0) and _same_text(effect, "This attack does 30 damage to 1 of your opponent's Benched Pokémon.")):
        return Attack(name, cost, 0, 'bench_only_30')
    if (r['name'] == 'Bonsly' and name == 'Teary Attack' and not cost and damage == 10
            and _same_text(effect, "During your opponent's next turn, attacks used by the Defending Pokémon do −30 damage.")):
        return Attack(name, cost, damage, 'teary_attack')
    if (r['name'] == 'Rockruff' and name == 'Signs of Evolution' and cost == ('fighting',)
            and damage in (None,0) and _same_text(effect, 'Put a random card that evolves from Rockruff from your deck into your hand.')):
        return Attack(name, cost, 0, 'search_rockruff_evolution')
    if ((r['name'], name, cost, damage) in (
            ('Mega Greninja ex', 'Splash of Darkness', ('water', 'water'), 100),
            ('Druddigon', 'Clutch', ('colorless', 'colorless'), 40)) and _same_text(effect,
            "During your opponent's next turn, the Defending Pokémon can't retreat.")):
        return Attack(name, cost, damage, 'lock_retreat')
    rabbit = {'Scorbunny': (('colorless',),20), 'Buneary': (('colorless',),20),
              'Lopunny': (('colorless',),40), 'Azumarill': (('psychic','colorless'),60)}
    if (name == 'Rabbit Jumping' and rabbit.get(r['name']) == (cost, damage)
            and _same_text(effect, f'Flip 2 coins. This attack does {damage} damage for each heads.')):
        return Attack(name, cost, damage, 'rabbit_jumping')
    if (r['name'] == 'Butterfree' and name == 'Sunny Wind' and cost == ('grass',)
            and damage == 60 and _same_text(effect, 'Heal 20 damage from this Pokémon.')):
        return Attack(name, cost, damage, 'sunny_wind')
    if (r['name'] == 'Cosmog' and name == 'Teleport' and cost == ('colorless',)
            and damage in (None, 0) and _same_text(effect,
            'Switch this Pokémon with 1 of your Benched Pokémon.')):
        return Attack(name, cost, 0, 'teleport')
    if (r['name'] == 'Gible' and name == 'Take Down' and cost == ('colorless',)
            and damage == 30 and _same_text(effect, 'This Pokémon also does 10 damage to itself.')):
        return Attack(name, cost, damage, 'recoil_10')
    if (r['name'] == 'Dratini' and name == 'Slam' and cost == ('colorless',)
            and damage == 20 and _same_text(effect, 'Flip 2 coins. This attack does 20 damage for each heads.')):
        return Attack(name, cost, damage, 'slam_20_twice')
    if (r['name'] == 'Mega Garchomp ex' and name == 'Falling Edge'
            and cost == ('water', 'fighting', 'colorless') and damage == 190
            and _same_text(effect, 'Discard 2 random Energy from this Pokémon.')):
        return Attack(name, cost, damage, 'falling_edge')
    if (r['name'] == 'Meltan' and name == 'Amass' and cost == ('metal',)
            and damage in (None, 0) and _same_text(effect,
            'Take 1 [M] Energy from your Energy Zone and attach it to this Pokémon.')):
        return Attack(name, cost, 0, 'amass_metal_1')
    if (r['name'] == 'Solgaleo ex' and name == 'Sol Breaker' and cost == ('metal','metal')
            and damage == 120 and _same_text(effect, 'This Pokémon also does 10 damage to itself.')):
        return Attack(name, cost, damage, 'recoil_10')
    if (r['name'] == 'Pupitar' and name == 'Amass' and cost == ('colorless',)
            and damage in (None, 0) and _same_text(effect,
            'Take 2 [F] Energy from your Energy Zone and attach it to this Pokémon.')):
        return Attack(name, cost, 0, 'amass_fighting_2')
    if (r['name'] == 'Paldean Clodsire' and name == 'Earthquake'
            and cost == ('fighting',) * 3 and damage == 130
            and _same_text(effect, 'This attack also does 20 damage to each of your Benched Pokémon.')):
        return Attack(name, cost, damage, 'earthquake')
    if (r['name'] == 'Flygon ex' and name == 'Dragon Pulse'
            and cost == ('grass', 'fighting', 'colorless') and damage == 140
            and _same_text(effect, 'Discard the top card of your deck.')):
        return Attack(name, cost, damage, 'world_wrecker')
    if (r['name'] == 'Koraidon ex' and name == 'World Wrecker'
            and cost == ('fighting',) * 3 and damage == 110
            and _same_text(effect, 'Discard the top card of your deck.')):
        return Attack(name, cost, damage, 'world_wrecker')
    if (r['name'] == 'Mega Tyranitar ex' and name == 'Crushing Rampage'
            and cost == ('darkness','darkness','colorless','colorless') and damage == 180
            and _same_text(effect, 'Discard the top 2 cards of your deck.')):
        return Attack(name, cost, damage, 'crushing_rampage')
    if (r['name'] == 'Mega Skarmory ex' and name == 'Shredding Claw'
            and cost == ('metal','metal','colorless') and damage == 90 and _same_text(effect,
            'Flip a coin until you get tails. This attack does 50 more damage for each heads.')):
        return Attack(name, cost, damage, 'shredding_claw')
    if (r['name'] == 'Minior' and name == 'Cosmic Tackle' and cost == ('colorless',)
            and damage == 10 and _same_text(effect,
            "If your opponent's Active Pokémon has an Ability, this attack does 40 more damage.")):
        return Attack(name, cost, damage, 'opponent_ability_plus_40')
    if (r['name'] == 'Dedenne ex' and name == 'Dede-Circuit' and cost == ('lightning','lightning')
            and damage == 40 and _same_text(effect,
            'This attack does 40 damage for each Pokémon Tool attached to all of your Pokémon.')):
        return Attack(name, cost, damage, 'own_tools_times_40')
    if (r['name'] == 'Indeedee ex' and name == 'Psychic' and cost == ('psychic','psychic')
            and damage == 30 and _same_text(effect,
            "This attack does 30 more damage for each Energy attached to your opponent's Active Pokémon.")):
        return Attack(name, cost, damage, 'opponent_energy_plus_30')
    if (r['name'] == 'Mega Lopunny ex' and name == 'Rapid Smashers'
            and cost == ('fighting','fighting') and damage == 90 and _same_text(effect,
            "Flip 2 coins. This attack does 90 damage for each heads. Your opponent's Active Pokémon is now Confused.")):
        return Attack(name, cost, damage, 'rapid_smashers')
    if (r['name'] == 'Combee' and name == 'Reckless Charge' and cost == ('grass',)
            and damage == 30 and _same_text(effect, 'This Pokémon also does 10 damage to itself.')):
        return Attack(name, cost, damage, 'recoil_10')
    if (r['name'] == 'Vespiquen ex' and name == 'Chase Order' and cost == ('grass', 'grass')
            and damage == 70 and _same_text(effect,
            'You may discard 1 of your Benched Basic [G] Pokémon. If you do, this attack does 70 more damage.')):
        return Attack(name, cost, damage, 'chase_order')
    if (r['name'] == 'Shuckle ex' and name == 'Triple Slap' and cost == ('grass',)
            and damage == 20 and _same_text(effect,
            'Flip 3 coins. This attack does 20 damage for each heads.')):
        return Attack(name, cost, damage, 'three_coins_20_each')
    if (r['name'] == 'Teal Mask Ogerpon ex' and name == 'Energized Leaves' and cost == ('grass', 'grass')
            and damage == 60 and _same_text(effect,
            'If the amount of Energy attached to both Active Pokémon is 5 or more, this attack does 60 more damage.')):
        return Attack(name, cost, damage, 'both_active_energy_5')
    if (r['name'] == 'Helioptile' and name == 'Thunder Shock' and cost == ('lightning',)
            and damage == 10 and _same_text(effect,
            "Flip a coin. If heads, your opponent's Active Pokémon is now Paralyzed.")):
        return Attack(name, cost, damage, 'coin_paralyze')
    if (r['name'] == 'Heliolisk' and name == 'Electrispark' and cost == ('lightning',)
            and damage == 40 and _same_text(effect,
            "This attack also does 10 damage to each of your opponent's Benched Pokémon.")):
        return Attack(name, cost, damage, 'snipe_all_bench_10')
    if (r['name'] == 'Mega Manectric ex' and name == 'Lightning Accelerator'
            and cost == ('lightning', 'lightning') and damage == 80 and _same_text(effect,
            'This attack does 30 more damage for each point you have gotten.')):
        return Attack(name, cost, damage, 'own_point_bonus_30')
    if ((r['name'], name, cost) in (
            ('Pichu', 'Crackly Toss', ()), ('Mantyke', 'Splashy Toss', ()),
            ('Magby', 'Toasty Toss', ()))
            and damage in (None, 0)):
        symbol, handler = {'Crackly Toss': ('L', 'crackly_toss'),
                           'Splashy Toss': ('W', 'splashy_toss'),
                           'Toasty Toss': ('R', 'toasty_toss')}[name]
        if _same_text(effect, f'Take a [{symbol}] Energy from your Energy Zone and attach it to 1 of your Benched Basic Pokémon.'):
            return Attack(name, cost, 0, handler)
    if (r['name'] == 'Dragonair' and cost == ('colorless',)
            and _same_text(name, "Sky's Blessing") and damage in (None, 0)
            and _same_text(effect, 'Take a [W] and a [L] Energy from your Energy Zone and attach them to this Pokémon.')):
        return Attack(name, cost, 0, 'skys_blessing')
    if name == 'Draco Meteor' and damage in (None, 0):
        variations = {
            'Noivern': (('psychic', 'darkness', 'darkness'), 3, 60, 'noivern_draco_meteor'),
            'Rayquaza ex': (('colorless',) * 4, 4, 40, 'rayquaza_draco_meteor'),
        }
        expected = variations.get(r['name'])
        if expected:
            energy, rolls, unit, handler = expected
            if cost == energy and _same_text(effect, f"1 of your opponent's Pokémon is chosen at random {rolls} times. For each time a Pokémon was chosen, do {unit} damage to it."):
                return Attack(name, cost, 0, handler)
    if (r['name'] == 'Haxorus' and name == 'Frenzied Blade' and damage == 50
            and cost == ('fighting', 'metal', 'colorless') and _same_text(effect,
                "This attack does 20 more damage for each Benched Pokémon (both yours and your opponent's).")):
        return Attack(name, cost, damage, 'frenzied_blade')
    if (r['name'] == 'Dragonite' and name == 'Draco Meteor' and damage in (None, 0)
            and cost == ('water', 'lightning', 'colorless', 'colorless')
            and _same_text(effect, "1 of your opponent's Pokémon is chosen at random 4 times. For each time a Pokémon was chosen, do 50 damage to it.")):
        return Attack(name, cost, 0, 'draco_meteor')
    if (r['name'] == 'Mega Dragonite ex' and name == 'Draconic Meteor' and damage in (None, 0)
            and cost == ('water', 'lightning', 'colorless', 'colorless', 'colorless')
            and _same_text(effect, "1 of your opponent's Pokémon is chosen at random. Do 250 damage to it.")):
        return Attack(name, cost, 0, 'draconic_meteor')
    if (r['name'] == 'Carbink' and name == 'Glittering Gift' and cost == ('psychic',)
            and damage in (None, 0) and _same_text(effect,
            'Choose 2 of your Benched Pokémon. For each of those Pokémon, take a [P] Energy from your Energy Zone and attach it to that Pokémon.')):
        return Attack(name, cost, 0, 'zone_psychic_to_two_bench')
    if (r['name'] == 'Mega Gardevoir ex' and name == 'Fantasia Force'
            and cost == ('psychic', 'psychic') and damage == 110
            and _same_text(effect, 'Take 3 [P] Energy from your Energy Zone and attach it to your [P] Pokémon in any way you like.')):
        return Attack(name, cost, damage, 'fantasia_force')
    if ((r['name'], name, damage) in (('Ralts', 'Confuse Ray', None), ('Ralts', 'Confuse Ray', 0),
                                      ('Kirlia', 'Psybeam', 20)) and cost == ('psychic',)
            and _same_text(effect, "Your opponent's Active Pokémon is now Confused.")):
        return Attack(name, cost, damage or 0, 'confuse_active')
    if (r['name'] == 'Mega Diancie ex' and name == 'Brilliant Storm' and cost == ('colorless',) * 3
            and damage == 40 and _same_text(effect,
            'This attack does 20 more damage for each [P] Energy attached to all of your Pokémon.')):
        return Attack(name, cost, damage, 'psychic_board_plus_20')
    if (r['name'] == 'Flutter Mane' and name == 'Hexing Flight' and cost == ('psychic', 'colorless')
            and damage == 90 and _same_text(effect,
            "If this Pokémon didn't move from the Bench to the Active Spot this turn, this attack does nothing.")):
        return Attack(name, cost, damage, 'hexing_flight')
    if (r['name'] == 'Mew ex' and name == 'Secret Guidance' and cost == ('psychic',)
            and damage in (None, 0) and _same_text(effect,
            'Flip 3 coins. Take an amount of [P] Energy from your Energy Zone equal to the number of heads and attach it to your Benched [P] Pokémon in any way you like.')):
        return Attack(name, cost, 0, 'secret_guidance')
    if (r['name'] == 'Giratina ex' and name == 'Dragon Impact' and damage == 140
            and cost == ('grass', 'psychic', 'colorless')
            and _same_text(effect, 'Discard 2 random Energy from this Pokémon.')):
        return Attack(name, cost, damage, 'discard_2_self_random')
    if (r['name'] == 'Drampa' and name == 'Power Blast' and damage == 70
            and cost == ('colorless',) * 2
            and _same_text(effect, 'Discard a random Energy from this Pokémon.')):
        return Attack(name, cost, damage, 'discard_1_self_random')
    if (r['name'] == 'Giratina ex' and name == 'Chaotic Impact' and damage == 130
            and cost == ('psychic', 'psychic', 'psychic', 'colorless')
            and _same_text(effect, 'This Pokémon also does 20 damage to itself.')):
        return Attack(name, cost, damage, 'recoil_20')
    if (r['name'] == 'Grovyle'  and name == 'Slicing Snipe' and cost == ('grass','grass')
            and damage in (None, 0) and _same_text(effect,
            "This attack does 50 damage to 1 of your opponent's Benched Pokémon.")):
        return Attack(name, cost, 0, 'bench_only_50')
    if (r['name'] == 'Mega Sceptile ex' and name == 'Terminating Tail' and cost == ('grass','grass')
            and damage == 130 and _same_text(effect,
            "Discard a [G] Energy from this Pokémon. Your opponent's Active Pokémon is now Poisoned.")):
        return Attack(name, cost, damage, 'discard_grass_1_poison')
    if ((r['name'], name, cost) in (
            ('Pheromosa', 'Jump Blues', ('grass',)),
            ('Hitmontop', 'Piercing Spin', ('fighting',)))
            and damage == 20 and _same_text(effect,
            "This attack also does 20 damage to 1 of your opponent's Benched Pokémon.")):
        return Attack(name, cost, damage, 'snipe_20_bench')
    if (r['name'] == 'Furfrou' and name == 'Continuous Steps' and cost == ('colorless',)
            and damage == 30 and _same_text(effect,
                'Flip a coin until you get tails. This attack does 30 damage for each heads.')):
        return Attack(name, cost, damage, 'continuous_steps')
    if (r['name'] == 'Furfrou' and name == 'Double Headbutt' and cost == ('colorless',)
            and damage == 30 and _same_text(effect,
            'Flip 2 coins. This attack does 30 damage for each heads.')):
        return Attack(name, cost, damage, 'two_coins_30_each')
    if (r['name'] == 'Frigibax' and name == 'Stiffen' and cost == ('water',)
            and damage in (None, 0) and _same_text(effect,
            "During your opponent's next turn, this Pokémon takes −20 damage from attacks.")):
        return Attack(name, cost, 0, 'stiffen')
    if (r['name'] == 'Gastly' and name == 'Astonish' and cost == ('colorless',)
            and damage in (None, 0) and _same_text(effect,
            'Flip a coin. If heads, your opponent reveals a random card from their hand and shuffles it into their deck.')):
        return Attack(name, cost, 0, 'astonish_shuffle')
    if (r['name'] == 'Swablu' and name == 'Find a Friend' and cost == ('colorless',)
            and damage in (None, 0) and _same_text(effect,
            'Put a random Pokémon from your deck into your hand.')):
        return Attack(name, cost, 0, 'find_friend_any')
    if (r['name'] == 'Combee' and name == 'Call for Family' and cost == ('colorless',)
            and damage in (None, 0) and _same_text(effect,
            'Put 1 random Basic Pokémon from your deck onto your Bench.')):
        return Attack(name, cost, 0, 'call_family_basic')
    if (r['name'] == 'Pidgey' and name == 'Find a Friend' and cost == ('colorless',)
            and damage in (None, 0) and _same_text(effect,
            'Put 1 random [C] Pokémon from your deck into your hand.')):
        return Attack(name, cost, 0, 'search_colorless_1')
    if ((r['name'], name, cost) in (('Absol', 'Leap Over', ('darkness',)),
                                            ('Heatmor', 'Tongue Whip', ('fire',)))
            and damage in (None, 0) and _same_text(effect,
            "This attack does 30 damage to 1 of your opponent's Benched Pokémon.")):
        return Attack(name, cost, 0, 'bench_only_30')
    if (r['name'] == 'Tadbulb' and name == 'Charge' and cost == ('colorless',)
            and damage in (None, 0) and _same_text(effect,
            'Take a [L] Energy from your Energy Zone and attach it to this Pokémon.')):
        return Attack(name, cost, 0, 'zone_lightning_to_self')
    if (r['name'] == 'Mega Sableye ex' and name == 'Cursed Jewel' and damage == 80
            and cost == ('darkness', 'colorless') and _same_text(effect,
            "During your opponent's next turn, if this Pokémon is damaged by an attack, do 40 damage to the Attacking Pokémon.")):
        return Attack(name, cost, damage, 'cursed_jewel')
    if (((r['name'] == 'Eevee' and name == 'Collect') or
         (r['name'] == 'Meowth' and _same_text(name, "Feelin' Fine"))) and cost == ('colorless',)
            and damage in (None, 0) and _same_text(effect, 'Draw a card.')):
        return Attack(name, cost, 0, 'draw_1')
    if (r['name'] == 'Manaphy' and name == 'Oceanic Gift' and cost == ('water',)
            and damage in (None, 0) and _same_text(effect,
            'Choose 2 of your Benched Pokémon. For each of those Pokémon, take a [W] Energy from your Energy Zone and attach it to that Pokémon.')):
        return Attack(name, cost, 0, 'zone_water_to_two_bench')
    if (r['name'] == 'Swablu' and name == 'Sing' and cost == ('colorless',)
            and damage in (None, 0) and _same_text(effect, "Your opponent's Active Pokémon is now Asleep.")):
        return Attack(name, cost, 0, 'sleep_active')
    if (r['name'] == 'Chien-Pao ex' and name == 'Diving Icicles'
        and damage is None and cost == ('water', 'water', 'water')
        and _same_text(effect, "Discard all [W] Energy from this Pokémon. This attack does 130 damage to 1 of your opponent's Pokémon.")):
        return Attack(name, cost, 0, 'water_snipe_130_discard')
    if (r['id'] == 'c1-037' and r['name'] == 'Lapras' and name == 'Ice Blade'
        and damage is None and cost == ('water',)
        and _same_text(effect, "This attack does 20 damage to 1 of your opponent's Pokémon.")):
        return Attack(name, cost, 20, 'ice_blade')
    if type(damage) is not int or damage < 0:
        raise UnsupportedEffect(f'{r["name"]} / {name}: dano dinâmico ou desconhecido')
    if not effect:
        return Attack(name, cost, damage)
    if _same_text(effect, "Your opponent's Active Pokémon is now Asleep."):
        return Attack(name,cost,damage,'sleep_active')
    if _same_text(effect, 'Heal 30 damage from this Pokémon.'):
        return Attack(name, cost, damage, 'heal_self_30')
    if _same_text(effect, 'Flip a coin. If heads, this attack does 30 more damage.'):
        return Attack(name, cost, damage, 'coin_bonus_30')
    if (r['name'] == 'Mega Blaziken ex' and name == 'Mega Burning' and damage == 120
            and cost == ('fire', 'fire') and _same_text(effect,
            "Discard a [R] Energy from this Pokémon. Your opponent's Active Pokémon is now Burned.")):
        return Attack(name, cost, damage, 'discard_fire_1_burn')
    if (r['name'] == 'Mega Mewtwo X ex' and name == 'Dual Impact' and damage == 100
            and cost == ('psychic', 'psychic', 'colorless') and _same_text(effect,
            'If a Stadium is in play, this attack does 40 more damage.')):
        return Attack(name, cost, damage, 'stadium_plus_40')
    if (r['name'] == 'Castform Sunny Form' and name == 'Sunny Scorching' and damage == 30
            and cost == ('fire',) and _same_text(effect,
            "If a Stadium is in play, your opponent's Active Pokémon is now Burned.")):
        return Attack(name, cost, damage, 'burn_if_stadium')
    if (r['name'] == 'Suicune ex' and name == 'Crystal Waltz'
        and damage == 20 and cost == ('water','water')
        and _same_text(effect, "This attack does 20 damage for each Benched Pokémon (both yours and your opponent's).")):
        return Attack(name, cost, damage, 'both_benches_times_20')
    if (r['id'] == 'c1-035' and r['name'] == 'Cloyster' and name == 'Blizzard'
        and cost == ('water', 'water', 'colorless') and damage == 60
        and _same_text(effect, "This attack also does 20 damage to each of your opponent's Benched Pokémon.")):
        return Attack(name, cost, damage, 'snipe_all_bench_20')
    if (r['name'] == 'Entei ex' and name == 'Blazing Beatdown'
        and damage == 60 and cost == ('fire','fire')
        and _is_one_of(effect,
            'If this Pokémon has at least 2 extra [R] Energy attached, this attack does 60 more damage.',
            'If this Pokémon has at least 2 extra Fire Energy attached, this attack does 60 more damage.')):
        return Attack(name, cost, damage, 'fire_extra_2_plus_60')
    if (r['name'] == 'Charizard ex' and name == 'Crimson Storm'
        and damage == 200 and cost == ('fire', 'fire', 'colorless', 'colorless')
        and _same_text(effect, 'Discard 2 [R] Energy from this Pokémon.')):
        return Attack(name, cost, damage, 'discard_self_fire_2')
    if (r['name'] == 'Charmander' and name == 'Ember'
        and ((damage == 50 and cost == ('fire', 'colorless'))
             or (r['id'] == 'a1-033' and damage == 30 and cost == ('fire',)))
        and _same_text(effect, 'Discard a [R] Energy from this Pokémon.')):
        return Attack(name, cost, damage, 'discard_self_fire_1')
    if (r['name'] == 'Mega Charizard Y ex' and name == 'Crimson Dive'
        and damage == 250 and cost == ('fire','fire','fire','colorless')
        and _same_text(effect, 'This Pokémon also does 50 damage to itself.')):
        return Attack(name, cost, damage, 'recoil_50')
    if (r['id'] == 'b3-054' and r['name'] == 'Magnezone ex' and name == 'Storm Blade'
        and damage == 130 and cost == ('lightning', 'lightning', 'lightning')
        and _same_text(effect, 'Discard a [L] Energy from this Pokémon.')):
        return Attack(name, cost, damage, 'discard_self_lightning_1')
    if (r['name'] == 'Magnezone' and name == 'Mirror Shot' and damage == 90
        and cost == ('lightning','colorless','colorless')
        and _same_text(effect, "During your opponent's next turn, if the Defending Pokémon tries to use an attack, your opponent flips a coin. If tails, that attack doesn't happen.")):
        return Attack(name,cost,damage,'mirror_shot')
    if (r['name'] == 'Miraidon ex' and name == 'Hadron Ray' and damage == 20
        and cost == ('colorless','colorless','colorless')
        and _same_text(effect, 'This attack does 20 more damage for each [L] Energy attached to this Pokémon.')):
        return Attack(name,cost,damage,'lightning_each_plus_20')
    if (r['name'] == 'Hydreigon' and name == 'Hyper Ray' and damage == 130
        and cost == ('darkness','darkness','darkness')
        and _same_text(effect, 'Discard all Energy from this Pokémon.')):
        return Attack(name,cost,damage,'discard_all_self_energy')
    if (r['name'] == 'Zeraora' and name == 'Thunderbolt' and damage == 90
            and cost == ('lightning', 'lightning')
            and _same_text(effect, 'Discard all Energy from this Pokémon.')):
        return Attack(name, cost, damage, 'discard_all_self_energy')
    if (r['name'] == 'Pikachu ex' and name == 'Thundertail' and damage == 130
            and cost == ('lightning', 'lightning', 'colorless')
            and _same_text(effect, 'Discard 2 [L] Energy from this Pokémon.')):
        return Attack(name, cost, damage, 'discard_2_lightning')
    if (r['name'] == 'Raikou ex' and name == 'Voltaic Bullet' and damage == 60
            and cost == ('lightning', 'lightning') and _same_text(effect,
            "This attack also does 10 damage to 1 of your opponent's Benched Pokémon.")):
        return Attack(name, cost, damage, 'snipe_10_bench')
    if (r['name'] == 'Bellibolt ex' and name == 'High-Voltage Cannon' and damage == 70
            and cost == ('lightning', 'lightning') and _same_text(effect,
            'If you have 4 or more [L] Energy in play, this attack does 70 more damage.')):
        return Attack(name, cost, damage, 'lightning_board_4_plus_70')
    if (r['name'] == 'Gengar' and name == 'Twilight Poison' and damage == 50
            and cost == ('darkness',) and _same_text(effect,
            "Your opponent's Active Pokémon is now Poisoned and Asleep.")):
        return Attack(name, cost, damage, 'poison_and_sleep')
    if (r['name'] == 'Mega Gengar ex' and name == 'Labyrinth of Shadows' and damage == 120
            and cost == ('darkness', 'darkness', 'darkness', 'colorless') and _same_text(effect,
            "During your opponent's next turn, they can't play any Trainer cards from their hand.")):
        return Attack(name, cost, damage, 'trainer_lock_next_turn')
    if (r['name'] == 'Pidgeot' and name == 'Clean Hit' and damage == 40
            and cost == ('colorless',) and _same_text(effect,
            "If your opponent's Active Pokémon is an Evolution Pokémon, this attack does 80 more damage.")):
        return Attack(name, cost, damage, 'evolution_plus_80')
    if (r['name'] == 'Umbreon' and name == 'Moonlit Raid' and damage == 30
        and cost == ('darkness',)
        and _same_text(effect, "If your opponent's Active Pokémon is a Basic Pokémon, this attack does 50 more damage.")):
        return Attack(name,cost,damage,'basic_plus_50')
    if (r['name'] in ('Espeon','Igglybuff')
        and name in ('Hypnoblast','Sleepy Lullaby')
        and _same_text(effect, "Your opponent's Active Pokémon is now Asleep.")):
        return Attack(name,cost,damage,'sleep_active')
    if (r['name'] == 'Mega Altaria ex' and name == 'Mega Harmony'
        and damage == 40 and cost == ('psychic','psychic')
        and _same_text(effect, 'This attack does 30 more damage for each of your Benched Pokémon.')):
        return Attack(name, cost, damage, 'bench_plus_30')
    if r['name'] == 'Hoopa ex':
        if (name == 'Shadow Bullet' and damage == 30 and cost == ('darkness',)
            and _same_text(effect, "This attack also does 20 damage to 1 of your opponent's Benched Pokémon.")):
            return Attack(name, cost, damage, 'snipe_20_bench')
        if (name == 'Dynamite Punch' and damage == 100 and cost == ('darkness','darkness','colorless')
            and _same_text(effect, 'This Pokémon also does 20 damage to itself.')):
            return Attack(name, cost, damage, 'recoil_20')
    if (r['name'] == 'Mega Absol ex' and name == 'Darkness Claw'
        and damage == 80 and cost == ('darkness','darkness')
        and _same_text(effect, 'Your opponent reveals their hand. Choose a Supporter card you find there and discard it.')):
        return Attack(name, cost, damage, 'discard_opponent_supporter')
    if (r['name'] == 'Chingling' and name == 'Jingly Noise'
        and damage == 10 and cost == ()
        and _same_text(effect, "During your opponent's next turn, they can't play any Item cards from their hand.")):
        return Attack(name, cost, damage, 'item_lock_next_turn')
    if (r['name'] == 'Mega Swampert ex' and name == 'Strong-Armed Destroyer'
        and damage == 150 and cost == ('water','water','water')
        and _same_text(effect, "Discard 2 random Energy from among the Energy attached to all Pokémon (both yours and your opponent's).")):
        return Attack(name, cost, damage, 'discard_2_global_random')
    raise UnsupportedEffect(f'{r["name"]} / {name}: efeito de ataque não reconhecido; conferir texto')


def _recognize_ability(r: dict) -> str:
    data = r.get('ability') or {}
    if not data.get('exists'):
        return ''
    name = data.get('name')
    effect = data.get('effect')
    spec = _C2_ABILITIES.get(r.get('id'))
    if spec:
        if (r['name'], name) != spec[:2] or not _same_text(effect, spec[2]):
            raise UnsupportedEffect('Habilidade C2 divergente')
        return spec[3]
    if (r['name'] == 'Flygon ex' and name == 'Sand Slammer' and _same_text(effect,
            "During Pokémon Checkup, if this Pokémon is in the Active Spot, do 10 damage to each of your opponent's Pokémon.")):
        return 'sand_slammer'
    if (r['name'] == 'Meowth' and name == 'Carefree Steps' and _same_text(effect,
            'If any damage is done to this Pokémon by attacks, flip a coin. If heads, prevent that damage.')):
        return 'carefree_steps'
    if (r['name'] == 'Zeraora' and name == 'Thunderclap Flash' and _same_text(effect,
            'At the end of your first turn, take a [L] Energy from your Energy Zone and attach it to this Pokémon.')):
        return 'thunderclap_flash'
    if (r['name'] == 'Mimikyu ex' and name == 'Disguise' and _is_one_of(effect,
            'When this Pokémon is first damaged by an attack after coming into play, prevent that damage.',
            'When this Pokémon is first damaged from an attack after coming into play, prevent that damage.')):
        return 'disguise'
    if (r['name'] == 'Zangoose' and name == 'Immunity' and _same_text(effect,
            "This Pokémon can't be affected by any Special Conditions.")):
        return 'immunity'
    if (r['name'] == 'Garchomp' and name == 'Reckless Shearing' and _same_text(effect,
            'You must discard a card from your hand in order to use this Ability. Once during your turn, you may draw a card.')):
        return 'reckless_shearing'
    if (r['name'] == 'Goomy' and name == 'Sticky Membrane' and _same_text(effect,
            "As long as this Pokémon is in the Active Spot, attacks used by your opponent's Active Pokémon cost 1 [C] more.")):
        return 'sticky_membrane'
    if (r['name'] == 'Indeedee ex' and name == 'Watch Over' and _same_text(effect,
            'Once during your turn, you may heal 20 damage from your Active Pokémon.')):
        return 'watch_over'
    if (r['name'] == 'Ribombee' and name == 'Honey Gather' and _is_one_of(effect,
            'Once during your turn, you may use this Ability. Put a Sweet Honey rental card into your hand.',
            'Once during your turn, you may use this Ability. Put a rental card into your hand.')):
        # The second text is the v5 scrape with inline Sweet Honey icon omitted.
        return 'honey_gather'
    if (r['name'] == 'Celebi' and name == 'Time Recall' and _same_text(effect,
            'Each of your evolved Pokémon can use any attack from its previous Evolutions. (You still need the necessary Energy to use each attack.)')):
        return 'time_recall'
    if (r['name'] == 'Venusaur' and name == 'Sunny Heal' and _same_text(effect,
            'Once during your turn, you may heal 30 damage from your Active Pokémon.')):
        return 'sunny_heal'
    if (r['name'] == 'Lucario' and name == 'Fighting Coach' and _same_text(effect,
            "Attacks used by your [F] Pokémon do +20 damage to your opponent's Active Pokémon.")):
        return 'fighting_coach'
    if (r['name'] == 'Lycanroc ex' and name == 'Reflexive Retaliation' and _same_text(effect,
            "If this Pokémon is in the Active Spot and is damaged by an attack from your opponent's Pokémon, do 30 damage to the Attacking Pokémon.")):
        return 'reflexive_retaliation'
    if (r['name'] == 'Caterpie' and name == 'Quick Growth' and _same_text(effect,
            "At the end of your opponent's turn, if this Pokémon is in the Active Spot, put a random card from your deck that evolves from this Pokémon onto this Pokémon to evolve it.")):
        return 'quick_growth'
    if (r['name'] == 'Raboot' and name == 'Jumping Coach' and _same_text(effect,
            'As long as this Pokémon is in play, flip 3 more coins for the Rabbit Jumping attack used by your Pokémon.')):
        return 'jumping_coach'
    if (r['name'] == 'Solgaleo ex' and name == 'Rising Road' and _same_text(effect,
            'Once during your turn, if this Pokémon is on your Bench, you may switch it with your Active Pokémon.')):
        return 'rising_road'
    if (r['name'] == 'Galarian Perrserker' and name == 'Dig Up' and _same_text(effect,
            'Once during your turn, when you play this Pokémon from your hand to evolve 1 of your Pokémon, you may put 2 random Pokémon Tool cards from your discard pile into your hand.')):
        return 'dig_up'
    if (r['name'] == 'Melmetal' and name == 'Metal Scrum' and _same_text(effect,
            "As long as this Pokémon is in play, all of your [M] Pokémon take −20 damage from attacks from your opponent's Pokémon. This effect doesn't stack.")):
        return 'metal_scrum'
    if (r['name'] == 'Meloetta' and name == 'Strange Singing'
            and _same_text(effect, 'At the beginning of your turn, if this Pokémon is in the Active Spot, put a random [P] Pokémon from your deck into your hand.')):
        return 'strange_singing'
    if (r['name'] == 'Comfey' and name == 'Flower Shield'
            and _same_text(effect, "Each of your Pokémon that has any [P] Energy attached recovers from all Special Conditions and can't be affected by any Special Conditions.")):
        return 'flower_shield'
    if (r['name'] == 'Teal Mask Ogerpon ex' and name == 'Soothing Wind' and _same_text(effect,
            "Each of your Pokémon that has any Energy attached recovers from all Special Conditions and can't be affected by any Special Conditions.")):
        return 'soothing_wind'
    if (r['name'] == 'Shuckle ex' and name == 'Solid Shell'
            and _same_text(effect, 'This Pokémon takes −20 damage from attacks.')):
        return 'fur_coat'
    if (r['name'] == 'Dragonair' and _same_text(name, "Dragon's Blessing") and _same_text(effect,
            'Once during your turn, if this Pokémon is on your Bench, you may attach an Energy from your discard pile to your Active [N] Pokémon.')):
        return 'dragon_blessing'
    if (r['name'] == 'Blastoise' and name == 'Aqua Charge' and _same_text(effect,
            'Once during your turn, you may take a [W] Energy from your Energy Zone and attach it to this Pokémon.')):
        return 'aqua_charge'
    if (r['name'] == 'Giratina ex' and _same_text(name, 'Broken-Space Bellow') and _same_text(effect,
            'Once during your turn, you may take a [P] Energy from your Energy Zone and attach it to this Pokémon. If you use this Ability, your turn ends.')):
        return 'broken_space_bellow'
    if (r['name'] == 'Frogadier' and name == 'Sudden Duplication'  and _same_text(effect,
            'Once during your turn, when you play this card from your hand to evolve 1 of your Pokémon, you may use this Ability. Put a random Frogadier from your deck onto your Bench.')):
        return 'sudden_duplication'
    if (r['name'] == 'Greninja ex' and name == 'Shifting Stream' and _same_text(effect,
            'Once during your turn, you may switch your Active [W] Pokémon with 1 of your Benched Pokémon.')):
        return 'shifting_stream'
    if (r['name'] == 'Umbreon ex' and name == 'Dark Chase' and _same_text(effect,
            "Once during your turn, if this Pokémon is in the Active Spot, you may switch in 1 of your opponent's Benched Pokémon that has damage on it to the Active Spot.")):
        return 'dark_chase'
    if (r['name'] == 'Pawmot' and name == 'Electrocreation' and _same_text(effect,
            'Once during your turn, you may take a [L] Energy from your Energy Zone and attach it to the [L] Pokémon in the Active Spot.')):
        return 'electrocreation'
    if (r['name'] == 'Bombirdier' and name == 'Villainous Delivery'
            and _same_text(effect,
            "As long as this Pokémon is on your Bench, your Active [D] Pokémon's Retreat Cost is 1 less.")):
        return 'villainous_delivery'
    if (r['name'] == 'Glaceon ex' and name == 'Snowy Terrain'
            and _same_text(effect,
            "During Pokémon Checkup, if this Pokémon is in the Active Spot, do 10 damage to your opponent's Active Pokémon.")):
        return 'snowy_terrain'
    if (r['name'] == 'Vaporeon' and name == 'Wash Out'
            and _same_text(effect,
            'As often as you like during your turn, you may move a [W] Energy from 1 of your Benched [W] Pokémon to your Active [W] Pokémon.')):
        return 'wash_out'
    if (r['name'] == 'Furfrou' and name == 'Fur Coat'
            and _same_text(effect, 'This Pokémon takes −20 damage from attacks.')):
        return 'fur_coat'
    if (name == 'Legendary Pulse' and r['name'] in ('Entei ex', 'Suicune ex', 'Raikou ex')
        and _same_text(effect, 'At the end of your turn, if this Pokémon is in the Active Spot, draw a card.')):
        return 'legendary_pulse'
    if (r['name'] == 'Baxcalibur' and name == 'Ice Maker'
        and _is_one_of(effect,
            'Once during your turn, you may take a [W] Energy from your Energy Zone and attach it to the [W] Pokémon in the Active Spot.',
            'Once during your turn, you may take a Water Energy from your Energy Zone and attach it to the Water Pokémon in the Active Spot.')):
        return 'ice_maker'
    if (r['name'] == 'Magneton' and name == 'Volt Charge'
        and _is_one_of(effect,
            'Once during your turn, you may take a [L] Energy from your Energy Zone and attach it to this Pokémon.',
            'Once during your turn, you may take a Lightning Energy from your Energy Zone and attach it to this Pokémon.')):
        return 'volt_charge'
    if (r['name'] == 'Charmeleon' and name == 'Ignition'
        and _is_one_of(effect,
            'Once during your turn, when you play this Pokémon from your hand to evolve 1 of your Pokémon, you may take a [R] Energy from your Energy Zone and attach it to your Active [R] Pokémon.',
            'Once during your turn, when you play this Pokémon from your hand to evolve 1 of your Pokémon, you may take a Fire Energy from your Energy Zone and attach it to your Active Fire Pokémon.')):
        return 'ignition'
    if (r['name'] == 'Charizard' and name == 'Flame Aura'
        and _same_text(effect, "Whenever you attach a [R] Energy from your Energy Zone to this Pokémon, do 30 damage to your opponent's Active Pokémon.")):
        return 'flame_aura'
    if (r['name'] == 'Oricorio' and name == 'Safeguard'
        and _same_text(effect, "Prevent all damage done to this Pokémon by attacks from your opponent's Pokémon ex.")):
        return 'safeguard_ex'
    if (r['name'] in ('Miraidon ex', 'Koraidon ex') and name == 'Legendary Drive'
        and _same_text(effect, "Once during your turn, when you put this Pokémon from your hand onto your Bench, you may switch it with your Active Pokémon. If you do, move all of your Energy in play to this Pokémon.")):
        return 'legendary_drive'
    if (r['name'] == 'Eevee' and name == 'Boosted Evolution'
        and _same_text(effect, "As long as this Pokémon is in the Active Spot, it can evolve during your first turn or the turn you play it.")):
        return 'boosted_evolution'
    if (r['name'] == 'Darkrai' and name == 'Bad Dreams'
        and _same_text(effect, "At the end of each turn, if your opponent's Active Pokémon is Asleep, do 20 damage to that Pokémon.")):
        return 'bad_dreams'
    if (r['name'] == 'Tyranitar' and name == 'Energy Plunder'
        and _same_text(effect, 'Once during your turn, you may move all [D] Energy from each of your Pokémon to this Pokémon.')):
        return 'energy_plunder'
    if (r['name'] == 'Hydreigon' and name == 'Roar in Unison'
        and _same_text(effect, "Once during your turn, you may take 2 [D] Energy from your Energy Zone and attach it to this Pokémon. If you do, do 30 damage to this Pokémon.")):
        return 'roar_in_unison'
    if (r['name'] == 'Greninja' and name == 'Water Shuriken'
        and _same_text(effect, "Once during your turn, you may do 20 damage to 1 of your opponent's Pokémon.")):
        return 'water_shuriken'
    if (r['name'] == 'Darkrai ex' and name == 'Nightmare Aura'
        and _same_text(effect, "Whenever you attach a [D] Energy from your Energy Zone to this Pokémon, do 20 damage to your opponent's Active Pokémon.")):
        return 'nightmare_aura'
    raise UnsupportedEffect(f'{r["name"]}: habilidade {name} não reconhecida; conferir texto')


FOSSIL_NAMES = frozenset({
    'Helix Fossil', 'Dome Fossil', 'Old Amber', 'Skull Fossil', 'Armor Fossil',
    'Plume Fossil', 'Cover Fossil', 'Jaw Fossil', 'Sail Fossil', 'Claw Fossil', 'Root Fossil',
})
FOSSIL_TEXT = ("Play this card as if it were a 40-HP Basic [C] Pokémon. "
               "At any time during your turn, you may discard this card from play. This card can't retreat.")


def compile_card(raw: dict) -> Card:
    """Fail closed: no silent approximation of abilities, tools or card text."""
    if not isinstance(raw, dict) or not raw.get('id') or not raw.get('name'):
        raise UnsupportedEffect('Incomplete card identity')
    if raw['id'] in _C2_ABILITIES and not (raw.get('ability') or {}).get('exists'):
        raise UnsupportedEffect('Habilidade C2 ausente')
    if raw['id'] in _C2_ATTACKS and not any(
            a and a.get('name') == _C2_ATTACKS[raw['id']][1]
            for a in (raw.get('attacks') or {}).values()):
        raise UnsupportedEffect('Ataque C2 ausente')
    spec = _C2_TRAINERS.get(raw['id'])
    if spec:
        if (raw.get('type') != 'Trainer' or (raw['name'], raw.get('subtype')) != spec[:2]
                or not _same_text(raw.get('card_text'), spec[2])):
            raise UnsupportedEffect('Treinador C2 divergente')
        return Card(raw['id'], raw['name'], spec[1].lower(), effect=spec[3])
    if raw.get('type') == 'Trainer' and (raw.get('stage') or raw['name'] in FOSSIL_NAMES):
        if (raw['name'] in FOSSIL_NAMES and raw.get('stage') == 'Basic'
                and str(raw.get('subtype', '')).casefold() == 'item'
                and raw.get('health') == 40 and raw.get('points') == 1
                and str(raw.get('weakness', 'none')).casefold() == 'none'
                and _same_text(raw.get('card_text'), FOSSIL_TEXT)):
            return Card(raw['id'], raw['name'], 'item', hp=40, points=1,
                        element='colorless', effect='fossil')
        raise UnsupportedEffect(f'{raw["name"]}: texto ou dados de fóssil não reconhecidos')
    if raw.get('type') == 'Trainer':
        subtype = str(raw.get('subtype', '')).lower()
        if subtype == 'supporter':
            kind = 'supporter'
        elif subtype == 'item':
            kind = 'item'
        elif subtype == 'tool':
            kind = 'tool'
        elif subtype == 'stadium':
            kind = 'stadium'
        else:
            raise UnsupportedEffect(f'{raw["name"]}: tipo {subtype} não implementado')
        if kind == 'stadium':
            draw_stadiums = {
                'Abandoned Station': ('abandoned_station',
                    "Once during each player's turn, that player may use this effect. Flip a coin. If heads, draw a card."),
                'Arcade': ('arcade',
                    "Once during each player's turn, that player may flip 3 coins. If all of them are heads, that player draws cards until they have 7 cards in their hand."),
                'Area Zero': ('area_zero',
                    "Once during each player's turn, that player may shuffle a Basic Pokémon from their hand into their deck. If they do, they draw a card."),
            }
            reference = draw_stadiums.get(raw['name'])
            if reference and _same_text(raw.get('card_text'), reference[1]):
                return Card(raw['id'], raw['name'], kind, effect=reference[0])
            if raw['name'] == 'Bounded Field' and _same_text(raw.get('card_text'),
                    "When applying the opponent's Active Pokémon's Weakness to damage from attacks used by Pokémon in play (both yours and your opponent's) that aren't Mega Evolution Pokémon ex, apply Weakness as ×2."):
                return Card(raw['id'], raw['name'], kind, effect='bounded_field')
            if raw['name'] == "Kid's Room" and _same_text(raw.get('card_text'),
                    "Once during each player's turn, that player may choose a card in their hand and switch it with a random Pokémon Tool card in their deck."):
                return Card(raw['id'], raw['name'], kind, effect='kids_room')
            if raw['name'] == 'Mesagoza' and _same_text(raw.get('card_text'),
                    "Once during each player's turn, that player may flip a coin. If heads, that player puts a random Pokémon from their deck into their hand."):
                return Card(raw['id'], raw['name'], kind, effect='mesagoza')
            if raw['name'] == 'Peculiar Plaza' and _same_text(raw.get('card_text'),
                    "The Retreat Cost of each [P] Pokémon in play (both yours and your opponent's) is 2 less."):
                return Card(raw['id'], raw['name'], kind, effect='peculiar_plaza')
            if raw['name'] == 'Starting Plains' and _same_text(raw.get('card_text'),
                    "Each Basic Pokémon in play (both yours and your opponent's) gets +20 HP."):
                return Card(raw['id'], raw['name'], kind, effect='starting_plains')
            if raw['name'] == 'Rainbow Cave' and _same_text(raw.get('card_text'),
                    'Once during each player\'s turn, that player may discard the Energy that has been generated in their Energy Zone. If they do, the next Energy is produced.'):
                return Card(raw['id'], raw['name'], kind, effect='rainbow_cave')
            if raw['name'] == 'Training Area' and _same_text(raw.get('card_text'),
                    "Attacks used by Stage 1 Pokémon in play (both yours and your opponent's) do +10 damage to the opponent's Active Pokémon."):
                return Card(raw['id'], raw['name'], kind, effect='training_area')
            if raw['name'] == 'Hiking Trail' and _same_text(raw.get('card_text'),
                    "At the end of each player's turn, that player draws cards until they have 3 cards in their hand."):
                return Card(raw['id'], raw['name'], kind, effect='hiking_trail')
            if raw['name'] == 'Fragrant Forest' and _same_text(raw.get('card_text'),
                    "Once during each player's turn, that player may put a random Basic [G] Pokémon from their deck into their hand."):
                return Card(raw['id'], raw['name'], kind, effect='fragrant_forest')
            if raw['name'] == 'Soothing Shore' and _same_text(raw.get('card_text'),
                    "At the end of each player's turn, that player heals 20 damage from each of their Pokémon that has any [W] Energy attached."):
                return Card(raw['id'], raw['name'], kind, effect='soothing_shore')
            if raw['name'] == 'Arena of Antiquity' and _same_text(raw.get('card_text'),
                    "Attacks used by each [F] Pokémon in play (both yours and your opponent's) do +20 damage to the opponent's Active Pokémon ex."):
                return Card(raw['id'], raw['name'], kind, effect='arena_of_antiquity')
            raise UnsupportedEffect(f"{raw['name']}: efeito de Stadium não reconhecido")
        if kind == 'tool':
            exact_tools = {
                'Electrical Cord': ('electrical_cord',
                    "If the [L] Pokémon this card is attached to is in the Active Spot and is Knocked Out by damage from an attack from your opponent's Pokémon, move 2 [L] Energy from that Pokémon and attach 1 Energy each to 2 of your Benched Pokémon."),
                'Beastite': ('beastite',
                    "Attacks used by the Ultra Beast this card is attached to do +10 damage to your opponent's Active Pokémon for each point you have gotten."),
                'Future Booster Energy Capsule': ('future_booster_energy_capsule',
                    "Attacks used by the Future Pokémon this card is attached to do +20 damage to your opponent's Active Pokémon."),
            }
            reference = exact_tools.get(raw['name'])
            if reference and _same_text(raw.get('card_text'), reference[1]):
                return Card(raw['id'], raw['name'], kind, effect=reference[0])
            detail = raw.get('card_text')
            if raw['name'] == 'Dark Pendant' and _same_text(detail,
                    "If the [D] Pokémon this card is attached to is in the Active Spot and is damaged by an attack from your opponent's Pokémon, your opponent reveals a random card from their hand and shuffles it into their deck."):
                return Card(raw['id'], raw['name'], kind, effect='dark_pendant')
            if raw['name'] == 'Memory Light' and _same_text(detail,
                    'The Pokémon this card is attached to can use any attack from its previous Evolutions. (You still need the necessary Energy to use each attack.)'):
                return Card(raw['id'], raw['name'], kind, effect='memory_light')
            if (raw['name'] == 'Rocky Helmet' and _same_text(detail,
                    "If the Pokémon this card is attached to is in the Active Spot and is damaged by an attack from your opponent's Pokémon, do 20 damage to the Attacking Pokémon.")):
                return Card(raw['id'], raw['name'], kind, effect='rocky_helmet')
            if (raw['name'] == 'Metal Core Barrier' and _same_text(detail,
                    "If this card is attached to 1 of your Pokémon, discard it at the end of your opponent's turn. The [M] Pokémon this card is attached to takes −50 damage from attacks from your opponent's Pokémon.")):
                return Card(raw['id'], raw['name'], kind, effect='metal_core_barrier')
            if (raw['name'] == 'Light Ball' and _same_text(detail,
                    "Attacks used by the Pikachu ex this card is attached to do +30 damage to your opponent's Active Pokémon.")):
                return Card(raw['id'], raw['name'], kind, effect='light_ball')
            if raw['name'] == 'Poison Barb' and _same_text(detail,
                    "If the Pokémon this card is attached to is your Active Pokémon and is damaged by an attack from your opponent's Pokémon, the Attacking Pokémon is now Poisoned."):
                return Card(raw['id'],raw['name'],kind,effect='poison_barb')
            if raw['name'] == 'Rescue Scarf' and _same_text(detail,
                    "If the Pokémon this card is attached to is Knocked Out by damage from an attack from your opponent's Pokémon, put it into your hand instead of the discard pile."):
                return Card(raw['id'],raw['name'],kind,effect='rescue_scarf')
            if raw['name'] == 'Big Air Balloon' and _same_text(detail,
                    'The Stage 2 Pokémon this card is attached to has no Retreat Cost.'):
                return Card(raw['id'],raw['name'],kind,effect='big_air_balloon')
            if raw['name'] == 'Clear Veil' and _same_text(detail,
                    "Prevent all effects of attacks used by your opponent's Pokémon done to the Pokémon this card is attached to. (Existing effects are not removed.)"):
                return Card(raw['id'],raw['name'],kind,effect='clear_veil')
            if raw['name'] == 'Lucky Mittens' and _same_text(detail,
                    "Whenever your opponent's Pokémon is Knocked Out by damage from an attack used by the Pokémon this card is attached to, draw a card."):
                return Card(raw['id'],raw['name'],kind,effect='lucky_mittens')
            if (raw['name'] == 'Lucky Egg' and _same_text(detail,
                "if the pokémon this card is attached to is knocked out by damage from an attack from your opponent's pokémon, draw cards until you have 5 cards in your hand")):
                return Card(raw['id'],raw['name'],kind,effect='lucky_egg')
            if (raw['name'] == 'Deceptive Needle' and _same_text(detail,
                "at the end of your turn, if the [ d ] pokémon this card is attached to is in the active spot, do 10 damage to your opponent's active pokémon")):
                return Card(raw['id'],raw['name'],kind,effect='deceptive_needle')
            if raw['name'] == 'Ancient Booster Energy Capsule' and _same_text(detail,
                    'The Ancient Pokémon this card is attached to gets +40 HP.'):
                return Card(raw['id'], raw['name'], kind, effect='ancient_booster_capsule')
            if raw['name'] == 'Leaf Cape' and _same_text(detail,
                    'The [G] Pokémon this card is attached to gets +30 HP.'):
                return Card(raw['id'], raw['name'], kind, effect='leaf_cape')
            if raw['name'] == 'Steel Apron' and _same_text(detail,
                    "The [M] Pokémon this card is attached to takes −10 damage from attacks from your opponent's Pokémon, recovers from all Special Conditions, and can't be affected by any Special Conditions."):
                return Card(raw['id'], raw['name'], kind, effect='steel_apron')
            if raw['name'] == 'Lum Berry' and _same_text(detail,
                    'At the end of each turn, if the Pokémon this card is attached to is affected by any Special Conditions, it recovers from all of them, and discard this card.'):
                return Card(raw['id'], raw['name'], kind, effect='lum_berry')
            if raw['name'] == 'Sitrus Berry' and _same_text(detail,
                    'At the end of each turn, if the Pokémon this card is attached to has half of its maximum HP or less remaining, heal 30 damage from it. If you do, discard this card.'):
                return Card(raw['id'], raw['name'], kind, effect='sitrus_berry')
            if raw['name'] == 'Leftovers' and _same_text(detail,
                    'At the end of your turn, if the Pokémon this card is attached to is in the Active Spot, heal 10 damage from that Pokémon.'):
                return Card(raw['id'], raw['name'], kind, effect='leftovers')
            if raw['name'] == 'Protective Poncho' and _same_text(detail,
                    "As long as the Pokémon this card is attached to is on your Bench, prevent all damage done to that Pokémon by your opponent's attacks and Abilities."):
                return Card(raw['id'], raw['name'], kind, effect='protective_poncho')
            if raw['name'] == 'Elegant Cape' and _same_text(detail,
                    'The Stage 1 Pokémon this card is attached to gets +30 HP.'):
                return Card(raw['id'], raw['name'], kind, effect='elegant_cape')
            if (raw['name'] == 'Giant Cape' and _same_text(detail,
                    'The Pokémon this card is attached to gets +20 HP.')):
                return Card(raw['id'],raw['name'],kind,effect='giant_cape')
            if (raw['name'] == 'Heavy Helmet' and _same_text(detail,
                    "If the Pokémon this card is attached to has a Retreat Cost of 3 or more, it takes −20 damage from attacks from your opponent's Pokémon.")):
                return Card(raw['id'], raw['name'], kind, effect='heavy_helmet')
            if (raw['name'] == 'Eviolite' and _same_text(detail,
                    "The Basic Pokémon this card is attached to takes −20 damage from attacks from your opponent's Pokémon.")):
                return Card(raw['id'],raw['name'],kind,effect='eviolite')
            if (raw['name'] == 'Inflatable Boat' and _is_one_of(detail,
                    'The Retreat Cost of the [ W ] Pokémon this card is attached to is 1 less.',
                    'The Retreat Cost of the {W} Pokémon this card is attached to is 1 less.')):
                return Card(raw['id'],raw['name'],kind,effect='inflatable_boat')
            if (raw['name'] == 'Small Balloon' and _same_text(detail,
                    'The Retreat Cost of the Basic Pokémon this card is attached to is 1 less.')):
                return Card(raw['id'], raw['name'], kind, effect='small_balloon')
            raise UnsupportedEffect(f'{raw["name"]}: efeito de ferramenta ainda não implementado')
        effect = _recognize_trainer(raw)
        defensive_kinds = {'blue_defense': 'supporter', 'adaman_defense': 'supporter', 'beast_wall_defense': 'item', 'jasmine_defense': 'supporter', 'hala_defense': 'supporter', 'cheren_defense': 'supporter'}
        if effect in defensive_kinds and kind != defensive_kinds[effect]:
            raise UnsupportedEffect(f'{raw["name"]}: categoria de treinador divergente')
        if effect in ('sophocles', 'iris', 'drayden') and kind != 'supporter':
            raise UnsupportedEffect(f'{raw["name"]}: tipo deve ser Apoiador')
        expected_kind = {'order_pad': 'item', 'arven': 'supporter', 'pokemon_flute': 'item',
                         'poke_mart_guy': 'supporter', 'big_malasada': 'item', 'super_potion': 'item',
                         'penny': 'supporter', 'hiker': 'supporter', 'morty': 'supporter',
                         'looker': 'supporter', 'parasol_lady': 'supporter', 'elesa': 'supporter',
                         'thieving_machine': 'item'}.get(effect)
        expected_kind = expected_kind or {'goozooka': 'item', 'squirt_bottle': 'item', 'hand_scope': 'item', 'nasty_notice': 'item', 'prank_spinner': 'item', 'maintenance': 'item',
                                           'hitting_hammer': 'item', 'team_rocket_grunt': 'supporter'}.get(effect)
        if expected_kind and kind != expected_kind:
            raise UnsupportedEffect(f'{raw["name"]}: categoria de treinador divergente')
        if effect in ('guzma', 'silver', 'team_rockets_boss', 'budding_expeditioner', 'leaf',
                      'blaine', 'cynthia', 'barry', 'hau', 'nemona', 'koga', 'acerola', 'ilima', 'lorelei') and kind != 'supporter':
            raise UnsupportedEffect(f'{raw["name"]}: tipo deve ser Apoiador')
        if effect == 'max_repel' and kind != 'item':
            raise UnsupportedEffect(f'{raw["name"]}: tipo deve ser Item')
        return Card(raw['id'], raw['name'], kind, effect=effect)
    if raw.get('type') != 'Pokémon':
        raise UnsupportedEffect(f'{raw["name"]}: categoria desconhecida')
    ability_handler = _recognize_ability(raw)
    stage_map = {'Basic': 0, 'Stage 1': 1, 'Stage 2': 2}
    if raw.get('stage') not in stage_map:
        raise UnsupportedEffect(f'{raw["name"]}: estágio desconhecido')
    element = str(raw.get('subtype', '')).casefold()
    if element not in ('grass','fire','water','lightning','psychic','fighting',
                       'darkness','metal','dragon','colorless'):
        raise UnsupportedEffect(f'{raw["name"]}: tipo desconhecido {element}')
    attacks = raw.get('attacks') or {}
    if not isinstance(attacks, dict):
        raise UnsupportedEffect(f'{raw["name"]}: formato de ataques inválido')
    out = []
    for slot in ('1', '2'):
        candidate = attacks.get(slot)
        if not candidate:
            continue
        attack = _recognize_attack(raw,candidate)
        if attack:
            out.append(attack)
    if not out:
        # Some playable Pokémon don't attack (e.g. Fossils), not yet supported.
        raise UnsupportedEffect(f'{raw["name"]}: sem ataques suportados')
    hp = raw.get('health')
    if type(hp) is not int or hp <= 0:
        raise UnsupportedEffect(f'{raw["name"]}: HP inválido')
    points = raw.get('points')
    if points not in (1,2,3):
        raise UnsupportedEffect(f'{raw["name"]}: pontuação inválida')
    retreat = raw.get('retreat')
    if type(retreat) is not int or retreat < 0:
        raise UnsupportedEffect(f'{raw["name"]}: recuo inválido')
    raw_tags = raw.get('special_tags') or []
    if not isinstance(raw_tags, (tuple, list)) or any(not isinstance(tag, str) for tag in raw_tags):
        raise UnsupportedEffect(f"{raw['name']}: marcadores especiais inválidos")
    tags = tuple(tag.casefold() for tag in raw_tags)
    second_type = str(raw.get('subtype_2') or '').casefold()
    # Fail closed on unfamiliar dual-type cards until their interactions are audited.
    dual_types = {'Mega Delphox ex': ('fire', 'psychic'),
                  'Mega Greninja ex': ('water', 'darkness'),
                  'Mega Mewtwo X ex': ('psychic', 'fighting')}
    if second_type or 'dual_type' in tags or raw['name'] in dual_types:
        if (element, second_type) != dual_types.get(raw['name']):
            raise UnsupportedEffect(f'{raw["name"]}: combinação de tipos não auditada')
    return Card(raw['id'],raw['name'],'pokemon',stage_map[raw['stage']],
                raw.get('evolves_from') or '',hp,points,
                element,str(raw.get('weakness') or '').casefold(),retreat,
                tuple(out), ability=ability_handler, tags=tags, second_type=second_type)


def compile_deck(counts: dict[str,int], gameplay: list[dict]) -> tuple[list[Card], list[str]]:
    lookup = {r['id']: r for r in gameplay}
    output, errors = [], []
    for card_id, n in counts.items():
        if type(n) is not int or n not in (1,2):
            errors.append(f'{card_id}: quantidade inválida')
            continue
        if card_id not in lookup:
            errors.append(f'{card_id}: não encontrado no catálogo gameplay')
            continue
        try:
            card = compile_card(lookup[card_id])
            output.extend([card] * n)
        except UnsupportedEffect as ex:
            errors.append(str(ex))
    if sum(counts.values()) != 20:
        errors.append('O deck precisa ter exatamente 20 cartas')
    return output, errors


def evolution_line_map(gameplay: list[dict]) -> dict[str,str]:
    return {str(r.get('name','')).casefold(): str(r['evolves_from'])
            for r in gameplay if r.get('stage') == 'Stage 1' and r.get('evolves_from')}

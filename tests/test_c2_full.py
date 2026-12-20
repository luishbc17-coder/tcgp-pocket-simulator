from unittest import TestCase
from types import SimpleNamespace

from battle_engine import Battle, Card, InPlay, RuleError
from gameplay_catalog import _C2_ATTACKS, _recognize_attack
from tactical_agent import TacticalAgent
from c2_training import prepare_c2, signature
from meta_decks import DECKS, get_preset
from training_center import identity


def unit(name='Test', **kw):
    return Card(name, name, 'pokemon', hp=300, points=1, **kw)


def board(effect, begin=True):
    cid, data = next((key, val) for key, val in _C2_ATTACKS.items() if val[-1] == effect)
    name, move, cost, damage, text, _ = data
    atk = _recognize_attack(dict(id=cid, name=name), dict(name=move, cost=cost, damage=damage, effect=text))
    deck = [unit(str(i), element='grass') for i in range(20)]
    b = Battle(deck, deck, ('water',), force_first=0)
    if begin:
        b.begin_turn()
    p, q = b.players
    p.active = InPlay(unit(name, attacks=(atk,)), energy=['water' if e=='colorless' else e for e in atk.cost])
    p.bench = [InPlay(unit('A', element='darkness')), InPlay(unit('B', element='water'))]
    q.bench = [InPlay(unit('Reserve'))]
    return b, p, q, atk


class FullC2(TestCase):
    def test_promotion_between_hits(self):
        for initial in (0, 2):
            b, p, q, atk = board('family_punch')
            p.points = initial
            q.active.damage = 290
            reserve = q.bench[0]
            b.attack(atk)
            self.assertEqual(p.points, initial + 1)
            self.assertEqual(reserve.damage, 0 if initial else 40)

    def test_energy_and_types(self):
        b, p, q, atk = board('energy_crush')
        q.bench[0].energy = ['grass', 'water']
        q.active.energy = ['grass']
        b.attack(atk)
        self.assertEqual(q.active.damage, atk.damage + 60)
        b, p, q, atk = board('brutal_bash')
        b.attack(atk)
        self.assertEqual(q.active.damage, 30)

    def test_turbo_shark(self):
        b, p, q, atk = board('turbo_shark')
        with self.assertRaises(RuleError):
            b.attack(atk, target=p.bench[0])
        b.attack(atk, target=p.bench[1])
        self.assertEqual(p.bench[1].energy, ['water'])

    def test_ascension(self):
        b, p, q, atk = board('ascension')
        evo = unit('Evolution', stage=1, evolves_from=p.active.card.name)
        p.deck.append(evo)
        b.attack(atk)
        self.assertEqual(p.active.card, evo)
        self.assertNotIn(evo, p.deck)

    def test_eevee_hand_only_and_switch(self):
        b, p, q, _ = board('ascension')
        p.active = InPlay(unit('Eevee ex', ability='veevee_evolve'), entered_at=-1)
        evo = unit('Vaporeon ex', stage=1, evolves_from='Eevee', ability='frozen_flow')
        p.hand.append(evo)
        p.deck = [evo]
        self.assertFalse(b._deck_evolution_candidates(p, p.active))
        with self.assertRaises(RuleError):
            b.evolve(p.active, evo)
        p.turns_taken = 2
        p.active.ability_suppressed = True
        with self.assertRaises(RuleError):
            b.evolve(p.active, evo)
        p.active.ability_suppressed = False
        b.evolve(p.active, evo)
        reserve = q.bench[0]
        b.use_ability(p.active)
        self.assertIs(q.active, reserve)

    def test_protected_target(self):
        b, p, q, _ = board('ascension', begin=False)
        p.active = InPlay(unit('User', ability='water_shuriken'))
        p.hand.clear()
        q.bench[0].damage = 290
        b.stadium = Card('stadium', 'Temple', 'stadium', effect='sunken_temple')
        TacticalAgent().play_turn(b)
        self.assertEqual(q.active.damage, 20)
        self.assertEqual(q.bench[0].damage, 290)

    def test_split(self):
        pool = {signature(identity(get_preset(key))) for key in DECKS if key.startswith('c2_')}
        state = {}
        st = SimpleNamespace(session_state=state, button=lambda *args, **kwargs: True)
        prepare_c2(st, DECKS, pool, 'train', 'check')
        self.assertEqual((len(state['train']), len(state['check'])), (6, 4))
        self.assertEqual(len(set(state['train'] + state['check'])), 10)

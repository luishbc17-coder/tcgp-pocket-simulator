from unittest import TestCase
from battle_engine import Battle, InPlay, Card, RuleError, UnsupportedEffect
from gameplay_catalog import _recognize_attack, _C2_ATTACKS


def attack_for(cid, **changes):
    mon, name, cost, damage, text, _ = _C2_ATTACKS[cid]
    raw = dict(name=name, cost=cost, damage=damage, effect=text)
    return _recognize_attack(dict(id=cid, name=mon), {**raw, **changes})


def setup(cid, energy):
    deck = [Card(str(i), str(i), 'pokemon', hp=300, element='water') for i in range(20)]
    b = Battle(deck, deck, force_first=0)
    b.begin_turn()
    me, foe = b.players
    attack = attack_for(cid)
    me.active = InPlay(Card(cid, _C2_ATTACKS[cid][0], 'pokemon', hp=200,
                            element='water', attacks=(attack,)), energy=energy)
    me.bench = [InPlay(deck[0]), InPlay(deck[1])]
    return b, me, foe, attack


class ExpansionTests(TestCase):
    def test_changed_text(self):
        for cid in _C2_ATTACKS:
            with self.assertRaises(UnsupportedEffect):
                attack_for(cid, effect='Unknown extra effect')

    def test_single_attachment(self):
        b, me, foe, atk = setup('c2-025', ['water'])
        with self.assertRaises(RuleError):
            b.attack(atk, target=foe.active)
        b.attack(atk, target=me.bench[1])
        self.assertEqual(foe.active.damage, 40)
        self.assertEqual([m.energy for m in me.bench], [[], ['water']])

    def test_empty_bench(self):
        b, me, foe, atk = setup('c2-025', ['water'])
        me.bench.clear()
        b.attack(atk)
        self.assertEqual(foe.active.damage, 40)

    def test_discard(self):
        b, me, foe, atk = setup('c2-079', ['water']*5)
        b.attack(atk)
        self.assertEqual(foe.active.damage, 200)
        self.assertEqual(me.active.energy, [])

    def test_extra_energy(self):
        for n, expected in [(4, 120), (5, 200)]:
            b, me, foe, atk = setup('c2-036', ['lightning']*n)
            b.attack(atk)
            self.assertEqual(foe.active.damage, expected)

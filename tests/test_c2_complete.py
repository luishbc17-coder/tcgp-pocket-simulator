from unittest import TestCase
from unittest.mock import patch
from battle_engine import Battle, Card, InPlay, RuleError
from gameplay_catalog import (_C2_ABILITIES, _C2_ATTACKS, _C2_TRAINERS,
                              _recognize_attack, compile_card, UnsupportedEffect)


def card(n):
    cid = f'c2-{n:03}'
    if cid in _C2_TRAINERS:
        name, sub, text, _ = _C2_TRAINERS[cid]
        return compile_card(dict(id=cid, name=name, type='Trainer', subtype=sub, card_text=text))
    if cid in _C2_ABILITIES:
        name, _, _, effect = _C2_ABILITIES[cid]
        return Card(cid, name, 'pokemon', hp=300, points=1, ability=effect)
    name, move, cost, damage, text, _ = _C2_ATTACKS[cid]
    atk = _recognize_attack(dict(id=cid, name=name), dict(name=move, cost=cost, damage=damage, effect=text))
    return Card(cid, name, 'pokemon', hp=300, points=1, attacks=(atk,))


def setup(n):
    deck = [Card(str(i), str(i), 'pokemon', hp=300, points=1, element='grass') for i in range(20)]
    b = Battle(deck, deck, ('water','fighting'), force_first=0)
    b.begin_turn()
    me, other = b.players
    atk = card(n).attacks[0]
    me.active = InPlay(card(n), energy=['water' if e=='colorless' else e for e in atk.cost])
    me.bench = [InPlay(Card('L','L','pokemon',hp=300, points=1,element='lightning'))]
    other.bench = [InPlay(deck[0]),InPlay(deck[1])]
    return b, me, other, atk


class C2Tests(TestCase):
    def test_bench_and_temple(self):
        for n, damage in [(3,120),(75,120),(22,70),(47,120)]:
            b,p,q,a = setup(n)
            b.attack(a)
            self.assertEqual(sum(m.damage for m in q.all_in_play()),damage)
        b,p,q,a = setup(3)
        p.hand.append(card(88))
        b.play_stadium(card(88))
        q.active.damage=q.bench[0].damage=10
        p.bench.append(InPlay(card(5)))
        b.use_ability(p.bench[-1])
        b.attack(a)
        self.assertEqual([m.damage for m in q.all_in_play()],[60,10,0])
        self.assertEqual(b._attack_damage_to(0,p.bench[0],60,q.active.card),0)

    def test_dragon_targets(self):
        b,p,q,a = setup(75)
        with self.assertRaises(RuleError):
            b.attack(a,bench_targets=(q.active,q.active))
        b.attack(a,bench_targets=tuple(q.bench))
        self.assertEqual([m.damage for m in q.all_in_play()],[0,60,60])

    def test_switch(self):
        for n in (9,13,29):
            b,p,q,a = setup(n)
            owner = p if n==29 else q
            old = owner.active
            b.attack(a)
            self.assertIn(old,owner.bench)
            self.assertEqual(old.damage,50 if n==9 else 0)
            self.assertEqual(q.active.damage,{9:0,13:40,29:20}[n])

    def test_dynamic(self):
        for n,damage in [(19,90),(32,120),(33,30),(43,90),(49,80),(77,70)]:
            b,p,q,a=setup(n)
            p.active.energy.extend(['water']*2)
            q.active.energy=['metal']*2
            q.hand=[card(84),card(88),card(25)]
            p.discarded_items=[card(83)]*2
            b.attack(a)
            self.assertEqual(q.active.damage,damage,n)

    def test_flips(self):
        for n,d in [(28,160),(42,30),(71,60)]:
            for heads in (True,False):
                b,p,q,a=setup(n)
                with patch.object(b,'_effect_coin',return_value=heads):
                    b.attack(a)
                self.assertEqual(q.active.damage,d if heads else 0)

    def test_delayed(self):
        for n in (65,66):
            b,p,q,a=setup(n)
            b.attack(a)
            b.begin_turn()
            b.end_turn()
            self.assertFalse(p.active.available_attacks)
            b.begin_turn()
            b.end_turn()
            self.assertTrue(p.active.available_attacks)
        for cleared in (False,True):
            b,p,q,a=setup(72)
            b.attack(a)
            self.assertFalse(p.active.energy)
            b.begin_turn()
            if cleared:
                q.active.clear_active_effects()
            b.end_turn()
            self.assertEqual(p.points,int(not cleared))

    def test_no_points(self):
        b,p,q,a=setup(52)
        b.attack(a)
        b.begin_turn()
        b._knockout(0,1)
        self.assertEqual(q.points,0)
        b.end_turn()
        b._award(1,1)
        self.assertEqual(q.points,1)

    def test_guards(self):
        for n,amount in [(8,70),(26,0),(57,0)]:
            b,p,q,a=setup(n)
            with patch.object(b,'_effect_coin',return_value=True):
                b.attack(a)
            self.assertEqual(b._attack_damage_to(0,p.active,100,q.active.card),amount)
            self.assertEqual(b.clear_veil_applies(p.active),n!=8)
            b.begin_turn()
            b.end_turn()
            self.assertFalse(p.active.diving or p.active.scorching_guard)

    def test_status(self):
        b,p,q,a=setup(14)
        b.attack(a)
        self.assertEqual(q.active.status,'confused')
        self.assertTrue(any('burn' in line.lower() for line in b.log))
        b,p,q,a=setup(30)
        p.active.entered_active_at=b.turn
        b.attack(a)
        self.assertEqual(q.active.status,'paralyzed')

    def test_draw_and_energy(self):
        b,p,q,a=setup(48)
        p.bench.append(InPlay(card(78)))
        before=len(p.hand),len(q.hand)
        b.use_ability(p.bench[-1])
        with self.assertRaises(RuleError):
            b.use_ability(p.bench[-1])
        b.attack(a)
        self.assertEqual((len(p.hand),len(q.hand)),(before[0]+2,before[1]+1))
        b,p,q,a=setup(50)
        n=len(p.active.energy)
        b.attack(a)
        self.assertEqual(len(p.active.energy),n+1)
        for n in (61,70):
            b,p,q,a=setup(n)
            q.active.energy=['water']*3
            with patch.object(b,'_effect_coin',return_value=True):
                b.attack(a)
            self.assertEqual(q.energy_discard['water'],1 if n==61 else 2)

    def test_trainers(self):
        b,p,q,a=setup(79)
        p.hand=[card(83),card(85)]
        p.energy_discard['water']=3
        p.active.energy=[]
        p.deck=[p.bench[0].card]*2
        b.play_trainer(card(83))
        b.play_trainer(card(85))
        self.assertEqual(p.active.energy,['water']*2)
        self.assertEqual(len(p.hand),2)
        b,p,q,a=setup(63)
        p.hand=[card(86)]
        with patch.object(b,'_effect_coin',return_value=True):
            b.play_trainer(card(86))
        b.attack(a)
        self.assertEqual(q.active.damage,130)
        b,p,q,a=setup(79)
        p.hand=[card(87)]
        b.play_trainer(card(87))
        b.end_turn()
        self.assertEqual(b._attack_damage_to(0,p.active,100,q.active.card),80)

    def test_passives_and_tool(self):
        b,p,q,a=setup(79)
        p.bench.append(InPlay(card(41)))
        q.active=InPlay(card(37),tool=card(84))
        b.attack(a)
        self.assertEqual(q.active.damage,230)
        self.assertEqual(p.active.damage,100)
        self.assertIsNone(q.active.tool)
        b,p,q,a=setup(79)
        p.hand=[card(84)]
        q.bench.append(InPlay(card(56)))
        with self.assertRaises(RuleError):
            b.equip_tool(card(84),p.active)

    def test_source_guard(self):
        for cid,(name,sub,text,_) in _C2_TRAINERS.items():
            with self.assertRaises(UnsupportedEffect):
                compile_card(dict(id=cid,name=name,type='Trainer',subtype=sub,card_text=text+' new'))

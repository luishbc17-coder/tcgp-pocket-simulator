"""Immutable-card sharing must preserve public/sampled state and live isolation."""
import unittest
from copy import deepcopy
from dataclasses import FrozenInstanceError
from unittest.mock import patch
from battle_engine import Card, Attack, InPlay, Player
from battle_audit import AuditedBattle
from turn_combo import _public_preview, _advance
from monte_carlo import _hypotheses, sampled_battle
from state_clone import clone_player
from test_ablation_v09211 import varied
from test_match_diagnostics import deck


class CloneTests(unittest.TestCase):
    def test_player_all_mutable_fields_and_aliases(self):
        c=Card('a','A','pokemon',hp=100,
               attacks=(Attack('hit',('water',),20),),tags=('future',))
        item=Card('i','I','item',effect='potion')
        p=Player([c],('water',),hand=[item],active=InPlay(c,energy=['water'],pre_evolutions=[c]),
                 bench=[InPlay(c)],starting_roster=(c,item))
        p.discarded_items.append(item)
        p.discarded_pokemon.append(c)
        p.discarded_bench_cards.append(c)
        p.discarded_tools.append(item)
        p.next_turn_defense.append((1,'guard'))
        p.draw_stadiums_used.add('a')
        p.energy_discard['water']=1
        p.future_field={'mutable':[1]}
        before=deepcopy(p)
        q=clone_player(p)
        self.assertEqual(vars(q),vars(before))
        self.assertIs(q.active.card,c)
        self.assertIs(q.deck[0],c)
        self.assertIs(q.bench[0].card,c)
        self.assertIs(q.active.pre_evolutions[0],c)
        self.assertIs(q.discarded_items[0],item)
        q.active.energy.append('fire')
        q.active.pre_evolutions.clear()
        q.bench[0].damage=5
        q.hand.clear()
        q.deck.clear()
        q.discarded_tools.clear()
        q.discarded_bench_cards.clear()
        q.discarded_pokemon.clear()
        q.discarded_items.clear()
        q.next_turn_defense.clear()
        q.draw_stadiums_used.clear()
        q.energy_discard['water']=3
        q.future_field['mutable'].append(2)
        self.assertEqual(vars(p),vars(before))
        with self.assertRaises(FrozenInstanceError):
            q.active.card.hp=999

    def test_frozen_with_mutable_nested_cost_is_not_shared(self):
        # Frozen does not guarantee that constructor input respected annotations.
        c=Card('a','A','pokemon',hp=100,attacks=(Attack('hit',['water'],20),))
        p=Player([c],('water',),active=InPlay(c))
        q=clone_player(p)
        self.assertIsNot(q.deck[0],c)
        self.assertIs(q.deck[0],q.active.card)
        q.active.card.attacks[0].cost.append('fire')
        self.assertEqual(c.attacks[0].cost,['water'])

    def test_public_preview_equivalent_to_original_and_no_hidden_state(self):
        b=AuditedBattle(varied(),deck('rival'),seed=71,force_first=0)
        b.begin_turn()
        with patch('turn_combo.clone_player',deepcopy):
            old=_public_preview(b)
        new=_public_preview(b)
        self.assertEqual(old.players,new.players)
        self.assertEqual(new.players[1].hand,[])
        self.assertEqual(new.players[1].deck,[])
        self.assertEqual(new.players[1].starting_roster,())
        self.assertIsNone(new.players[1].zone_next)
        # Child copies cannot mutate their siblings or root.
        before=deepcopy(new.players)
        for j in range(len(new.players[0].all_in_play())):
            _advance(new,('energy','',j))
            self.assertEqual(new.players,before)

    def test_sampled_state_same_as_original(self):
        a,z=varied(),deck('rival')
        b=AuditedBattle(a,z,seed=14,force_first=0)
        b.begin_turn()
        own,candidates=_hypotheses(b,0,((tuple(z),('water',)),))
        self.assertTrue(candidates)
        with patch('monte_carlo.clone_player',deepcopy):
            old=sampled_battle(b,0,own,candidates,55)
        new=sampled_battle(b,0,own,candidates,55)
        self.assertEqual(old.players,new.players)
        self.assertEqual(old.rng.getstate(),new.rng.getstate())
        before=deepcopy(b.players)
        new.players[0].hand.clear()
        new.players[1].deck.clear()
        new.players[0].active.energy.append('water')
        self.assertEqual(b.players,before)

if __name__=='__main__':unittest.main()

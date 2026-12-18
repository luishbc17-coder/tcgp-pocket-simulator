import unittest
from copy import deepcopy
from dataclasses import replace
from battle_engine import Battle,Card,Attack,InPlay,RuleError
from test_ablation_v09211 import varied
from test_match_diagnostics import deck
from opening_model import vector,basics,opening_policy,FEATURES
from winning_turn import find_win,WinProofPilot,proof_policy
from turn_combo import fast_draw_policy,_apply
from deck_pilot import planner_from_adaptive
from action_adaptive import fit_adaptive
from self_play import entry,policy_id,make_agent
from training_agent import Profile

class OpeningFinishTests(unittest.TestCase):
    def test_callback_and_legacy_replay(self):
        a,b=varied(),deck('rival')
        capture=[]
        def selector(h,r,z,f):
            from battle_engine import default_opening
            capture.append((h,r,z,f))
            return default_opening(basics(h))
        x=Battle(a,b,seed=44,force_first=0)
        y=Battle(a,b,seed=44,force_first=0,opening_selectors=(selector,None))
        self.assertEqual(x.log,y.log)
        self.assertEqual(x.players,y.players)
        self.assertEqual(x.rng.getstate(),y.rng.getstate())
        self.assertTrue(capture[0][3])
        self.assertEqual(set(c.id for c in capture[0][1]),set(c.id for c in a))
        with self.assertRaises(RuleError):
            Battle(a,b,seed=44,opening_selectors=(lambda *x:replace(a[0]),None))

    def test_model_identity_and_validation(self):
        p=planner_from_adaptive(entry('base',Profile().export(),fit_adaptive([])))
        fast=fast_draw_policy(p)
        model=dict(schema=1,features=list(FEATURES),weights=[.01]*len(FEATURES),cutoff=.01,reference_id=policy_id(fast))
        opening=opening_policy(p,model)
        self.assertNotEqual(policy_id(fast),policy_id(opening))
        self.assertTrue(callable(make_agent({},opening).select_opening))
        with self.assertRaises(ValueError):opening_policy(p,dict(model,cutoff=None))
        self.assertNotEqual(policy_id(proof_policy(p)),policy_id(fast))

    def battle(self):
        b=Battle(varied(),deck('rival'),seed=15,force_first=0)
        b.current=0;b.turn=4;b._in_turn=True
        p,f=b.players
        p.active=InPlay(Card('atk','Attacker','pokemon',hp=100,element='water',attacks=(Attack('Strike',('water',),60),)))
        p.bench=[];p.energy_used=False;p.zone_energy='water';p.supporter_used=False;p.points=2
        p.hand=[Card('c','Cyrus','supporter',effect='cyrus')]
        f.active=InPlay(Card('tank','Tank','pokemon',hp=140,points=1,element='water'))
        f.bench=[InPlay(Card('weak','Weak','pokemon',hp=70,points=1,element='water'),damage=20)]
        return b
    def test_cyrus_energy_win_does_not_mutate(self):
        b=self.battle();snapshot=deepcopy(b.players);rng=b.rng.getstate()
        proof=find_win(b)
        self.assertIsNotNone(proof)
        self.assertEqual(b.players,snapshot);self.assertEqual(b.rng.getstate(),rng)
        actions,attack,slot=proof
        _apply(b,actions);b.attack(attack,target=b.players[1].all_in_play()[slot] if slot is not None else None)
        self.assertTrue(b.finished);self.assertEqual(b.winner,0)
    def test_random_attack_not_proof(self):
        b=self.battle()
        b.players[0].active.card=replace(b.players[0].active.card,attacks=(Attack('Coin',('water',),100,'coin_bonus_30'),))
        self.assertIsNone(find_win(b))

if __name__=='__main__':unittest.main()

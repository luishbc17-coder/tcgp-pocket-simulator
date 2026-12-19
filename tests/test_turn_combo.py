import unittest
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from unittest.mock import MagicMock,patch
from battle_engine import Battle,Card,Attack,InPlay
from battle_audit import AuditedBattle
from action_adaptive import fit_adaptive
from deck_pilot import planner_from_adaptive,factories,versus,describe
from self_play import entry,make_agent,policy_id
from position_value import FEATURES
from turn_combo import (combo_policy,_public_preview,_advance,_resume,draw_candidate,
                        MAX_SEARCHES,SAMPLES,fast_draw_policy)
from training_agent import Profile,public_state
from batch_runner import run_technical_batch
from sequence_benchmark import benchmark
from test_ablation_v09211 import varied
from test_match_diagnostics import deck
from test_evolution_v0919 import EvolutionTests


class CombinedTurnTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a=varied();cls.b=deck('rival')
        cls.base=planner_from_adaptive(entry('Adaptativa',Profile(energy=True,mobility=True).export(),fit_adaptive([])))
        value=dict(schema=1,features=list(FEATURES),target='left_win',weights=[.02]*len(FEATURES),brier=.2,baseline=.25)
        d=dict(name='Rival',cards=dict(Counter(c.id for c in cls.b)),energy_types=['water'])
        with patch('monte_carlo.load_compiled_deck',return_value=cls.b):
            cls.policy=combo_policy(cls.base,dict(decks=[d]),[],value)

    def test_public_preview_does_not_depend_on_hidden_cards_or_rng(self):
        b=AuditedBattle(self.a,self.b,seed=13,force_first=0)
        b.begin_turn()
        first=_public_preview(b)
        p,f=b.players
        f.hand=[replace(x,id='hidden') for x in f.hand]
        f.deck.reverse()
        f.starting_roster=()
        f.zone_next='secret'
        p.deck.reverse()
        b.rng.random()
        before=deepcopy(b.players)
        second=_public_preview(b)
        self.assertEqual(first.players,second.players)
        self.assertEqual(b.players,before)
        self.assertEqual(second.players[1].hand,[])

    def test_draw_then_evolution_without_new_turn(self):
        b=Battle(self.a,self.b,seed=15,force_first=0)
        b.current=0;b.turn=4;b._in_turn=True
        p=b.players[0]
        basic=Card('basic','Basic','pokemon',hp=60,points=1,element='water')
        evolved=Card('stage1','Stage 1','pokemon',stage=1,evolves_from='Basic',hp=100,points=1,element='water',attacks=(Attack('Hit',('water',),70),))
        research=Card('r','Research','supporter',effect='research')
        p.active=InPlay(basic,entered_at=0,energy=['water'])
        p.bench=[];p.turns_taken=3;p.hand=[research];p.deck=[evolved]
        p.energy_used=False
        planned=draw_candidate(b)
        self.assertEqual(planned,(('trainer','research',None),))
        agent=MagicMock();agent.line_map={}
        _resume(agent,b,planned)
        self.assertEqual(p.active.card,evolved)
        self.assertEqual(p.active.evolved_at,4)
        self.assertEqual(b.turn,4);self.assertTrue(p.supporter_used);self.assertFalse(p.energy_used)
        agent._after_setup.assert_called_once_with(b)

    def test_combined_cyrus_energy_retreat_preview(self):
        b=Battle(self.a,self.b,seed=17,force_first=0)
        b.current=0;b.turn=4;b._in_turn=True
        p,f=b.players
        p.active=InPlay(self.a[0],energy=['water'],entered_at=0)
        p.bench=[InPlay(self.a[4],entered_at=0)]
        p.hand=[Card('c','Cyrus','supporter',effect='cyrus')]
        f.bench=[InPlay(self.b[0],damage=20,entered_at=0)]
        v=_public_preview(b)
        original=deepcopy(b.players)
        for action in (('trainer','cyrus',1),('energy','',1),('retreat','',1)):
            v=_advance(v,action)
            self.assertIsNotNone(v)
        self.assertTrue(v.players[0].supporter_used and v.players[0].energy_used and v.players[0].retreated)
        self.assertEqual(v.players[1].active.damage,20)
        self.assertEqual(b.players,original)

    def test_deterministic_bounded_game_runs(self):
        args=dict(games=16,seed=42000000,keep_replay=False,collect_details=False,collect_outcomes=True,agent_mode='strategic',agent_factories=factories(versus(self.policy,None)))
        x=run_technical_batch(self.a,self.b,('water',),('water',),**args)
        y=run_technical_batch(self.a,self.b,('water',),('water',),**args)
        self.assertEqual(x['failed'],0,x['errors'])
        self.assertEqual(y['failed'],0,y['errors'])
        self.assertEqual(x['round_outcomes'],y['round_outcomes'])
        self.assertEqual(x['pilot_counts'],y['pilot_counts'])
        count=x['pilot_counts']['left']
        self.assertGreater(count.get('combo_searches',0),0)
        self.assertLessEqual(count['combo_searches'],16*MAX_SEARCHES)
        self.assertLessEqual(count['combo_pairs'],count['combo_searches']*SAMPLES*2)
        self.assertEqual(count.get('combo_invalid',0),0)
        self.assertNotEqual(policy_id(self.base),policy_id(self.policy))
        self.assertEqual(describe(self.policy)['combo_reference'],policy_id(self.base))


    def test_fast_draw_is_separate_and_preserves_competing_supporter(self):
        b=Battle(self.a,self.b,seed=15,force_first=0)
        b.current=0;b.turn=4;b._in_turn=True
        p=b.players[0]
        basic=Card('basic','Basic','pokemon',hp=60,points=1,element='water')
        evo=Card('stage1','Stage 1','pokemon',stage=1,evolves_from='Basic',hp=100,points=1,element='water',attacks=(Attack('Hit',('water',),70),))
        research=Card('r','Research','supporter',effect='research')
        cyrus=Card('c','Cyrus','supporter',effect='cyrus')
        p.active=InPlay(basic,entered_at=0,energy=['water'])
        p.bench=[];p.turns_taken=3;p.hand=[research,cyrus];p.deck=[evo]
        policy=fast_draw_policy(self.base)
        self.assertNotEqual(policy_id(policy),policy_id(self.base))
        self.assertEqual(describe(policy)['fast_reference'],policy_id(self.base))
        with patch('sequence_pilot.SequencePilot._after_setup') as suffix:
            a=make_agent({},policy)
            a._after_setup(b)
            self.assertEqual(p.active.card,basic)
            self.assertFalse(p.supporter_used)
            p.hand=[research]
            a._after_setup(b)
            self.assertEqual(p.active.card,evo)
            self.assertTrue(p.supporter_used)
            self.assertEqual(a.pilot_counts['fast_draw'],1)
            self.assertEqual(suffix.call_count,2)

    def test_reference_comparison(self):
        get,core,base,opt,rivals=EvolutionTests().setup_data()
        with patch('sequence_benchmark._compiler',return_value=get):
            result=benchmark(base,{'focus':2},['water'],['focus'],core,core,rivals,
                             policies=[self.policy,self.base,fast_draw_policy(self.base)],seed=21,games=32,workers=1,objective='competitive')
        c=result['combo_comparison']
        self.assertTrue(c['paired'])
        self.assertEqual(c['delta'],-result['rows'][1]['comparison']['delta'])
        self.assertTrue(result['fast_comparison']['paired'])


if __name__=='__main__':unittest.main()

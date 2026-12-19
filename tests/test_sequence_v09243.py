import unittest
from unittest.mock import patch
from battle_engine import Card,Attack
from battle_audit import assert_state
from sequence_pilot import SequencePilot,_preview
from sequence_benchmark import benchmark
from deck_pilot import planner_from_adaptive,describe,factories,versus
from deck_checkpoint import export_checkpoint,restore_checkpoint
from deck_search import SearchPaused,SearchRunner
from deck_memory import read
from training_agent import Profile
from self_play import entry
from action_adaptive import fit_adaptive
import test_adaptive_v09232 as adaptive_tests
import test_pilot_v0921 as pilot_tests
import test_evolution_v0919 as evolution_tests
from test_ablation_v09211 import varied
from test_match_diagnostics import deck
from batch_runner import run_technical_batch


class SequenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model=fit_adaptive(adaptive_tests.AdaptiveTests().labels());cls.profile=Profile(energy=True,mobility=True,trainer=True)
        cls.adaptive=entry('adaptativa',cls.profile.export(),cls.model);cls.policy=planner_from_adaptive(cls.adaptive)
    def agent(self):return SequencePilot({},self.profile,self.model)
    def test_joint_energy_leaf_retreat_and_public_preview(self):
        b,p,_=pilot_tests.PilotTests().fixture();b.turn=2;p.energy_used=False;p.bench[0].energy=[]
        ai=self.agent();old=p.active;incoming=p.bench[0];rng=b.rng.getstate();log=list(b.log);hand=list(p.hand)
        before=ai._plans(b,1)
        self.assertTrue(any(x['attach']==1 and x['leaf'] and x['dest']==1 and x['damage']==100 for x in before))
        self.assertEqual((old.energy,incoming.energy,p.hand,b.log,b.rng.getstate()),([],[],hand,log,rng))
        # Different hidden contents cannot affect the planner's candidates.
        foe=b.players[1];foe.hand.reverse();foe.deck.reverse()
        self.assertEqual(before,ai._plans(b,1));self.assertEqual(_preview(b).players[1].hand,[])
        ai._leaf_retreat_when_useful(b);self.assertIs(p.active,incoming);self.assertTrue(p.energy_used and p.retreated and p.supporter_used);self.assertEqual(incoming.energy,['water']);self.assertEqual(old.energy,[])
        self.assertEqual(ai.pilot_counts['sequence_committed'],1);self.assertEqual(ai.pilot_counts['sequence_attach'],1);assert_state(b)
    def test_locked_cards_and_healing(self):
        b,p,_=pilot_tests.PilotTests().fixture();ai=self.agent();p.trainer_locked=True
        self.assertFalse(any(x['leaf'] for x in ai._plans(b,None)))
        ai._leaf_retreat_when_useful(b);self.assertFalse(p.retreated)
        b,p,_=pilot_tests.PilotTests().fixture('potion');p.active.damage=40;p.active.energy=['water'];p.bench=[]
        ai=self.agent();ai._leaf_retreat_when_useful(b);self.assertEqual(p.active.damage,20);self.assertEqual(ai.pilot_counts['sequence_heal'],1);assert_state(b)
    def test_deterministic_games_and_policy_identity(self):
        a=varied();a[-4:]=[Card('leaf','Leaf','supporter',effect='leaf')]*2+[Card('speed','X Speed','item',effect='x_speed')]*2
        kw=dict(games=32,seed=310000041,keep_replay=False,collect_details=False,collect_outcomes=True,diagnose=True,agent_mode='strategic',agent_factories=factories(versus(self.policy,None)))
        x=run_technical_batch(a,deck('B'),('water',),('water',),**kw);y=run_technical_batch(a,deck('B'),('water',),('water',),**kw)
        self.assertFalse(x['failed'],x['errors']);self.assertEqual(x['round_outcomes'],y['round_outcomes']);self.assertEqual(x['pilot_counts'],y['pilot_counts']);self.assertGreater(x['pilot_counts']['left']['sequence_committed'],0);self.assertEqual(x['pilot_counts']['right'],{});self.assertNotEqual(describe(self.policy)['id'],describe(self.adaptive)['id'])
        print('Sequence synthetic:',x['outcomes'],x['pilot_counts']['left'])
    def test_benchmark_resume_fixed_rival(self):
        get,core,base,opt,rivals=evolution_tests.EvolutionTests().setup_data();args=(base,{'focus':2},['water'],['focus'],core,core,rivals);kw=dict(policies=[None,self.adaptive,self.policy],seed=21,games=32,workers=1,objective='competitive');state={}
        with patch('sequence_benchmark._compiler',return_value=get):
            with self.assertRaises(SearchPaused):benchmark(*args,**kw,state=state,seconds=0)
            resumed=restore_checkpoint(export_checkpoint('sequence','fixture',state),'sequence','fixture')
            x=benchmark(*args,**kw,state=resumed);y=benchmark(*args,**kw)
        self.assertEqual(x['rows'],y['rows']);self.assertEqual(x['records'],y['records']);self.assertEqual(x['new_games'],64);self.assertEqual(x['cached_screens'],1);self.assertEqual(y['new_games'],96)
        self.assertTrue(all(p['games_per_second']>0 for p in y['performance']))
        self.assertEqual(sum(p['new_games'] for p in x['performance']),64)
        cached=[p for p in x['performance'] if p['cached_screens']]
        self.assertEqual(len(cached),1)
        self.assertIsNone(cached[0]['games_per_second'])
        self.assertIsNone(cached[0]['wall_seconds'])
        self.assertTrue(all(r['comparison']['paired'] for r in x['rows'][1:]));self.assertTrue(all(r['screen']['rivals'][0]['pilot_counts']['right']=={} for r in x['rows']))
        self.assertEqual(len(read(__import__('json').dumps(x).encode())['records']),3)
        print('Benchmark synthetic:',[(r['policy']['name'],r['screen']['wins']) for r in y['rows']])

if __name__=='__main__':unittest.main()

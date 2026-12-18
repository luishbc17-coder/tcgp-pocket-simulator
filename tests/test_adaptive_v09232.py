import unittest
from unittest.mock import patch
from dataclasses import replace
from collections import Counter
from learning_cycle import partition
from action_adaptive import _rows,fit_adaptive,score,VARIANTS
from action_learning import validate_model
from action_explore import ExplorationPilot
from action_uncertainty import sample_future,blockers
from deck_pilot import describe,factories
from self_play import entry
from training_agent import Profile
from batch_runner import run_technical_batch
from battle_audit import AuditedBattle
from test_action_learning_v0922 import example
from test_ablation_v09211 import varied
from test_match_diagnostics import deck
import test_evolution_v0919 as evolution_tests
from deck_lab import _screen
from deck_evolution import optimize_deck

class AdaptiveTests(unittest.TestCase):
    def labels(self):
        return [example(i+100*j,'energy',deck=d,rival=r) for j,(d,r) in enumerate([('a','b'),('b','c'),('c','a'),('d','e')]) for i in range(30)]
    def test_calibration_odd_scores_and_no_leak(self):
        m=fit_adaptive(self.labels());self.assertEqual(m,fit_adaptive(self.labels()))
        h=m['heads']['energy'];self.assertTrue(h['calibration_supported']);self.assertEqual(len(h['adaptive']['candidates']),len(VARIANTS))
        self.assertIsNone(m['heads']['tactic']['adaptive']['cutoff'])
        v=[.5,-.2]+[.1]*22
        self.assertAlmostEqual(score(h,v),-score(h,[-x for x in v]))
        train,reserve=partition(_rows(self.labels(),'energy'))
        self.assertEqual(h['reserved_games'],len(reserve))
        self.assertTrue(all(f['train_games']==sum(f['deck'] not in key[:2] for key in train) for f in h['deck_cv']))
        with self.assertRaises(ValueError):validate_model(dict(m,adaptive_schema=3))
    def test_audited_draw_order(self):
        a=varied();b=deck('B');a=list(a);a[-1]=replace(a[-1],effect='serenas_choice',name='Serena')
        game=AuditedBattle(a,b,seed=72);old=[(list(p.hand),Counter(p.deck)) for p in game.players]
        self.assertEqual(blockers(game),[]);self.assertEqual(sample_future(game,99,True),('draw_order',[]))
        self.assertEqual(old,[(list(p.hand),Counter(p.deck)) for p in game.players])
        a[-1]=replace(a[-1],effect='pokedex',name='Pokedex');self.assertIn('trainer:pokedex',blockers(AuditedBattle(a,b,seed=72)))
    def test_pilot_executes_and_preserves_determinism(self):
        model=fit_adaptive(self.labels());h=model['heads']['energy'];h['adaptive'].update(variant='linear_equal',weights=[-3.]+[0.]*23,cutoff=.01)
        p=Profile(mobility=True,energy=True,trainer=True,margin=16,damage_guard=0);policy=entry('test',p.export(),model)
        kw=dict(games=24,seed=81,keep_replay=False,collect_details=False,collect_outcomes=True,agent_modes=('strategic','strategic'),agent_factories=factories(policy))
        x=run_technical_batch(varied(),deck('B'),('water',),('water',),**kw);y=run_technical_batch(varied(),deck('B'),('water',),('water',),**kw)
        self.assertFalse(x['failed'],x['errors']);self.assertEqual(x['round_outcomes'],y['round_outcomes']);self.assertGreater(sum(z.get('energy_overrides',0) for z in x['pilot_counts'].values()),0)
    def test_deck_evaluation_policy_and_pinned_cards(self):
        get,core,base,opt,rivals=evolution_tests.EvolutionTests().setup_data();model=fit_adaptive(self.labels());p=Profile(mobility=True,energy=True,trainer=True);policy=entry('test',p.export(),model)
        screen=_screen(base,('water',),[('rival',rivals[0]['cards'],('water',))],{},get,23,games_per_rival=8,paired=True,pilot_entry=policy)
        self.assertEqual(screen['pilot_policy'],describe(policy));self.assertTrue(all(side in screen['rivals'][0]['pilot_counts'] for side in ('left','right')))
        with patch('deck_evolution._compiler',return_value=get):
            r=optimize_deck([opt],{'focus':2},core,core,opponents=rivals,budget=100,seed=12,objective='competitive',pilot_entry=policy)
        self.assertEqual(r['pilot_policy'],describe(policy));self.assertTrue(all(x['cards']['focus']==2 and x['screen']['pilot_policy']==describe(policy) for x in r['finalists']));self.assertLessEqual(r['charged_games'],100)
        print('Montador adaptive',r['completed_games'],'games',r['candidates'],'candidates')

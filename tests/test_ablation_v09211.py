import json
import unittest
from unittest.mock import patch
from battle_engine import Card,Attack,InPlay
from battle_audit import AuditedBattle
from batch_runner import run_technical_batch
from match_diagnostics import MatchObserver
from pilot_ablation import benchmark_ablation, factorial_effects, energy_counterfactual, decision_counterfactual
from pilot_ablation_agents import AblationPilot,AttackOnly
from test_match_diagnostics import deck


def varied():
    return [Card(f'a{i}',f'A{i}','pokemon',hp=60+20*(i%4),retreat=1+i%2,points=1,element='water',attacks=(Attack('Hit',('water',)*(1+i%3),20+30*(i%3)),)) for i in range(8) for _ in range(2)]+deck('a')[-4:]

class AblationTests(unittest.TestCase):
    def test_factorial_signs(self):
        from pilot_ablation import MODES
        s={c:{'games':100,'wins':20+10*int(c[0])+5*int(c[1])} for c in MODES}
        effects=factorial_effects(s)
        self.assertAlmostEqual(effects['M'],.1);self.assertAlmostEqual(effects['E'],.05)
        for k in ('A','ME','MA','EA','MEA'):self.assertAlmostEqual(effects[k],0)
    def test_actual_factorial_holdout_and_replay(self):
        a,b=varied(),deck('b',('water',),40)
        left={'name':'A','cards':{'a':20},'energy_types':['water']}; right={'name':'B','cards':{'b':20},'energy_types':['water']}
        with patch('pilot_ablation.load_compiled_deck',side_effect=lambda payload,raw:a if payload['name']=='A' else b):
            r=benchmark_ablation(left,{'B':right},[],games=16,seed=81,focus_ids=['a0'])
        self.assertEqual(r['completed'],160);self.assertEqual(r['configured'],160)
        self.assertEqual(len(r['screens']),8);self.assertTrue(all(r['complete'].values()))
        self.assertTrue(all(v['overall']['paired'] for v in r['contrasts'].values()))
        self.assertEqual(r['holdout']['seed'],10000081); self.assertEqual(r['holdout']['candidate'],r['selected'])
        self.assertTrue(r['replay_cases']);case=r['replay_cases'][0]
        self.assertTrue(case['verified']);self.assertEqual(case['round_offset'],7)
        self.assertEqual(case['seed'],88);self.assertTrue(case['old']['agent_decisions']['left'])
        self.assertTrue(case['first_divergence']);self.assertLessEqual(r['counterfactual_games_attempted'],2)
        for code,mode in [('000','strategic'),('110','decision_v0921')]:
            batch=run_technical_batch(a,b,('water',),('water',),games=16,seed=81,keep_replay=False,collect_details=False,collect_outcomes=True,agent_modes=(mode,'strategic'))
            self.assertEqual(batch['round_outcomes'],r['screens'][code]['rivals'][0]['round_outcomes'])
        json.dumps(r)
        print('Ablation synthetic:',{k:s['wins'] for k,s in r['screens'].items()},'holdout:',r['holdout']['status'],'replays:',[(x['seed'],x['decision_counterfactual']['status']) for x in r['replay_cases']])
    def test_energy_branch_exact_prefix(self):
        r=energy_counterfactual(varied(),deck('b',('water',),60),('water',),('water',),{},81,1,'decision_v0921')
        self.assertEqual(r['status'],'verified',r);self.assertEqual(r['decision'],'energy');self.assertTrue(r['verified']);self.assertNotEqual(r['chosen_index'],r['legacy_index']);self.assertEqual(r['runs_attempted'],2)
        self.assertNotIn('state',r);json.dumps(r)
    def test_mobility_observation(self):
        b=AuditedBattle(deck('a'),deck('b'),seed=7,force_first=0)
        b.begin_turn();p=b.players[0]
        p.active=InPlay(Card('x','X','pokemon',hp=80,retreat=1,element='water',points=1,attacks=(Attack('Hit',('water',),30),)),energy=['water'])
        p.bench=[InPlay(Card('y','Y','pokemon',hp=80,element='water',points=1,attacks=(Attack('Hit',('water',),30),)))];p.retreat_discount=1
        obs=b.match_observer=MatchObserver(b,0)
        b.retreat(p.bench[0]);b.end_turn();b.begin_turn();b.end_turn();b.begin_turn()
        obs.finish(b)
        self.assertEqual(obs.mobility['retreats'],1);self.assertEqual(obs.mobility['energy_paid'],0)
        self.assertEqual(obs.mobility['temporary_discount_energy_saved'],1);self.assertEqual(obs.mobility['retreats_from_payable_attack_without_resolved_attack'],1)
        self.assertEqual(obs.mobility['former_active_survived_to_next_own_turn'],1)
    def test_four_factor_subset(self):
        a,b=deck('a'),deck('b');left={'name':'A','cards':{'a':20},'energy_types':['water']};right={'name':'B','cards':{'b':20},'energy_types':['water']}
        with patch('pilot_ablation.load_compiled_deck',side_effect=lambda payload,raw:a if payload['name']=='A' else b):
            r=benchmark_ablation(left,{'B':right},[],games=4,include_attack=False,confirm=False,replay_limit=0)
        self.assertEqual(set(r['screens']),{'000','100','010','110'});self.assertEqual(r['completed'],16);self.assertIsNone(r['holdout']);self.assertEqual(set(r['factorial_effects']),{'M','E','ME'})
    def test_attack_extension_conservative(self):
        b=AuditedBattle(deck('a'),deck('b'),seed=7,force_first=0); b.begin_turn();p=b.players[0]
        small=Attack('Small',(),10); big=Attack('Big',(),50)
        p.active=InPlay(Card('x','X','pokemon',hp=80,element='water',attacks=(small,big)))
        ai=AttackOnly();ai._context_battle=b
        self.assertEqual(ai._choose_attack(b,[small,big]),big)
        with patch('pilot_ablation_agents.StrategicAgentV097._choose_attack',return_value=small):
            self.assertEqual(ai._choose_attack(b,[small,big]),big);self.assertEqual(ai.pilot_counts['attack_changed_from_legacy'],1)
        self.assertEqual(ai._choose_attack(b,[small]),small)

if __name__=='__main__':unittest.main()

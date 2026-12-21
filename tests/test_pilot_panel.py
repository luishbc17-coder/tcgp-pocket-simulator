import unittest
from unittest.mock import patch

from pilot_panel import benchmark_panel
from test_evolution_v0919 import EvolutionTests


class PilotPanelTests(unittest.TestCase):
    def setup_panel(self):
        get,core,base,opt,rivals=EvolutionTests().setup_data()
        other=dict(base);other['g']=other.pop('f')
        players={'a':opt,'b':dict(opt,cards=other)}
        opponents={'r':rivals[0]}
        def compile(payload,_):
            return [get(k)[0] for k,n in payload['cards'].items() for _ in range(n)]
        return players,opponents,core,compile

    def test_fixed_panel_real_games(self):
        players,rivals,core,compile=self.setup_panel()
        with patch('pilot_panel.load_compiled_deck',side_effect=compile):
            r=benchmark_panel(players,rivals,core,{'old':'strategic','new':'planning'},
                              reference='old',games=4,seed=11)
        self.assertEqual(r['planned_games'],16)
        self.assertEqual(r['completed_games'],16)
        self.assertTrue(r['comparisons']['new']['overall']['paired'])
        self.assertEqual(set(r['comparisons']['new']['by_deck']),{'a','b'})
        self.assertFalse(r['production_ready'])
        manifest=r['manifest']
        self.assertEqual(len(manifest['source_sha256']),64)
        self.assertEqual(manifest['rival_policy'],'strategic')
        for a,b in zip(r['screens']['old']['rivals'],r['screens']['new']['rivals']):
            self.assertEqual(a['deck_signatures'],b['deck_signatures'])
            self.assertEqual(a['round_seed'],b['round_seed'])
            self.assertEqual(a['policy_ids'][1],b['policy_ids'][1])
            self.assertNotEqual(a['policy_ids'][0],b['policy_ids'][0])

    def test_rejects_duplicate_and_over_budget(self):
        players,rivals,core,compile=self.setup_panel()
        with self.assertRaises(ValueError):
            benchmark_panel(players,rivals,core,{'a':'strategic','b':None},reference='a',games=4)
        with patch('pilot_panel.load_compiled_deck',side_effect=compile):
            with self.assertRaises(ValueError):
                benchmark_panel({'a':players['a'],'b':players['a']},rivals,core,
                    {'a':'strategic','b':'planning'},reference='a',games=4)
        with self.assertRaises(ValueError):
            benchmark_panel(players,{str(i):rivals['r'] for i in range(5)},core,
                {'a':'strategic','b':'planning'},reference='a',games=1000)

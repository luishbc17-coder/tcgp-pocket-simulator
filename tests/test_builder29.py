from unittest import TestCase
from unittest.mock import MagicMock, patch
from types import SimpleNamespace
from builder29 import discover, explore
from builder13_ui import render_discovery


class DiscoveryTests(TestCase):
    def setUp(self):
        self.base = dict(name='base', cards=dict.fromkeys('abcdefghij', 2), energy_types=['water'])
        self.panel = dict(options=[self.base], overall=dict(wins=[3]), policy='test',
                          rivals=[1], seed=10**10, count=16)

    def test_candidates(self):
        catalog = {i: dict(name=i, type='Trainer') for i in self.base['cards']}
        for i in 'kKlmn':
            catalog[i] = dict(name=i, type='Pokémon', stage='Basic')
        def compile_one(raw):
            i = raw['name']
            attack = SimpleNamespace(cost=['fire' if i == 'n' else 'water'], damage=40,
                                     effect={'l':'zone_water_to_two_bench','m':'draw_1'}.get(i,''))
            return SimpleNamespace(kind='pokemon', stage=0, attacks=[attack], hp=80,
                                   retreat=1, points=1, ability='', effect='')
        with patch('builder29.compile_card', compile_one), patch('builder29.load_compiled_deck'), patch('builder29.validate_deck'):
            opts = [self.base, {'cards': {'K':1}}]
            trials = discover(opts, self.base, {'a':2}, catalog)
            self.assertEqual([t['added'] for t in trials], ['l','m'])
            self.assertEqual(len(discover([self.base], self.base, {}, catalog)), 3)
            self.assertFalse(discover(opts, self.base, self.base['cards'], catalog))
            for t in trials:
                self.assertEqual(t['option']['cards']['a'], 2)
                self.assertEqual(sum(t['option']['cards'].values()), 20)
                self.assertEqual(t['option']['energy_types'], ['water'])

    @patch('builder29.lab11.unpack', return_value=(b'', None))
    @patch('builder29.lab11.read_snapshot', return_value=({'cards.json':'[]'}, []))
    @patch('builder29.discover')
    def test_decision(self, discover_mock, *_):
        alt = dict(self.base, name='alt')
        for score, upper, accepted in [(4,-1,False),(6,1,False),(6,0,False),(6,-1,True)]:
            discover_mock.return_value = [dict(option=alt, added='X', removed='a', role='Suporte')]
            seeds = []
            def simulate(raw, req):
                seeds.append(req['seed'])
                return dict(overall=dict(games=req['count'], wins=[5,score],
                            comparisons=[dict(delta_pp=-4, ci_pp=[-8,upper])]), matchups=[])
            with patch('builder12.isolated', side_effect=simulate):
                report = explore(b'', self.panel, {})
            self.assertEqual(report['recommended'], accepted)
            self.assertEqual(report['selected'], alt if accepted else self.base)
            self.assertEqual(len(set(seeds)), 2 if score > 5 else 1)
            self.assertTrue(all(0 <= s < self.panel['seed'] for s in seeds))
            st = MagicMock()
            st.session_state = {}
            st.button.return_value = True
            with patch('builder29.explore', return_value=report):
                render_discovery(st, b'', self.panel, {})
            self.assertEqual('deck_lab_draft' in st.session_state, accepted)

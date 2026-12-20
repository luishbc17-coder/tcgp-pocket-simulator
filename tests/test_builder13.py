from unittest import TestCase
from unittest.mock import MagicMock, patch

import builder13
from builder13_ui import render_trials


class SwapTests(TestCase):
    def setUp(self):
        self.catalog = {k: dict(name=k, type='Trainer') for k in 'abcdefghijklm'}
        self.catalog['a']['type'] = 'Pokémon'
        self.cards = dict.fromkeys('abcdefghij', 2)
        self.options = [dict(name='base', cards=self.cards, energy_types=['water']),
                        dict(name='other', cards=dict(self.cards, a=1, b=1, k=1, l=1),
                             energy_types=['water'])]
        self.data = dict(options=self.options, overall=dict(wins=[6, 4], games=8),
                         rivals=[3], count=8, seed=10**10)

    def test_one_copy_fixed_and_pokemon_preserved(self):
        swaps = builder13.propose(self.data, {'b': 1}, self.catalog)
        self.assertEqual(len(swaps), 2)
        for swap in swaps:
            trial = swap['option']['cards']
            self.assertEqual((trial['a'], trial['b'], sum(trial.values())), (2, 1, 20))
        self.assertEqual(self.cards['b'], 2)
        self.assertFalse(builder13.propose(self.data, {'b': 2}, self.catalog))

    def test_no_alternate_print_or_zone(self):
        for k in 'kl':
            self.catalog[k]['name'] = 'c'
        self.assertFalse(builder13.propose(self.data, {}, self.catalog))
        self.catalog['k']['name'] = 'k'
        self.options[1]['energy_types'] = ['fire']
        self.assertFalse(builder13.propose(self.data, {}, self.catalog))

    def test_skip_repeated_list(self):
        self.options[1]['cards'] = dict(self.cards, b=1, k=1)
        self.assertFalse(builder13.propose(self.data, {}, self.catalog))

    @patch('builder12.isolated')
    def test_fresh_seeds_and_interval_direction(self, run):
        run.return_value = dict(overall=dict(comparisons=[
            dict(a=0, b=1, ci_pp=[-9, -1], delta_pp=-5),
            dict(a=0, b=2, ci_pp=[-4, 0], delta_pp=-2),
            dict(a=1, b=2, ci_pp=[1, 7], delta_pp=3)]))
        report = builder13.confirm(b'', self.data, {}, self.catalog)
        request = run.call_args.args[1]
        self.assertEqual(request['seed'], 10**10-1000000)
        self.assertEqual(request['rivals'], [3])
        self.assertEqual([c['supported'] for c in report['changes']], [True, False])
        self.assertEqual(report['changes'][0]['ci_pp'], [1, 9])

    @patch('builder12.isolated')
    def test_ui_discard_on_change(self, run):
        st = MagicMock()
        st.session_state = {}
        st.button.side_effect = [True, False, False, False]
        run.side_effect = lambda raw, req: dict(options=req['options'], overall=dict(
            comparisons=[dict(a=0, b=i, ci_pp=[-5, 5], delta_pp=0) for i in (1, 2)],
            games=8, wins=[4, 4, 4]))
        render_trials(st, b'', self.data, {}, self.catalog)
        self.data['seed'] = 1
        render_trials(st, b'', self.data, {}, self.catalog)
        self.assertEqual(st.download_button.call_count, 3)
        self.assertNotIn('deck_lab_draft', st.session_state)

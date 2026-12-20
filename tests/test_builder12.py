from importlib.util import find_spec
from unittest import TestCase, skipUnless
from unittest.mock import MagicMock, patch

import builder12 as b
from builder12_ui import render_comparison


def games(*outcomes):
    return [dict(seed=200, offset=i, outcomes=list(pair)) for i, pair in enumerate(outcomes)]


class BuilderTests(TestCase):
    def test_no_leader_on_tie_or_small_difference(self):
        for rows in [games(('left','left')), games(('left','right'))]:
            self.assertIsNone(b.summarize(rows, 2)['leader'])

    def test_dominance_requires_every_pair(self):
        rows = games(*[('right','left','draw')]*64)
        self.assertEqual(b.summarize(rows, 3)['leader'], 1)
        rows = games(*[('right','left','left')]*64)
        self.assertIsNone(b.summarize(rows, 3)['leader'])

    def test_single_option(self):
        stats = b.summarize(games(('draw',), ('left',)), 1)
        self.assertEqual(stats['wins'], [1])
        self.assertIsNone(stats['leader'])

    def test_duplicate_or_incomplete(self):
        rows = games(('left','right'))
        with self.assertRaises(ValueError):
            b.summarize(rows+rows, 2)
        with self.assertRaises(ValueError):
            b.summarize(rows, 3)

    def test_invalid_panel(self):
        for panel in ([], [0,0], [-1], [42]):
            with self.assertRaises(ValueError):
                b.run(b'', [{}], panel, 8, 42)

    def test_results_are_bound_to_settings(self):
        st = MagicMock()
        st.session_state = {}
        st.multiselect.return_value = [1]
        st.selectbox.return_value = 8
        st.number_input.return_value = 50
        st.button.side_effect = [True, False]
        options = [dict(name='A', cards={}, energy_types=['water'])]
        result = dict(overall=b.summarize(games(('left',)), 1), matchups=[])
        with patch.object(b.lab11, 'read_snapshot', return_value=({}, [{}, {}])), \
                patch.object(b, 'isolated', return_value=result):
            render_comparison(st, options)
            st.number_input.return_value = 51
            render_comparison(st, options)
            st.download_button.assert_called_once()

    @skipUnless(find_spec('streamlit'), 'UI smoke test on CI')
    def test_empty_upload(self):
        from streamlit.testing.v1 import AppTest
        app = AppTest.from_string('import streamlit as st\nfrom builder12_ui import render_comparison\nrender_comparison(st, [])').run()
        self.assertFalse(app.exception)

import unittest
from unittest.mock import patch
from checkpoint_trial_backend import select_structural_trial
from tools import structural504
from tools.structural509 import TASKS

class RouteTests(unittest.TestCase):
    def test_supported(self):
        with patch('checkpoint_trial_backend.structural_unavailable_reason',return_value=None),patch('checkpoint_trial_backend.run_structural_trial',return_value={'seed':1}) as fast,patch('checkpoint_trial_backend.run_checkpoint_trial') as ref:
            result=select_structural_trial(('args',))
        self.assertEqual(result['backend']['used'],'structural')
        fast.assert_called_once();ref.assert_not_called()
    def test_unavailable_before_match(self):
        with patch('checkpoint_trial_backend.structural_unavailable_reason',return_value='fixture'),patch('checkpoint_trial_backend.run_structural_trial') as fast,patch('checkpoint_trial_backend.run_checkpoint_trial',return_value={'seed':1}) as ref:
            result=select_structural_trial(('args',))
        self.assertEqual(result['backend'],dict(requested='structural',used='checkpoint',fallback_reason='fixture'))
        fast.assert_not_called();ref.assert_called_once()
    def test_invariant_failure_not_retried(self):
        with patch('checkpoint_trial_backend.structural_unavailable_reason',return_value=None),patch('checkpoint_trial_backend.run_structural_trial',side_effect=ValueError('parity')) as fast,patch('checkpoint_trial_backend.run_checkpoint_trial') as ref:
            with self.assertRaisesRegex(ValueError,'parity'):select_structural_trial(('args',))
        fast.assert_called_once();ref.assert_not_called()
    def test_new_schedule(self):
        prior=sum([structural504.schedule(start,seed) for start,seed in ((795000000,489731),(796000000,494731),(797000000,499731),(798000000,504732))],[])
        def pairs(rows):return {(r[0],r[1],*sorted(r[2:4])) for r in rows}
        self.assertFalse(pairs(TASKS)&pairs(prior))
        self.assertEqual(len({r[4] for r in TASKS}),8)

class StreamlitRouteTests(unittest.TestCase):
    def test_explicit_checkbox_and_fallback_display(self):
        from streamlit.testing.v1 import AppTest
        app=AppTest.from_string("""
from unittest.mock import patch
from ismcts_trial_ui import render_ismcts_trial
fixture={'energy_types':['fire']}
def reference(*args,**kwargs):
    assert 'structural' not in kwargs
    return dict(result={'outcome':'left'},decisions=[],simulations=1,elapsed_seconds=1.0)
def candidate(*args,**kwargs):
    assert kwargs['structural'] is True
    return dict(reference(),backend=dict(requested='structural',used='checkpoint',fallback_reason='fixture fallback'))
with patch('matchup_compatibility.load_compiled_deck',return_value=[]),patch('gameplay_catalog.evolution_line_map',return_value={}),patch('ismcts_rolling_trial.rolling_trial_match',side_effect=reference),patch('checkpoint_trial_backend.checkpoint_trial_match',side_effect=candidate):
    render_ismcts_trial(fixture,fixture,{},123)
""",default_timeout=30).run()
        self.assertFalse(app.exception)
        app.radio(key='ismcts409_mode').set_value('rolling').run()
        self.assertFalse(app.checkbox(key='ismcts509_structural').value)
        app.button(key='ismcts394_run').click().run()
        self.assertFalse(app.exception);self.assertEqual(len(app.metric),3)
        app.checkbox(key='ismcts509_structural').check().run()
        self.assertEqual(len(app.metric),0)
        app.button(key='ismcts394_run').click().run()
        self.assertFalse(app.exception)
        self.assertTrue(any('fixture fallback' in w.value for w in app.warning))
        self.assertEqual(app.session_state['ismcts394_result'][1]['backend']['used'],'checkpoint')

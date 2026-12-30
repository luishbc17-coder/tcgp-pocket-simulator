"""Release smoke: real application route, manual activation, unchanged default."""
import json,unittest
from pathlib import Path
from unittest.mock import patch
from streamlit.testing.v1 import AppTest

class ReleaseUI(unittest.TestCase):
    def test_runtime_bound_and_default(self):
        import ismcts_rolling_trial as rolling
        from batch_runner import MODE_AGENTS
        self.assertEqual(rolling.MAX_ROLLING_ROLLOUTS,5377)
        self.assertNotIn("rolling399",MODE_AGENTS)
        self.assertNotIn("guarded379",MODE_AGENTS)
        self.assertTrue(Path(rolling.__file__).resolve().is_relative_to(Path.cwd().resolve()))

    def test_duel_panel_manual(self):
        from meta_decks import get_preset
        result=dict(seed=20261116,result=dict(outcome="left",points=3,energy=2,turn=12),
            decisions=[],simulations=1,elapsed_seconds=0.05,policy="rolling399",experimental=True,max_roots=4)
        with patch("ismcts_rolling_trial.rolling_trial_match",return_value=result) as run:
            app_path=Path(__file__).resolve().parents[1]/"web_app.py"
            self.assertTrue(app_path.is_file(),app_path)
            app=AppTest.from_file(str(app_path),default_timeout=90).run()
            self.assertFalse(app.exception,app.exception)
            deck=get_preset("glaceon_ex_vaporeon")
            app.session_state["counts"]=dict(deck["cards"])
            app.session_state["energy"]=list(deck["energy_types"])
            app.radio(key="main_view_v0933").set_value("Duelo").run()
            self.assertFalse(app.exception,app.exception)
            self.assertEqual(app.selectbox(key="policy_choice_v09").value,"strategic")
            app.radio(key="opponent_mode").set_value("Espelhar meu deck (depuração)").run()
            self.assertFalse(app.exception,app.exception)
            self.assertEqual(app.radio(key="ismcts409_mode").value,"single")
            app.radio(key="ismcts409_mode").set_value("rolling").run()
            self.assertFalse(app.exception,app.exception)
            run.assert_not_called()
            app.button(key="ismcts394_run").click().run()
            self.assertFalse(app.exception,app.exception)
            run.assert_called_once()
            self.assertEqual(app.selectbox(key="policy_choice_v09").value,"strategic")
            self.assertTrue(any(x.label=="Simulações" and x.value=="1" for x in app.metric))
            app.radio(key="ismcts409_mode").set_value("single").run()
            self.assertFalse(app.exception,app.exception)
            self.assertEqual(run.call_count,1)
            self.assertFalse(any(x.label=="Simulações" and x.value=="1" for x in app.metric))
if __name__=="__main__":unittest.main()

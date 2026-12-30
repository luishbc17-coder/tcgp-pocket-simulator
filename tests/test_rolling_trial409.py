import json,unittest,importlib.util
from unittest.mock import patch
from collections import Counter
from test_teacher350 import TestEngine,Rival
from test_tactics330 import Prior,snapshot
from test_rolling399 import ThreeTurns
from tools.rolling404 import compare
from tools.analysis409 import jobs,WORKERS,N,validate_source,MAIN_SHA,NEURAL195_SHA,FROZEN_HASH
from ismcts_rolling_trial import run_rolling_trial,assert_rolling_parity,MAX_ROLLING_ROLLOUTS
from ismcts_trial_ui import decision_rows
class Trial409Test(unittest.TestCase):
    def test_parity_and_report(self):
        args=(Prior,ThreeTurns,([],[]),((),()),{},717000000,0,TestEngine,snapshot)
        r=run_rolling_trial(args);ref=json.loads(json.dumps(compare(args)))
        assert_rolling_parity(r,ref)
        self.assertGreaterEqual(len(r["decisions"]),2)
        self.assertLessEqual(r["simulations"],MAX_ROLLING_ROLLOUTS)
        for d in r["decisions"]:
            self.assertNotIn("confirmation",d)
            self.assertIn("escolhida",decision_rows(d)[d["root"]]["Papel"])
        r["decisions"][-1]["suffix_changes"]+=1
        with self.assertRaisesRegex(ValueError,"parity"):assert_rolling_parity(r,ref)
    def test_archived_provenance_roundtrip(self):
        panel=(["a","b"],["c","d"]);learn=["training"]
        rows=[dict(schedule=list(t),seed=t[4]) for t in jobs(0)]
        source=json.loads(json.dumps(dict(reference=NEURAL195_SHA,main_sha=MAIN_SHA,
            rule_sha=FROZEN_HASH,panels=panel,train=learn,rows=rows)))
        self.assertEqual(set(validate_source(source,panel,learn,0)),{r["seed"] for r in rows})
        with self.assertRaisesRegex(ValueError,"provenance"):
            validate_source(source,(["b","a"],["c","d"]),learn,0)
        source["rows"][0]["seed"]+=1
        with self.assertRaisesRegex(ValueError,"schedule"):
            validate_source(source,panel,learn,0)
    def test_schedule(self):
        t=[row for w in range(WORKERS) for row in jobs(w)]
        self.assertEqual(len({row[4] for row in t}),N)
        self.assertEqual(Counter((p,o) for p,o,*_ in t),{(0,0):16,(0,1):16,(1,0):16,(1,1):16})

@unittest.skipUnless(importlib.util.find_spec("streamlit") and importlib.util.find_spec("matchup_compatibility"),"UI dependencies unavailable")
class Trial409UI(unittest.TestCase):
    def test_manual_activation_and_mode_switch(self):
        from streamlit.testing.v1 import AppTest
        args=(Prior,ThreeTurns,([],[]),((),()),{},717000000,0,TestEngine,snapshot)
        rolling=run_rolling_trial(args)
        from ismcts_trial import run_trial
        single=run_trial(args)
        script = """
from ismcts_trial_ui import render_ismcts_trial
render_ismcts_trial({"energy_types":[]},{"energy_types":[]},{},717000000)
"""
        with patch("matchup_compatibility.load_compiled_deck",return_value=[]), patch("gameplay_catalog.evolution_line_map",return_value={}), patch("ismcts_rolling_trial.rolling_trial_match",return_value=rolling) as run, patch("ismcts_trial.trial_match",return_value=single) as once:
            at=AppTest.from_string(script).run()
            self.assertEqual(len(at.exception),0)
            run.assert_not_called();once.assert_not_called()
            at.radio(key="ismcts409_mode").set_value("rolling").run()
            self.assertEqual(len(at.exception),0)
            run.assert_not_called()
            at.button(key="ismcts394_run").click().run()
            self.assertEqual(len(at.exception),0)
            run.assert_called_once();once.assert_not_called()
            self.assertEqual(len(at.dataframe),len(rolling["decisions"]))
            at.radio(key="ismcts409_mode").set_value("single").run()
            self.assertEqual(len(at.exception),0)
            self.assertEqual(len(at.metric),0)
            once.assert_not_called()
            at.button(key="ismcts394_run").click().run()
            self.assertEqual(len(at.exception),0)
            once.assert_called_once()
            self.assertEqual(len(at.metric),3)
if __name__=="__main__":unittest.main()


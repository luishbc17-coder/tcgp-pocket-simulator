"""Stages 64-68: real-agent mobility opportunity diagnostics.
64 route eligibility; 65 score-gap distribution; 66 threshold sensitivity;
67 actual changed actions; 68 conservative no-promotion report.
No policy behavior is changed by this instrumented candidate.
"""
import importlib.util
import json
from collections import Counter
from pathlib import Path
from batch_runner import MODE_AGENTS, run_technical_batch
from test_match_diagnostics import deck

ROOT=Path(__file__).parent
def load(filename,name):
    spec=importlib.util.spec_from_file_location(name,ROOT/filename)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.DecisionPilotFastProjection

Frozen=load("stage23_frozen_competitive.py","stage64_frozen_module")
Candidate=load("stage25_mobility_instrumented.py","stage64_candidate_module")
class Instrumented(Candidate):
    def _best_route(self,rows):
        stay=rows[0]
        alternatives=[r for r in rows[1:] if r["index"]]
        self.pilot_counts["diagnostic_route_calls"]+=1
        if alternatives:
            self.pilot_counts["diagnostic_legal_alternatives"]+=1
            best=max(alternatives,key=lambda r:r["score"])
            gap=best["score"]-stay["score"]
            self.pilot_counts["diagnostic_gap_negative" if gap<0 else "diagnostic_gap_0_9" if gap<10 else "diagnostic_gap_10_15" if gap<16 else "diagnostic_gap_16_plus"]+=1
            for threshold in (0,5,10,16):
                if gap>=threshold:
                    self.pilot_counts[f"diagnostic_threshold_{threshold}"]+=1
            if stay["finish"]:
                self.pilot_counts["diagnostic_stay_finishes"]+=1
        return super()._best_route(rows)

MODE_AGENTS["stage64_candidate"]=Instrumented
MODE_AGENTS["stage64_frozen"]=Frozen

def measure():
    aggregate=Counter()
    rows=[]
    for matchup,(a,b) in enumerate((("a","b"),("b","a"))):
        for orientation in (0,1):
            side="left" if orientation==0 else "right"
            other="right" if orientation==0 else "left"
            modes=("stage64_candidate","stage64_frozen") if orientation==0 else ("stage64_frozen","stage64_candidate")
            result=run_technical_batch(deck(a),deck(b),energy_left=("water",),energy_right=("water",),
                games=40,seed=164000+matchup*1000,agent_modes=modes,
                keep_replay=False,collect_details=False,collect_outcomes=True)
            assert not result["failed"] and result["completed"]==40
            outcomes=result["round_outcomes"]
            aggregate.update(result["pilot_counts"][side])
            rows.append({"matchup":f"{a}_vs_{b}","candidate_side":side,
                         "games":40,"candidate_wins":outcomes.count(side),
                         "baseline_wins":outcomes.count(other),"draws":outcomes.count("draw")})
    assert sum(r["games"] for r in rows)==160
    summary={k:sum(r[k] for r in rows) for k in ("games","candidate_wins","baseline_wins","draws")}
    assert sum(summary[k] for k in ("candidate_wins","baseline_wins","draws"))==160
    assert aggregate["diagnostic_legal_alternatives"]<=aggregate["diagnostic_route_calls"]
    return {"stages":"64-68","summary":summary,"diagnostics":dict(sorted(aggregate.items())),
            "rows":rows,"promotion_allowed":False,
            "limitations":["same two diagnostic decks","instrumentation only","no demonstrated policy improvement"]}

def main():
    result=measure()
    p=Path("reports/stages64_68_mobility_activation.json")
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result,indent=2))
    print("MOBILITY_DIAGNOSTIC_COMPLETE")

if __name__=="__main__": main()

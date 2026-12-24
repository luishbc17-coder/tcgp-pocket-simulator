"""Stages 69-73: trace why candidate retreat choices do not change.
69 context, 70 score gap, 71 threshold boundary, 72 execution gates,
73 paired outcomes. Instrumentation only; never promotes policy.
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

Frozen=load("stage23_frozen_competitive.py","stage69_frozen_module")
Candidate=load("stage25_mobility_instrumented.py","stage69_candidate_module")

class Traced(Candidate):
    def _best_route(self,rows):
        stay=rows[0]
        best=max(rows,key=lambda r:r["score"])
        gap=best["score"]-stay["score"]
        self.pilot_counts["trace_calls"]+=1
        if best["index"]:
            self.pilot_counts["trace_best_is_retreat"]+=1
            if gap>=16: self.pilot_counts["trace_gap_ge_16"]+=1
            elif gap>=10: self.pilot_counts["trace_gap_10_to_15"]+=1
            elif gap>0: self.pilot_counts["trace_gap_1_to_9"]+=1
            else: self.pilot_counts["trace_gap_nonpositive"]+=1
        else:
            self.pilot_counts["trace_best_is_stay"]+=1
        if stay["finish"]: self.pilot_counts["trace_stay_finishes"]+=1
        choice=super()._best_route(rows)
        if choice["index"]: self.pilot_counts["trace_selected_retreat"]+=1
        return choice

    def _leaf_retreat_when_useful(self,battle):
        p=battle.players[battle.current]
        before=p.retreated
        previous=self.pilot_counts["trace_selected_retreat"]
        super()._leaf_retreat_when_useful(battle)
        if self.pilot_counts["trace_selected_retreat"]>previous:
            self.pilot_counts["trace_discounted_context_selected"]+=1
            if p.retreated and not before:
                self.pilot_counts["trace_discounted_context_executed"]+=1
            else:
                self.pilot_counts["trace_discounted_context_not_executed"]+=1

    def _retreat_option(self,battle):
        self.pilot_counts["trace_plain_retreat_context"]+=1
        dest=super()._retreat_option(battle)
        if dest is not None: self.pilot_counts["trace_plain_retreat_selected"]+=1
        return dest

MODE_AGENTS["stage69_candidate"]=Traced
MODE_AGENTS["stage69_frozen"]=Frozen

def main():
    counts=Counter()
    rows=[]
    for matchup,(a,b) in enumerate((("a","b"),("b","a"))):
        for orientation in (0,1):
            side="left" if orientation==0 else "right"
            other="right" if orientation==0 else "left"
            modes=("stage69_candidate","stage69_frozen") if orientation==0 else ("stage69_frozen","stage69_candidate")
            result=run_technical_batch(deck(a),deck(b),energy_left=("water",),energy_right=("water",),
                games=40,seed=169000+matchup*1000,agent_modes=modes,
                keep_replay=False,collect_details=False,collect_outcomes=True)
            assert not result["failed"] and result["completed"]==40
            counts.update(result["pilot_counts"][side])
            outcomes=result["round_outcomes"]
            rows.append({"matchup":f"{a}_vs_{b}","candidate_side":side,"games":40,
                         "candidate_wins":outcomes.count(side),"baseline_wins":outcomes.count(other),
                         "draws":outcomes.count("draw")})
    assert sum(x["games"] for x in rows)==160
    assert counts["trace_selected_retreat"]<=counts["trace_best_is_retreat"]
    summary={k:sum(row[k] for row in rows) for k in ("games","candidate_wins","baseline_wins","draws")}
    result={"stages":"69-73","summary":summary,"decision_trace":dict(sorted(counts.items())),
            "rows":rows,"promotion_allowed":False,
            "limitations":["diagnostic decks only","no policy changes","not proof of competitive gain"]}
    path=Path("reports/stages69_73_retreat_decision_trace.json")
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result,indent=2))
    print("RETREAT_DECISION_TRACE_COMPLETE")

if __name__=="__main__": main()

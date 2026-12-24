"""Stages 74-78: identify why a selected discounted retreat is not executed.
Instrumentation only; candidate strategy is unchanged and never promoted.
"""
import importlib.util
import json
from collections import Counter
from pathlib import Path
from batch_runner import MODE_AGENTS, run_technical_batch
from test_match_diagnostics import deck

ROOT=Path(__file__).parent
def load(file,name):
    spec=importlib.util.spec_from_file_location(name,ROOT/file)
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.DecisionPilotFastProjection

Frozen=load("stage23_frozen_competitive.py","stage74_frozen")
Candidate=load("stage25_mobility_instrumented.py","stage74_candidate")

class GateTrace(Candidate):
    def _leaf_retreat_when_useful(self,battle):
        p,foe=battle.players[battle.current],battle.players[1-battle.current]
        if battle.finished or not p.active or not foe.active or p.retreated or not p.bench:
            self.pilot_counts["gate_initial_ineligible"]+=1
            return super()._leaf_retreat_when_useful(battle)
        rows=self._routes(battle,p,foe)
        best=self._best_route(rows)
        self.pilot_counts["gate_eligible_context"]+=1
        if not best["index"]:
            self.pilot_counts["gate_stay_selected"]+=1
        elif not (best["leaf"] or best["speeds"]):
            self.pilot_counts["gate_no_discount_required"]+=1
        else:
            self.pilot_counts["gate_discount_selected"]+=1
            before_energy=not p.energy_used and not (battle.turn==0 and battle.first==battle.current)
            if before_energy and not best["finish"] and best["score"]<rows[0]["score"]+40:
                self.pilot_counts["gate_before_energy_margin_40"]+=1
            else:
                self.pilot_counts["gate_discount_execution_eligible"]+=1
        before=p.retreated
        result=super()._leaf_retreat_when_useful(battle)
        if not before and p.retreated:
            self.pilot_counts["gate_discount_executed"]+=1
        return result

MODE_AGENTS["stage74_candidate"]=GateTrace
MODE_AGENTS["stage74_frozen"]=Frozen

def main():
    counts=Counter()
    rows=[]
    for matchup,(a,b) in enumerate((("a","b"),("b","a"))):
        for orientation in (0,1):
            side="left" if orientation==0 else "right"
            other="right" if orientation==0 else "left"
            modes=("stage74_candidate","stage74_frozen") if orientation==0 else ("stage74_frozen","stage74_candidate")
            result=run_technical_batch(deck(a),deck(b),energy_left=("water",),energy_right=("water",),
                games=40,seed=174000+matchup*1000,agent_modes=modes,
                keep_replay=False,collect_details=False,collect_outcomes=True)
            assert not result["failed"] and result["completed"]==40
            counts.update(result["pilot_counts"][side])
            outcomes=result["round_outcomes"]
            rows.append({"matchup":f"{a}_vs_{b}","candidate_side":side,"games":40,
                         "candidate_wins":outcomes.count(side),"baseline_wins":outcomes.count(other),
                         "draws":outcomes.count("draw")})
    assert counts["gate_discount_selected"]==counts["gate_before_energy_margin_40"]+counts["gate_discount_execution_eligible"]
    assert counts["gate_discount_executed"]<=counts["gate_discount_execution_eligible"]
    summary={k:sum(row[k] for row in rows) for k in ("games","candidate_wins","baseline_wins","draws")}
    assert summary["games"]==160
    report={"stages":"74-78","summary":summary,"gate_counts":dict(sorted(counts.items())),
            "rows":rows,"promotion_allowed":False,
            "limitations":["two diagnostic decks","instrumentation only","no candidate strategy change"]}
    path=Path("reports/stages74_78_retreat_gates.json")
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,indent=2))
    print("RETREAT_GATES_COMPLETE")

if __name__=="__main__": main()

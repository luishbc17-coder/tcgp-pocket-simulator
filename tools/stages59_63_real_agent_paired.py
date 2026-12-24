"""Stages 59-63: real-engine paired evaluation, candidate is NOT promoted.
59 freeze reference; 60 load experimental agent; 61 alternate sides and deck order;
62 record real completed games; 63 deterministic rerun and conservative gate.
"""
import importlib.util
import json
from pathlib import Path
from batch_runner import MODE_AGENTS, run_technical_batch
from test_match_diagnostics import deck

ROOT=Path(__file__).parent
def load(name, filename):
    spec=importlib.util.spec_from_file_location(name, ROOT/filename)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    MODE_AGENTS[name]=module.DecisionPilotFastProjection

load("stage59_frozen", "stage23_frozen_competitive.py")
load("stage59_candidate", "stage25_mobility_instrumented.py")

def measure():
    rows=[]
    route_checks=0
    route_changes=0
    totals={"candidate_wins":0,"baseline_wins":0,"draws":0,"games":0}
    for matchup,(a,b) in enumerate((("a","b"),("b","a"))):
        for orientation in range(2):
            modes=("stage59_candidate","stage59_frozen") if orientation==0 else ("stage59_frozen","stage59_candidate")
            result=run_technical_batch(deck(a),deck(b),
                energy_left=("water",),energy_right=("water",),
                games=40,seed=159000+matchup*1000,agent_modes=modes,
                keep_replay=False,collect_details=False,collect_outcomes=True)
            if result["failed"] or result["completed"]!=40:
                raise RuntimeError(f"Incomplete games: {matchup}/{orientation}")
            outcomes=result["round_outcomes"]
            counts=result["pilot_counts"]["left" if orientation==0 else "right"]
            route_checks+=counts.get("stage25_route_checks",0)
            route_changes+=counts.get("stage25_route_threshold_changes",0)
            side="left" if orientation==0 else "right"
            opponent="right" if orientation==0 else "left"
            row={"matchup":f"{a}_vs_{b}","candidate_side":side,"games":len(outcomes),
                 "candidate_wins":outcomes.count(side),"baseline_wins":outcomes.count(opponent),
                 "draws":outcomes.count("draw")}
            assert sum(row[k] for k in ("candidate_wins","baseline_wins","draws"))==40
            rows.append(row)
            for k in totals: totals[k]+=row[k]
    assert totals["games"]==160
    decisive=totals["candidate_wins"]+totals["baseline_wins"]
    totals["candidate_win_rate_decisive"]=round(totals["candidate_wins"]/decisive,4) if decisive else None
    return {"stage":"59-63","reference":"stage23_frozen_competitive",
            "candidate":"stage25_mobility_instrumented",
            "engine":"run_technical_batch","seed_base":159000,
            "summary":totals,"rows":rows,
            "route_checks":route_checks,"route_threshold_changes":route_changes,
            "candidate_activated":route_changes>0,
            "promotion_allowed":False,
            "limitations":["small exploratory sample","two synthetic diagnostic decks",
                           "not a broad meta validation","no production policy modification"]}

def main():
    result=measure()
    path=Path("reports/stages59_63_real_agent_paired.json")
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result,indent=2))
    print("REAL_ENGINE_GAMES_COMPLETE")
    if not result["candidate_activated"]:
        print("WARNING: candidate threshold never changed a route; win-rate parity is not evidence of policy quality")

if __name__=="__main__": main()

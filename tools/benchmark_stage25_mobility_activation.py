"""Frozen competitive baseline: real head-to-head games, not speed equivalence."""
import importlib.util
import json
from pathlib import Path
from batch_runner import MODE_AGENTS, run_technical_batch
from test_match_diagnostics import deck

path=Path(__file__).with_name("stage23_frozen_competitive.py")
spec=importlib.util.spec_from_file_location("stage23_frozen_competitive",path)
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
MODE_AGENTS["stage23_frozen_competitive"]=module.DecisionPilotFastProjection
candidate="stage25_mobility_instrumented"
baseline="stage23_frozen_competitive"
candidate_path=Path(__file__).with_name("stage25_mobility_instrumented.py")
candidate_spec=importlib.util.spec_from_file_location("stage25_mobility_instrumented",candidate_path)
candidate_module=importlib.util.module_from_spec(candidate_spec)
candidate_spec.loader.exec_module(candidate_module)
MODE_AGENTS[candidate]=candidate_module.DecisionPilotFastProjection
rows=[]
route_checks=0
route_changes=0
total={"candidate_wins":0,"baseline_wins":0,"draws":0,"games":0}
for matchup,(a,b) in enumerate((("a","b"),("b","a"))):
    for orientation,modes in enumerate(((candidate,baseline),(baseline,candidate))):
        result=run_technical_batch(
            deck(a),deck(b),energy_left=("water",),energy_right=("water",),
            games=300,seed=124000+matchup*1000,agent_modes=modes,
            keep_replay=False,collect_details=False,collect_outcomes=True)
        if result["failed"] or result["completed"]!=300:
            raise RuntimeError(f"Incomplete matchup {matchup}, orientation {orientation}")
        outcomes=result["round_outcomes"]
        side="left" if orientation==0 else "right"
        route_checks+=result["pilot_counts"][side].get("stage25_route_checks",0)
        route_changes+=result["pilot_counts"][side].get("stage25_route_threshold_changes",0)
        wins=sum(x==("left" if orientation==0 else "right") for x in outcomes)
        losses=sum(x==("right" if orientation==0 else "left") for x in outcomes)
        draws=outcomes.count("draw")
        total["candidate_wins"]+=wins
        total["baseline_wins"]+=losses
        total["draws"]+=draws
        total["games"]+=len(outcomes)
        rows.append(dict(deck_left=a,deck_right=b,candidate_side="left" if orientation==0 else "right",
                         games=len(outcomes),candidate_wins=wins,baseline_wins=losses,draws=draws))
decisive=total["candidate_wins"]+total["baseline_wins"]
total["candidate_win_rate_decisive"]=round(total["candidate_wins"]/decisive,4) if decisive else None
total["reference"]="frozen Stage 23 tactical policy vs experimental mobility thresholds"
print(json.dumps(dict(summary=total,route_checks=route_checks,route_threshold_changes=route_changes,route_change_rate=round(route_changes/route_checks,6) if route_checks else None,rows=rows),indent=2))
if total["games"]!=1200: raise AssertionError("Incomplete competitive benchmark")

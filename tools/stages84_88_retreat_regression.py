"""Stages 84-88: confirm mobility regressions on independent seeds.
84 frozen reference; 85 focus KO and attacker-switch scenarios;
86 mirrored orientations; 87 independent seed blocks; 88 conservative gate.
No production policy modification or promotion.
"""
import json
from collections import Counter
from pathlib import Path
from batch_runner import MODE_AGENTS, run_technical_batch
from stages79_83_diverse_retreat_scenarios import build, GateTrace, Frozen

MODE_AGENTS["stage84_candidate"]=GateTrace
MODE_AGENTS["stage84_frozen"]=Frozen

def main():
    rows=[]
    counts=Counter()
    for scenario_index,scenario in enumerate(("knockout_threat","attacker_switch")):
        for seed_block in range(4):
            for orientation in (0,1):
                side="left" if orientation==0 else "right"
                other="right" if orientation==0 else "left"
                modes=("stage84_candidate","stage84_frozen") if orientation==0 else ("stage84_frozen","stage84_candidate")
                result=run_technical_batch(build("A",scenario),build("B",scenario,True),
                    energy_left=("water",),energy_right=("water",),games=20,
                    seed=184000+scenario_index*10000+seed_block*100,
                    agent_modes=modes,keep_replay=False,collect_details=False,collect_outcomes=True)
                assert result["completed"]==20 and not result["failed"],result.get("errors")
                outcomes=result["round_outcomes"]
                counts.update(result["pilot_counts"][side])
                rows.append({"scenario":scenario,"seed_block":seed_block,"candidate_side":side,
                    "games":20,"candidate_wins":outcomes.count(side),
                    "baseline_wins":outcomes.count(other),"draws":outcomes.count("draw")})
    assert sum(r["games"] for r in rows)==320
    summary={k:sum(r[k] for r in rows) for k in ("games","candidate_wins","baseline_wins","draws")}
    scenarios={}
    for scenario in ("knockout_threat","attacker_switch"):
        rs=[r for r in rows if r["scenario"]==scenario]
        scenarios[scenario]={k:sum(r[k] for r in rs) for k in ("games","candidate_wins","baseline_wins","draws")}
    result={"stages":"84-88","summary":summary,"scenarios":scenarios,"rows":rows,
        "candidate_counters":dict(sorted(counts.items())),
        "promotion_allowed":False,
        "limitations":["synthetic decks","seeds differ from stages 79-83",
                       "aggregate action counts do not establish per-decision causal effect",
                       "no production policy change"]}
    p=Path("reports/stages84_88_retreat_regression.json")
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result,indent=2))
    print("RETREAT_REGRESSION_COMPLETE")

if __name__=="__main__":main()

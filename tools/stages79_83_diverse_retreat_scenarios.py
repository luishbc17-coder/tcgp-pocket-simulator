"""Stages 79-83: varied retreat-cost, damage, HP and energy scenarios.
All results exploratory. No policy changes or automatic promotion.
"""
import json
from collections import Counter
from pathlib import Path
from battle_engine import Card, Attack
from batch_runner import MODE_AGENTS, run_technical_batch
from stages74_78_retreat_gates import GateTrace, Frozen

MODE_AGENTS["stage79_candidate"]=GateTrace
MODE_AGENTS["stage79_frozen"]=Frozen

def build(prefix, scenario, opponent=False):
    # Each scenario contains distinct active/bench incentives, not identical clones.
    # Multiplicities and trainer count follow the existing 20-card diagnostic fixture.
    configs={
      "expensive_retreat": [(110,2,("water",),35),(80,0,("water",),55),(90,1,("water",)*2,80),(70,0,("water",),30)],
      "energy_pressure": [(120,3,("water",)*3,100),(75,0,("water",),30),(85,1,("water",)*2,65),(95,2,("water",),50)],
      "knockout_threat": [(55,2,("water",),45),(130,1,("water",)*2,75),(100,0,("water",),30),(80,1,("water",),40)],
      "attacker_switch": [(100,2,("water",),25),(90,0,("water",)*2,95),(120,1,("water",),55),(70,0,("water",),35)],
    }
    spec=configs[scenario]
    if opponent: spec=list(reversed(spec))
    cards=[]
    for i in range(8):
        hp,retreat,cost,damage=spec[i%4]
        # Card API supports retreat_cost in engine; assert in CI if mismatched.
        card=Card(id=f"{prefix}{i}",name=f"{prefix}{i}",kind="pokemon",hp=hp,points=1,
                  element="water",retreat_cost=retreat,attacks=(Attack("Hit",cost,damage),))
        cards.extend([card,card])
    cards.extend([Card(id=f"{prefix}research",name="Research",kind="supporter",effect="research")]*2)
    cards.extend([Card(id=f"{prefix}ball",name="Ball",kind="item",effect="pokeball")]*2)
    return cards

def main():
    scenarios=("expensive_retreat","energy_pressure","knockout_threat","attacker_switch")
    rows=[]
    counts=Counter()
    for i,scenario in enumerate(scenarios):
        for orientation in (0,1):
            side="left" if orientation==0 else "right"
            other="right" if orientation==0 else "left"
            modes=("stage79_candidate","stage79_frozen") if orientation==0 else ("stage79_frozen","stage79_candidate")
            result=run_technical_batch(build("A",scenario),build("B",scenario,True),
                energy_left=("water",),energy_right=("water",),
                games=20,seed=179000+i*1000,agent_modes=modes,
                keep_replay=False,collect_details=False,collect_outcomes=True)
            assert result["completed"]==20 and not result["failed"],result.get("errors")
            counts.update(result["pilot_counts"][side])
            outcomes=result["round_outcomes"]
            rows.append({"scenario":scenario,"candidate_side":side,"games":20,
                         "candidate_wins":outcomes.count(side),"baseline_wins":outcomes.count(other),
                         "draws":outcomes.count("draw")})
    summary={k:sum(row[k] for row in rows) for k in ("games","candidate_wins","baseline_wins","draws")}
    assert summary["games"]==160
    report={"stages":"79-83","summary":summary,"rows":rows,
            "gate_counts":dict(sorted(counts.items())),"promotion_allowed":False,
            "limitations":["synthetic diagnostic decks","not representative of meta","policy unchanged"]}
    p=Path("reports/stages79_83_diverse_retreat_scenarios.json")
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,indent=2))
    print("DIVERSE_RETREAT_SCENARIOS_COMPLETE")
if __name__=="__main__":main()

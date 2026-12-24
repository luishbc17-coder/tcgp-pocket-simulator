"""Stages 54-58: diagnostic retreat guardrails, not a production policy change.
54 classify paired outcome changes; 55 compare margins; 56 inspect attack access;
57 stratify by matchup/turn; 58 enforce deterministic reporting and guardrails.
"""
import json
from pathlib import Path
from stages49_53_counterfactual_evidence import measure

def analyze(data):
    s=data["summary"]
    n=s["pairs"]
    assert n>0 and len(data["strata"])==12
    assert s.get("retreat_improved",0)+s.get("retreat_worsened",0)+s.get("same_winner",0)+s.get("other",0)==n
    rows=[]
    for key,v in sorted(data["strata"].items()):
        assert v["pairs"]>0
        rows.append({"stratum":key,"pairs":v["pairs"],
                     "retreat_improved":v.get("retreat_improved",0),
                     "retreat_worsened":v.get("retreat_worsened",0),
                     "margin_improved":v.get("margin_improved",0),
                     "margin_worsened":v.get("margin_worsened",0),
                     "stay_attack":v.get("stay_attack",0),
                     "retreat_attack":v.get("retreat_attack",0)})
    return {"stage": "54-58", "pairs":n,
            "outcomes":{"retreat_improved":s.get("retreat_improved",0),
                        "retreat_worsened":s.get("retreat_worsened",0),
                        "same_winner":s.get("same_winner",0)},
            "margin":{"improved":s.get("margin_improved",0),
                      "worsened":s.get("margin_worsened",0),
                      "unchanged":s.get("margin_unchanged",0)},
            "attack_access":{"stay":s.get("stay_attack",0),
                             "retreat":s.get("retreat_attack",0)},
            "strata":rows,
            "promotion_allowed":False,
            "reason":"Synthetic continuation does not establish production policy gain",
            "next_required":"Paired frozen-production-agent evaluation with reserved seeds"}

def main():
    a=analyze(measure())
    b=analyze(measure())
    assert a==b,"Non-deterministic diagnostic report"
    path=Path("reports/stages54_58_retreat_diagnostics.json")
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(a,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(a,indent=2))
    print("DETERMINISM_CHECK_PASSED")

if __name__=="__main__":
    main()

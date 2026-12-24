"""Stage 36: decision-trace diagnostic of failed Stage 35 candidate.

Compare decision records and outcomes; observations are NOT causal proof.
Run with PYTHONPATH=.:tests:tools.
"""
import importlib.util
import json
from collections import Counter
from pathlib import Path
from battle_engine import Card, Attack
from batch_runner import MODE_AGENTS, run_technical_batch
from stage35_risk_candidate import Stage35RiskCandidate
from strategic_agent import StrategicAgentV097

path=Path(__file__).with_name("stage23_frozen_competitive.py")
spec=importlib.util.spec_from_file_location("stage23_frozen_competitive",path)
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
MODE_AGENTS["stage23_frozen_competitive"]=module.DecisionPilotFastProjection
class TraceCandidate(Stage35RiskCandidate):
    def _note(self, decision, chosen, alternatives, reason):
        StrategicAgentV097._note(self, decision, chosen, alternatives, reason)

class TraceFrozen(module.DecisionPilotFastProjection):
    def _note(self, decision, chosen, alternatives, reason):
        StrategicAgentV097._note(self, decision, chosen, alternatives, reason)

MODE_AGENTS["stage35_risk_candidate"]=TraceCandidate
MODE_AGENTS["stage23_frozen_competitive"]=TraceFrozen

def deck(prefix,style):
    if style=="mobility":
        pokemon=[
            Card(prefix+"tank","Tank","pokemon",hp=150,points=1,element="water",retreat=3,
                 attacks=(Attack("Heavy",("water","water","water"),100),)),
            Card(prefix+"finisher","Finisher","pokemon",hp=90,points=1,element="water",retreat=1,
                 attacks=(Attack("Fast",("water",),70),)),
            Card(prefix+"pivot","Pivot","pokemon",hp=100,points=1,element="water",retreat=0,
                 attacks=(Attack("Pivot Hit",("water",),40),)),
        ]
        cards=[pokemon[0]]*5+[pokemon[1]]*5+[pokemon[2]]*4
        cards += [Card(prefix+"leaf","Leaf","supporter",effect="leaf")]*2
        cards += [Card(prefix+"speed","X Speed","item",effect="x_speed")]*2
        cards += [Card(prefix+"ball","Ball","item",effect="pokeball")]*2
    else:
        cards=[
            Card(prefix+"heavy","Heavy","pokemon",hp=130,points=1,element="water",retreat=2,
                 attacks=(Attack("Heavy Hit",("water","water"),90),))]*8
        cards += [
            Card(prefix+"quick","Quick","pokemon",hp=80,points=1,element="water",retreat=1,
                 attacks=(Attack("Quick Hit",("water",),50),))]*8
        cards += [Card(prefix+"leaf","Leaf","supporter",effect="leaf")]*2
        cards += [Card(prefix+"ball","Ball","item",effect="pokeball")]*2
    # Synthetic cards retain their tactical profiles, but each name/id must
    # appear at most twice under the actual deck validator.
    from dataclasses import replace
    occurrences={}
    normalized=[]
    for card in cards:
        n=occurrences.get(card.id,0)
        occurrences[card.id]=n+1
        variant=n//2
        normalized.append(replace(card,id=f"{card.id}_{variant}",name=f"{card.name} {variant}"))
    cards=normalized
    assert len(cards)==20
    return cards

def run(games=120):
    rows=[]
    examples=[]
    categories=Counter()
    quality=Counter()
    actionable=[]
    paired={}
    disagreement_examples=[]
    pair_counts=Counter()
    metric_disagreements=[]
    for i,(left,right) in enumerate((("mobility","pressure"),("pressure","mobility"),
                                      ("mobility","mobility"))):
        for j,modes in enumerate((("stage35_risk_candidate","stage23_frozen_competitive"),
                                  ("stage23_frozen_competitive","stage35_risk_candidate"))):
            result=run_technical_batch(deck("a",left),deck("b",right),
                energy_left=("water",),energy_right=("water",),games=games,
                seed=133000+i*1000,agent_modes=modes,
                keep_replay=False,collect_details=True,collect_outcomes=True)
            if result["failed"] or result["completed"]!=games:
                raise RuntimeError(f"Incomplete varied matchup {i}/{j}: {result['errors'][:2]}")
            side="left" if j==0 else "right"
            counters=result["pilot_counts"][side]
            outcome_by_seed={r["seed"]:r["outcome"] for r in result.get("rounds",[])}
            for trace_side in ("left","right"):
                for trace in result.get("pilot_examples",{}).get(trace_side,[]):
                    if trace.get("decision") not in ("mobility","retreat"):
                        continue
                    options=trace.get("alternatives",[])
                    signature=tuple(sorted((str(x.get("name")),x.get("index"),x.get("cost"),x.get("leaf"),x.get("speeds")) for x in options))
                    # Observable tactical fingerprint only, not full engine state.
                    tactical=tuple(sorted((str(x.get("name")),x.get("index"),x.get("hp"),x.get("threat"),x.get("damage"),x.get("danger"),x.get("ko"),x.get("next_turn")) for x in options))
                    key=(i,trace.get("seed"),trace.get("turn"),trace.get("player"),trace_side)
                    paired.setdefault(key,[]).append((trace.get("chosen"),signature,"candidate" if trace_side==side else "baseline",tactical))
            for note in result.get("pilot_examples",{}).get(side,[]):
                if note.get("decision") in ("mobility","retreat"):
                    outcome=outcome_by_seed.get(note["seed"])
                    lost=outcome==("right" if side=="left" else "left")
                    alternatives=note.get("alternatives",[])
                    stay=next((x for x in alternatives if x.get("index")==0),None)
                    escape=next((x for x in alternatives if x.get("index",0)>0 and not x.get("danger")),None)
                    if stay and stay.get("danger") and escape:
                        category="possible_avoidable_ko"
                    elif stay and any(x.get("index",0)>0 and x.get("score",-1e9)>stay.get("score",0) for x in alternatives):
                        category="possible_missed_retreat"
                    elif any(x.get("index",0)>0 and (x.get("cost",0)>0 or x.get("leaf") or x.get("speeds",0)) for x in alternatives):
                        category="mobility_resource_tradeoff"
                    else:
                        category="insufficient_alternatives"
                    if lost: categories[category]+=1
                    if len(alternatives)<2:
                        quality["single_route"]+=1
                    elif not any(x.get("index",0)>0 for x in alternatives):
                        quality["no_retreat"]+=1
                    else:
                        quality["multiple_legal_routes"]+=1
                        if len(actionable)<12:
                            actionable.append(dict(seed=note["seed"],turn=note.get("turn"),loss=lost,category=category,chosen=note.get("chosen"),alternatives=alternatives))
                    examples.append(dict(matchup=i,side=side,outcome=outcome,loss=lost,category=category,**note))
            outcomes=result["round_outcomes"]
            wins=sum(x==("left" if j==0 else "right") for x in outcomes)
            losses=sum(x==("right" if j==0 else "left") for x in outcomes)
            rows.append(dict(left=left,right=right,candidate_side=side,
                games=games,candidate_wins=wins,baseline_wins=losses,
                draws=outcomes.count("draw"),
                mobility_evaluations=counters.get("mobility_evaluations",0),
                discounted_retreats=counters.get("discounted_retreats",0),
                leaf_used=counters.get("leaf_used_for_retreat",0),
                x_speed_used=counters.get("x_speed_used_for_retreat",0)))
    for key,records in paired.items():
        if len(records)<2 or len({r[2] for r in records})<2:
            pair_counts["unpaired"]+=1
            continue
        first=records[0]
        if any(r[1]!=first[1] for r in records[1:]):
            pair_counts["different_route_sets"]+=1
        elif any(r[3]!=first[3] for r in records[1:]):
            pair_counts["different_tactical_fingerprints"]+=1
            if len(metric_disagreements)<12:
                metric_disagreements.append(dict(key=key,choices=[r[0] for r in records]))
        elif any(r[0]!=first[0] for r in records[1:]):
            pair_counts["different_choices_same_route_set"]+=1
            if len(disagreement_examples)<12:
                disagreement_examples.append(dict(key=key,choices=[r[0] for r in records]))
        else:
            pair_counts["same_choice"]+=1
    totals={k:sum(row[k] for row in rows) for k in (
        "games","candidate_wins","baseline_wins","draws","mobility_evaluations",
        "discounted_retreats","leaf_used","x_speed_used")}
    print(json.dumps(dict(summary=totals,matchups=rows,
        decision_examples=examples[:40],
        trace_count=len(examples),
        loss_categories=dict(categories),
        route_quality=dict(quality),
        paired_trace_quality=dict(pair_counts),
        tactical_fingerprint_mismatches=metric_disagreements,
        disagreement_examples=disagreement_examples,
        actionable_examples=actionable,
        trace_status="available" if examples else "not_instrumented",
        note="Sampled loss-linked traces: heuristic categories are hypotheses, NOT verified causes or population rates"),indent=2))
    if not examples:
        print("WARNING: agent does not emit decision_records; this diagnostic cannot establish decision-level causes.")
    if not actionable:
        raise RuntimeError("No traces with multiple legal routes: diagnostic insufficient")
    return totals

if __name__=="__main__":
    run()

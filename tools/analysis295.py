"""Retrospective headroom, not a realizable win rate or global upper bound."""
from collections import defaultdict
from pathlib import Path
from random import Random
import json

START=462_000_000
WORKERS=20
GROUPS_PER_WORKER=12
PER_GROUP=20
N=WORKERS*GROUPS_PER_WORKER*PER_GROUP
OPPONENTS=("strategic","planning")
KINDS=("attach","retreat","attack","evolution")
CAPS={"attach":4,"retreat":3,"attack":4,"evolution":1}
SCORE={"left":1.,"draw":.5,"right":0.}


def jobs(worker):
    if not 0<=worker<WORKERS:
        raise ValueError("Invalid worker")
    opp,part=divmod(worker,10)
    order=list(range(96))
    Random(295).shuffle(order)
    for k in range(GROUPS_PER_WORKER):
        g=part*GROUPS_PER_WORKER+k
        i=order[g%96]
        j=i if g%10==0 else order[(g%96+1+(g//96*17+g%96*11)%95)%96]
        index=worker*GROUPS_PER_WORKER+k
        seed=START+index*PER_GROUP
        yield opp,i,j,range(seed,seed+PER_GROUP)


def best(base,events):
    return max([SCORE[base]]+[SCORE[t["outcome"]] for e in events for t in e["tests"]])


def summarize(rows,kind=None):
    n=len(rows)
    b=0.
    potential=0.
    losses=0
    rescued=0
    loss_draw=0
    draw_win=0
    eligible=0
    eligible_nonwin=0
    checked=0
    tested=0
    capped=0
    better=worse=same=0
    sampled_wins=harmful_win=0
    phases=defaultdict(lambda:dict(checkpoints=0,improved=0))
    subtype=defaultdict(lambda:dict(checkpoints=0,improved=0))
    for r in rows:
        base=r["baseline"]
        score=SCORE[base]
        events=[e for k,e in r["events"].items() if kind is None or k==kind]
        upper=best(base,events)
        b+=score
        potential+=upper-score
        losses+=base=="right"
        rescued+=base=="right" and upper==1
        loss_draw+=base=="right" and upper==.5
        draw_win+=base=="draw" and upper==1
        eligible+=bool(events)
        eligible_nonwin+=bool(events) and base!="left"
        checked+=any(e["tests"] for e in events)
        sampled_wins+=base=="left" and any(e["tests"] for e in events)
        harmful_win+=base=="left" and any(SCORE[t["outcome"]]<1 for e in events for t in e["tests"])
        for e in events:
            event=e["event"]
            tested+=len(e["tests"])
            capped+=len(e["planned"])<len(event["legal"])-1
            improvement=best(base,[e])>score
            if e["tests"]:
                turn=event["turn"]
                phase="early" if turn<6 else "mid" if turn<12 else "late"
                label=event["subtype"] if kind else event["kind"]+"/"+event["subtype"]
                for cell in (phases[phase],subtype[label]):
                    cell["checkpoints"]+=1
                    cell["improved"]+=improvement
            for t in e["tests"]:
                val=SCORE[t["outcome"]]
                better+=val>score
                worse+=val<score
                same+=val==score
    return dict(n=n,baseline_points=b,baseline_score_pct=100*b/n if n else 0,
                hindsight_gain_pp=100*potential/n if n else 0,
                hypothetical_score_pct=100*(b+potential)/n if n else 0,
                losses=losses,loss_to_win=rescued,loss_to_draw=loss_draw,draw_to_win=draw_win,
                eligible_games=eligible,eligible_nonwins=eligible_nonwin,checked_games=checked,
                tested_alternatives=tested,capped_checkpoints=capped,
                alternatives_better=better,alternatives_worse=worse,alternatives_same=same,
                sampled_wins=sampled_wins,sampled_wins_with_harmful_alternative=harmful_win,
                phases=dict(phases),subtypes=dict(subtype))


def validate_row(row,offset):
    base=row["baseline"]
    if base not in SCORE or set(row["events"])-set(KINDS):
        raise ValueError("Invalid baseline record")
    for kind,e in row["events"].items():
        ev=e["event"]
        legal=ev["legal"]
        planned=e["planned"]
        if (ev["kind"]!=kind or ev["selected"] not in legal or len(legal)!=len(set(legal)) or
                len(planned)!=min(CAPS[kind],len(legal)-1) or not planned or
                len(set(planned))!=len(planned) or ev["selected"] in planned or
                any(a not in legal for a in planned) or e["eligible_calls"]<1):
            raise ValueError("Invalid action enumeration")
        expected=planned if base!="left" or row["seed"]%8==0 else []
        if [t["choice"] for t in e["tests"]]!=expected:
            raise ValueError("Missing or duplicate alternative simulations")
        for t in e["tests"]:
            if t["outcome"] not in SCORE or len(t["terminal_delta"])!=4:
                raise ValueError("Invalid counterfactual observation")


def report():
    buckets=defaultdict(list)
    signature=None
    for worker in range(WORKERS):
        d=json.loads(Path(f"oracle-{worker}.json").read_text())
        if not d["signature"] or (worker and d["signature"]!=signature):
            raise ValueError("Reference model mismatch")
        signature=d["signature"]
        rows=d["rows"]
        if len(rows)!=GROUPS_PER_WORKER*PER_GROUP:
            raise ValueError("Incomplete baseline shard")
        for k,(opp,i,j,seeds) in enumerate(jobs(worker)):
            block=rows[k*PER_GROUP:(k+1)*PER_GROUP]
            if [r["seed"] for r in block]!=list(seeds):
                raise ValueError("Seed mismatch")
            for offset,row in enumerate(block):
                validate_row(row,offset)
                buckets["all"].append(row)
                buckets[OPPONENTS[opp]].append(row)
    if len(buckets["all"])!=N:
        raise ValueError("Incomplete experiment")
    outcomes={k:{"overall":summarize(v),**{kind:summarize(v,kind) for kind in KINDS}}
              for k,v in buckets.items()}
    total=N+outcomes["all"]["overall"]["tested_alternatives"]
    if total>N*(1+sum(CAPS.values())):
        raise ValueError("Budget exceeded")
    out=dict(reference_signature=signature,seed_start=START,baseline_games=N,simulations=total,
             max_simulations=N*(1+sum(CAPS.values())),training_roster_only=True,
             hindsight_only=True,promoted=False,results=outcomes,
             limitations=["one uniformly sampled eligible checkpoint per family per game",
                          "bounded alternatives; maximum chosen after observing terminal outcomes",
                          "same future RNG at fork; luck and future knowledge inflate envelope",
                          "full reference continuation; no joint or multi-step intervention",
                          "standard attach/retreat, standard attack or pass, default evolution timing; bypass paths excluded",
                          "winning trajectories sampled only for harm checks; uplift impossible from an existing win"])
    Path("metrics295.json").write_text(json.dumps(out,allow_nan=False))
    print("RESULT295",json.dumps(out,allow_nan=False))


if __name__=="__main__":
    report()

"""Recompute selectors, check complete fresh confirmation runs, report by deck."""
from collections import Counter
from pathlib import Path
from statistics import mean
import json
from tools.deckrank369 import *
from tools.analysis335 import MAIN_SHA,NEURAL195_SHA,REFERENCE

def expected(w,stage):
    return {key(*x) for x in schedule(w,stage)}

def validate(row,w):
    if (row["worker"]!=w or row["main_sha"]!=MAIN_SHA or row["reference"]!=NEURAL195_SHA
        or row["archive"]!=REFERENCE or row["runner"]!=RUNNER_BLOB or len(set(row["parents"]+row["rivals"]))!=40
        or len(row["parents"])!=20 or len(row["rivals"])!=20
        or len(set(row["train"]))!=96 or set(row["train"])&set(row["parents"]+row["rivals"])):
        raise ValueError("Provenance or roster violation")
    variants=row["variants"];screen=row["screen"]
    if (len(variants)!=len(screen) or len(variants)!=1+row["legacy_count"]+row["peer_count"] or row["peer_count"]>MAX_PEER or len(variants)>MAX_CANDIDATES
        or any(set(s)!=expected(w,"screen") for s in screen)):
        raise ValueError("Incomplete screening")
    pre=row["pre"]
    if len(pre)>MAX_PRE or shortlist(pre)!=variants[1+row["legacy_count"]:]:raise ValueError("Opening shortlist mismatch")
    for v in pre:
        if v["source"] not in row["train"] or not 1<=v["depth"]<=3 or set(v["pre_opening"])!=set(OPENING) or any(not 0<=x<=1 for x in v["pre_opening"].values()):raise ValueError("Invalid prefilter")
    fingerprints=set()
    for i,v in enumerate(variants):
        kind="base" if i==0 else "legacy" if i<=row["legacy_count"] else "peer"
        if v["kind"]!=kind or v["depth"]!=len(v["changes"]) or (kind=="peer" and (v["source"] not in row["train"] or not 1<=v["depth"]<=3)) or (kind!="peer" and v["source"] is not None):raise ValueError("Candidate origin")
        fp=fingerprint(v["counts"])
        if fp in fingerprints:raise ValueError("Duplicate candidate")
        fingerprints.add(fp)
        order=list(variants[0]["order"])
        for a,b in v["changes"]:
            if kind!="peer" and (a in row["fixed"] or b in row["fixed"]):raise ValueError("Legacy protected slot changed")
            order[order.index(a)]=b
        if order!=v["order"]:raise ValueError("Slot provenance")
        if (Counter(v["order"])!=Counter(v["counts"])
            or sum(v["counts"].values())!=sum(variants[0]["counts"].values())
            or (kind!="peer" and any(v["counts"].get(c,0)!=n for c,n in row["fixed"].items()))):
            raise ValueError("Protected composition violation")
    labels=select(screen,row["legacy_count"])
    if labels!=row["chosen"]:raise ValueError("Selector mismatch")
    selected={str(i) for i in {0,*labels.values()}}
    if (set(row["confirm"])!=selected or set(row["opening"])!=selected
        or any(set(s)!=expected(w,"confirm") for s in row["confirm"].values())):
        raise ValueError("Incomplete confirmation")
    for m in row["opening"].values():
        if set(m)!=set(OPENING) or any(not 0<=v<=1 for v in m.values()):
            raise ValueError("Invalid opening metrics")
    base=row["confirm"]["0"]
    out={}
    for method,i in labels.items():
        q=compare(base,row["confirm"][str(i)])
        q.update(changed=bool(i),source=variants[i]["kind"],depth=variants[i]["depth"],creature_change=variants[i].get("creature_change",False),opening_delta={k:row["opening"][str(i)][k]-row["opening"]["0"][k] for k in OPENING})
        out[method]=q
    out["robust_vs_legacy"]=compare(row["confirm"][str(labels["legacy"])],row["confirm"][str(labels["robust"])])
    return out

def report():
    rows=[json.loads(Path(f"decksearch-{w}.json").read_text()) for w in range(WORKERS)]
    for r in rows:
        if any(r[k]!=rows[0][k] for k in ("parents","rivals","train","catalog")):
            raise ValueError("Shard provenance mismatch")
    results=[validate(r,w) for w,r in enumerate(rows)]
    summary={}
    for method in (*METHODS,"robust_vs_legacy"):
        q=[d[method] for d in results]
        item=dict(deck_cluster_ci=interval(x["mean"] for x in q),
                  by_policy={m:interval(x["by_mode"][m]["mean"] for x in q) for m in MODES},
                  negative_decks=sum(x["mean"]<0 for x in q),
                  worst_deck=min(x["mean"] for x in q),
                  mean_worst_cell=mean(x["worst_delta"] for x in q),
                  rates={k:mean(x[k] for x in q) for k in ("base_win","candidate_win","base_score","candidate_score")})
        if method!="robust_vs_legacy":
            item.update(changed=sum(x["changed"] for x in q),
                        source_counts=dict(Counter(x["source"] for x in q)),
                        creature_changes=sum(x["creature_change"] for x in q),
                        depth_counts=dict(Counter(x["depth"] for x in q)),
                        changed_negative=sum(x["changed"] and x["mean"]<0 for x in q),
                        opening_delta={k:mean(x["opening_delta"][k] for x in q) for k in OPENING},
                        changed_deck_scores=[x["mean"] for x in q if x["changed"]])
        summary[method]=item
    sim=sum(sum(len(v) for s in r["screen"] for v in s.values())
            +sum(len(v) for s in r["confirm"].values() for v in s.values()) for r in rows)
    opening=sum(len(r["opening"])*OPENING_TRIALS+len(r["pre"])*PRE_TRIALS for r in rows)
    out=dict(main_sha=MAIN_SHA,reference=NEURAL195_SHA,archive=REFERENCE,runner=RUNNER_BLOB,
             full_simulations=sim,opening_trials=opening,decks=WORKERS,
             eligible_decks=sum(r["peer_count"]>0 for r in rows),
             legacy_variants=sum(r["legacy_count"] for r in rows),
             peer_variants=sum(r["peer_count"] for r in rows),
             pre_candidates=sum(len(r["pre"]) for r in rows),
             creature_variants=sum(v.get("creature_change",False) for r in rows for v in r["variants"]),
             different_choices=sum(r["chosen"]["legacy"]!=r["chosen"]["robust"] for r in rows),
             results=summary,by_deck=dict(zip(rows[0]["parents"],results)),promoted=False,
             limitations=["peer-guided one to three slot swaps including creature lines; energy unchanged; not full deck construction",
                          "same 20 parent lists; different rival signatures from 365 and fresh seeds; no fitting on held-out parents or rivals",
                          "legacy swap rule on experimental panel; forced exploratory peer choice is diagnostic, not a recommendation",
                          "technical simulation; paired initial seeds rather than identical future trajectories",
                          "exploratory intervals with only 20 parent decks; shared opponents permit dependence",
                          "passive opening diagnostic, not competitive performance"])
    Path("metrics369.json").write_text(json.dumps(out,allow_nan=False))
    print("RESULT369",json.dumps({k:v for k,v in out.items() if k!="by_deck"},allow_nan=False))

if __name__=="__main__":report()

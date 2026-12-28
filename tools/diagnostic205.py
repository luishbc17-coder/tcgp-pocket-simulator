"""Diagnostic replays only. No policy fitting or promotion."""
from random import Random
from tools.neural190 import pilot
from collections import Counter
from itertools import combinations
import hashlib
import numpy as np
import json
from pathlib import Path
import sys
from math import comb

def ending(b, seat, limit):
    conditions = [int(p.points>=3)+int(not b.players[1-i].active and not b.players[1-i].bench)
                  for i,p in enumerate(b.players)]
    if b.winner is not None:
        reason = "decisive"
    elif conditions[0] == conditions[1] and conditions[0]:
        reason = "simultaneous"
    elif b.turn>=limit:
        reason = "turn_limit"
    else:
        reason = "unknown"
    return dict(reason=reason,turn=b.turn,score=[b.players[seat].points,b.players[1-seat].points])


def observe(agent, disabled=()):
    class Observed(agent):
        def __init__(self, lines):
            super().__init__(lines)
            self.changes = []

        def pick(self,p,foe,opts,default,kind):
            if kind in disabled:
                return default
            chosen = super().pick(p,foe,opts,default,kind)
            if chosen is not default:
                self.changes.append([kind,default[kind],chosen[kind]])
            return chosen

        def final_training_record(self,battle,seat):
            from battle_engine import MAX_TURNS
            return dict(**ending(battle,seat,MAX_TURNS),changes=self.changes)
    return Observed


def check_replay(data,expected,column):
    if any(expected[s][column]!=outcome for s,(outcome,record) in data.items()):
        raise ValueError("Stored outcome mismatch")


def summarize(rows):
    return dict(Counter(o for o,r in rows))


def run(path):
    from tools.parallel180 import policy, partner
    from tools.parallel185 import valid
    from tools.energy170 import FEATURES, validate
    from tools.mobility175 import MOVE
    from tools.prospective68 import eligible_decks, audit_registered_decks
    from gameplay_catalog import compile_deck, evolution_line_map
    from batch_runner import MODE_AGENTS, run_technical_batch
    from tools.preference143 import paired_metrics
    raw = Path(path).read_bytes()
    catalog = json.loads(raw)
    decks, pool, labels = eligible_decks(), {}, {}
    for name, info in audit_registered_decks(catalog,12,diverse=True)["decks"].items():
        if info["eligible"]:
            labels.setdefault(info["signature"],name)
            pool.setdefault(info["signature"],decks[name])
    keys = sorted(pool,key=lambda s:hashlib.sha256(s.encode()).digest())
    train = keys[:16]
    prior = Path("prior/candidate190.json").read_bytes()
    saved = json.loads(prior)
    initial = saved["initial"]
    if (saved["train"]!=train or saved["features"]!=[FEATURES,MOVE] or
            saved["catalog"]!=hashlib.sha256(raw).hexdigest() or not valid(initial)
            or saved["source"]!=52362024337):
        raise ValueError("Incompatible checkpoint")
    signature = hashlib.sha256(prior+Path(__file__).read_bytes()).hexdigest()
    lines = evolution_line_map(catalog)
    base = MODE_AGENTS["planning"]

    def play(x,y,seed,games,left_agent,right_agent):
        a,b = pool[x],pool[y]
        left,el = compile_deck(a["cards"],catalog)
        right,er = compile_deck(b["cards"],catalog)
        if el or er:
            raise ValueError("Invalid decks")
        data = {}
        result = run_technical_batch(left,right,energy_left=tuple(a["energy_types"]),
            energy_right=tuple(b["energy_types"]),left_payload=a,right_payload=b,
            games=games,seed=seed,line_map=lines,keep_replay=False,collect_details=False,
            agent_modes=("planning","planning"),agent_factories=(left_agent,right_agent),
            policy_ids=(left_agent.__name__,right_agent.__name__),
            experience_sink=lambda s,i,o,r:data.update({s:(o,r)}))
        validate(result,data,seed,games)
        return data

    parent = policy(base,initial,None,Counter(),Counter())
    checkpoint = Path("prior/candidate195.json").read_bytes()
    report = json.loads(Path("prior/fresh195.json").read_text())
    candidate = json.loads(checkpoint)
    panel = keys[128:136]
    if (hashlib.sha256(checkpoint).hexdigest()!=report["checkpoint"] or panel!=report["test"]
            or candidate["initial"]!=initial or candidate["catalog"]!=saved["catalog"]):
        raise ValueError("Wrong panel or checkpoint")
    expected = {row[0]:row for row in report["rows"]}
    if len(expected)!=5600:
        raise ValueError("Incomplete reference")
    names = [labels[x] for x in panel]
    print("PANEL205",json.dumps(names,ensure_ascii=False),flush=True)
    model = tuple(np.asarray(x) for x in candidate["network"])
    neural = pilot(parent,Counter(),model=model)
    arms = dict(planning=observe(base), full=observe(neural), energy_only=observe(neural,("retreat",)),
                retreat_only=observe(neural,("attach",)), linear=observe(parent))
    records, ties = [], []
    for i,(x,y) in enumerate(combinations(range(8),2)):
        for side,(a,b) in enumerate(((x,y),(y,x))):
            if a!=2 and (x,y)!=(4,6):
                continue
            seed=195000000+i*1000+side*200
            runs={name:play(panel[a],panel[b],seed,100,agent,base)
                  for name,agent in arms.items() if a==2 or name in ("planning","full")}
            check_replay(runs["planning"],expected,1)
            check_replay(runs["full"],expected,3)
            for s in range(seed,seed+100):
                row=dict(seed=s,own=a,opp=b,**{k:v[s] for k,v in runs.items()})
                (records if a==2 else ties).append(row)
    if len(records)!=700 or len(ties)!=200:
        raise ValueError("Missing diagnostic games")
    wins = lambda r,k: int(r[k][0]=="left")
    delta = lambda k: sum(wins(r,k)-wins(r,"full") for r in records)
    summary=dict(outcomes={k:summarize([r[k] for r in records]) for k in arms},
                 net_vs_full={k:delta(k) for k in arms},
                 by_opponent={i:{k:sum(wins(r,k) for r in records if r["opp"]==i)
                                 for k in arms} for i in range(8) if i!=2},
                 changes=Counter(e[0] for r in records for e in r["full"][1]["changes"]),
                 draws={})
    for k in ("planning","full"):
        d=[r[k][1] for r in ties if r[k][0]=="draw"]
        summary["draws"][k]=dict(total=len(d),reason=Counter(r["reason"] for r in d),
            scoreless=sum(r["score"]==[0,0] for r in d),
            unequal_points=sum(r["score"][0]!=r["score"][1] for r in d))
    summary["shared_draws"]=sum(r["planning"][0]==r["full"][0]=="draw" for r in ties)
    print("DIAG205",json.dumps(summary),flush=True)
    Path("diagnostic205.json").write_text(json.dumps(dict(names=names,summary=summary,
        deck2=records,draw_match=ties,diagnostic_only=True),ensure_ascii=False))


if __name__=="__main__":
    run(sys.argv[1])

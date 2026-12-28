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

from tools.diagnostic205 import check_replay
from copy import copy


def protect(before,after):
    # Preserve progress toward a damaging attack over skipping or overcharging.
    return before in ("enable","build") and after in ("skip","idle")


def purpose(b,p,foe,slot):
    if slot is None:
        return "skip"
    mon=p.all_in_play()[slot]
    charged=copy(mon)
    charged.energy=list(mon.energy)+[p.energy_types[0]]
    building=False
    for a in b.available_attacks(mon,p.all_in_play()):
        if not a.damage or b.can_pay_energy(mon,a,foe.active):
            continue
        if b.can_pay_energy(charged,a,foe.active):
            return "enable"
        if p.energy_types[0] in a.cost or "colorless" in a.cost:
            building=True
    return "build" if building else "idle"


def instrument(agent,guard=False):
    class Probe(agent):
        def __init__(self,lines):
            super().__init__(lines)
            self.moves=Counter()

        def pick(self,p,foe,opts,default,kind):
            chosen=super().pick(p,foe,opts,default,kind)
            if kind!="attach" or chosen is default or len(p.energy_types)!=1:
                return chosen
            before,after=[purpose(self._context_battle,p,foe,x["attach"]) for x in (default,chosen)]
            def label(o):
                return "skip" if o["attach"] is None else p.all_in_play()[o["attach"]].card.name
            self.moves[f"{label(default)}:{before} -> {label(chosen)}:{after}"]+=1
            if guard and protect(before,after):
                self.moves["blocked"]+=1
                return default
            return chosen

        def play_turn(self,b):
            if not hasattr(b,"trace210"):
                b.trace210=Counter()
            p=b.players[b.current]
            if p.active:
                b.trace210["start "+p.active.card.name]+=1
            return super().play_turn(b)

        def _execute_attack(self,b,viable):
            p=b.players[b.current]
            if p.active:
                name=p.active.card.name
                b.trace210["attack_phase "+name]+=1
                if not any(m.tool for m in p.all_in_play()):
                    b.trace210["no_tool "+name]+=1
                if not any(m.card.has_type("psychic") for m in p.bench):
                    b.trace210["no_psychic_bench "+name]+=1
            return super()._execute_attack(b,viable)

        def final_training_record(self,b,seat):
            return dict(moves=dict(self.moves),trace=dict(getattr(b,"trace210",{})),turns=b.turn,
                        points=[p.points for p in b.players])
    return Probe


def measure(rows):
    return dict(games=len(rows),wins=sum(x=="left" for x,_ in rows),
                draws=sum(x=="draw" for x,_ in rows),blocked=sum(r["moves"].get("blocked",0) for _,r in rows))


def run(path,task):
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

    model = tuple(np.asarray(x) for x in candidate["network"])
    neural = pilot(parent,Counter(),model=model)
    agents=dict(reference=instrument(base), neural=instrument(neural), guarded=instrument(neural,True))
    if task=="draws":
        for idx in (2,4,6):
            deck=pool[panel[idx]]
            cards,errors=compile_deck(deck["cards"],catalog)
            if errors:
                raise ValueError("Compilation failed")
            roster={m.name:[m.ability,[(a.name,a.cost,a.damage,a.effect) for a in m.attacks]]
                    for m in cards if m.kind=="pokemon"}
            print("CARDS210",idx,deck["energy_types"],json.dumps(roster,ensure_ascii=False))
        import batch_runner
        original=batch_runner.AuditedBattle
        class Logged(original):
            def attack(self,selected,*args,**kwargs):
                name=self.players[self.current].active.card.name
                key="used "+name+" "+selected.name
                p=self.players[self.current]
                if selected.effect=="own_tools_times_40" and not any(m.tool for m in p.all_in_play()):
                    self.trace210["zero_tool_uses"]+=1
                if selected.effect=="secret_guidance" and not any(m.card.has_type("psychic") for m in p.bench):
                    self.trace210["empty_guidance"]+=1
                result=super().attack(selected,*args,**kwargs)
                self.trace210[key]+=1
                return result
        batch_runner.AuditedBattle=Logged
        agents=dict(neural=agents["neural"])
    if task=="fresh":
        panel=keys[136:144]
        if len(panel)!=8 or set(panel)&set(candidate["train"]+report["test"]):
            raise ValueError("Independent panel unavailable")
    rows=[]
    for i,(x,y) in enumerate(combinations(range(8),2)):
        for side,(a,b) in enumerate(((x,y),(y,x))):
            if task=="energy" and a!=2:
                continue
            if task=="draws" and (x,y)!=(4,6):
                continue
            seed=(210000000 if task=="fresh" else 195000000)+i*1000+side*200
            games=40 if task=="fresh" else 100
            runs={k:play(panel[a],panel[b],seed,games,agent,instrument(base))
                  for k,agent in agents.items()}
            if task!="fresh":
                check_replay(runs["neural"],expected,3)
                if "reference" in runs:
                    check_replay(runs["reference"],expected,1)
            for s in range(seed,seed+games):
                rows.append(dict(seed=s,own=a,opp=b,**{k:data[s] for k,data in runs.items()}))
    summary={k:measure([r[k] for r in rows]) for k in agents}
    if task=="draws":
        for group in ("draw","decisive"):
            sample=[r["neural"][1] for r in rows if (r["neural"][0]=="draw")==(group=="draw")]
            counts=Counter()
            for record in sample:
                counts.update(record["trace"])
            summary[group]=dict(n=len(sample),trace=dict(counts))
    else:
        counts=Counter()
        for r in rows:
            counts.update(r["neural"][1]["moves"])
        summary["moves"]=counts.most_common(8)
        summary["gains"]=sum(r["guarded"][0]=="left" and r["neural"][0]!="left" for r in rows)
        summary["losses"]=sum(r["guarded"][0]!="left" and r["neural"][0]=="left" for r in rows)
    print("RESULT210",task,json.dumps(summary,ensure_ascii=False))
    Path(task+"210.json").write_text(json.dumps(dict(panel=panel,summary=summary,rows=rows)))


if __name__=="__main__":
    run(*sys.argv[1:])

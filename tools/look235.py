"""Experimental reply and follow-up valuation, no production registration."""
from collections import Counter
from dataclasses import replace
from itertools import combinations
import hashlib
import json
from pathlib import Path
import sys
import numpy as np


def projected(attack,stadium):
    if stadium is not None and attack.effect=="stadium_plus_40":
        return replace(attack,damage=attack.damage+40,effect="")
    return attack


def finish(points,target_points,projected_ko):
    return bool(projected_ko and points+target_points>=3)


def forecast(parent,prioritize=False):
    class Forecast(parent):
        projecting=False

        def predicted_damage(self,attacker,opponent,attack,bench_count,*,stadium=None):
            if self.projecting:
                stadium=self._context_battle.stadium
                attack=projected(attack,stadium)
            return super().predicted_damage(attacker,opponent,attack,bench_count,stadium=stadium)

        def _opponent_threat(self,attacker,foe,own_bench,foe_bench):
            self.projecting=True
            try:
                return super()._opponent_threat(attacker,foe,own_bench,foe_bench)
            finally:
                self.projecting=False

        def _future_best(self,own,active_idx,enemy,player,zone,enemy_reply_damage,enemy_ko):
            self.projecting=True
            try:
                result=super()._future_best(own,active_idx,enemy,player,zone,enemy_reply_damage,enemy_ko)
            finally:
                self.projecting=False
            if prioritize and finish(player.points,enemy.card.points,result.get("projected_ko")):
                # A possible finish on the next turn is not a guaranteed win.
                result=dict(result,score=result["score"]+65)
            return result
    return Forecast


def trace(original):
    class Logged(original):
        def note(self,event):
            if not hasattr(self,"events235"):
                self.events235=[Counter(),Counter()]
            self.events235[self.current][event]+=1

        def attach(self,target):
            self.note("energy "+target.card.name)
            return super().attach(target)

        def retreat(self,incoming):
            self.note("retreat "+self.players[self.current].active.card.name+" -> "+incoming.card.name)
            return super().retreat(incoming)

        def attack(self,selected,*args,**kwargs):
            self.note("attack "+selected.name)
            if selected.effect=="stadium_plus_40" and self.stadium is not None:
                self.note("stadium bonus")
            return super().attack(selected,*args,**kwargs)
    return Logged


def record(parent):
    class Reporter(parent):
        def final_training_record(self,b,seat):
            events=getattr(b,"events235",[{},{}])
            return [dict(events[seat]),dict(events[1-seat]),b.turn,b.first==seat]
    return Reporter


def run(path,task):
    from tools.parallel180 import policy, partner
    from tools.neural190 import pilot
    import batch_runner
    from tools.energy170 import FEATURES, validate
    from tools.mobility175 import MOVE
    from tools.prospective68 import eligible_decks, audit_registered_decks
    from gameplay_catalog import compile_deck, evolution_line_map
    from batch_runner import MODE_AGENTS, run_technical_batch
    raw = Path(path).read_bytes()
    catalog = json.loads(raw)
    decks, pool, names = eligible_decks(), {}, {}
    for name, info in audit_registered_decks(catalog,12,diverse=True)["decks"].items():
        if info["eligible"]:
            names.setdefault(info["signature"],name)
            pool.setdefault(info["signature"],decks[name])
    keys = sorted(pool,key=lambda s:hashlib.sha256(s.encode()).digest())
    prior=Path("prior/candidate195.json").read_bytes()
    if hashlib.sha256(prior).hexdigest()!="096a16eec4e606988e59682a71d703f0dc5b5f2294a1f351d0b3a5c5c31cf74c":
        raise ValueError("Unexpected parent")
    saved=json.loads(prior)
    if saved["catalog"]!=hashlib.sha256(raw).hexdigest():
        raise ValueError("Catalog mismatch")
    initial=saved["initial"]
    batch_runner.AuditedBattle=trace(batch_runner.AuditedBattle)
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
    model=tuple(np.asarray(a) for a in saved["network"])
    neural=pilot(parent,Counter(),model=model)
    policies=[record(a) for a in (neural,forecast(neural),forecast(neural,True))]
    focus=decks["c2_mega_mewtwo_x_ex_c1"]["signature"]
    if task=="focus":
        jobs=[(focus,focus,270000000,800)]
    elif task in ("mirrorA","mirrorB"):
        start=200 if task=="mirrorA" else 224
        jobs=[(x,x,271000000+i*1000,100) for i,x in enumerate(keys[start:start+24],start) if x!=focus]
    else:
        start={"crossA":312,"crossB":320}[task]
        panel=keys[start:start+8]
        if len(panel)!=8 or set(panel)&set(saved["train"]):
            raise ValueError("Panel mismatch")
        jobs=[(a,b,272000000+start*100000+i*1000+side*200,48)
              for i,(x,y) in enumerate(combinations(panel,2))
              for side,(a,b) in enumerate(((x,y),(y,x)))]
    rows=[]
    for x,y,seed,n in jobs:
        opponent=base if x!=y else MODE_AGENTS["strategic"]
        runs=[play(x,y,seed,n,a,opponent) for a in policies]
        for key in sorted(runs[0]):
            rows.append([names[x],names[y],key,[r[key][0] for r in runs],
                         [r[key][1] for r in runs] if task=="focus" else None])
    summary=dict(n=len(rows),wins=[sum(r[3][i]=="left" for r in rows) for i in range(3)],
                 draws=[sum(r[3][i]=="draw" for r in rows) for i in range(3)])
    for i in (1,2):
        margins=Counter()
        for x,y,_,results,_ in rows:
            margins[tuple(sorted((x,y)))]+=int(results[i]=="left")-int(results[0]=="left")
        summary[str(i)]=dict(gained=sum(r[3][i]=="left" and r[3][0]!="left" for r in rows),
            lost=sum(r[3][i]!="left" and r[3][0]=="left" for r in rows),
            worse=sum(x<0 for x in margins.values()),worst=min(margins.values()))
    if task=="focus":
        for i in range(3):
            for side in range(2):
                tally=Counter()
                for r in rows:
                    tally.update(r[4][i][side])
                print("TRACE235",i,side,json.dumps(tally))
        print("ROSTER235",[(c.name,[(a.name,a.effect,a.damage,a.cost) for a in c.attacks]) for c in compile_deck(pool[focus]["cards"],catalog)[0] if c.kind=="pokemon"])
    print("RESULT235",task,json.dumps(summary))
    Path(task+"235.json").write_text(json.dumps(dict(summary=summary,rows=rows)))


if __name__=="__main__":
    run(*sys.argv[1:])

"""Learn which of two legal proposals to use. No deck names in the decision inputs."""
from collections import Counter
import hashlib
import json
from itertools import combinations
from pathlib import Path
import sys
import numpy as np
from neural195 import Neural195Direct
from tools.dispatch240 import FLAGGED, intervention, PARENT
from tools.board220 import power

SCORE={"left":1.0,"draw":.5,"right":0.0}
KINDS=("attach","retreat")


def permitted(current,other):
    if current["immediate_ko"] and not other["immediate_ko"]:
        return False
    return not (current["survives_worst_visible_reply"] and not other["survives_worst_visible_reply"])


def state(p,foe,a,b,kind):
    board=p.all_in_play()
    def local(o):
        slot=o[kind]
        m=board[slot] if slot is not None else None
        ready,soon=power(m,board,foe.active) if m else (0,0)
        return [float(slot is None),float(slot==0),float(slot not in (None,0)),
                len(m.energy)/4 if m else 0,ready/160,soon/160,
                (m.max_hp-m.damage)/200 if m else 0,
                float(bool(m and foe.points+m.card.points>=3)),
                o["current_damage"]/160,float(o["immediate_ko"]),
                float(o["survives_worst_visible_reply"]),o["retreat_cost"]/3,
                o["setup_bonus"]/30,min(2,o["incoming_risk"]/160)]
    x,y=local(a),local(b)
    context=[1.,p.points/3,foe.points/3,len(p.bench)/3,
             float(p.active.card.points+foe.points>=3),
             float(foe.active.card.points+p.points>=3),
             float(any(power(m,board,foe.active)[0]>0 for m in p.bench))]
    return context+x+y+[max(-1.,min(1.,(b["score"]-a["score"])/100))]


def use_old(x,w):
    return float(np.dot(x,w))>.025


def selector(only=None,force=False,weights=None):
    class Selector(Neural195Direct):
        def __init__(self,lines):
            super().__init__(lines)
            self.samples=[]
            self.capture=False

        def _sequence_options(self,p,foe,allow_energy=True,allow_retreat=True):
            opts=super()._sequence_options(p,foe,allow_energy,allow_retreat)
            if self.capture and allow_energy:
                self.energy_plans=opts
            return opts

        def decide(self,battle,current,opts,kind):
            if not opts or (only and (kind!=only or self.samples)):
                return current
            p,foe=battle.players[battle.current],battle.players[1-battle.current]
            if not p.active or not foe.active or len(p.energy_types)!=1:
                return current
            helper=self._basic_only_reference
            helper._context_battle=battle
            try:
                alt=helper.select_energy_target(p) if kind=="attach" else helper._retreat_option(battle)
            finally:
                helper._context_battle=None
            if alt is current:
                return current
            board=p.all_in_play()
            def find(mon):
                return next((o for o in opts if
                    (None if o[kind] is None else board[o[kind]]) is mon),None)
            a,b=find(current),find(alt)
            if a is None or b is None or not permitted(a,b):
                return current
            x=state(p,foe,a,b,kind)
            switch=force if only else use_old(x,weights[kind])
            self.samples.append([kind,battle.turn,a[kind],b[kind],switch,x if only else None])
            return alt if switch else current

        def select_energy_target(self,p):
            self.capture=True
            self.energy_plans=[]
            try:
                current=super().select_energy_target(p)
            finally:
                self.capture=False
            return self.decide(self._context_battle,current,self.energy_plans,"attach")

        def _retreat_option(self,battle):
            current=super()._retreat_option(battle)
            return self.decide(battle,current,self.move_options,"retreat")

        def final_training_record(self,b,seat):
            return self.samples
    return Selector


def fit(rows):
    x=np.asarray([r[0] for r in rows],float)
    y=np.asarray([r[1] for r in rows],float)
    if x.ndim!=2 or x.shape[1]!=36 or not np.isfinite(x).all() or not np.isin(y,[-1,-.5,0,.5,1]).all():
        raise ValueError("Invalid samples")
    return np.linalg.solve(x.T@x+40*np.eye(x.shape[1]),x.T@y).tolist()


def run(path,task):
    from tools.parallel185 import valid
    from tools.energy170 import FEATURES, validate
    from tools.mobility175 import MOVE
    from tools.prospective68 import eligible_decks, audit_registered_decks
    from gameplay_catalog import compile_deck, evolution_line_map
    from batch_runner import MODE_AGENTS, run_technical_batch
    raw = Path(path).read_bytes()
    catalog = json.loads(raw)
    decks, pool = eligible_decks(), {}
    for name, info in audit_registered_decks(catalog,12,diverse=True)["decks"].items():
        if info["eligible"]:
            pool.setdefault(info["signature"],decks[name])
    keys = sorted(pool,key=lambda s:hashlib.sha256(s.encode()).digest())
    train = keys[:16]
    if len(keys)<328:
        raise ValueError("Missing evaluation decks")
    prior = Path("prior/candidate215.json").read_bytes()
    saved = json.loads(prior)
    initial = saved["initial"]
    if (hashlib.sha256(prior).hexdigest()!=PARENT or saved["games"]!=2000000
            or saved["train"]!=train+keys[144:192]+keys[248:280] or not valid(initial)
            or saved["catalog"]!=hashlib.sha256(raw).hexdigest()):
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


    focus=[decks[name]["signature"] for name in FLAGGED]
    train=[k for k in saved["train"] if k not in focus]
    if len(set(focus))!=4 or set(train)&set(keys[296:328]) or len(keys)<328:
        raise ValueError("Invalid split")
    if task.isdigit():
        worker=int(task)
        group=train[worker::12]
        samples={k:[] for k in KINDS}
        games=0
        for i,(a,b) in enumerate(combinations(group,2)):
            for side,(x,y) in enumerate(((a,b),(b,a))):
                for j,kind in enumerate(KINDS):
                    seed=310000000+worker*100000+i*1000+side*300+j*100
                    original,changed=[play(x,y,seed,24,selector(kind,v),base) for v in (False,True)]
                    games+=48
                    for key,(outcome,events) in original.items():
                        result,other=changed[key]
                        if not events:
                            if other or outcome!=result:
                                raise ValueError("Control mismatch")
                            continue
                        if len(other)!=1 or events[0][:4]!=other[0][:4] or events[0][5]!=other[0][5]:
                            raise ValueError("Decision mismatch")
                        samples[kind].append([events[0][5],SCORE[result]-SCORE[outcome]])
        Path(f"sample-{worker}.json").write_text(json.dumps(dict(signature=signature,
            train=group,games=games,samples=samples)))
        return

    data=json.loads(Path("selector245.json").read_text())
    if signature!=data["signature"] or set(data["train"])!=set(train):
        raise ValueError("Selector mismatch")
    if task=="focus":
        panel=focus
        jobs=[(x,x,320000000+i*1000,400) for i,x in enumerate(panel)]
    else:
        index=["crossA","crossB","mirrorA","mirrorB"].index(task)
        panel=keys[296+8*index:304+8*index]
        start=321000000+index*100000
        if index<2:
            jobs=[(x,y,start+i*1000+side*200,64) for i,(a,b) in enumerate(combinations(panel,2))
                  for side,(x,y) in enumerate(((a,b),(b,a)))]
        else:
            jobs=[(x,x,start+i*1000,240) for i,x in enumerate(panel)]
    if set(panel)&set(train):
        raise ValueError("Holdout overlap")
    agents=[Neural195Direct,intervention(True,True),selector(weights=data["weights"])]
    rows=[]
    counts=Counter()
    for x,y,seed,n in jobs:
        runs=[play(x,y,seed,n,a,base if x!=y else MODE_AGENTS["strategic"]) for a in agents]
        for key in sorted(runs[0]):
            events=runs[2][key][1]
            flags=[e[4] for e in events]
            counts["mixed"]+=int(any(flags) and not all(flags))
            for k in KINDS:
                counts[k]+=sum(e[0]==k and e[4] for e in events)
            rows.append([panel.index(x),panel.index(y),key,[r[key][0] for r in runs],events])
    summary=dict(n=len(rows),wins=[sum(r[3][i]=="left" for r in rows) for i in range(3)],
        draws=[sum(r[3][i]=="draw" for r in rows) for i in range(3)],choices=counts)
    for i in (0,1):
        margins=Counter()
        for x,y,_,out,_ in rows:
            margins[tuple(sorted((x,y)))]+=int(out[2]=="left")-int(out[i]=="left")
        summary[str(i)]=[sum(r[3][2]=="left" and r[3][i]!="left" for r in rows),
            sum(r[3][2]!="left" and r[3][i]=="left" for r in rows),
            sum(m<0 for m in margins.values()),min(margins.values())]
    print("RESULT245",task,json.dumps(summary))
    Path(task+"245.json").write_text(json.dumps(dict(summary=summary,panel=panel,rows=rows)))


def train_model():
    prior=Path("prior/candidate215.json").read_bytes()
    signature=hashlib.sha256(prior+Path(__file__).read_bytes()).hexdigest()
    rows={k:[] for k in KINDS}
    train=[]
    games=0
    for i in range(12):
        d=json.loads(Path(f"sample-{i}.json").read_text())
        if d["signature"]!=signature or set(train)&set(d["train"]):
            raise ValueError("Invalid shard")
        train.extend(d["train"])
        games+=d["games"]
        for k in KINDS:
            rows[k].extend(d["samples"][k])
    print("TRAIN245",len(train),games,{k:len(rows[k]) for k in KINDS})
    Path("selector245.json").write_text(json.dumps(dict(signature=signature,train=train,
        weights={k:fit(rows[k]) for k in KINDS})))


if __name__=="__main__":
    if sys.argv[1]=="fit":
        train_model()
    else:
        run(*sys.argv[1:])

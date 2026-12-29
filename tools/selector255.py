"""Learn which of two legal proposals to use. No deck names in the decision inputs."""
from collections import Counter
import hashlib
import json
from itertools import combinations
from pathlib import Path
import sys
import numpy as np
from time import perf_counter
from tools.strategy250 import strategy
from tools.profile255 import profile
from tools.risk255 import risk
from tools.learn255 import features, fit as contextual, choose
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


def selector(only=None,force=False,weights=None,style_mode='all'):
    class Selector(Neural195Direct):
        def __init__(self,lines):
            super().__init__(lines)
            self.samples=[]
            self.capture=False

        def configure_own_deck(self, roster):
            cards=tuple(roster)
            self.deck_profile=profile(cards)
            return super().configure_own_deck(cards)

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
            label=strategy(p,foe,a,b,kind)
            z=features(self.deck_profile,risk(p,foe,a,b,kind),x)
            if only:
                x=x+z
                switch=force
            else:
                switch=choose(weights[kind],style_mode,kind,label,x,z)
            self.samples.append([kind,battle.turn,a[kind],b[kind],switch,x if only else None,label])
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
        samples={k:[] for k in KINDS}
        seeds=[]
        for job,(x,y,seed,kind) in enumerate(schedule(train)):
            if job%20!=worker:
                continue
            seeds.append(seed)
            original,changed=[play(x,y,seed,24,selector(kind,v),base) for v in (False,True)]
            for key,(outcome,events) in original.items():
                result,other=changed[key]
                if not events:
                    if other or outcome!=result:
                        raise ValueError("Control mismatch")
                    continue
                if len(other)!=1 or events[0][:4]!=other[0][:4] or events[0][5:]!=other[0][5:]:
                    raise ValueError("Decision mismatch")
                samples[kind].append([events[0][5],SCORE[result]-SCORE[outcome],events[0][6]])
        Path(f"sample-{worker}.json").write_text(json.dumps(dict(signature=signature,
            train=train,seeds=seeds,samples=samples)))
        return

    data=json.loads(Path("selector255.json").read_text())
    if signature!=data["signature"] or data["train"]!=train:
        raise ValueError("Selector mismatch")
    task,part=task.split("-")
    if task=="focus":
        panel=focus
        jobs=[(x,x,340000000+i*1000,400) for i,x in enumerate(panel)]
    else:
        index=["crossA","crossB","mirrorA","mirrorB"].index(task)
        panel=keys[296+8*index:304+8*index]
        start=341000000+index*100000
        if index<2:
            jobs=[(x,y,start+i*1000+side*200,64) for i,(a,b) in enumerate(combinations(panel,2))
                  for side,(x,y) in enumerate(((a,b),(b,a)))]
        else:
            jobs=[(x,x,start+i*1000,240) for i,x in enumerate(panel)]
    if set(panel)&set(train):
        raise ValueError("Holdout overlap")
    agents=[Neural195Direct,intervention(True,True)]+[selector(weights=data["weights"],style_mode=k)
                                                     for k in MODES[2:]]
    rows=[]
    durations=Counter()
    for x,y,seed,n in jobs:
        # Each chunk is a multiple of four to preserve the original seating sequence.
        start=seed+int(part)*(n//4)
        runs=[]
        for label,agent in zip(MODES,agents):
            before=perf_counter()
            runs.append(play(x,y,start,n//4,agent,base if x!=y else MODE_AGENTS["strategic"]))
            durations[label]+=perf_counter()-before
        for key in sorted(runs[0]):
            rows.append([panel.index(x),panel.index(y),key,[r[key][0] for r in runs],
                         [[[e[0],e[4],e[6]] for e in runs[j][key][1]] for j in (2,3)]])
    Path(f"eval-{task}-{part}.json").write_text(json.dumps(dict(panel=panel,rows=rows,durations=durations)))


MODES=["direct","legacy_decisions","prior","all","profile","risk","attach","retreat"]
PANELS=["focus","crossA","crossB","mirrorA","mirrorB"]


def schedule(train):
    for worker in range(12):
        for i,(a,b) in enumerate(combinations(train[worker::12],2)):
            for side,(x,y) in enumerate(((a,b),(b,a))):
                for j,kind in enumerate(KINDS):
                    yield x,y,310000000+worker*100000+i*1000+side*300+j*100,kind


def train_model():
    prior=Path("prior/candidate215.json").read_bytes()
    signature=hashlib.sha256(prior+Path(__file__).read_bytes()).hexdigest()
    rows={k:[] for k in KINDS}
    for i in range(20):
        d=json.loads(Path(f"sample-{i}.json").read_text())
        if not i:
            train=d["train"]
        expected=[r[2] for r in list(schedule(train))[i::20]]
        if d["signature"]!=signature or train!=d["train"] or d["seeds"]!=expected:
            raise ValueError("Invalid shard")
        for k in KINDS:
            rows[k].extend(d["samples"][k])
    if [len(rows[k]) for k in KINDS]!=[10917,2965]:
        raise ValueError("Training coverage differs from 245")
    weights={}
    for k in KINDS:
        weights[k]=contextual(rows[k])
        print("TRAIN255",k,dict(Counter(label for _,_,label in rows[k])))
    Path("selector255.json").write_text(json.dumps(dict(signature=signature,train=train,weights=weights)))


def report():
    seen=set()
    results={}
    for name,n in zip(PANELS,[1600,3584,3584,1920,1920]):
        rows=[]
        times=Counter()
        panel=None
        for i in range(4):
            d=json.loads(Path(f"eval-{name}-{i}.json").read_text())
            if i and d["panel"]!=panel:
                raise ValueError("Panel mismatch")
            panel=d["panel"]
            rows+=d["rows"]
            times.update(d["durations"])
        keys={r[2] for r in rows}
        if len(keys)!=n or len(rows)!=n or seen&keys:
            raise ValueError("Incomplete or duplicate seeds")
        seen.update(keys)
        wins=[sum(r[3][i]=="left" for r in rows) for i in range(len(MODES))]
        draws=[sum(r[3][i]=="draw" for r in rows) for i in range(len(MODES))]
        margins=Counter()
        switches=Counter()
        for x,y,seed,out,histories in rows:
            margins[tuple(sorted((x,y)))]+=SCORE[out[3]]-SCORE[out[2]]
            for tag,events in zip(("prior","all"), histories):
                switches.update(tag+"_"+kind for kind,change,label in events if change)
        values=np.array(list(margins.values()))
        rng=np.random.default_rng(255)
        bounds=np.percentile(rng.choice(values,(10000,len(values))).sum(axis=1)*100/n,[2.5,97.5])
        result=dict(n=n,wins=wins,draws=draws,worse=sum(v<0 for v in margins.values()),worst=min(margins.values()),
                    switches=switches,cluster_interval_pp=bounds.tolist(),rate=round(n*len(MODES)/sum(times.values()),2))
        results[name]=result
        print("RESULT255",name,json.dumps(result))
    Path("metrics255.json").write_text(json.dumps(dict(modes=MODES,results=results)))


if __name__=="__main__":
    if sys.argv[1]=="fit":
        train_model()
    elif sys.argv[1]=="report":
        report()
    else:
        run(*sys.argv[1:])

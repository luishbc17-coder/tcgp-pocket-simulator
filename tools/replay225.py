"""Replay one decision per game with frozen continuations. No production registration."""
from collections import Counter
from copy import copy
from itertools import combinations
import hashlib
import json
from pathlib import Path
import sys
import numpy as np

from tools.board220 import PARENT, power
from tools.neural190 import pilot, vector

KINDS = ("attach","retreat")
REWARD = {"left":1.,"draw":.5,"right":0.}


def features(p,foe,o,kind):
    slot = o[kind]
    target = p.all_in_play()[slot] if slot is not None else None
    local = [0.]*6
    if target is not None:
        now,next_hit = power(target,p.all_in_play(),foe.active)
        possible = [c for c in p.hand if c.kind=="pokemon" and c.stage==target.card.stage+1
                    and c.evolves_from.casefold()==target.hand_parent()]
        local = [now/200,next_hit/200,float(bool(possible)),
                 max([0]+[c.hp-target.card.hp for c in possible])/200,
                 float(foe.points+target.card.points>=3),float(target is p.active)]
    finish = o["immediate_ko"] and (p.points+foe.active.card.points>=3 or not foe.bench)
    return np.array(vector(p,foe,o,kind)[54:]+local+[float(finish),o["score"]/100,
        float(slot is not None and not p.bench),float(o["attack"] is not None)],dtype=float)


def allowed(current,other):
    return (abs(current["score"]-other["score"])<=30 and
            current["immediate_ko"]==other["immediate_ko"] and
            current["survives_worst_visible_reply"]==other["survives_worst_visible_reply"])


def fingerprint(b):
    # Only the replay check sees the RNG and full state. Never pass them to the model.
    return hashlib.sha256(repr((b.turn,b.current,b.players,b.stadium,b.rng.getstate())).encode()).hexdigest()


def probe(parent,kind,arm=0,weights=None):
    class Probe(parent):
        event = None
        in_energy = False

        def select_energy_target(self,player):
            self.in_energy=True
            try:
                return super().select_energy_target(player)
            finally:
                self.in_energy=False

        def pick(self,p,foe,opts,default,decision):
            chosen=super().pick(p,foe,opts,default,decision)
            if (self.event is not None or decision!=kind or not p.active or not foe.active
                    or (kind=="attach" and (not self.in_energy or len(p.energy_types)!=1
                        or p.selected_energy is None or p.energy_used))):
                return chosen
            pool={chosen[kind]:chosen}
            for row in opts:
                pool.setdefault(row[kind],row)
            if len(pool)<2:
                return chosen
            options=list(pool.values())
            b=self._context_battle
            delta=[features(p,foe,o,kind)-features(p,foe,chosen,kind) for o in options]
            picked=arm if arm<len(options) else 0
            if weights is not None:
                scores=[float(v@weights) if allowed(chosen,o) else -np.inf for o,v in zip(options,delta)]
                best=int(np.argmax(scores))
                picked=best if scores[best]>.025 else 0
            self.event=(fingerprint(b),list(pool),picked,[d.tolist() for d in delta],b.turn)
            return options[picked]

        def final_training_record(self,b,seat):
            p,q=b.players[seat],b.players[1-seat]
            return (self.event,b.turn,p.points-q.points,
                    sum(len(m.energy) for m in p.all_in_play())-sum(len(m.energy) for m in q.all_in_play()))
    return Probe


def fit(rows):
    if not rows:
        raise ValueError("No alternatives")
    x=np.asarray([r[0] for r in rows])
    y=np.asarray([r[1] for r in rows])
    if not np.isfinite(x).all() or not np.isin(y,[-1,-.5,0,.5,1]).all():
        raise ValueError("Bad labels")
    return np.linalg.solve(x.T@x+50*np.eye(x.shape[1]),x.T@y)


def panel(keys,learn,task):
    if len(keys)<328 or set(keys[312:328])&set(learn):
        raise ValueError("Invalid holdout")
    if task in ("fresh","replica"):
        start=312 if task=="fresh" else 320
        return keys[start:start+8],100,250000000+(start-312)*100000
    worker=int(task)
    if not 0<=worker<12:
        raise ValueError("Bad worker")
    return learn[worker::12],24,245000000+worker*100000


def run(path,task):
    from tools.parallel180 import policy, partner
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
    if len(keys)<296:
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

    parent = policy(base,initial,None,Counter(),Counter())
    model = tuple(np.asarray(a,dtype=float) for a in saved["network"])
    if [a.shape for a in model]!=[(66,32),(32,),(32,),(1,)] or not all(np.isfinite(a).all() for a in model):
        raise ValueError("Invalid network")
    learn = saved["train"]
    if len(set(learn))!=96 or set(learn)&set(keys[112:144]+keys[192:248]+keys[280:296]):
        raise ValueError("Invalid partition")
    previous = pilot(parent,Counter(),model=model)
    decks,games,start=panel(keys,learn,task)
    testing=task in ("fresh","replica")
    records=[]
    counts=Counter()
    for idx,(x,y) in enumerate(combinations(decks,2)):
        for side,(a,b) in enumerate(((x,y),(y,x))):
            seed=start+idx*2000+side*1000
            # Cross deck direction with decision type rather than assigning one type per deck.
            for k,kind in enumerate(KINDS):
                n=games//2 if not testing else games
                first=seed+k*300
                original=play(a,b,first,n,probe(previous,kind),base)
                counts["original"]+=n
                if testing:
                    model_file=json.loads(Path("weights225.json").read_text())
                    if model_file["signature"]!=signature:
                        raise ValueError("Invalid weights")
                    weights=np.array(model_file[kind])
                    runs=[play(a,b,first,n,probe(previous,kind,weights=weights),base)]
                else:
                    limit=max([1]+[len(v[1][0][1]) for v in original.values() if v[1][0]])
                    runs=[play(a,b,first,n,probe(previous,kind,arm),base) for arm in range(1,limit)]
                for j,run2 in enumerate(runs,1):
                    counts["replays"]+=n
                    for key,(old,meta) in original.items():
                        new,other=run2[key]
                        e,f=meta[0],other[0]
                        if (e is None)!=(f is None) or (e and e[:2]!=f[:2]):
                            raise ValueError(("Non-identical replay",key))
                        if not f or not f[2]:
                            if old!=new or meta!=other:
                                raise ValueError(("Control diverged",key))
                            counts["controls"]+=1
                            if not testing:
                                continue
                        if not testing and f[2]!=j:
                            raise ValueError("Wrong alternative")
                        changes=[b-a for a,b in zip(meta[1:],other[1:])]
                        records.append(dict(seed=key,pair=idx,kind=kind,old=old,new=new,
                            changed=bool(f and f[2]),turn=e[4] if e else None,
                            slots=[e[1][0],f[1][f[2]]] if f else None,
                            features=f[3][f[2]] if f and not testing else None,
                            changes=changes))
    if testing:
        for kind in KINDS:
            group=[r for r in records if r["kind"]==kind]
            if len(group)!=5600:
                raise ValueError("Invalid evaluation size")
            margins=[sum(int(r["new"]=="left")-int(r["old"]=="left") for r in group
                         if r["pair"]==i) for i in range(28)]
            print("RESULT225",task,kind,json.dumps(dict(changed=sum(r["changed"] for r in group),
                gains=sum(r["new"]=="left" and r["old"]!="left" for r in group),
                losses=sum(r["new"]!="left" and r["old"]=="left" for r in group),
                draws=[sum(r[k]=="draw" for r in group) for k in ("old","new")],
                better=sum(m>0 for m in margins),worse=sum(m<0 for m in margins),worst=min(margins))))
    Path(f"replay-{task}.json").write_text(json.dumps(dict(signature=signature,task=task,
        decks=decks,counts=counts,records=records)))


def train():
    signature=hashlib.sha256(Path("prior/candidate215.json").read_bytes()+Path(__file__).read_bytes()).hexdigest()
    weights=dict(signature=signature)
    rows=[]
    seen=set()
    counts=Counter()
    for i in range(12):
        shard=json.loads(Path(f"parts/replay-{i}.json").read_text())
        if (shard["task"]!=str(i) or shard["signature"]!=signature or
                seen.intersection(shard["decks"]) or shard["counts"]["original"]!=1344):
            raise ValueError("Bad shard")
        seen.update(shard["decks"])
        rows+=shard["records"]
        counts.update(shard["counts"])
    if len(seen)!=96:
        raise ValueError("Wrong training set")
    print("GAMES225",json.dumps(counts))
    for kind in KINDS:
        group=[r for r in rows if r["kind"]==kind]
        weights[kind]=fit([(r["features"],REWARD[r["new"]]-REWARD[r["old"]]) for r in group]).tolist()
        print("FIT225",kind,len(group),"recoverable",len({r["seed"] for r in group if
              r["old"]=="right" and r["new"]=="left"}),"lost",len({r["seed"] for r in group if
              r["old"]=="left" and r["new"]=="right"}))
    Path("weights225.json").write_text(json.dumps(weights))


if __name__=="__main__":
    if sys.argv[1]=="train":
        train()
    else:
        run(*sys.argv[1:])

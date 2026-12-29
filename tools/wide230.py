"""Frozen 195/215 vs expanded network with and without the 225 energy preference."""
from collections import Counter
import hashlib
from itertools import combinations
import json
from pathlib import Path
import sys
import numpy as np
from tools import board220, replay225
from tools.board220 import extras, PARENT
from tools.neural190 import alternatives, pilot, predict, vector
from tools.scale195 import fine_tune

OLD = "096a16eec4e606988e59682a71d703f0dc5b5f2294a1f351d0b3a5c5c31cf74c"


def expand(model):
    w,b,v,c=model
    wide=np.zeros((93,64))
    wide[:66,:32]=w
    wide[:,32:]=np.random.default_rng(230).normal(0,.1,(93,32))
    return wide,np.pad(b,(0,32)),np.pad(v,(0,32)),c.copy()


def panel(keys,task):
    if len(keys)<336 or len(set(keys))!=len(keys):
        raise ValueError("Missing unique decks")
    return {"fresh":keys[328:332],"replica":keys[332:336],"mirror":keys[200:248]}[task]


def wide_policy(previous,net):
    class Wide(previous):
        def pick(self,p,foe,opts,default,kind):
            pool=alternatives(opts,default,kind)
            if len(pool)<2 or not p.active or not foe.active:
                return default
            turn=self._context_battle.turn
            x=np.array([vector(p,foe,o,kind)+sum(extras(p,foe,o,turn),[]) for o in pool])
            values=predict(x,net)
            best=int(values.argmax())
            return pool[best] if values[best]-values[0]>.02 else default
    return Wide


def train():
    prior=Path("prior/candidate215.json").read_bytes()
    if hashlib.sha256(prior).hexdigest()!=PARENT:
        raise ValueError("Wrong initial weights")
    old=tuple(np.asarray(a) for a in json.loads(prior)["network"])
    signature=hashlib.sha256(prior+Path(board220.__file__).read_bytes()).hexdigest()
    blocks=[]
    for i in range(8):
        with np.load(f"parts/board-{i}.npz",allow_pickle=False) as p:
            d=p["data"]
            if (str(p["signature"])!=signature or int(p["worker"])!=i or d.shape[1]!=96
                    or not np.all((d[:,1]>=240000000+i*100000)&(d[:,1]<240100000+i*100000))):
                raise ValueError("Wrong training sample")
            blocks.append(d)
    data=np.concatenate(blocks)
    if len(data)!=23395 or len(np.unique(data[:,1]))!=len(data):
        raise ValueError("Missing or repeated samples")
    x,y=data[:,3:],data[:,2]
    model=expand(old)
    np.testing.assert_allclose(predict(x,model),predict(x[:,:66],old),atol=1e-12)
    trained=fine_tune(x,y,model)
    energy=json.loads(Path("prior/weights225.json").read_text())
    if (energy["signature"]!=hashlib.sha256(prior+Path(replay225.__file__).read_bytes()).hexdigest()
            or len(energy["attach"])!=22 or not np.isfinite(energy["attach"]).all()):
        raise ValueError("Invalid energy preferences")
    Path("candidate230.json").write_text(json.dumps(dict(parent=PARENT,network=[a.tolist() for a in trained],
        energy=energy["attach"],samples=len(data),promoted=False)))
    print("FIT230",x.shape,trained[0].shape)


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
    first=Path("prior/candidate195.json").read_bytes()
    if hashlib.sha256(first).hexdigest()!=OLD or json.loads(first)["initial"]!=initial:
        raise ValueError("Wrong 195 parent")
    original=pilot(parent,Counter(),model=tuple(np.asarray(a) for a in json.loads(first)["network"]))
    candidate=json.loads(Path("candidate230.json").read_text())
    if candidate["parent"]!=PARENT:
        raise ValueError("Wrong 230 parent")
    wide=wide_policy(previous,tuple(np.asarray(a) for a in candidate["network"]))
    combined=replay225.probe(wide,"attach",weights=np.asarray(candidate["energy"]))
    agents=[original,previous,wide,combined]
    test=panel(keys,task)
    if set(test)&set(learn):
        raise ValueError("Overlapping sample")
    mirror=task=="mirror"
    if mirror:
        jobs=[(i,x,x,260000000+i*1000) for i,x in enumerate(test)]
    else:
        start=261000000 if task=="fresh" else 262000000
        jobs=[(i,a,b,start+i*1000+j*300) for i,(x,y) in enumerate(combinations(test,2))
              for j,(a,b) in enumerate(((x,y),(y,x)))]
    rows=[]
    for i,a,b,seed in jobs:
        runs=[play(a,b,seed,100 if mirror else 200,agent,MODE_AGENTS["strategic"] if mirror else base)
              for agent in agents]
        for key in sorted(runs[0]):
            rows.append([i,key]+[r[key][0] for r in runs])
    summary=dict(n=len(rows),wins=[sum(r[k]=="left" for r in rows) for k in range(2,6)],
                 draws=[sum(r[k]=="draw" for r in rows) for k in range(2,6)])
    for k,j in [(4,3),(5,2),(5,3),(5,4)]:
        gains=sum(r[k]=="left" and r[j]!="left" for r in rows)
        losses=sum(r[k]!="left" and r[j]=="left" for r in rows)
        margins=[sum(int(r[k]=="left")-int(r[j]=="left") for r in rows if r[0]==i)
                 for i in range(48 if mirror else 6)]
        summary[f"{k}-{j}"]=[gains,losses,sum(m>0 for m in margins),sum(m<0 for m in margins),min(margins)]
    print("RESULT230",task,json.dumps(summary))
    Path(f"{task}230.json").write_text(json.dumps(dict(summary=summary,test=test,rows=rows,
        checkpoint=hashlib.sha256(Path("candidate230.json").read_bytes()).hexdigest())))


if __name__=="__main__":
    if sys.argv[1]=="train":
        train()
    else:
        run(*sys.argv[1:])

"""Paired direct inference and isolated all-basic regression diagnostics."""
from collections import Counter
from itertools import combinations
import hashlib
import json
import sys
from pathlib import Path
import numpy as np
from tools.dispatch236 import PREVIOUS, FOCUS, observe, PARENT, OLD
from neural195 import Neural195, Neural195Direct

FLAGGED=sorted(n for n in PREVIOUS if "hoopa" in n)
NAMES=["direct195","direct215","historical","old_energy","old_retreat","both_old","planner"]


def intervention(energy,retreat):
    class Variant(Neural195Direct):
        def select_energy_target(self,player):
            if not energy:
                return super().select_energy_target(player)
            helper=self._basic_only_reference
            helper._context_battle=self._context_battle
            try:
                return helper.select_energy_target(player)
            finally:
                helper._context_battle=None

        def _retreat_option(self,battle):
            if not retreat:
                return super()._retreat_option(battle)
            helper=self._basic_only_reference
            helper._context_battle=battle
            try:
                return helper._retreat_option(battle)
            finally:
                helper._context_battle=None
    return Variant


def jobs(keys,basics,evolved):
    for i,name in enumerate(FLAGGED):
        for rep in range(2):
            yield "focus"+str(rep),name,name,300000000+i*2000+rep*1000,400
    for offset,(tag,group) in enumerate((("basic",basics),("evolved",evolved))):
        for i,name in enumerate(group):
            yield tag,name,name,301000000+offset*1000000+i*1000,240
    for rep in range(2):
        panel=keys[312+rep*8:320+rep*8]
        for i,(a,b) in enumerate(combinations(panel,2)):
            for side,(x,y) in enumerate(((a,b),(b,a))):
                yield "cross"+str(rep),x,y,303000000+rep*1000000+1000*i+side*200,80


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


    model = tuple(np.asarray(a,dtype=float) for a in saved["network"])
    if [a.shape for a in model]!=[(66,32),(32,),(32,),(1,)] or not all(np.isfinite(a).all() for a in model):
        raise ValueError("Invalid network")
    learn = saved["train"]
    if len(set(learn))!=96 or set(learn)&set(keys[112:144]+keys[192:248]+keys[280:296]):
        raise ValueError("Invalid partition")
    if hashlib.sha256(Path("candidate195.json").read_bytes()).hexdigest()!=OLD:
        raise ValueError("Invalid 195")
    if json.loads(Path("candidate195.json").read_text())["initial"]!=initial:
        raise ValueError("Different inherited weights")
    class Direct215(Neural195Direct):
        def __init__(self,lines):
            super().__init__(lines)
            self.network=model

    class Planner(base):
        use_basic_reference=False

    agents=[observe(Neural195Direct,True),observe(Direct215,True)]
    variants=[Neural195,intervention(True,False),intervention(False,True),
              intervention(True,True),Planner]
    basics=sorted([*PREVIOUS,FOCUS])
    aliases={d["signature"]:name for name,d in decks.items() if d["signature"] in pool}
    evolved=[aliases[x] for x in keys if x not in learn and any(c.kind=="pokemon" and c.stage>0
             for c in compile_deck(pool[x]["cards"],catalog)[0])][:48]
    if len(evolved)!=48 or len(FLAGGED)!=4:
        raise ValueError("Wrong cohorts")
    rows=[]
    for idx,(tag,a,b,seed,n) in enumerate(jobs([aliases[x] for x in keys],basics,evolved)):
        if idx%20!=int(task):
            continue
        x,y=decks[a]["signature"],decks[b]["signature"]
        opponent=MODE_AGENTS["strategic"] if x==y else base
        arms=agents+variants if tag.startswith("focus") else agents
        runs=[play(x,y,seed,n,arm,opponent) for arm in arms]
        outcomes=["".join(r[k][0][0] for k in sorted(r)) for r in runs]
        choices=[sum(v[1] for v in r.values()) for r in runs[:2]]
        rows.append(dict(tag=tag,a=a,b=b,n=n,seed=seed,outcomes=outcomes,choices=choices,
                         trained=x in learn or y in learn))
    Path(f"pair-{task}.json").write_text(json.dumps(rows))


def report():
    rows=sum([json.loads(Path(f"pair-{i}.json").read_text()) for i in range(20)],[])
    if len(rows)!=251 or len({s for r in rows for s in range(r["seed"],r["seed"]+r["n"])})!=sum(r["n"] for r in rows):
        raise ValueError("Incomplete or duplicate games")
    for tag in ("focus0","focus1","basic","evolved","cross0","cross1","basic_untrained"):
        group=[r for r in rows if (r["tag"]=="basic" and not r["trained"] if tag=="basic_untrained" else r["tag"]==tag)]
        arms=len(group[0]["outcomes"])
        totals=[sum(r["outcomes"][i].count("l") for r in group) for i in range(arms)]
        margins=Counter()
        gains=losses=0
        for r in group:
            old,new=r["outcomes"][:2]
            margins[tuple(sorted((r["a"],r["b"])))]+=new.count("l")-old.count("l")
            gains+=sum(a!="l" and b=="l" for a,b in zip(old,new))
            losses+=sum(a=="l" and b!="l" for a,b in zip(old,new))
        print("RESULT240",tag,json.dumps(dict(n=sum(r["n"] for r in group),wins=totals,
            gains=gains,losses=losses,worse=sum(m<0 for m in margins.values()),
            better=sum(m>0 for m in margins.values()),worst=min(margins.values()),
            choices=[sum(r["choices"][i] for r in group) for i in range(2)])))
    for name in FLAGGED:
        rs=[r for r in rows if r["a"]==name and r["tag"].startswith("focus")]
        print("FOCUS240",name,[sum(r["outcomes"][i].count("l") for r in rs) for i in range(7)])
    Path("report240.json").write_text(json.dumps(dict(arms=NAMES,rows=rows)))


if __name__=="__main__":
    if sys.argv[1]=="report":
        report()
    else:
        run(*sys.argv[1:])

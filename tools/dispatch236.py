"""Compare the production 195 policy and explicit network dispatch on basic-only mirrors."""
from collections import Counter
import hashlib
import json
import sys
from pathlib import Path
import numpy as np
from tools.board220 import PARENT
from tools.neural190 import pilot, alternatives
from tools.wide230 import wide_policy, OLD
from neural195 import Neural195, Neural195Direct

PREVIOUS={"t40_022_mega_mewtwo_x_ex_mew_ex":3,"t40_048_mega_mewtwo_x_ex_mew_ex":7,"t40_043_mew_ex_mega_mewtwo_x_ex":3,"mega_mewtwo_x_diancie":18,"treinadores20_06_fuecoco_ex":0,"t40_066_mew_ex_mega_mewtwo_x_ex":-1,"t40_059_mega_mewtwo_x_ex_mew_ex":6,"t40_041_mega_mewtwo_x_ex_mew_ex":10,"t40_049_mew_ex_mega_mewtwo_x_ex":3,"t40_032_fuecoco_ex":1,"dupla_b14_mega_mewtwo_x_ex_mew_ex":6,"t40_073_mega_mewtwo_x_ex_mew_ex":8,"treinadores20_14_hoopa_ex_mega_absol_ex":-4,"mewtwo_y_022_dedenne_ex_indeedee_ex":8,"mewtwo_y_024_dedenne_ex_indeedee_ex":18,"t20extra_008_mega_skarmory_ex_mantyke":8,"hoopa_mega_absol":-1,"mewtwo_y_008_mega_mewtwo_y_ex_indeedee_ex":7,"mewtwo_y_016_mega_mewtwo_y_ex_giratina_ex":-5,"c2_dedenne_ex_b3b_indeedee_ex_b1":14,"treinadores20_10_mega_absol_ex":3,"t40_044_mega_mewtwo_x_ex_mew_ex":4,"t40_069_mew_ex_mega_mewtwo_x_ex":-4,"mewtwo_y_018_mega_mewtwo_y_ex_mega_mewtwo_x_ex":14,"t40_060_mega_mewtwo_x_ex_mew_ex":6,"mewtwo_y_012_mega_mewtwo_y_ex_mega_diancie_ex":17,"mewtwo_y_006_giratina_ex_mimikyu_ex_com_mega_mewtwo_y_ex":5,"t40_018_mega_mewtwo_x_ex_mew_ex":2,"mewtwo_y_026_dedenne_ex_indeedee_ex":10,"mewtwo_y_027_mega_mewtwo_y_ex_mega_mewtwo_x_ex":15,"mewtwo_y_011_mega_mewtwo_x_ex_mew_ex":11,"t40_030_mew_ex_mega_mewtwo_x_ex":7,"mewtwo_y_014_mega_mewtwo_x_ex_mew_ex_com_mega_mewtwo_y_ex":4,"t40_065_mega_mewtwo_x_ex_mew_ex":7,"t40_040_mew_ex_mega_mewtwo_x_ex":3,"t40_058_mega_mewtwo_x_ex_mew_ex":6,"t20extra_018_fuecoco_ex":5,"t20extra_019_pikachu_ex_zangoose":-6,"t40_038_mew_ex_mega_mewtwo_x_ex":4,"c2_mega_mewtwo_x_ex_c1_mega_diancie_ex_b3b":15,"t40_117_giratina_ex_darkrai_ex":5,"t40_012_growlithe_rockruff":5,"mewtwo_y_020_mega_mewtwo_y_ex_giratina_ex":5,"mewtwo_y_009_mega_mewtwo_y_ex_giratina_ex":5,"trainers_final_011_mega_mewtwo_x_ex_mew_ex":2,"t40_061_mega_mewtwo_x_ex_mew_ex":6,"t40_087_mew_ex_mega_mewtwo_x_ex":-2,"t40_103_mega_mewtwo_x_ex_mew_ex":10,"t40_003_mew_ex_mega_mewtwo_x_ex":9,"t40_063_mega_skarmory_ex":-1,"torneio_15_hoopa_ex_mega_absol_ex":-6,"treinadores20_07_mega_mewtwo_x_ex_mew_ex":4,"torneio_02_mega_diancie_ex_mimikyu_ex":15,"mega_diancie_carbink":9,"mewtwo_y_005_mega_mewtwo_y_ex_giratina_ex":1,"t40_051_mew_ex_mega_mewtwo_x_ex":2,"trainers_final_006_indeedee_ex_mega_mewtwo_x_ex":12,"mewtwo_y_019_mega_mewtwo_y_ex_mega_mewtwo_x_ex":7,"dedenne_indeedee":1,"t40_071_mega_mewtwo_x_ex_mew_ex":5,"t40_027_growlithe_rockruff":4,"mewtwo_y_010_mega_mewtwo_y_ex_mega_diancie_ex":16,"c2_mega_mewtwo_x_ex_c1_mantyke_a4a":4,"mewtwo_y_015_mega_mewtwo_y_ex_mega_diancie_ex":13,"t20extra_016_mega_mewtwo_x_ex_mew_ex":0,"t40_019_mega_mewtwo_x_ex_mew_ex":8,"t40_024_mew_ex_mega_mewtwo_x_ex":4,"mewtwo_y_001_mega_mewtwo_y_ex_mega_diancie_ex":13,"mewtwo_y_025_dedenne_ex_indeedee_ex":12,"t40_014_mega_mewtwo_x_ex_mew_ex":3,"t40_055_mew_ex_mega_mewtwo_x_ex":7,"c2_lugia_ex_piplup_ex_c2":-2,"c2_mega_diancie_ex_carbink_b3b":22,"mewtwo_y_021_mega_mewtwo_y_ex_mega_diancie_ex":16,"mewtwo_y_023_dedenne_ex_indeedee_ex":6,"c2_hoopa_ex_b4_mega_absol_ex_b1":-6,"t40_037_mega_mewtwo_x_ex_mew_ex":13,"t40_046_mew_ex_mega_mewtwo_x_ex":-1,"mega_mewtwo_x_mew":7,"mega_skarmory_mantyke":11,"t40_052_mew_ex_mega_mewtwo_x_ex":5,"t40_017_mega_mewtwo_x_ex_mew_ex":6}
FOCUS="c2_mega_mewtwo_x_ex_c1"


def observe(parent,direct):
    class Measured(parent):
        use_basic_reference=not direct
        opportunities=0

        def _pick195(self,p,foe,opts,default,kind):
            self.opportunities+=int(len(alternatives(opts,default,kind))>1 and bool(p.active and foe.active))
            return super()._pick195(p,foe,opts,default,kind)

        def pick(self,p,foe,opts,default,kind):
            self.opportunities+=int(len(alternatives(opts,default,kind))>1 and bool(p.active and foe.active))
            return super().pick(p,foe,opts,default,kind)

        def final_training_record(self,b,seat):
            legacy=self._execution_route=="planning_v099_guardrail_all_basic"
            if legacy==direct:
                raise ValueError("Wrong dispatch")
            return self.opportunities
    return Measured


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
    first=Path("candidate195.json").read_bytes()
    if hashlib.sha256(first).hexdigest()!=OLD or json.loads(first)["initial"]!=initial:
        raise ValueError("Wrong 195 parent")
    original=pilot(parent,Counter(),model=tuple(np.asarray(a) for a in json.loads(first)["network"]))
    candidate=json.loads(Path("candidate230.json").read_text())
    if candidate["parent"]!=PARENT:
        raise ValueError("Wrong 230 parent")
    wide=wide_policy(previous,tuple(np.asarray(a) for a in candidate["network"]))
    agents=[observe(Neural195,False),observe(Neural195Direct,True),observe(previous,True),observe(wide,True)]
    rows=[]
    for i,name in enumerate(sorted([*PREVIOUS,FOCUS])):
        if i%16!=int(task):
            continue
        key=decks[name]["signature"]
        cards,errors=compile_deck(pool[key]["cards"],catalog)
        if errors or any(c.kind=="pokemon" and c.stage>0 for c in cards):
            raise ValueError("Expected all-basic list")
        n=800 if name==FOCUS or PREVIOUS[name]<0 else 240
        seed=290000000+i*1000
        runs=[play(key,key,seed,n,agent,MODE_AGENTS["strategic"]) for agent in agents]
        outcomes=["".join(r[k][0][0] for k in sorted(r)) for r in runs]
        choices=[sum(v[1] for v in r.values()) for r in runs]
        if choices[0]:
            raise ValueError("Unexpected legacy choice")
        rows.append(dict(name=name,seed=seed,n=n,choices=choices,outcomes=outcomes,
                         previous=PREVIOUS.get(name)))
    Path(f"dispatch-{task}.json").write_text(json.dumps(rows))


def report():
    rows=sum([json.loads(Path(f"dispatch-{i}.json").read_text()) for i in range(16)],[])
    if len(rows)!=83 or {r["name"] for r in rows}!=set(PREVIOUS)|{FOCUS}:
        raise ValueError("Missing or repeated deck")
    for row in rows:
        row["wins"]=[o.count("l") for o in row["outcomes"]]
        row["delta"]=row["wins"][1]-row["wins"][0]
        if row["previous"] is None or row["previous"]<0:
            print("RETEST236",row["name"],row["wins"],row["choices"][1])
    for label,group in [("focus",[r for r in rows if r["name"]==FOCUS]),
                        ("flagged",[r for r in rows if (r["previous"] or 0)<0]),
                        ("other82",[r for r in rows if r["name"]!=FOCUS])]:
        rates=[100*r["delta"]/r["n"] for r in group]
        print("REPORT236",label,json.dumps(dict(games=sum(r["n"] for r in group),
              wins=[sum(r["wins"][i] for r in group) for i in range(4)],
              opportunities=[sum(r["choices"][i] for r in group) for i in range(4)],
              equal_deck_pp=sum(rates)/len(group),worse=sum(x<0 for x in rates),better=sum(x>0 for x in rates),
              worst=min(rates))))
    Path("report236.json").write_text(json.dumps(rows))


if __name__=="__main__":
    if sys.argv[1]=="report":
        report()
    else:
        run(*sys.argv[1:])

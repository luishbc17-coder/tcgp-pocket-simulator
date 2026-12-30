"""Generic bounded peer-composition proposals and independent ranking."""
from collections import Counter
from tools.deckrank365 import (MODES, OPENING, OPENING_TRIALS, WORKERS, SCREEN_GAMES,
                              CONFIRM_GAMES, RUNNER_BLOB, git_blob, interval, compare, key,
                              select as select_legacy)

START=615_000_000
MAX_LEGACY=3
MAX_PEER=6
MAX_CANDIDATES=1+MAX_LEGACY+MAX_PEER
METHODS=("legacy","robust","explore_peer")

def schedule(worker,stage):
    if not 0<=worker<WORKERS or stage not in ("screen","confirm"):
        raise ValueError("Invalid schedule")
    base,count,games,off=(0,3,SCREEN_GAMES,0) if stage=="screen" else (10,4,CONFIRM_GAMES,100_000)
    return [(mode,base+(worker+i*3)%10,START+worker*1_000_000+off+j*20_000+i*1000,games)
            for j,mode in enumerate(MODES) for i in range(count)]

def fingerprint(counts):
    return tuple(sorted(counts.items()))

PRE_TRIALS=32
MAX_PRE=24

def peer_variants(counts,energy,donors,legal,is_creature,opening,existing=()):
    """Fixed-budget search across donor lists; include changes in creature slots."""
    from tools.decksearch369 import candidates
    base=Counter(counts)
    peers=[(-sum((base&Counter(deck)).values()),sig,deck) for sig,deck,zone in donors if set(zone)==set(energy)]
    peers.sort(key=lambda x:(x[0],x[1]))
    seen={fingerprint(counts),*(fingerprint(v) for v in existing)}
    pool=[]
    for depth in (1,2,3):
        for creature in (True,False):
            count=0
            for _,sig,deck in peers[:8]:
                def valid(v):
                    fp=fingerprint(v)
                    changed=any(is_creature(c) for c in set(v)|set(counts) if v.get(c,0)!=counts.get(c,0))
                    return fp not in seen and changed==creature and legal(v)
                for v in candidates(counts,[deck],valid,limit=2,depths=(depth,),max_examined=4000):
                    fp=fingerprint(v["counts"])
                    if fp in seen:continue
                    seen.add(fp)
                    v.update(source=sig,depth=depth,kind="peer",creature_change=creature)
                    v["pre_opening"]=opening(v)
                    pool.append(v);count+=1
                    if count>=4:break
                if count>=4:break
    return pool,shortlist(pool)

def opening_score(v):
    m=v["pre_opening"]
    return (.40*m["damage_by_turn_2"]+.25*m["attack_by_turn_3"]+
            .20*m["bench_by_turn_2"]+.15*(1-m["opening_only_one_basic"]))

def shortlist(pool):
    selected=[]
    for depth in (1,2,3):
        for creature in (True,False):
            options=[v for v in pool if v["depth"]==depth and v["creature_change"]==creature]
            if options:selected.append(min(options,key=lambda v:(-opening_score(v),fingerprint(v["counts"]))))
    return selected

def select(screen,legacy_count):
    if not 1<=len(screen)<=MAX_CANDIDATES or not 0<=legacy_count<=min(MAX_LEGACY,len(screen)-1):
        raise ValueError("Candidate dimensions")
    base=screen[0];scores=[compare(base,v) for v in screen]
    legacy=select_legacy(screen[:1+legacy_count])["old"]
    rank=lambda i:(min(x["mean"] for x in scores[i]["by_mode"].values()),scores[i]["ci95"][0],scores[i]["worst_delta"],-i)
    allowed=[i for i,q in enumerate(scores) if i and q["ci95"][0]>0
             and all(v["mean"]>0 for v in q["by_mode"].values()) and q["worst_delta"]>=-.25]
    robust=max(allowed,key=rank,default=0)
    explore=max(range(1+legacy_count,len(screen)),key=rank,default=0)
    return dict(legacy=legacy,robust=robust,explore_peer=explore)

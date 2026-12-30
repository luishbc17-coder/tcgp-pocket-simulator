"""Compare frozen rolling search with a plain controller of matching per-root rollout cost."""
from statistics import mean
from tools.teacher350 import SearchController,KINDS,SCORE,DISCOVERY,MAX_OPTIONS,choose_best,safe
from tools.ismcts355 import TreeController,run_game
from tools.guarded379 import TRAIN,SELECT,guard
from tools.rolling399 import Rolling,CAP,CONFIRM,event,terminal_only
from ismcts_trial import ROLLOUTS_PER_ACTION,run_trial

WORLD_IDS=tuple(range(2000,2000+TRAIN))+tuple(range(5000,5000+SELECT))
MATCHED=TRAIN+SELECT

def ordinary(args,prefix,rec,i,w):
    seed=args[5];side=(args[6]//2)%2
    ctl=TreeController(seed,side,args[-1],[*prefix,dict(rec,choice=rec["event"]["legal"][i])],w,None,i,True)
    return run_game(args,ctl)

class MatchedRolling(Rolling):
    """The original evaluation and policy remain frozen; add shadow controls."""
    def __init__(self,args):
        super().__init__(args,CAP,True);self.control_rollouts=0
    def evaluate(self,rec):
        choice=super().evaluate(rec)
        a=self.anchors[-1];n=len(a["legal"]);prefix=list(self.prefix)
        vals=[[ordinary(self.args,prefix,rec,i,w)["outcome"] for w in WORLD_IDS] for i in range(n)]
        root,bounds=guard(vals,a["flat"])
        confirm=[ordinary(self.args,prefix,rec,root,10000+w) for w in range(CONFIRM)]
        self.control_rollouts+=n*MATCHED+CONFIRM
        a["equal_control"]=dict(root=root,bounds=bounds,selection=vals,confirmation=confirm,simulations=n*MATCHED+CONFIRM)
        return choice

class PlainRolling(SearchController):
    """Same number of eligible roots, initial discovery worlds and budget,
    no suffix policy. All 144 additional rollouts use ordinary continuation.
    """
    def __init__(self,args):
        self.args=args;seed=args[5];side=(args[6]//2)%2
        super().__init__(seed,side,args[-1]);self.rng_seed=seed
        self.first_kind=KINDS[seed%len(KINDS)];self.prefix=[];self.roots=[];self.rollouts=1
    def choose(self,b,kind,action,opts,selected,subtype):
        self.ordinal+=1
        if (selected not in opts or not 2<=len(opts)<=MAX_OPTIONS or kind not in KINDS or not safe(b)
            or len(self.roots)>=CAP):return selected
        if not self.roots and kind!=self.first_kind and b.turn<8:return selected
        if self.roots and b.turn<=self.roots[-1]["turn"]:return selected
        if b.current!=self.seat or b.finished or not b._in_turn:raise ValueError("Invalid plain root")
        ev=event(b,kind,action,opts,selected,subtype,self.ordinal)
        rec=dict(event=ev,state=self.snapshot(b));legal=ev["legal"];n=len(legal);ref=legal.index(selected)
        prefix=list(self.prefix)
        discovery=[[ordinary(self.args,prefix,rec,i,w) for w in range(DISCOVERY)] for i in range(n)]
        f=choose_best(discovery,ref)
        vals=[[ordinary(self.args,prefix,rec,i,w)["outcome"] for w in WORLD_IDS] for i in range(n)]
        root,bounds=guard(vals,f)
        self.rollouts+=n*ROLLOUTS_PER_ACTION
        self.roots.append(dict(kind=kind,turn=b.turn,ordinal=self.ordinal,legal=legal,base=ref,flat=f,root=root,
            flat_means=[mean(SCORE[x["outcome"]] for x in v) for v in discovery],selection=vals,bounds=bounds,
            simulations=n*ROLLOUTS_PER_ACTION))
        choice=legal[root];self.prefix.append(dict(rec,choice=choice))
        if kind!="support":self.expect(kind,action,b.turn,opts[choice])
        return choice

def compare(args):
    from time import perf_counter
    start=perf_counter()
    single=run_trial(args);ctl=MatchedRolling(args);rolling=run_game(args,ctl)
    plain_ctl=PlainRolling(args);plain=run_game(args,plain_ctl)
    a=ctl.anchors;d=single["decision"];pr=plain_ctl.roots
    if (d is None)!= (not a) or (not a)!=(not pr):raise ValueError("First anchor coverage")
    if d is not None:
        r=a[0]
        if (r["kind"],r["turn"],r["ordinal"],r["legal"],r["base"],r["flat"],r["root"],
            r["flat_means"],r["plan_selection"],r["bounds"],r["root_visits"],r["nodes"])!=(
            d["kind"],d["turn"],d["ordinal"],d["legal"],d["base"],d["flat"],d["root"],
            d["flat_means"],d["selection"],d["bounds"],d["root_visits"],d["nodes"]):raise ValueError("Frozen first root parity")
        q=pr[0];m=r["equal_control"]
        if (q["kind"],q["turn"],q["ordinal"],q["legal"],q["base"],q["flat"],q["root"],q["flat_means"],q["selection"],q["bounds"])!=(
            r["kind"],r["turn"],r["ordinal"],r["legal"],r["base"],r["flat"],m["root"],r["flat_means"],m["selection"],m["bounds"]):
            raise ValueError("Matched first root parity")
    if len(a)<2 and rolling!=terminal_only(single["result"]):raise ValueError("Single root parity")
    if not a and plain!=rolling:raise ValueError("No anchor divergence")
    return dict(seed=args[5],single=terminal_only(single["result"]),single_simulations=single["simulations"],
        rolling=rolling,anchors=a,simulations=ctl.rollouts,control_rollouts=ctl.control_rollouts,
        plain=plain,plain_roots=pr,plain_rollouts=plain_ctl.rollouts,seconds=perf_counter()-start)

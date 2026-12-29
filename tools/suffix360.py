"""Preregistered fixed-root follow-up to 355's diagnostic.

The flat teacher alone chooses the first action. Shared information-set
statistics optimise only the subsequent decisions. Test the frozen suffix
on independent worlds and replay it on the real hidden trajectory without
exposing private facts to the selector. No new game rules or production use.
"""
import json
from tools.teacher350 import SearchController,KINDS,SCORE,DISCOVERY,choose_best
from tools.ismcts355 import TreeController,InfoTree,ROOT,run_game

TRAIN_WORLDS=96
VERIFY_WORLDS=64

def run(args):
    seed=args[5];offset=args[6];snapshot=args[-1];side=(offset//2)%2
    anchor=[]
    def capture(prefix,record):
        if prefix or anchor:raise ValueError("Exactly one anchor")
        anchor.append(record);scout.pick=None
        return record["event"]["selected"],{}
    scout=SearchController(seed,side,snapshot,pick=capture,first_kind=KINDS[seed%len(KINDS)])
    scout.rng_seed=seed
    initial=run_game(args,scout)
    if not anchor:return dict(seed=seed,old=initial,new=initial,anchor=None,simulations=1)
    rec=anchor[0];ev=rec["event"];legal=ev["legal"];n=len(legal);ref=legal.index(ev["selected"])
    def branch(i,w,tree=None,frozen=False):
        ctl=TreeController(seed,side,snapshot,[dict(rec,choice=legal[i])],w,tree,i,frozen)
        result=run_game(args,ctl)
        return result,ctl
    flat=[[branch(i,w)[0] for w in range(DISCOVERY)] for i in range(n)]
    root=choose_best(flat,ref);tree=InfoTree(n)
    for w in range(TRAIN_WORLDS):
        out,ctl=branch(root,2000+w,tree)
        tree.backup(ctl.visited,SCORE[out["outcome"]])
    frozen_nodes=json.dumps(tree.nodes,sort_keys=True)
    # Plan frozen prior to confirmation and before the actual future.
    confirms=[];changes=hits=0
    for w in range(VERIFY_WORLDS):
        old,_=branch(root,10000+w)
        new,ctl=branch(root,10000+w,tree,True)
        if not ctl.suffix_changes and old!=new:raise ValueError("Unmodified continuation changed")
        confirms.append(dict(old=old,new=new,changes=ctl.suffix_changes,hits=ctl.hits))
        changes+=ctl.suffix_changes;hits+=ctl.hits
    actual_old,_=branch(root,None)
    actual_new,actual_ctl=branch(root,None,tree,True)
    if not actual_ctl.suffix_changes and actual_old!=actual_new:raise ValueError("Unchanged actual continuation differs")
    if frozen_nodes!=json.dumps(tree.nodes,sort_keys=True):raise ValueError("Evaluation modified frozen policy")
    return dict(seed=seed,old=actual_old,new=actual_new,anchor=dict(kind=ev["kind"],turn=ev["turn"],ordinal=ev["ordinal"],
        legal=legal,baseline=ref,root=root,flat_means=[sum(SCORE[x["outcome"]] for x in v)/DISCOVERY for v in flat],
        root_visits=tree.nodes[ROOT],depths=dict(tree.depths),nodes=len(tree.nodes),reused=tree.reused,
        actual_changes=actual_ctl.suffix_changes,hits=hits,changes=changes,confirmation=confirms),
        simulations=3+n*DISCOVERY+TRAIN_WORLDS+2*VERIFY_WORLDS)

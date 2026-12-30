"""Paired root training, independent plan selection, and conservative state abstraction.

Only the existing decision hooks and audited simulator are used. The selector
never receives the actual future. Two variants differ only in suffix key.
"""
from collections import Counter
from hashlib import sha256
from statistics import mean
import json
from tools.teacher350 import SearchController,KINDS,SCORE,DISCOVERY,MAX_OPTIONS,choose_best,safe
from tools.ismcts355 import (TreeController,InfoTree,ROOT,DEPTH,HORIZON,MIN_CHILD_VISITS,
                               board,descriptor,cid,run_game)

TRAIN_WORLDS=32
SELECT_WORLDS=24
VERIFY_WORLDS=48
ARMS=("exact","compact")

def compact_key(b,kind,action,opts,selected,subtype,history):
    p,foe=b.players[b.current],b.players[1-b.current]
    flags=("turns_taken","energy_used","supporter_used","retreated","item_locked",
           "trainer_locked","retreat_discount","stadium_used","stadium_action_used")
    # Keep legal descriptors, public board, reference decision, timing and
    # information that is directly relevant to hand-dependent decisions.
    # Pool other tactical contexts across sampled private-hand variation.
    hand=sorted(cid(c) for c in p.hand) if kind in ("support","evolution") else len(p.hand)
    x=[b.turn,b.current,getattr(b,"first",None),p.points,foe.points,board(p),board(foe),
       [(k,getattr(p,k,None)) for k in flags],[(k,getattr(foe,k,None)) for k in flags],
       hand,len(p.deck),len(foe.hand),len(foe.deck),getattr(p,"selected_energy",None),
       getattr(p,"zone_next",None),cid(getattr(b,"stadium",None)),kind,action,subtype,
       [[str(k),descriptor(v)] for k,v in opts.items()],str(selected),history[0][1],len(history)]
    return sha256(json.dumps(x,sort_keys=True,default=str).encode()).hexdigest()

class CompactController(TreeController):
    def choose(self,b,kind,action,opts,selected,subtype):
        if self.root_turn is None:
            return super().choose(b,kind,action,opts,selected,subtype)
        self.ordinal+=1
        if (self.tree is None or selected not in opts or not 2<=len(opts)<=MAX_OPTIONS
            or len(self.visited)>=DEPTH or b.turn>self.root_turn+HORIZON or not safe(b)
            or kind not in KINDS or self.expanded):
            return selected
        if b.current!=self.seat or b.finished or not b._in_turn:raise ValueError("Illegal compact node")
        choices=list(opts);ref=choices.index(selected)
        key=compact_key(b,kind,action,opts,selected,subtype,self.visited)
        if self.frozen:
            if key in self.tree.nodes:self.hits+=1
            else:
                self.expanded=True
                return selected
            idx=self.tree.best(key,ref,MIN_CHILD_VISITS)
        else:
            new=key not in self.tree.nodes
            idx=self.tree.select(key,len(choices),ref)
            if new:self.expanded=True
        self.visited.append((key,idx));choice=choices[idx]
        self.suffix_changes+=int(choice!=selected)
        if kind!="support":self.expect(kind,action,b.turn,opts[choice])
        return choice

def score(rows):return mean(SCORE[r["outcome"]] for r in rows)

def run(args):
    seed=args[5];side=(args[6]//2)%2;snapshot=args[-1];anchor=[]
    def capture(prefix,record):
        if prefix or anchor:raise ValueError("Exactly one matched anchor")
        anchor.append(record);scout.pick=None
        return record["event"]["selected"],{}
    scout=SearchController(seed,side,snapshot,pick=capture,first_kind=KINDS[seed%len(KINDS)])
    scout.rng_seed=seed
    baseline=run_game(args,scout)
    if not anchor:return dict(seed=seed,baseline=baseline,flat=baseline,exact=baseline,compact=baseline,anchor=None,simulations=1)
    rec=anchor[0];ev=rec["event"];legal=ev["legal"];n=len(legal);ref=legal.index(ev["selected"])
    simulations=1
    def branch(i,w,arm=None,tree=None,frozen=False):
        nonlocal simulations
        cls=CompactController if arm=="compact" else TreeController
        ctl=cls(seed,side,snapshot,[dict(rec,choice=legal[i])],w,tree,i,frozen)
        result=run_game(args,ctl);simulations+=1
        return result,ctl
    # Each root alternative sees the exact same sampled world IDs.
    flat_train=[[branch(i,w)[0] for w in range(DISCOVERY)] for i in range(n)]
    flat=choose_best(flat_train,ref);trees={};plans={}
    for arm in ARMS:
        tree=InfoTree(n)
        for w in range(TRAIN_WORLDS):
            for j in range(n):
                i=(j+w)%n
                out,ctl=branch(i,2000+w,arm,tree)
                tree.backup(ctl.visited,SCORE[out["outcome"]])
        frozen=json.dumps(tree.nodes,sort_keys=True)
        selection=[[branch(i,5000+w,arm,tree,True)[0] for w in range(SELECT_WORLDS)] for i in range(n)]
        root=choose_best(selection,flat)
        if frozen!=json.dumps(tree.nodes,sort_keys=True):raise ValueError("Selection modified tree")
        trees[arm]=(tree,frozen)
        plans[arm]=dict(root=root,root_visits=tree.nodes[ROOT],nodes=len(tree.nodes),reused=tree.reused,
                        depths=dict(tree.depths),selection_means=[score(v) for v in selection])
    # Confirmation is entirely separate from tree training and root selection.
    audit=[[branch(i,10000+w)[0] for w in range(VERIFY_WORLDS)] for i in range(n)]
    actual_flat,_=branch(flat,None)
    actual={}
    for arm in ARMS:
        tree,frozen=trees[arm];d=plans[arm];root=d["root"];confirmed={}
        for i in sorted({root,flat}):
            rows=[]
            for w in range(VERIFY_WORLDS):
                out,ctl=branch(i,10000+w,arm,tree,True)
                if not ctl.suffix_changes and out!=audit[i][w]:raise ValueError("Unchanged suffix diverged")
                rows.append(dict(result=out,changes=ctl.suffix_changes,hits=ctl.hits))
            confirmed[str(i)]=rows
        out,ctl=branch(root,None,arm,tree,True)
        if root==flat and not ctl.suffix_changes and out!=actual_flat:raise ValueError("Unchanged actual differs")
        if frozen!=json.dumps(tree.nodes,sort_keys=True):raise ValueError("Confirmation modified tree")
        actual[arm]=out
        d.update(confirmed=confirmed,actual_changes=ctl.suffix_changes)
    return dict(seed=seed,baseline=baseline,flat=actual_flat,**actual,simulations=simulations,
                anchor=dict(kind=ev["kind"],turn=ev["turn"],ordinal=ev["ordinal"],legal=legal,base=ref,
                            flat=flat,flat_means=[score(v) for v in flat_train],audit=audit,plans=plans))

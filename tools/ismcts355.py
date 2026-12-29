"""Root-local, single-observer information-set tree pilot.

Uses existing audited engine hooks, a sampled hidden partition and one frozen
opponent policy. Tree nodes share statistics across observationally equivalent
worlds; bounded depth, approximate observations, not a full equilibrium solver.
"""
from collections import Counter
from math import sqrt,log
from hashlib import sha256
import json
from tools.teacher350 import (SearchController,search_probe,terminal,world_state,
    choose_best,safe,SCORE,KINDS,DISCOVERY,CONFIRM,MAX_OPTIONS,MIN_GAP)
from tools.oracle295 import observed_battle

ROOT="root"
DEPTH=3
HORIZON=4
MIN_ROOT_VISITS=8
MIN_CHILD_VISITS=2

def cid(c):
    if c is None:return None
    return str(getattr(c,"id",getattr(c,"name",type(c).__name__)))

def board(p):
    return [[cid(m.card),m.max_hp-m.damage,list(m.energy),str(getattr(m,"status",None)),
        cid(getattr(m,"tool",None)),getattr(m,"entered_at",None),getattr(m,"evolved_at",None),
        getattr(m,"ability_used_turn",None),getattr(m,"entered_active_at",None)]
        for m in p.all_in_play()]

def descriptor(v):
    if v is None:return None
    if hasattr(v,"card"):return ["slot",cid(v.card)]
    if hasattr(v,"cost"):return ["attack",str(getattr(v,"name","")),str(getattr(v,"effect","")),v.damage,list(v.cost)]
    return ["card",cid(v)]

def information_key(b,kind,action,opts,subtype,history):
    p,foe=b.players[b.current],b.players[1-b.current]
    # No actual opponent hand IDs, opponent deck IDs/order, private RNG, or
    # complete-state snapshot enters the tree key.
    flags=("turns_taken","energy_used","supporter_used","retreated","item_locked",
           "trainer_locked","retreat_discount","stadium_used","stadium_action_used")
    public=[b.turn,b.current,getattr(b,"first",None),p.points,foe.points,board(p),board(foe),
        [(k,getattr(p,k,None)) for k in flags],[(k,getattr(foe,k,None)) for k in flags],
        [cid(c) for c in p.hand],sorted(cid(c) for c in p.deck),len(foe.hand),len(foe.deck),
        getattr(p,"selected_energy",None),getattr(p,"zone_next",None),cid(getattr(b,"stadium",None)),
        kind,action,subtype,[[str(k),descriptor(v)] for k,v in opts.items()],history]
    return sha256(json.dumps(public,sort_keys=True,default=str).encode()).hexdigest()

class InfoTree:
    def __init__(self,n):
        self.nodes={ROOT:[[0,0.] for _ in range(n)]};self.depths=Counter()
        self.reused=0
    def node(self,key,n):
        if key not in self.nodes:self.nodes[key]=[[0,0.] for _ in range(n)]
        if len(self.nodes[key])!=n:raise ValueError("Information-set action mismatch")
        return self.nodes[key]
    def select(self,key,n,ref,minimum=1):
        node=self.node(key,n)
        if sum(e[0] for e in node) and key!=ROOT:self.reused+=1
        under=[i for i,e in enumerate(node) if e[0]<minimum]
        if under:return min(under,key=lambda i:(node[i][0],i!=ref,i))
        total=sum(e[0] for e in node)
        return max(range(n),key=lambda i:(node[i][1]/node[i][0]+sqrt(2*log(total)/node[i][0]),i==ref,-i))
    def backup(self,path,value):
        if len(path)>DEPTH:raise ValueError("Search depth")
        self.depths[len(path)]+=1
        for k,i in path:
            n=self.nodes[k];n[i][0]+=1;n[i][1]+=value
    def best(self,key,ref,minimum):
        node=self.nodes.get(key)
        if node is None or node[ref][0]<minimum:return ref
        candidates=[i for i,(n,_) in enumerate(node) if n>=minimum]
        vals=lambda i:node[i][1]/node[i][0]
        best=max(candidates,key=lambda i:(vals(i),i==ref,-i))
        return best if vals(best)-vals(ref)>=MIN_GAP-1e-12 else ref

class TreeController(SearchController):
    def __init__(self,seed,side,snapshot,script,world,tree=None,root_index=None,frozen=False):
        super().__init__(seed,side,snapshot,script,world)
        self.rng_seed=seed;self.tree=tree;self.root_index=root_index;self.frozen=frozen
        self.visited=[];self.root_turn=None;self.expanded=False;self.hits=0;self.suffix_changes=0
    def choose(self,b,kind,action,opts,selected,subtype):
        if self.root_turn is None:
            ans=super().choose(b,kind,action,opts,selected,subtype)
            if self.pos==len(self.script):
                self.root_turn=b.turn
                if self.tree is not None:self.visited=[(ROOT,self.root_index)]
            return ans
        self.ordinal+=1
        if (self.tree is None or selected not in opts or not 2<=len(opts)<=MAX_OPTIONS
            or len(self.visited)>=DEPTH or b.turn>self.root_turn+HORIZON or not safe(b)
            or kind not in KINDS or self.expanded):
            return selected
        if b.current!=self.seat or b.finished or not b._in_turn:raise ValueError("Illegal leaf")
        choices=list(opts);ref=choices.index(selected)
        key=information_key(b,kind,action,opts,subtype,self.visited)
        if self.frozen:
            if key in self.tree.nodes:self.hits+=1
            idx=self.tree.best(key,ref,MIN_CHILD_VISITS)
            if key not in self.tree.nodes:
                # Do not enter invented edges during independent evaluation.
                self.expanded=True;return selected
        else:
            new=key not in self.tree.nodes
            idx=self.tree.select(key,len(choices),ref)
            if new:self.expanded=True
        self.visited.append((key,idx));choice=choices[idx]
        self.suffix_changes+=int(choice!=selected)
        if kind!="support":self.expect(kind,action,b.turn,opts[choice])
        return choice

def horizon(b,side):
    p,foe=b.players[side],b.players[1-side]
    return dict(points=p.points-foe.points,energy=sum(len(m.energy) for m in p.all_in_play()),
                hand=len(p.hand),board=len(p.all_in_play()))

def run_game(args,ctl):
    prior,rival,decks,zones,lines,seed,offset,battle,snapshot=args
    side=(offset//2)%2;first=side if offset%2==0 else 1-side
    ds=decks[::-1] if side else decks;zs=zones[::-1] if side else zones
    agents=[rival(lines),rival(lines)];agents[side]=search_probe(prior,ctl,lines)(lines)
    for a,d in zip(agents,ds):
        if hasattr(a,"configure_own_deck"):a.configure_own_deck(d)
    opens=tuple(getattr(a,"select_opening",None) for a in agents)
    kwargs=dict(opening_selectors=opens) if any(opens) else {}
    b=observed_battle(battle,ctl)(*ds,*zs,seed=seed,force_first=first,collect_trace=False,**kwargs)
    own=reply=None
    while not b.finished:
        current=b.current;agents[current].play_turn(b)
        if isinstance(ctl,TreeController) and ctl.root_turn is not None:
            if own is None and current==side:own=horizon(b,side)
            elif own is not None and reply is None and current!=side:reply=horizon(b,side)
    ctl.finish()
    out=terminal(b,side)
    if isinstance(ctl,TreeController):
        if own is None:raise ValueError("Missing target measurement")
        out.update(own=own,reply=reply if reply is not None else own)
    return out

def evaluate(args,prefix,record):
    seed=args[5];offset=args[6];snapshot=args[-1];side=(offset//2)%2
    ev=record["event"];legal=ev["legal"];n=len(legal);ref=legal.index(ev["selected"])
    def branch(idx,w,tree=None,frozen=False):
        script=[*prefix,dict(record,choice=legal[idx])]
        ctl=TreeController(seed,side,snapshot,script,w,tree,idx,frozen)
        result=run_game(args,ctl)
        return result,ctl
    # Identical flat search budget and worlds to 350 at this exact state.
    flat=[[branch(i,w)[0] for w in range(DISCOVERY)] for i in range(n)]
    incumbent=choose_best(flat,ref)
    tree=InfoTree(n)
    for w in range(n*DISCOVERY):
        i=tree.select(ROOT,n,ref,MIN_ROOT_VISITS)
        out,ctl=branch(i,2000+w,tree)
        tree.backup(ctl.visited,SCORE[out["outcome"]])
    chosen=tree.best(ROOT,incumbent,MIN_ROOT_VISITS)
    before=json.dumps(tree.nodes,sort_keys=True)
    # All actions audited, no confirmation may update the tree or chosen
    # root. Sequence test uses the frozen tree suffix, both on same worlds.
    audit=[[branch(i,10000+w)[0] for w in range(CONFIRM)] for i in range(n)]
    planned=[];hits=changes=0
    for w in range(CONFIRM):
        out,ctl=branch(chosen,10000+w,tree,True)
        planned.append(out);hits+=ctl.hits;changes+=ctl.suffix_changes
    if before!=json.dumps(tree.nodes,sort_keys=True):raise ValueError("Confirmation changed tree")
    return legal[chosen],dict(kind=ev["kind"],ordinal=ev["ordinal"],turn=ev["turn"],legal=legal,
        base=ref,flat=incumbent,chosen=chosen,
        flat_means=[sum(SCORE[x["outcome"]] for x in v)/DISCOVERY for v in flat],
        root=tree.nodes[ROOT],nodes=len(tree.nodes),depths=dict(tree.depths),reused=tree.reused,
        confirmation=audit,planned=planned,frozen_hits=hits,suffix_changes=changes,
        simulations=n*(2*DISCOVERY+CONFIRM)+CONFIRM)

def play(args):
    seed=args[5];offset=args[6];snapshot=args[-1];side=(offset//2)%2
    ctl=SearchController(seed,side,snapshot,pick=lambda prefix,record:evaluate(args,prefix,record),
        first_kind=KINDS[seed%len(KINDS)])
    ctl.rng_seed=seed
    score=run_game(args,ctl)
    return score,ctl.reports,ctl.capped

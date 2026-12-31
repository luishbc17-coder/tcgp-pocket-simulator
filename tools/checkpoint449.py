"""Turn-boundary restore prototype. No policy or engine modifications.

Capture battle AND both agents as one object graph at the start of an own
turn, rebind the instrumented classes to a fresh replay controller, and
replay only the remainder of that turn up to the original legal checkpoint.
Actual hidden partition is copied only for exact prefix restoration; the
original world_state randomization still executes at the target boundary.
"""
from copy import deepcopy
from time import perf_counter
from tools.profile444 import Scout,checkpoints
from tools.ismcts355 import TreeController,run_game,horizon
from tools.teacher350 import search_probe,terminal
from tools.oracle295 import observed_battle

class CheckpointScout(Scout):
    def __init__(self,args,intervene):
        super().__init__(args);self.intervene=intervene;self.turn_start=None;self.changed=[]
    def choose(self,b,kind,action,opts,selected,subtype):
        n=len(self.checkpoints);choice=super().choose(b,kind,action,opts,selected,subtype)
        if len(self.checkpoints)==n:return choice
        rec=self.checkpoints[-1];rec['start']=self.turn_start;rec['prior']=list(self.changed)
        if self.intervene and len(self.changed)<2:
            choice=next(x for x in opts if x!=selected)
            self.changed.append(dict(event=rec['event'],state=rec['state'],choice=choice))
            if kind!='support':self.expect(kind,action,b.turn,opts[choice])
        return choice

def initial(args,ctl):
    prior,rival,decks,zones,lines,seed,offset,battle,snapshot=args
    side=(offset//2)%2;first=side if offset%2==0 else 1-side
    ds=decks[::-1] if side else decks;zs=zones[::-1] if side else zones
    agents=[rival(lines),rival(lines)];agents[side]=search_probe(prior,ctl,lines)(lines)
    for a,d in zip(agents,ds):
        if hasattr(a,'configure_own_deck'):a.configure_own_deck(d)
    opens=tuple(getattr(a,'select_opening',None) for a in agents)
    kwargs=dict(opening_selectors=opens) if any(opens) else {}
    b=observed_battle(battle,ctl)(*ds,*zs,seed=seed,force_first=first,collect_trace=False,**kwargs)
    return b,agents

def play(args,ctl,b,agents,capture=False):
    side=(args[6]//2)%2;own=reply=None;capture_seconds=0.;captures=0
    while not b.finished:
        current=b.current
        if capture and current==side:
            if any(not e['done'] for e in ctl.active.values()):raise ValueError('Pending action before turn')
            start=perf_counter();state=args[-1](b);graph=deepcopy((b,agents));capture_seconds+=perf_counter()-start;captures+=1
            ctl.turn_start=dict(graph=graph,ordinal=ctl.ordinal,state=state,turn=b.turn)
        agents[current].play_turn(b)
        if isinstance(ctl,TreeController) and ctl.root_turn is not None:
            if own is None and current==side:own=horizon(b,side)
            elif own is not None and reply is None and current!=side:reply=horizon(b,side)
    ctl.finish();out=terminal(b,side)
    if isinstance(ctl,TreeController):
        if own is None:raise ValueError('Target checkpoint missing')
        out.update(own=own,reply=reply if reply is not None else own)
    return out,args[-1](b),capture_seconds,captures

def collect(args,intervene):
    ctl=CheckpointScout(args,intervene);b,agents=initial(args,ctl)
    _,_,capture_seconds,captures=play(args,ctl,b,agents,True)
    return checkpoints(ctl.checkpoints),capture_seconds,captures,len(ctl.changed)

def controller(args,rec,choice,w,saved):
    ev=rec['event'];script=[*rec['prior'],dict(event=ev,state=rec['state'],choice=choice)]
    ordinal=rec['start']['ordinal'] if saved else 0
    script=[r for r in script if r['event']['ordinal']>ordinal]
    side=(args[6]//2)%2;ctl=TreeController(args[5],side,args[-1],script,w,None,ev['legal'].index(choice),True)
    ctl.ordinal=ordinal;return ctl

def replay(args,rec,choice,w,saved):
    ctl=controller(args,rec,choice,w,saved)
    if saved:
        start=rec['start'];b,agents=deepcopy(start['graph']);side=ctl.seat
        b.__class__=observed_battle(args[7],ctl)
        agents[side].__class__=search_probe(args[0],ctl,args[4])
        if args[-1](b)!=start['state'] or b.turn!=start['turn']:raise ValueError('Restored turn state mismatch')
    else:b,agents=initial(args,ctl)
    value,state,_,_=play(args,ctl,b,agents)
    if ctl.pos!=len(ctl.script):raise ValueError('Unverified replay')
    return value,state

def case(args):
    rows=[];captures=[]
    for variant in (False,True):
        recs,capture_seconds,n,changes=collect(args,variant);captures.append(dict(intervened=variant,seconds=capture_seconds,turns=n,changes=changes))
        for i,rec in enumerate(recs):
            ev=rec['event'];ref=ev['selected'];other=next(x for x in ev['legal'] if x!=ref)
            for ai,choice in enumerate((ref,other)):
                for w in range(6):
                    # Alternate timing order to limit warm-cache bias.
                    order=(False,True) if (w+i+ai)%2==0 else (True,False);result={};times={}
                    for saved in order:
                        t=perf_counter();result[saved]=replay(args,rec,choice,w,saved);times[saved]=perf_counter()-t
                    if result[False]!=result[True]:raise ValueError(f'Complete state or result mismatch at turn {ev["turn"]}')
                    if w==0 and ai==0:
                        legacy=run_game(args,controller(args,rec,choice,w,False))
                        if legacy!=result[False][0]:raise ValueError('Legacy replay parity')
                    rows.append(dict(intervened=variant,checkpoint=i,turn=ev['turn'],ordinal=ev['ordinal'],start_ordinal=rec['start']['ordinal'],
                        action=ai,world_id=w,prior_actions=len(rec['prior']),full_seconds=times[False],restored_seconds=times[True],exact=True))
    return dict(seed=args[5],rows=rows,captures=captures,parity=len(rows))

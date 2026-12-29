"""Train a conservative action advantage model from paired, legal interventions.

Feature inputs: own known/public board, energy zone, public opposing board.
Private state/RNG is used only for exact replay assertions via oracle295.
"""
from collections import Counter
from tools.oracle295 import Controller, probe_factory, observed_battle, zone_options, retreat_options
from tools.boundary280 import slot
import numpy as np

TRAINABLE=("attach","retreat")
THRESHOLD=.08
RIDGE=.03
VERSION="public-pair-ridge-v1"


def missing(cost, energy):
    counts=Counter(energy)
    needed=Counter(t for t in cost if t!="colorless")
    typed=sum(max(n-counts[t],0) for t,n in needed.items())
    return max(typed,len(cost)-len(energy),0)


def piece(mon,extra=None):
    if mon is None:
        return [0.]*13
    energy=list(mon.energy)
    if extra is not None:energy.append(extra)
    attacks=list(mon.available_attacks)
    needs=[missing(a.cost,energy) for a in attacks]
    return [(mon.max_hp-mon.damage)/200,mon.max_hp/200,mon.damage/200,
            len(energy)/5,mon.card.points/3,mon.card.stage/2,mon.card.retreat/4,
            float(bool(mon.status)),float(mon.can_attack),float(mon.can_retreat),
            max((a.damage for a in attacks),default=0)/200,
            max((a.damage for a,n in zip(attacks,needs) if n==0),default=0)/200,
            min(needs,default=5)/5]


def context(b):
    p,foe=b.players[b.current],b.players[1-b.current]
    cost=b.retreat_cost(p.active,p.bench,p.retreat_discount,b.stadium) if p.active else 0
    def bench_summary(player):
        pieces=[piece(m) for m in player.bench]
        return [len(pieces)/4]+[max((x[i] for x in pieces),default=0.) for i in (0,3,4,10,11)]
    # No opponent hand, deck, selected energy, hidden state or RNG.
    return [min(b.turn,40)/40,p.points/3,foe.points/3,(p.points-foe.points)/3,
            cost/4,float(p.energy_used),len(p.hand)/10]+piece(p.active)+piece(foe.active)+bench_summary(p)+bench_summary(foe)


def descriptor(b,kind,index):
    p=b.players[b.current]
    mon=None if index is None else p.all_in_play()[index]
    target=p.active if kind=="retreat" and index is None else mon
    extra=p.selected_energy if kind=="attach" and index is not None else None
    cost=b.retreat_cost(p.active,p.bench,p.retreat_discount,b.stadium) if p.active else 0
    before=piece(target)
    after=piece(target,extra)
    return [float(index is None),float(target is p.active and target is not None),
            float(index is not None and index>0),float(cost/4 if kind=="retreat" and index is not None else 0),
            *before,after[11]-before[11],after[12]-before[12]]


def compact(b,kind,reference,alternate):
    a=descriptor(b,kind,reference);c=descriptor(b,kind,alternate)
    return [context(b),[y-x for x,y in zip(a,c)]]


def expand(x):
    ctx,diff=map(lambda v:np.asarray(v,dtype=float),x)
    if ctx.shape!=(45,) or diff.shape!=(19,) or not np.isfinite(ctx).all() or not np.isfinite(diff).all():
        raise ValueError("Invalid public feature schema")
    # Direct action differences plus interpretable context interactions.
    selected=ctx[[0,1,2,3,4,5,6,7,10,18,20,23,31,33,39]]
    return np.concatenate([diff,np.outer(selected,diff).ravel()])


def estimate(model,x):
    a=expand(x)
    return float((a/np.asarray(model["scale"]))@np.asarray(model["coef"]))


def fit(examples):
    X=np.array([expand(x) for x,y in examples])
    y=np.array([y for x,y in examples],dtype=float)
    if len(y)<100 or not set(y).issubset({-1.,-.5,0.,.5,1.}) or len(set(y))<2:
        raise ValueError("Insufficient comparative observations")
    scale=np.maximum(np.sqrt((X**2).mean(axis=0)),.1)
    X=X/scale
    coef=np.linalg.solve(X.T@X+RIDGE*len(y)*np.eye(X.shape[1]),X.T@y)
    if not np.isfinite(coef).all():raise ValueError("Invalid fit")
    return dict(scale=scale.tolist(),coef=coef.tolist())


class Teacher(Controller):
    def choose(self,b,kind,action,options,selected,subtype):
        result=super().choose(b,kind,action,options,selected,subtype)
        if kind in TRAINABLE and self.record is None:
            rec=self.records.get(kind)
            if rec is not None and rec["event"]["ordinal"]==self.ordinal:
                rec["features"]=[compact(b,kind,selected,k) for k in rec["alternatives"]]
        if kind in TRAINABLE and self.record is not None and self.ordinal==self.record["event"]["ordinal"]:
            j=self.record["alternatives"].index(self.alternate)
            if compact(b,kind,selected,self.alternate)!=self.record["features"][j]:
                raise ValueError("Public feature mismatch")
        return result


def teacher_probe(prior,ctl):
    class Probe(probe_factory(prior,ctl)):
        def _execute_selected(self,b,selected):
            # Attack is outside this round's fit; leave exactly as reference.
            return prior._execute_selected(self,b,selected)

        def _execute_planned_evolutions(self,battle):
            # Match the frozen planner's four-iteration sequence. The only
            # additional branch is a deliberate stop of remaining planned
            # evolutions this turn, rather than immediately reselecting one.
            p=battle.players[battle.current]
            for _ in range(4):
                candidates=self._evolution_candidates(battle)
                if not candidates:break
                idx,evo,candy=max(candidates,key=lambda item:(self._evolution_priority(p,*item),-item[0],item[1].id))
                mon=p.all_in_play()[idx]
                action="rare_candy" if candy is not None else "evolve"
                if not ctl.choose(battle,"evolution",action,{False:None,True:mon},True,
                                  "planned_candy" if candy is not None else "planned_regular"):
                    break
                before=mon.card.name
                if candy is not None:battle.rare_candy(candy,mon,evo,self.line_map)
                else:battle.evolve(mon,evo)
                self._turn_sequence_events.append({"kind":"evolution","from":before,
                    "to":evo.name,"slot":idx,"method":"rare_candy" if candy else "regular"})
                if battle.finished:return
    return Probe


def collect(prior,opponent,decks,zones,lines,seed,offset,base_battle,snapshot):
    side=(offset//2)%2
    first=side if offset%2==0 else 1-side
    decks=decks[::-1] if side else decks
    zones=zones[::-1] if side else zones

    def simulate(record=None,alternate=None,plain=False):
        controller=Teacher(seed,side,snapshot,record,alternate)
        agents=[opponent(lines),opponent(lines)]
        agents[side]=(prior if plain else teacher_probe(prior,controller))(lines)
        for a,roster in zip(agents,decks):
            if hasattr(a,"configure_own_deck"):a.configure_own_deck(roster)
        opening=tuple(getattr(a,"select_opening",None) for a in agents)
        extra=dict(opening_selectors=opening) if any(opening) else {}
        cls=base_battle if plain else observed_battle(base_battle,controller)
        b=cls(*decks,*zones,seed=seed,force_first=first,collect_trace=False,**extra)
        while not b.finished:agents[b.current].play_turn(b)
        controller.finish()
        result="draw" if b.winner is None else "left" if b.winner==side else "right"
        final=snapshot(b) if offset==0 and record is None else None
        return controller,result,final

    ctl,base,final=simulate()
    if offset==0:
        _,unprobed,refstate=simulate(plain=True)
        if unprobed!=base or refstate!=final:
            raise ValueError("Instrumentation changed frozen baseline")
    events={}
    for kind,record in ctl.records.items():
        tests=[]
        for j,alt in enumerate(record["alternatives"]):
            _,out,_=simulate(record,alt)
            tests.append(dict(choice=alt,outcome=out,
                              **({"x":record["features"][j]} if kind in TRAINABLE else {})))
        events[kind]=dict(event=record["event"],eligible_calls=ctl.seen[kind],tests=tests)
    return dict(seed=seed,baseline=base,events=events,plain_check=offset==0)


def policy(prior,model):
    if model["version"]!=VERSION or model["threshold"]!=THRESHOLD or set(model["models"])!=set(TRAINABLE):
        raise ValueError("Invalid frozen candidate")
    class Candidate(prior):
        def __init__(self,lines):
            super().__init__(lines)
            self.interventions=Counter()
        def _coordinate_action(self,b,kind,proposed):
            chosen=super()._coordinate_action(b,kind,proposed)
            if self.interventions or kind not in ("energy","retreat"):return chosen
            k="attach" if kind=="energy" else "retreat"
            p=b.players[b.current]
            options=zone_options(b) if k=="attach" else retreat_options(b)
            ref=slot(p,chosen)
            if ref not in options:raise ValueError("Illegal reference")
            best=ref
            value=THRESHOLD
            for other in options:
                if other==ref:continue
                prediction=estimate(model["models"][k],compact(b,k,ref,other))
                if prediction>value:
                    best,value=other,prediction
            if best!=ref:self.interventions[k]+=1
            return options[best]
        def final_training_record(self,battle,seat):
            return dict(self.interventions)
    Candidate.__name__="teach300_once"
    return Candidate

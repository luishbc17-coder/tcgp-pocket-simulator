"""One-change hindsight envelope on existing audited action boundaries.

No policy receives hidden state. The private snapshot is used internally ONLY
for pre-intervention equality, then discarded. Every alternate branch resumes
the ordinary policy until completion. This is not a playable oracle policy.
"""
from random import Random
from tools.boundary280 import slot

KINDS=("attach","retreat","attack","evolution")
CAPS={"attach":4,"retreat":3,"attack":4,"evolution":1}


def zone_options(b):
    p=b.players[b.current]
    if (b.finished or not b._in_turn or p.energy_used or p.selected_energy is None
            or (b.turn==0 and b.current==b.first)):
        return {None:None}
    return {None:None,**{i:m for i,m in enumerate(p.all_in_play())}}


def retreat_options(b):
    p=b.players[b.current]
    if (b.finished or not b._in_turn or not p.active or not p.bench or
            p.retreated or not p.active.can_retreat or
            len(p.active.energy)<b.retreat_cost(p.active,p.bench,p.retreat_discount,b.stadium)):
        return {None:None}
    return {None:None,**{i:m for i,m in enumerate(p.all_in_play()) if i>0}}


def attack_options(b):
    p,foe=b.players[b.current],b.players[1-b.current]
    if b.finished or not b._in_turn or not p.active or not foe.active or not p.active.can_attack:
        return {None:None}
    legal=[a for a in b.available_attacks(p.active,p.all_in_play())
           if b.can_pay_energy(p.active,a,foe.active,attack_supporter=p.active_damage_supporter)
           and b.has_attack_resources(p,a)
           and (a.effect!="hexing_flight" or p.active.entered_active_at==b.turn)]
    return {None:None,**{i:a for i,a in enumerate(legal)}}


class Controller:
    def __init__(self,seed,seat,snapshot,record=None,alternate=None):
        self.seat=seat
        self.snapshot=snapshot
        self.record=record
        self.alternate=alternate
        self.rng=Random(seed ^ 295031)
        self.records={}
        self.seen={k:0 for k in KINDS}
        self.active={}
        self.ordinal=0

    def choose(self,b,kind,action,options,selected,subtype):
        self.ordinal+=1
        if selected not in options or len(options)<2:
            return selected
        if b.current!=self.seat or b.finished or not b._in_turn:
            raise ValueError("Not an own active decision boundary")
        event=dict(kind=kind,action=action,turn=b.turn,ordinal=self.ordinal,
                   selected=selected,legal=list(options),subtype=subtype)
        if self.record is not None:
            if self.ordinal!=self.record["event"]["ordinal"]:
                return selected
            if event!=self.record["event"] or self.snapshot(b)!=self.record["state"]:
                raise ValueError("Exact engine state/RNG not reproduced")
            if self.alternate not in self.record["alternatives"] or self.alternate not in options:
                raise ValueError("Unregistered intervention")
            self.expect(kind,action,b.turn,options[self.alternate])
            return self.alternate
        self.seen[kind]+=1
        # Uniform reservoir sample of eligible checkpoints, independent of result.
        # A separate RNG is used; the battle RNG is never advanced by sampling.
        if self.rng.randrange(self.seen[kind])!=0:
            return selected
        prev=self.active.get(kind)
        if prev and not prev["done"]:
            raise ValueError("Prior sampled action was not executed")
        alternatives=[x for x in options if x!=selected]
        if len(alternatives)>CAPS[kind]:
            alternatives=self.rng.sample(alternatives,CAPS[kind])
        self.records[kind]=dict(event=event,state=self.snapshot(b),alternatives=alternatives)
        self.expect(kind,action,b.turn,options[selected])
        return selected

    def expect(self,kind,action,turn,obj):
        self.active[kind]=dict(action=action,turn=turn,object=obj,done=obj is None)

    def check(self,b,action,obj):
        if b.current!=self.seat:
            return None
        for e in self.active.values():
            if e["action"]!=action or e["turn"]!=b.turn or e["done"]:
                continue
            matches=(obj==e["object"]) if action=="attack" else (obj is e["object"])
            if not matches:
                raise ValueError("Executed action differs from selected target")
            return e
        return None

    def finish(self):
        kinds=set(self.records) if self.record is None else {self.record["event"]["kind"]}
        if set(self.active)!=kinds or any(not e["done"] for e in self.active.values()):
            raise ValueError("Sampled or intervened action not executed")


def probe_factory(prior,ctl):
    class Probe(prior):
        def _coordinate_action(self,b,kind,proposed):
            chosen=super()._coordinate_action(b,kind,proposed)
            if kind not in ("energy","retreat"):
                return chosen
            p=b.players[b.current]
            k="attach" if kind=="energy" else "retreat"
            options=zone_options(b) if k=="attach" else retreat_options(b)
            selected=slot(p,chosen)
            if selected not in options:
                raise ValueError("Reference selected an illegal standard target")
            index=ctl.choose(b,k,k,options,selected,"standard")
            return options[index]

        def _execute_selected(self,b,selected):
            options=attack_options(b)
            idx=next((i for i,a in options.items() if a is not None and a==selected),None)
            if idx is None:
                # Special/boosted paths not represented by the normal legal
                # enumeration are intentionally left to the reference policy.
                return super()._execute_selected(b,selected)
            chosen=ctl.choose(b,"attack","attack",options,idx,
                              "multiple_attacks" if len(options)>2 else "attack_or_pass")
            if chosen is None:
                if not self._broken_bellow_before_pass(b):
                    b.end_turn()
                return
            return super()._execute_selected(b,options[chosen])

        def _allow_default_evolution(self,b,kind,mon):
            allowed=super()._allow_default_evolution(b,kind,mon)
            if kind not in ("evolution","candy"):
                return allowed
            action="rare_candy" if kind=="candy" else "evolve"
            return ctl.choose(b,"evolution",action,{False:None,True:mon},
                              bool(allowed),kind)
    return Probe


def observed_battle(base,ctl):
    """Verify non-skip selected actions actually reach the audited engine."""
    class Observed(base):
        def attach(self,mon,*args,**kwargs):
            e=ctl.check(self,"attach",mon)
            r=super().attach(mon,*args,**kwargs)
            if e is not None:e["done"]=True
            return r

        def retreat(self,mon,*args,**kwargs):
            e=ctl.check(self,"retreat",mon)
            r=super().retreat(mon,*args,**kwargs)
            if e is not None:e["done"]=True
            return r

        def attack(self,selected,*args,**kwargs):
            e=ctl.check(self,"attack",selected)
            r=super().attack(selected,*args,**kwargs)
            if e is not None:e["done"]=True
            return r

        def evolve(self,target,*args,**kwargs):
            e=ctl.check(self,"evolve",target)
            r=super().evolve(target,*args,**kwargs)
            if e is not None:e["done"]=True
            return r

        def rare_candy(self,candy,target,*args,**kwargs):
            e=ctl.check(self,"rare_candy",target)
            r=super().rare_candy(candy,target,*args,**kwargs)
            if e is not None:e["done"]=True
            return r
    return Observed


def replay(prior,opponent,decks,zones,lines,seed,offset,base_battle,snapshot):
    side=(offset//2)%2
    first=side if offset%2==0 else 1-side
    decks=decks[::-1] if side else decks
    zones=zones[::-1] if side else zones

    def simulate(record=None,alternate=None):
        ctl=Controller(seed,side,snapshot,record,alternate)
        agents=[opponent(lines),opponent(lines)]
        agents[side]=probe_factory(prior,ctl)(lines)
        for a,roster in zip(agents,decks):
            if hasattr(a,"configure_own_deck"):a.configure_own_deck(roster)
        opening=tuple(getattr(a,"select_opening",None) for a in agents)
        extra=dict(opening_selectors=opening) if any(opening) else {}
        b=observed_battle(base_battle,ctl)(*decks,*zones,seed=seed,force_first=first,
                                           collect_trace=False,**extra)
        while not b.finished:
            agents[b.current].play_turn(b)
        ctl.finish()
        p,foe=b.players[side],b.players[1-side]
        result="draw" if b.winner is None else "left" if b.winner==side else "right"
        terminal=[p.points,foe.points,b.turn,sum(len(m.energy) for m in p.all_in_play())]
        return ctl,result,terminal

    ctl,base,terminal=simulate()
    events={}
    # Every eligible nonwin is evaluated. A predetermined 1/8 subset of wins
    # is also audited for harmful alternatives, without using them for uplift.
    evaluate=base!="left" or seed%8==0
    for kind,record in ctl.records.items():
        tests=[]
        if evaluate:
            for alt in record["alternatives"]:
                _,result,final=simulate(record,alt)
                tests.append(dict(choice=alt,outcome=result,
                                  terminal_delta=[b-a for a,b in zip(terminal,final)]))
        events[kind]=dict(event=record["event"],eligible_calls=ctl.seen[kind],
                          planned=record["alternatives"],tests=tests)
    return dict(seed=seed,baseline=base,events=events)

"""Training-only paired interventions at the final standard-action boundary.

Models see exactly the same public planning options. Full engine state and
RNG are used ONLY to assert replay equality; never to choose a target or
export telemetry. Subsequent choices use the frozen 215 policy.
"""
from tools.trace275 import option, public_board

KINDS = ("attach", "retreat")
BOUNDARY = {"energy": "attach", "retreat": "retreat"}


def slot(p, target):
    if target is None:
        return None
    return next(i for i,m in enumerate(p.all_in_play()) if m is target)


def ensure_legal(b, kind, index):
    if b.finished or not b._in_turn:
        raise ValueError("Not an active action boundary")
    p = b.players[b.current]
    if index is None:
        return
    if not isinstance(index,int) or not 0<=index<len(p.all_in_play()):
        raise ValueError("Invalid target slot")
    if kind == "attach":
        if p.energy_used or p.selected_energy is None or (b.turn==0 and b.current==b.first):
            raise ValueError("Illegal energy")
    elif kind == "retreat":
        if (index==0 or not p.active or p.retreated or not p.active.can_retreat
                or len(p.active.energy)<b.retreat_cost(p.active,p.bench,p.retreat_discount,b.stadium)):
            raise ValueError("Illegal retreat")
    else:
        raise ValueError("Unknown action")


def probe_class(old, new, snapshot, records, active, target=None):
    """Shadow only selectors contributing to the engine's direct action hook."""
    class Probe(old):
        def __init__(self, lines):
            super().__init__(lines)
            self.capture = None
            self.options_seen = []
            self.pending = None
            self.ordinal = 0

        def pick(self,p,foe,opts,default,kind):
            selected = old.pick(self,p,foe,opts,default,kind)
            if self.capture==kind and ((target is None and kind not in records) or target==kind):
                candidate = new.pick(self,p,foe,opts,default,kind)
                if not any(candidate is o for o in opts) and candidate is not default:
                    raise ValueError("Candidate outside legal planning options")
                self.options_seen.append((option(selected,kind),option(candidate,kind)))
            return selected

        def selector(self,kind,call,*args):
            self.capture=kind
            self.options_seen=[]
            try:
                choice=call(*args)
                self.pending=(kind,self.options_seen[:])
                return choice
            finally:
                self.capture=None

        def select_energy_target(self,p):
            return self.selector("attach",super().select_energy_target,p)

        def _retreat_option(self,b):
            return self.selector("retreat",super()._retreat_option,b)

        def _coordinate_action(self,b,kind,proposed):
            chosen=super()._coordinate_action(b,kind,proposed)
            self.ordinal+=1
            pending,self.pending=self.pending,None
            kind=BOUNDARY.get(kind)
            if kind is None:
                return chosen
            p,foe=b.players[b.current],b.players[1-b.current]
            selected=slot(p,chosen)
            choices=pending[1] if pending and pending[0]==kind else []
            # Ignore hypothetical or ambiguous planning calls, including X Speed
            # probes that never reach this final direct-action boundary.
            event=None
            if len(choices)==1:
                a,c=choices[0]
                if a[0]==selected and a[0]!=c[0]:
                    event=dict(kind=kind,ordinal=self.ordinal,turn=b.turn,old=a,new=c,
                               board=public_board(p),foe=public_board(foe))
            if target is None:
                if kind in records or not event:
                    return chosen
                ensure_legal(b,kind,event["old"][0])
                ensure_legal(b,kind,event["new"][0])
                records[kind] = dict(event=event,state=snapshot(b))
                active[kind] = dict(turn=b.turn,slot=selected,done=selected is None,later=False)
                return chosen
            expected=records[target]
            if self.ordinal!=expected["event"]["ordinal"]:
                return chosen
            if event!=expected["event"] or snapshot(b)!=expected["state"]:
                raise ValueError("Exact pre-action state/RNG not reproduced")
            index=event["new"][0]
            ensure_legal(b,kind,index)
            active[kind]=dict(turn=b.turn,slot=index,done=index is None,later=False)
            return p.all_in_play()[index] if index is not None else None
    return Probe


def check_action(active,b,seat,kind,target):
    """Called by audited engine wrapper immediately before the real action."""
    e=active.get(kind)
    if e is None or b.current!=seat or b.turn!=e["turn"]:
        return None
    if e["slot"] is None:
        # The normal policy can opt to use another action later (e.g. X Speed).
        e["later"]=True
        return None
    if not e["done"]:
        if slot(b.players[seat],target)!=e["slot"]:
            raise ValueError("Engine target differs from intervened choice")
        return e
    return None


def replay_pair(old,new,opponent,decks,zones,lines,seed,offset,battle_type,snapshot):
    side=(offset//2)%2
    first=side if offset%2==0 else 1-side
    decks=decks[::-1] if side else decks
    zones=zones[::-1] if side else zones
    records={}

    def simulate(target=None):
        active={}
        class ObservedBattle(battle_type):
            def attach(self,mon):
                e=check_action(active,self,side,"attach",mon)
                result=super().attach(mon)
                if e is not None:
                    e["done"]=True
                return result

            def retreat(self,mon):
                e=check_action(active,self,side,"retreat",mon)
                result=super().retreat(mon)
                if e is not None:
                    e["done"]=True
                return result
        agent=probe_class(old,new,snapshot,records,active,target)
        agents=[opponent(lines),opponent(lines)]
        agents[side]=agent(lines)
        for a,roster in zip(agents,decks):
            if hasattr(a,"configure_own_deck"):
                a.configure_own_deck(roster)
        opening=tuple(getattr(a,"select_opening",None) for a in agents)
        extra=dict(opening_selectors=opening) if any(opening) else {}
        b=ObservedBattle(*decks,*zones,seed=seed,force_first=first,collect_trace=False,**extra)
        while not b.finished:
            agents[b.current].play_turn(b)
        expected=set(records) if target is None else {target}
        if set(active)!=expected or any(not e["done"] for e in active.values()):
            raise ValueError("Standard action not observed or replay boundary missing")
        p,foe=b.players[side],b.players[1-side]
        outcome="draw" if b.winner is None else "left" if b.winner==side else "right"
        final=[p.points,foe.points,b.turn,sum(len(m.energy) for m in p.all_in_play())]
        return outcome,final,active

    baseline,final,observed=simulate()
    events={}
    for kind,record in records.items():
        alternate,terminal,seen=simulate(kind)
        events[kind]=dict(event=record["event"],outcome=alternate,
                         terminal_delta=[b-a for a,b in zip(final,terminal)],
                         baseline_later=observed[kind]["later"],alternate_later=seen[kind]["later"])
    return dict(seed=seed,baseline=baseline,events=events)

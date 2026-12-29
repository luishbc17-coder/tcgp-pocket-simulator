"""Frozen inference for the opt-in neural policy from experiment 195."""
import hashlib
import json
from functools import lru_cache
from pathlib import Path

from planning_agent import PlanningAgentV0914


CHECKPOINT = "096a16eec4e606988e59682a71d703f0dc5b5f2294a1f351d0b3a5c5c31cf74c"


@lru_cache(maxsize=1)
def parameters():
    import numpy as np
    data = Path(__file__).with_name("candidate195.json").read_bytes()
    if hashlib.sha256(data).hexdigest() != CHECKPOINT:
        raise ValueError("Arquivo da IA neural 195 não corresponde ao modelo validado.")
    saved = json.loads(data)
    network = tuple(np.asarray(a) for a in saved["network"])
    for a in network:
        a.setflags(write=False)
    energy, retreat = saved["initial"]
    return tuple(energy), tuple(retreat), network


def features(o):
    return [int(o["attach"] == 0), int(o["attach"] not in (None, 0)),
            int(o["attack"] is not None), min(1, o["current_damage"]/150),
            int(o["immediate_ko"]), int(o["survives_worst_visible_reply"]),
            min(1, max(0,o["incoming_risk"]/150)), min(1,o["retreat_cost"]/3),
            min(1,o["setup_bonus"]/25)]


def choose(options, weights):
    # One representative per destination. Keep decisive finishes and distant scores fixed.
    by_slot = {}
    for o in options:
        if options[0]["score"] - o["score"] <= 12 and o["immediate_ko"] == options[0]["immediate_ko"]:
            by_slot.setdefault(o["attach"], o)
    pool = list(by_slot.values())
    if len(pool) < 2:
        return options[0]
    vectors = [features(o) for o in pool]
    logits = [(o["score"]-pool[0]["score"])/8 + sum(a*b for a,b in zip(weights,v))
              for o,v in zip(pool,vectors)]
    return pool[max(range(len(pool)), key=logits.__getitem__)]


def decide(stay, move, threshold, weights):
    # Exclude tactical changes and major disparities. Zero residual follows planning.
    if any(stay[k]!=move[k] for k in ("immediate_ko","survives_worst_visible_reply")):
        return None
    margin = move["score"]-stay["score"]-threshold
    if abs(margin)>24:
        return None
    x = [1,(move["current_damage"]-stay["current_damage"])/150,
         (stay["incoming_risk"]-move["incoming_risk"])/150,move["retreat_cost"]/3,
         int(move["attack"] is not None)-int(stay["attack"] is not None)]
    x = [min(1,max(-1,v)) for v in x]
    z = margin/12 + sum(a*b for a,b in zip(weights,x))
    return z >= 0


def board(p):
    def piece(m):
        return [(m.max_hp-m.damage)/200, len(m.energy)/5, m.card.points/3,
                float(bool(m.status)), max((a.damage for a in m.available_attacks), default=0)/200]
    reserve = sorted((piece(m) for m in p.bench),reverse=True)
    return [p.points/3,len(reserve)/4]+piece(p.active)+sum((reserve+[[0.]*5]*4)[:4],[])


def vector(p,foe,o,kind):
    slot = o[kind]
    target = p.all_in_play()[slot] if slot is not None else None
    return board(p)+board(foe)+[float(kind=="retreat"),float(slot is None),float(slot==0),
        len(target.energy)/5 if target else 0,
        (target.max_hp-target.damage)/200 if target else 0,
        target.card.points/3 if target else 0,
        o["current_damage"]/200,float(o["immediate_ko"]),float(o["survives_worst_visible_reply"]),
        o["incoming_risk"]/200,o["retreat_cost"]/3,o["setup_bonus"]/25]


def predict(x, model):
    import numpy as np
    w,b,v,c = model
    return 1/(1+np.exp(-np.clip(np.tanh(x@w+b)@v+c,-30,30)))


def alternatives(opts, default, kind):
    pool = {default[kind]:default}
    for o in opts:
        if (abs(o["score"]-default["score"])<=30 and
                o["immediate_ko"]==default["immediate_ko"] and
                o["survives_worst_visible_reply"]==default["survives_worst_visible_reply"]):
            pool.setdefault(o[kind],o)
    return list(pool.values())


class Neural195(PlanningAgentV0914):
    """Reorder close planning alternatives without collecting training data."""

    def __init__(self, lines):
        super().__init__(lines)
        self.energy_weights, self.retreat_weights, self.network = parameters()

    def _pick195(self, p, foe, opts, default, kind):
        import numpy as np
        pool = alternatives(opts, default, kind)
        if len(pool)<2 or not p.active or not foe.active:
            return default
        values = predict(np.array([vector(p,foe,o,kind) for o in pool]), self.network)
        best = int(values.argmax())
        return pool[best] if values[best]-values[0]>.02 else default

    def _sequence_options(self,p,foe,allow_energy=True,allow_retreat=True):
        opts = super()._sequence_options(p,foe,allow_energy,allow_retreat)
        if not allow_energy and allow_retreat:
            self.move_options = opts
        if not opts or not allow_energy or p.energy_used:
            return opts
        picked = choose(opts, self.energy_weights)
        opts = [picked]+[o for o in opts if o is not picked]
        best = self._pick195(p,foe,opts,picked,"attach")
        return [best]+[o for o in opts if o is not best]

    def _retreat_option(self,battle):
        self.move_options = []
        default = super()._retreat_option(battle)
        p,foe = battle.players[battle.current],battle.players[1-battle.current]
        opts = self.move_options
        stay = next((o for o in opts if o["retreat"] is None),None)
        move = next((o for o in opts if o["retreat"] is not None),None)
        if stay is not None and move is not None:
            dest = p.all_in_play()[move["retreat"]]
            if default is None or default is dest:
                take = decide(stay,move,self.RETREAT_MIN_GAIN,self.retreat_weights)
                if take is not None:
                    default = dest if take else None
        current = next((o for o in opts if
            (None if o["retreat"] is None else p.all_in_play()[o["retreat"]]) is default),None)
        if current is None:
            return default
        best = self._pick195(p,foe,opts,current,"retreat")
        return None if best["retreat"] is None else p.all_in_play()[best["retreat"]]


class Neural195Direct(Neural195):
    """Use the selected network on basic-only lists too. Preserve the full roster."""
    use_basic_reference = False

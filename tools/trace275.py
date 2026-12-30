"""Replay the same seed, changing only the first divergent model recommendation.

The record hashes observable planning inputs and the common recommendation
prefix, not hidden cards or RNG internals. A recommendation can occur before
an actual engine action; this is not a claim of an executed-action checkpoint.
"""
import hashlib
import json

FIELDS = ("score", "current_damage", "immediate_ko",
          "survives_worst_visible_reply", "incoming_risk", "retreat_cost",
          "setup_bonus")


def option(o, kind):
    return [o[kind], *[float(o[k]) for k in FIELDS]]


def public_board(p):
    return [p.points, bool(p.energy_used), [
        [m.max_hp, m.damage, len(m.energy), m.card.points, bool(m.status),
         max((a.damage for a in m.available_attacks), default=0)]
        for m in p.all_in_play()]]


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def trace_policy(old, new, change):
    class Trace(old):
        def __init__(self, lines):
            super().__init__(lines)
            self.prefix = hashlib.sha256()
            self.event = None
            self.calls = 0

        def pick(self, p, foe, opts, default, kind):
            selected = old.pick(self, p, foe, opts, default, kind)
            if self.event is not None:
                return selected
            candidate = new.pick(self, p, foe, opts, default, kind)
            if not any(candidate is o for o in opts) and candidate is not default:
                raise ValueError("Non-legal candidate")
            self.calls += 1
            self.prefix.update(encode([kind, public_board(p), public_board(foe),
                                      option(default, kind), [option(o, kind) for o in opts],
                                      option(selected, kind), option(candidate, kind)]))
            if selected[kind] != candidate[kind]:
                self.event = dict(kind=kind, old=option(selected, kind),
                                  new=option(candidate, kind))
                return candidate if change else selected
            return selected

        def final_training_record(self, battle, seat):
            p, foe = battle.players[seat], battle.players[1-seat]
            terminal = [p.points, foe.points, battle.turn,
                        sum(len(m.energy) for m in p.all_in_play())]
            return dict(prefix=self.prefix.hexdigest(), calls=self.calls,
                        event=self.event, terminal=terminal)

    Trace.__name__ = "once275" if change else "prior275"
    return Trace


def check_replay(prior, once, outcomes):
    if any(prior[k] != once[k] for k in ("prefix", "calls", "event")):
        raise ValueError("Divergent replay prefix")
    event = prior["event"]
    if event is None and (len(set(outcomes)) != 1 or prior["terminal"] != once["terminal"]):
        raise ValueError("Result changed without a divergent recommendation")
    delta = [b-a for a,b in zip(prior["terminal"], once["terminal"])]
    return event, delta

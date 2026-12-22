"""Frozen pre-PR#9 threat projection for reproducible A/B only.

Never select this historical policy as the app default.
"""
from dataclasses import replace
from decision_pilot import DecisionPilot


class DecisionPilotBeforeRetreatFix(DecisionPilot):
    policy_name = 'decision_before_retreat_fix'

    def _threat(self, b, active, foe, *, ko=False):
        attackers = foe.bench if ko else [foe.active, *foe.bench]
        damage = 0.
        for m in attackers:
            if m is None:
                continue
            if not ko and m is not foe.active:
                if (not foe.active.can_retreat or len(foe.active.energy) + 1 <
                        b.retreat_cost(foe.active, foe.bench, 0, b.stadium)):
                    continue
            bench = [x for x in foe.all_in_play() if x is not m and (not ko or x is not foe.active)]
            for e in (None, *foe.energy_types):
                projected = replace(m, energy=[*m.energy] + ([e] if e else []))
                if projected.status in ('asleep', 'paralyzed'):
                    projected.status = ''
                hit = self._forecast(b, projected, active, bench,
                                     promoted=m is not foe.active, future=True)
                damage = max(damage, hit['damage'] +
                             (20 if projected.ability == 'snowy_terrain' else 0))
        return damage

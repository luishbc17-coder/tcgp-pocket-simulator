"""Frozen pre-bench-access projection for controlled A/B only.

Never use this experimental mode as the app's default policy.
"""
from dataclasses import replace
from decision_pilot import DecisionPilot


class DecisionPilotBeforeBenchAccess(DecisionPilot):
    policy_name = 'decision_before_bench_access'

    def _next_value(self, b, active, bench, p, foe, *, active_doomed=False):
        best = 0.
        zone = p.zone_next or p.selected_energy
        for m in [active, *bench]:
            cards = [m.card] + [
                c for c in p.hand
                if c.kind == 'pokemon' and c.stage == m.card.stage + 1
                and c.evolves_from.casefold() == m.card.name.casefold()
            ]
            rest = [x for x in [active, *bench] if x is not m]
            for c in cards:
                future = replace(m, card=c, energy=[*m.energy] + ([zone] if zone else []))
                if c is not m.card:
                    future.clear_active_effects()
                f = self._forecast(b, future, foe.active, rest,
                                   promoted=m is not active, future=True)
                access = .35 if active_doomed and m is active else 1 if m is active else .68
                best = max(best, min(105., max(0., f['value'])) * access)
        return best

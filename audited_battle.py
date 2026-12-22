"""Opt-in battle instrumentation for deterministic missed-win measurements.

Use AuditedBattle in place of Battle for benchmark runs. Gameplay decisions
are unchanged; audit data is kept outside the event log.
"""
from battle_audit import AuditedBattle as InvariantAuditedBattle
from tactical_audit_recorder import TacticalAuditRecorder


class AuditedBattle(InvariantAuditedBattle):
    def __init__(self, *args, tactical_recorder=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.tactical_recorder = tactical_recorder or TacticalAuditRecorder()

    def attack(self, selected, target=None, bench_targets=None, *,
               sacrifice=None, energy_targets=None, discard_card=None):
        # Only the simple, legally payable attack shape can be proven by the
        # existing public-state preview. Complex choices remain unclassified.
        own = self.players[self.current]
        foe = self.players[1-self.current]
        eligible = (
            not self.finished and self._in_turn and own.active is not None
            and foe.active is not None and own.active.can_attack
            and selected in self.available_attacks(own.active, own.all_in_play())
            and sacrifice is None and bench_targets is None
            and energy_targets is None and discard_card is None
            and self.can_pay_energy(
                own.active, selected, foe.active,
                attack_supporter=own.active_damage_supporter,
            )
        )
        slot = None
        if target is not None:
            slot = next((i for i, mon in enumerate(foe.all_in_play())
                         if mon is target), None)
            eligible = eligible and slot is not None
        # Audit first, but commit the observation only if the real engine
        # accepts the move. This keeps invalid calls out of the denominator.
        from tactical_error_audit import missed_immediate_win
        error = missed_immediate_win(self, selected, slot) if eligible else None
        result = super().attack(
            selected, target=target, bench_targets=bench_targets,
            sacrifice=sacrifice, energy_targets=energy_targets,
            discard_card=discard_card,
        )
        if eligible:
            recorder = self.tactical_recorder
            recorder.observed += 1
            if error is not None:
                recorder.missed_wins += 1
                recorder.by_attack[error['chosen_attack']] += 1
                if len(recorder.examples) < 20:
                    recorder.examples.append(error)
        return result

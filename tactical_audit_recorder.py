"""Aggregate deterministic tactical mistakes without storing private game state.

The caller records an observation immediately before the chosen attack executes.
Only proven immediate wins count as errors; uncertain decisions are excluded.
"""
from collections import Counter
from tactical_error_audit import missed_immediate_win


class TacticalAuditRecorder:
    def __init__(self):
        self.observed = 0
        self.missed_wins = 0
        self.by_attack = Counter()
        self.examples = []

    def observe(self, battle, chosen_attack, target_slot=None):
        self.observed += 1
        error = missed_immediate_win(battle, chosen_attack, target_slot)
        if error is not None:
            self.missed_wins += 1
            self.by_attack[error['chosen_attack']] += 1
            if len(self.examples) < 20:
                self.examples.append(error)
        return error

    def summary(self):
        return {
            'schema': 1,
            'observed_attack_decisions': self.observed,
            'proven_missed_immediate_wins': self.missed_wins,
            'missed_wins_per_1000_observations': (
                1000 * self.missed_wins / self.observed if self.observed else None
            ),
            'by_chosen_attack': dict(sorted(self.by_attack.items())),
            'examples': list(self.examples),
            'scope': 'deterministic immediate wins on public board only',
        }

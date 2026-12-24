"""Opt-in full-game RuleAgent with experimental start-of-turn mobility.

Does not modify the production baseline. Interventions occur only on legal
start-of-turn actions, followed by the complete baseline turn policy.
"""
from collections import Counter
from battle_engine import RuleAgent
from experimental_mobility_policy import choose_experimental_mobility
from legal_mobility_actions import enumerate_direct_mobility, apply_direct_mobility


class ExperimentalMobilityAgent(RuleAgent):
    def __init__(self, line_map=None):
        super().__init__(line_map)
        self.mobility_decisions = 0
        self.mobility_retreats = 0
        self.pilot_counts = Counter()
        self.decision_records = []

    def play_turn(self, battle, *, already_started=False):
        if not already_started:
            battle.begin_turn()
        if battle.finished:
            return super().play_turn(battle, already_started=True)
        actions = enumerate_direct_mobility(battle)
        if len(actions) > 1:
            decision = choose_experimental_mobility(battle)
            self.mobility_decisions += 1
            self.pilot_counts['mobility_opportunities'] += 1
            p = battle.players[battle.current]
            active = p.active
            opponent = battle.players[1 - battle.current].active
            note = {'decision': 'mobility', 'action': decision.action_id,
                    'active_card': active.card.id,
                    'active_hp': active.max_hp - active.damage,
                    'active_energy': len(active.energy),
                    'opponent_card': opponent.card.id if opponent else None,
                    'retreat_cost': next((a.energy_cost for a in actions
                                          if a.action_id == decision.action_id), 0),
                    'legal_retreats': len(actions) - 1}
            self.decision_records.append(note)
            if decision.action_id != "stay":
                action = next(a for a in actions if a.action_id == decision.action_id)
                apply_direct_mobility(battle, action)
                self.mobility_retreats += 1
                self.pilot_counts['mobility_retreats'] += 1
                self.pilot_counts['mobility_retreat_energy_spent'] += action.energy_cost
            else:
                self.pilot_counts['mobility_stays'] += 1
        return super().play_turn(battle, already_started=True)

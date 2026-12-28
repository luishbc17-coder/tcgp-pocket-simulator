"""Opt-in full-turn learned mobility agent. Baseline RuleAgent is unchanged."""
from battle_engine import RuleAgent
from learned_mobility_policy import choose_learned_mobility
from legal_mobility_actions import enumerate_direct_mobility, apply_direct_mobility


class LearnedMobilityAgent(RuleAgent):
    def __init__(self, learned, line_map=None, *, retreat_margin=0.0):
        super().__init__(line_map)
        self.learned = learned
        self.retreat_margin = retreat_margin
        self.mobility_opportunities = 0
        self.mobility_retreats = 0
        self.mobility_trace = []

    def play_turn(self, battle, *, already_started=False):
        if not already_started:
            battle.begin_turn()
        if not battle.finished:
            actions = enumerate_direct_mobility(battle)
            if len(actions) > 1:
                self.mobility_opportunities += 1
                choice = choose_learned_mobility(battle, self.learned, retreat_margin=self.retreat_margin)
                self.mobility_trace.append({"turn": battle.turn, "actor": battle.current,
                                            "action": choice.action_id,
                                            "margin": self.retreat_margin,
                                            "active_card": battle.players[battle.current].active.card.id,
                                            "opponent_card": (battle.players[1-battle.current].active.card.id
                                                              if battle.players[1-battle.current].active else None)})
                if choice.action_id != "stay":
                    action = next(a for a in actions if a.action_id == choice.action_id)
                    apply_direct_mobility(battle, action)
                    self.mobility_retreats += 1
        return super().play_turn(battle, already_started=True)

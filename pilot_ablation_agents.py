"""Factorial pilot variants. M and E reproduce v0.9.21 exactly; A is new.
No changes to engine legality or default policies.
"""
from decision_pilot import DecisionPilot
from strategic_agent import StrategicAgentV097


class AblationPilot(DecisionPilot):
    mobility = False
    energy = False
    attack = False

    def _leaf_retreat_when_useful(self, battle):
        if self.mobility:
            return DecisionPilot._leaf_retreat_when_useful(self, battle)
        return StrategicAgentV097._leaf_retreat_when_useful(self, battle)

    def _retreat_option(self, battle):
        if self.mobility:
            return DecisionPilot._retreat_option(self, battle)
        return StrategicAgentV097._retreat_option(self, battle)

    def select_energy_target(self, player):
        if self.energy:
            return DecisionPilot.select_energy_target(self, player)
        return StrategicAgentV097.select_energy_target(self, player)

    def _choose_attack(self, battle, viable):
        prior = StrategicAgentV097._choose_attack(self, battle, viable)
        if not self.attack or len(viable) < 2:
            return prior
        p, foe = battle.players[battle.current], battle.players[1-battle.current]
        # Only compare plain attacks with other plain attacks. Unknown/dynamic
        # effects retain the old agent's decision. This is intentionally narrow.
        if prior.effect or not p.active or not foe.active:
            return prior
        if p.active.status == 'confused' or p.active.mirror_shot_pending or foe.active.disguise_ready:
            return prior
        if p.active_damage_supporter or p.eevee_attack_bonus or p.korrina_boost or p.clemont_damage_bonus:
            return prior
        self.pilot_counts['attack_choice_evaluations'] += 1
        remaining = foe.active.max_hp-foe.active.damage
        def score(a):
            d = self.predicted_damage(p.active, foe.active, a, len(p.bench), stadium=battle.stadium)
            return min(remaining, d), d
        best = max((a for a in viable if not a.effect), key=score, default=prior)
        # Strict improvement only; preserve baseline tie-breaking.
        if score(best)[0] >= score(prior)[0]+10:
            self.pilot_counts['attack_changed_from_legacy'] += 1
            self._note('attack',best.name,[{'name':a.name,'score':score(a)[0]} for a in viable if not a.effect],
                       'Comparação conservadora de dano útil entre ataques simples; efeitos especiais mantêm a escolha antiga.')
            return best
        return prior


# Fixed classes rather than global mutable flags: fresh instance per player/game.
class MobilityOnly(AblationPilot):
    mobility=True
class EnergyOnly(AblationPilot):
    energy=True
class AttackOnly(AblationPilot):
    attack=True
class MobilityAttack(AblationPilot):
    mobility=attack=True
class EnergyAttack(AblationPilot):
    energy=attack=True
class FullAblation(AblationPilot):
    mobility=energy=attack=True

ABLATION_AGENTS = {
    'ablation_m':MobilityOnly, 'ablation_e':EnergyOnly, 'ablation_a':AttackOnly,
    'ablation_ma':MobilityAttack, 'ablation_ea':EnergyAttack, 'ablation_mea':FullAblation,
}

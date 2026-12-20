"""Experimental retreat policy. No access to opposing hands, draws or RNG."""
from dataclasses import replace

from strategic_agent import StrategicAgentV097


class KnockoutPreview(StrategicAgentV097):
    policy_name = 'ko_preview_v1'

    def _damage(self, battle, attacker, defender, bench_size):
        return max((self.predicted_damage(attacker, defender, move, bench_size,
                                          stadium=battle.stadium)
                    for move in attacker.available_attacks
                    if battle.can_pay_energy(attacker, move, defender)), default=0)

    def _retreat_option(self, battle):
        usual = super()._retreat_option(battle)
        p, rival = battle.players[battle.current], battle.players[1 - battle.current]
        active, enemy = p.active, rival.active
        if (usual is not None or not active or not enemy or not p.bench or p.retreated
                or not active.can_retreat or len(rival.energy_types) != 1):
            return usual
        cost = battle.retreat_cost(active, p.bench, p.retreat_discount, battle.stadium)
        if cost > len(active.energy):
            return None
        # Only risk an extra switch to protect a multi-point unit or avoid defeat.
        if active.card.points < 2 and rival.points + active.card.points < 3:
            return None
        current = self._damage(battle, active, enemy, len(p.bench))
        if current >= enemy.max_hp - enemy.damage:
            return None

        projected = replace(enemy, energy=[*enemy.energy, rival.energy_types[0]])

        def margin(mon):
            damage = max(self._damage(battle, source, mon, len(rival.bench))
                         for source in (enemy, projected))
            return mon.max_hp - mon.damage - damage

        if margin(active) > 0:
            return None
        choices = []
        for mon in p.bench:
            if not mon.can_attack:
                continue
            damage = self._damage(battle, mon, enemy, len(p.bench))
            if damage <= 0 or damage < current:
                continue
            safety = margin(mon)
            if safety > 0:
                choices.append((damage, safety, mon))
        if not choices:
            return None
        chosen = max(choices, key=lambda row: row[:2])[2]
        self._note('retreat_preview', chosen.card.name,
                   [{'name': m.card.name, 'score': dmg, 'margin': hp} for dmg, hp, m in choices],
                   'Evitar possível nocaute após uma energia rival e manter o dano previsto')
        return chosen

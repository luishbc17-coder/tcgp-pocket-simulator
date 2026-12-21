"""Opt-in two-turn counterattack against a projected Active knockout."""
from dataclasses import replace
from strategic_agent import StrategicAgentV097


def charged(mon, energy):
    return replace(mon, energy=[*mon.energy, energy])


class CounterattackPlan(StrategicAgentV097):
    policy_name = 'counterattack_v1'

    def select_energy_target(self, player):
        default = super().select_energy_target(player)
        battle = self._context_battle
        if not battle or not player.active or not player.bench or len(player.energy_types) != 1:
            return default
        foe = battle.players[1 - battle.current]
        active, enemy = player.active, foe.active
        if (not enemy or len(foe.energy_types) != 1 or player.energy_used
                or foe.points + active.card.points >= 3):
            return default
        energy = player.energy_types[0]

        def damage(user, target, bench_count):
            if not user.can_attack:
                return 0
            return max((self.predicted_damage(user, target, attack, bench_count,
                                               stadium=battle.stadium)
                        for attack in user.available_attacks
                        if battle.can_pay_energy(user, attack, target)), default=0)

        # Keep the ordinary attachment whenever an immediate knockout is in reach.
        hp = enemy.max_hp - enemy.damage
        loaded = charged(active, energy)
        immediate = damage(loaded, enemy, len(player.bench))
        if immediate >= hp:
            return default
        reply = charged(enemy, foe.energy_types[0])
        if damage(reply, active, len(foe.bench)) < active.max_hp - active.damage:
            return default
        chip = damage(active, enemy, len(player.bench))
        if chip >= hp:
            return default

        def forecast(target):
            # Same stable promotion order as the engine after the Active falls.
            reserve = max(player.bench, key=lambda m: (len(m.energy) + int(m is target),
                                                       m.max_hp - m.damage))
            first = immediate if target is active else chip
            promoted = charged(reserve, energy) if reserve is target else reserve
            defender = replace(reply, damage=enemy.damage + first)
            follow = damage(charged(promoted, energy), defender, len(player.bench) - 1)
            return reserve, first + follow

        if forecast(default)[1] >= hp:
            return default
        options = []
        for mon in player.bench:
            if mon is default:
                continue
            promoted, total = forecast(mon)
            if promoted is mon and total >= hp:
                options.append((total, mon))
        if not options:
            return default
        chosen = max(options, key=lambda item: item[0])[1]
        self._note('counterattack', chosen.card.name,
                   [dict(name=m.card.name, score=total) for total, m in options],
                   'Preparar o Banco para nocautear após a queda prevista do Ativo')
        return chosen

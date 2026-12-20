"""TCG Pocket Lab 0.9 tactical policy.

Deterministic, explainable one-ply heuristics. No hidden hand/deck peeking in
turn decisions: future evolutions are considered from the player's own cards,
which a deck player is permitted to know (but not their shuffled order).

This is NOT an optimal/learned player. Outcomes are technical only.
"""
from __future__ import annotations
from collections import Counter
from battle_engine import Attack, Battle, InPlay, Player, RuleAgent


class TacticalAgent(RuleAgent):
    policy_name = 'tactical_v09'

    def _compatible(self, attack: Attack, energy: str) -> bool:
        return all(t in (energy, 'colorless') for t in attack.cost)

    def _prospective_attacks(self, target: InPlay, player: Player):
        """Return plausible future moves from own cards, not opponent state.

        Evolved moves are tagged as contingent; this is a prioritization hint,
        never permission to perform an unavailable attack.
        """
        energy = player.energy_types[0]
        def compatible(attack):
            if self._compatible(attack, energy):
                return True
            if attack.effect not in ('draco_meteor', 'draconic_meteor', 'recoil_20', 'discard_2_self_random'):
                return False
            # The allowed off-type Energy must already be physically attached
            # by a printed effect. Its existence does not change the Zone.
            return all(target.energy.count(kind) >= attack.cost.count(kind)
                       for kind in set(attack.cost) - {energy, 'colorless'})
        candidates = [(attack, 0) for attack in Battle.available_attacks(target, player.all_in_play())
                      if compatible(attack)]
        name = target.card.name.casefold()
        for card in player.hand + player.deck:
            if card.kind != 'pokemon':
                continue
            stage = 0
            if card.stage == target.card.stage + 1 and card.evolves_from.casefold() == name:
                stage = 1
            elif (target.card.stage == 0 and card.stage == 2
                  and self.line_map.get(card.evolves_from.casefold(), '').casefold() == name):
                stage = 2
            if stage:
                for attack in card.attacks:
                    if compatible(attack):
                        candidates.append((attack, stage))
        return candidates

    def select_energy_target(self, player: Player) -> InPlay | None:
        """Charge a reachable move, including an evolution we can eventually play.

        The 0.8.x baseline sometimes placed Psychic energy on Froakie despite
        Greninja's Water attack. 0.9 considers what Swablu can evolve into.
        """
        if len(player.energy_types) != 1:
            return self._mixed_energy_target(player)
        options = []
        for mon in player.all_in_play():
            if mon.damage >= mon.max_hp:
                continue
            moves = self._prospective_attacks(mon, player)
            for attack, evo_steps in moves:
                cost = len(attack.cost)
                if cost == 0:
                    continue  # free attacks need no charging
                # Don't load energy beyond what's required for this move.
                if len(mon.energy) >= cost:
                    continue
                deficit = cost - len(mon.energy)
                expected_damage = attack.damage
                if attack.effect == 'bench_plus_30':
                    expected_damage += 30 * min(3, len(player.bench))
                if attack.effect == 'coin_bonus_30':
                    expected_damage += 15
                if attack.effect == 'water_snipe_130_discard':
                    expected_damage += 105
                if attack.effect in ('draco_meteor', 'draconic_meteor'):
                    expected_damage += 140 if attack.effect == 'draco_meteor' else 155
                if attack.effect == 'skys_blessing':
                    expected_damage += 60
                if attack.effect == 'snipe_20_bench':
                    expected_damage += 18
                if attack.effect == 'recoil_20':
                    expected_damage -= 15
                # Value high-impact evolved attacks, but penalize distant goals.
                score = (expected_damage + 24 * (evo_steps > 0) - 11 * evo_steps
                         - 7 * max(0, deficit - 1)
                         + 8 * int(mon is player.active)
                         + 9 * int(len(mon.energy) > 0)
                         + 7 * int(attack.effect == 'discard_opponent_supporter')
                         + 8 * int(mon.ability == 'nightmare_aura'))
                # Do not invest heavily into a damaged fragile Pokemon.
                if mon.max_hp - mon.damage <= 30:
                    score -= 35
                options.append((score, mon, attack.name))
        if not options:
            # The only useful energy may be for retreat or future unseen draw.
            # A zero-cost attacker needs no energy, so do not automatically charge it.
            return None
        return max(options, key=lambda item: item[0])[1]

    @staticmethod
    def attack_utility(attacker: InPlay, opponent: InPlay, bench: list[InPlay],
                       attack: Attack) -> float:
        score = RuleAgent.attack_utility(attacker, opponent, bench, attack)
        remaining = opponent.max_hp - opponent.damage
        predicted = attack.damage + (30 * len(bench) if attack.effect == 'bench_plus_30' else 0)
        if predicted > 0 and attacker.card.has_type(opponent.card.weakness):
            predicted += 20
        if attack.effect == 'snipe_20_bench':
            score += 10  # single-turn pressure across two lanes
        if attack.effect == 'discard_opponent_supporter':
            score += 10
        # Avoid a needless self-KO: scoring may secure 3 points, but that is
        # treated as a special case (simultaneous KOs are handled by the engine).
        if attack.effect in ('recoil_10', 'recoil_20', 'recoil_50'):
            recoil = int(attack.effect.rsplit('_',1)[1])
            if attacker.damage + recoil >= attacker.max_hp:
                score -= 150 if predicted >= remaining else 320
        return score

    def _choose_cyrus_target(self, battle: Battle) -> InPlay | None:
        i = battle.current
        owner, opp = battle.players[i], battle.players[1-i]
        if not owner.active or not opp.active:
            return None
        current = max((self.attack_utility(owner.active, opp.active, owner.bench, a)
                       for a in owner.active.available_attacks if battle.can_pay_energy(owner.active, a)),
                      default=0)
        viable = []
        for target in opp.bench:
            if target.damage <= 0:
                continue
            value = max((self.attack_utility(owner.active, target, owner.bench, a)
                         for a in owner.active.available_attacks if battle.can_pay_energy(owner.active, a)),
                        default=0)
            # A switch is useful if it exposes a KO or a significantly better target.
            if value > current + 25:
                viable.append((value, target))
        return max(viable, key=lambda x: x[0])[1] if viable else None

    def _retreat_option(self, battle: Battle):
        p = battle.players[battle.current]
        if not p.active or not p.active.can_retreat or p.retreated or not p.bench:
            return None
        if len(p.active.energy) < battle.retreat_cost(p.active, p.bench, p.retreat_discount, getattr(battle, 'stadium', None)):
            return None
        foe = battle.players[1-battle.current].active
        if not foe:
            return None
        old = max((self.attack_utility(p.active, foe, p.bench, a)
                   for a in p.active.available_attacks if battle.can_pay_energy(p.active, a)
                   and (a.effect != 'hexing_flight' or p.active.entered_active_at == battle.turn)), default=-30)
        targets = []
        for mon in p.bench:
            new = max((self.attack_utility(mon, foe, [x for x in p.bench if x is not mon] + [p.active], a)
                       for a in mon.available_attacks if battle.can_pay_energy(mon, a)), default=-30)
            # Don't retreat just for tiny benefits or lose huge invested energy.
            if new > old + 25 and (new > 20 or old < 0):
                targets.append((new - old, mon))
        return max(targets, key=lambda x: x[0])[1] if targets else None

    @staticmethod
    def _water_transfer_when_useful(battle: Battle):
        """Use repeatable Wash Out with only visible, own resources."""
        p = battle.players[battle.current]
        if not p.active or not p.active.card.has_type('water'):
            return
        user = next((mon for mon in p.all_in_play() if mon.ability == 'wash_out'), None)
        if user is None:
            return
        budget = sum(mon.energy.count('water') for mon in p.bench)
        for _ in range(budget):
            if any(battle.can_pay_energy(p.active, atk) for atk in p.active.available_attacks):
                break
            donors = [mon for mon in p.bench if mon.card.has_type('water') and 'water' in mon.energy]
            if not donors:
                break
            donor = max(donors, key=lambda mon: (mon.energy.count('water'), mon.max_hp - mon.damage))
            battle.use_ability(user, donor)

    def play_turn(self, battle: Battle):
        i = battle.current
        p, foe = battle.players[i], battle.players[1-i]
        battle.begin_turn()
        battle.play_c2_actions()
        if battle.finished:
            battle.end_turn()
            return
        self._guzma_when_useful(battle, urgent_only=True)
        if battle.finished:
            battle.end_turn()
            return
        self._thieving_machine_when_useful(battle)
        self._celestic_town_elder_when_useful(battle)
        self._four_trainer_items_when_useful(battle)
        self._researcher_and_puppies_when_useful(battle)
        self._deck_view_items_when_useful(battle)
        self._gladion_when_useful(battle)
        self._random_trainer_search_when_useful(battle)

        # Search and set up only while a Bench slot exists.
        for card in list(p.playable_hand()):
            if (card.effect == 'pokeball' and not p.item_locked and len(p.bench) < 3
                    and any(c.kind == 'pokemon' and c.stage == 0 for c in p.deck)):
                battle.play_trainer(card)
        for card in list(p.playable_hand()):
            if card.kind == 'pokemon' and card.stage == 0 and len(p.bench) < 3:
                battle.bench_basic(card, trigger_bench_ability=(card.ability == 'legendary_drive' and sum(len(x.energy) for x in p.all_in_play()) >= 2))
        for card in list(p.playable_hand()):
            if card.effect == 'field_blower' and not p.item_locked and any(x.tool for x in foe.all_in_play()):
                battle.play_trainer(card)
                if battle.finished:
                    battle.end_turn()
                    return

        self._targeted_search_supporter_when_useful(battle)
        for card in list(p.playable_hand()):
            if (card.kind == 'stadium' and not p.stadium_used and (not battle.stadium or battle.stadium.name != card.name)
                    and self._stadium_is_worth_playing(battle, card)):
                battle.play_stadium(card)
                if battle.finished:
                    battle.end_turn()
                    return
                break
        self._fragrant_forest_when_useful(battle)
        self._mesagoza_when_useful(battle)
        self._draw_stadium_when_useful(battle)
        self._kids_room_when_useful(battle)
        # Trade a hand Pokémon with a random deck Pokémon via the exact
        # Pokémon Communication rule, not a selective hidden-deck peek.
        if not p.item_locked:
            trade=next((c for c in p.playable_hand() if c.effect=='pokemon_communication'),None)
            if trade and any(c.kind=='pokemon' for c in p.playable_hand() if c is not trade) and \
                    any(c.kind=='pokemon' for c in p.deck):
                battle.play_trainer(trade)

        self._draw_refresh_when_useful(battle, merchant_only=True)
        # Optional experimental decision before automatic tools. Historical agents have no hook.
        early_tactic = getattr(self, "_early_tactic", None)
        if early_tactic is not None:
            early_tactic(battle)
            if battle.finished:
                battle.end_turn()
                return
        # Tool attachment: Deceptive Needle has an effect only on a Darkness
        # Pokemon in the Active Spot; don't waste it on a non-Dark Pokemon.
        for card in [c for c in list(p.playable_hand()) if c.kind == 'tool']:
            target = None
            if card.effect in ('deceptive_needle', 'dark_pendant'):
                if p.active and p.active.card.has_type('darkness') and not p.active.tool:
                    target = p.active
                else:
                    target = next((x for x in p.bench if x.card.has_type('darkness') and not x.tool), None)
            elif card.effect in ('lucky_egg', 'giant_cape', 'eviolite', 'rocky_helmet'):
                if p.active and not p.active.tool and (card.effect != 'eviolite' or p.active.card.stage == 0):
                    target = p.active
                else:
                    target = next((x for x in p.bench if not x.tool and
                                   (card.effect != 'eviolite' or x.card.stage == 0)), None)
            elif card.effect == 'ancient_booster_capsule':
                target = max((m for m in p.all_in_play() if not m.tool and 'ancient' in m.card.tags),
                             key=lambda m: (m is p.active, len(m.energy)), default=None)
            elif card.effect == 'steel_apron':
                target = max((m for m in p.all_in_play() if not m.tool and m.card.has_type('metal')),
                             key=lambda m: (m.has_special_condition, m is p.active, m.card.points), default=None)
            elif card.effect == 'protective_poncho':
                target = max((m for m in p.bench if m.tool is None),
                             key=lambda m: (m.card.points, m.damage), default=None)
            elif card.effect == 'leftovers':
                target = next((m for m in p.all_in_play() if m.tool is None), None)
            elif card.effect in ('poison_barb','rescue_scarf','big_air_balloon','clear_veil','lucky_mittens'):
                target = self._new_tool_target(battle, card.effect)
            elif card.effect in ('lum_berry','sitrus_berry'):
                target = self._berry_target(battle, card.effect)
            elif card.effect == 'leaf_cape':
                target = max((m for m in p.all_in_play() if not m.tool and m.card.has_type('grass')),
                             key=lambda m: (m is p.active, m.card.points, len(m.energy)), default=None)
            elif card.effect == 'heavy_helmet':
                target = max((m for m in p.all_in_play() if not m.tool and m.card.retreat >= 3),
                             key=lambda m: (m is p.active, m.card.stage), default=None)
            elif card.effect == 'light_ball':
                target = next((m for m in p.all_in_play() if m.card.name == 'Pikachu ex' and not m.tool), None)
            elif card.effect == 'small_balloon':
                if p.active and p.active.card.stage == 0 and not p.active.tool:
                    target = p.active
                else:
                    target = next((x for x in p.bench if x.card.stage == 0 and not x.tool),None)
            elif card.effect == 'inflatable_boat':
                if p.active and p.active.card.has_type('water') and not p.active.tool:
                    target = p.active
                else:
                    target = next((x for x in p.bench if x.card.has_type('water') and not x.tool), None)
            if target:
                battle.try_equip(card, target)

        # v0.9.12 optional public-state sequencing hook. Earlier agents keep
        # their original evolution order; no engine legality rules change.
        self._bench_fossils_when_useful(battle)
        evolution_hook = getattr(self, '_execute_planned_evolutions', None)
        if evolution_hook is not None:
            evolution_hook(battle)
        else:
            for candy in [c for c in list(p.playable_hand()) if c.effect == 'rare_candy' and not p.item_locked]:
                made = False
                for mon in p.all_in_play():
                    for evo in list(p.playable_hand()):
                        if (evo.stage == 2 and p.turns_taken > 1
                            and self.line_map.get(evo.evolves_from.casefold(), '').casefold() == mon.card.name.casefold()
                            and mon.entered_at != battle.turn and mon.evolved_at != battle.turn):
                            if self._allow_default_evolution(battle, 'candy', mon):
                                battle.rare_candy(candy, mon, evo, self.line_map)
                            made = True
                            break
                    if made:
                        break
            for evo in sorted(list(p.playable_hand()), key=lambda c: c.stage, reverse=True):
                for mon in p.all_in_play():
                    if (evo.stage in (1, 2) and evo.stage == mon.card.stage + 1
                        and evo.evolves_from.casefold() == mon.hand_parent()
                        and p.turns_taken > 1 and mon.entered_at != battle.turn and mon.evolved_at != battle.turn):
                        if self._allow_default_evolution(battle, 'evolution', mon):
                            battle.evolve(mon, evo)
                        break

        self._quick_grow_when_useful(battle)
        self._wallace_when_useful(battle)
        if battle.finished:
            battle.end_turn()
            return
        for card in list(p.playable_hand()):
            if (card.effect == 'flame_patch' and not p.item_locked and p.active
                    and p.active.card.has_type('fire') and p.energy_discard['fire'] > 0):
                battle.play_trainer(card)
        self._water_transfer_when_useful(battle)
        self._dragon_blessing_when_useful(battle)
        ability_hook = getattr(self, '_execute_planned_abilities', None)
        if ability_hook is not None:
            ability_hook(battle)
            if battle.finished:
                battle.end_turn()
                return
        else:
            for mon in list(p.all_in_play()):
                if mon.ability_used_turn == battle.turn:
                    continue
                if mon.ability == 'water_shuriken':
                    choices = [m for m in foe.all_in_play() if not battle._bench_shield(foe, m)]
                    if choices:
                        victim = min(choices, key=lambda x: (x.max_hp-x.damage, x.card.points))
                        battle.use_ability(mon, victim)
                        if battle.finished:
                            battle.end_turn()
                            return
                elif mon.ability == 'reckless_shearing':
                    self._shear_when_useful(battle, mon)
                elif mon.ability == 'frozen_flow' and battle.frozen_flow_useful(mon):
                    battle.use_ability(mon)
                elif mon.ability == 'volt_charge' and 'lightning' in p.energy_types:
                    battle.use_ability(mon)
                elif mon.ability == 'aqua_charge' and 'water' in p.energy_types:
                    battle.use_ability(mon)
                elif (mon.ability == 'electrocreation' and 'lightning' in p.energy_types
                      and p.active and p.active.card.has_type('lightning')):
                    battle.use_ability(mon)
                elif (mon.ability == 'ice_maker' and 'water' in p.energy_types
                      and p.active and p.active.card.has_type('water')):
                    battle.use_ability(mon)
                elif (mon.ability == 'roar_in_unison' and 'darkness' in p.energy_types
                      and mon.damage + 30 < mon.max_hp):
                    battle.use_ability(mon)

        return self._after_setup(battle)

    def _allow_default_evolution(self, battle, kind, mon):
        """Optional instrumentation at the default evolution boundary."""
        return True

    def _coordinate_action(self, battle, kind, proposed):
        """Final standard-action boundary; historical pilots pass through."""
        return proposed

    def _after_setup(self, battle: Battle):
        """Remaining turn after setup/evolution/initial abilities.

        Historical pilots follow the same sequence as before. Experimental
        policies may compare continuations starting at this exact boundary.
        """
        i = battle.current
        p, foe = battle.players[i], battle.players[1-i]
        # Misty is a Supporter: spend it to accelerate an own Water Pokémon
        # with a not-yet-payable attack. Coin results come only from Battle.rng.
        if not p.supporter_used and p.energy_types==('water',):
            misty=next((c for c in p.playable_hand() if c.effect=='misty'),None)
            water=[mon for mon in p.all_in_play() if mon.card.has_type('water')]
            targets=[mon for mon in water if not any(battle.can_pay_energy(mon,a)
                      for a in mon.available_attacks)]
            if misty and targets:
                target=max(targets,key=lambda mon:(mon is p.active,
                    max((a.damage for a in mon.available_attacks),default=0),-len(mon.energy)))
                battle.play_trainer(misty,target=target)

        # Draw support first if the hand is shallow; a preserved Cyrus can turn
        # an otherwise weak attack into an immediate KO after energy attachment.
        # Supporters with specific eligibility: only spend them when useful.
        # Wally accelerates Stage 2 Pokémon with genuine Colorless Energy.
        if not p.supporter_used:
            wally = next((c for c in p.playable_hand() if c.effect == 'wally_colorless'), None)
            stage2 = [mon for mon in p.all_in_play() if mon.card.stage == 2]
            if wally and stage2:
                target = max(stage2, key=lambda mon:(mon is p.active, -len(mon.energy)))
                battle.play_trainer(wally, target=target)
        self._complex_supporters_when_useful(battle, urgent=True)
        self._team_supporters_when_useful(battle, urgent_only=True)
        if battle.finished:
            battle.end_turn()
            return
        self._budding_expeditioner_when_useful(battle)
        self._leaf_retreat_when_useful(battle)
        # Turo recycles a badly damaged Future Pokémon (no points awarded).
        if not p.supporter_used:
            turo = next((c for c in p.playable_hand() if c.effect == 'professor_turo'), None)
            candidates = [mon for mon in p.bench if 'future' in mon.card.tags
                          and mon.damage >= max(30, mon.max_hp // 2)]
            if turo and candidates:
                target = max(candidates,key=lambda mon:(mon.damage / mon.max_hp, -len(mon.energy)))
                battle.play_trainer(turo, target=target)
        for card in list(p.playable_hand()):
            if (card.effect == 'research' and not p.supporter_used and len(p.hand) <= 5 and p.deck
                    and self._damage_supporter_ko(battle) is None and self._barry_attack(battle) is None
                    and not self._reserve_will_for_psychic_blaster(battle)
                    and self._lorelei_target_ko(battle) is None):
                battle.play_trainer(card)
                break
        for card in list(p.playable_hand()):
            if card.kind == 'pokemon' and card.stage == 0 and len(p.bench) < 3:
                battle.bench_basic(card, trigger_bench_ability=(card.ability == 'legendary_drive' and sum(len(x.energy) for x in p.all_in_play()) >= 2))
        self._bench_fossils_when_useful(battle)
        self._electric_generator_when_useful(battle)
        if battle.finished:
            battle.end_turn()
            return
        self._rainbow_when_useful(battle)
        if not p.energy_used and not (battle.turn == 0 and battle.first == i):
            target = self._psychic_blaster_energy_target(battle)
            if target is None:
                target = self._coordinate_action(battle, "energy", self.select_energy_target(p))
            if target is not None:
                battle.attach(target)
                if battle.finished:
                    battle.end_turn()
                    return

        self._diantha_when_useful(battle)
        self._rika_when_useful(battle)
        self._sada_when_useful(battle)
        self._recovery_supporters_when_useful(battle)
        # A damaged opponent on Bench can be pulled into the Active spot if it
        # improves attack utility. No switching solely because Cyrus is in hand.
        for card in list(p.playable_hand()):
            if card.effect == 'cyrus' and not p.supporter_used:
                target = self._choose_cyrus_target(battle)
                if target:
                    battle.play_trainer(card, target=target)
                    break
        for card in list(p.playable_hand()):
            if (card.effect == 'blues_provocation' and not p.supporter_used and foe.bench
                and any(mon.card.name in ('Venusaur','Charizard','Blastoise','Pidgeot') for mon in p.all_in_play())):
                target = min(foe.bench,key=lambda x:(x.max_hp-x.damage,x.card.points))
                if p.active and any(battle.can_pay_energy(p.active,a) and
                    self.attack_utility(p.active,target,p.bench,a) >
                    self.attack_utility(p.active,foe.active,p.bench,a) + 15 for a in p.active.available_attacks):
                    battle.play_trainer(card,target=target)
                    break
        for card in list(p.playable_hand()):
            if card.effect == 'sabrina' and not p.supporter_used and foe.bench and foe.active:
                if len(foe.active.energy)>=2 and max(len(x.energy) for x in foe.bench)<len(foe.active.energy):
                    battle.play_trainer(card)
                    break
        for card in list(p.playable_hand()):
            if card.effect == 'sightseer' and not p.supporter_used and any(
                    candidate.kind == 'pokemon' and candidate.stage == 1 for candidate in p.deck):
                battle.play_trainer(card)
                break
        for card in list(p.playable_hand()):
            if (card.effect == 'serena_mega_search' and not p.supporter_used
                    and any(candidate.is_mega_ex for candidate in p.deck)):
                battle.play_trainer(card)
                break
        for card in list(p.playable_hand()):
            if card.effect == 'serenas_choice' and not p.supporter_used and p.deck:
                battle.play_trainer(card)
                break
        for card in list(p.playable_hand()):
            if card.effect in ('lisia','clemont','may') and not p.supporter_used and p.deck:
                match = {'lisia': lambda x: x.kind=='pokemon' and x.stage==0 and x.hp<=50,
                         'clemont': lambda x: x.name in ('Magneton','Heliolisk',"Clemont's Backpack"),
                         'may': lambda x: x.kind=='pokemon'}[card.effect]
                if any(match(x) for x in p.deck):
                    battle.play_trainer(card)
                    break
        for card in list(p.playable_hand()):
            if card.effect == 'copycat' and not p.supporter_used and p.deck:
                if len(foe.hand) >= len(p.hand) + 2:
                    battle.play_trainer(card)
                    break
        self._grass_healing_when_useful(battle)
        self._erika_when_useful(battle)
        for card in list(p.playable_hand()):
            if card.effect == 'lillie' and not p.supporter_used:
                targets = [m for m in p.all_in_play() if m.card.stage == 2 and m.damage >= 30]
                if targets:
                    battle.play_trainer(card, target=max(targets, key=lambda m: (m is p.active, min(60, m.damage))))
                    break
        for card in list(p.playable_hand()):
            if card.effect == 'center_lady' and not p.supporter_used:
                targets = [x for x in p.all_in_play() if x.damage >= 30 or x.has_special_condition]
                if targets:
                    target = max(targets, key=lambda x: (x.damage, x is p.active))
                    battle.play_trainer(card, target=target)
                    break
        for card in list(p.playable_hand()):
            if card.effect == 'mars' and not p.supporter_used and len(foe.hand) > max(0, 3 - foe.points):
                battle.play_trainer(card)
                break
        for card in list(p.playable_hand()):
            if card.effect == 'lucky_ice_pop' and not p.item_locked and p.active and p.active.damage >= 20:
                battle.play_trainer(card)
                break

        self._elegant_cape_when_useful(battle)

        # Avoid retreating unless the new Active can do something stronger.
        self._rising_road_when_useful(battle)
        self._shifting_stream_when_useful(battle)
        self._full_heal_when_useful(battle)
        self._malasada_when_useful(battle)
        self._budding_expeditioner_when_useful(battle)
        self._skyla_when_useful(battle)
        self._leaf_retreat_when_useful(battle)
        proposed = self._retreat_option(battle)
        destination = self._coordinate_action(battle, "retreat", proposed)
        if destination:
            battle.retreat(destination)
        elif proposed is None and any(c.effect == 'x_speed' for c in p.playable_hand()) and not p.item_locked and p.active and p.bench:
            # Use X Speed only when it enables a desirable retreat.
            old_discount = p.retreat_discount
            p.retreat_discount += 1
            candidate = self._retreat_option(battle)
            p.retreat_discount = old_discount
            if candidate:
                x_speed = next(c for c in p.playable_hand() if c.effect == 'x_speed')
                battle.play_trainer(x_speed)
                battle.retreat(candidate)

        self._metal_barrier_when_useful(battle)
        # A newly promoted Water Active can receive energy from Vaporeon
        # after the retreat. Repeatable transfers stop once an attack is payable.
        self._water_transfer_when_useful(battle)
        if not p.item_locked:
            for bag in [c for c in list(p.playable_hand()) if c.effect=='eevee_bag']:
                line=[mon for mon in p.all_in_play() if mon.card.evolves_from.casefold()=='eevee']
                if sum(min(20,mon.damage) for mon in line)>=20:
                    battle.play_trainer(bag,option='heal')
                elif (p.active in line and p.active.can_attack and
                        any(battle.can_pay_energy(p.active,a) for a in p.active.available_attacks)):
                    battle.play_trainer(bag,option='boost')

        self._dragon_supporters_when_useful(battle)
        self._dragon_blessing_when_useful(battle)
        for tool in [c for c in list(p.playable_hand()) if c.effect == 'memory_light']:
            target = next((m for m in p.all_in_play() if m.pre_evolutions and not m.tool), None)
            if target:
                battle.try_equip(tool, target)
        self._korrina_when_useful(battle)
        self._elemental_switch_when_useful(battle)
        self._genome_converter_when_useful(battle)
        self._dawn_when_useful(battle)
        self._guzma_when_useful(battle)
        if battle.finished:
            battle.end_turn()
            return
        self._poke_mart_guy_when_useful(battle)
        self._max_repel_when_useful(battle)
        self._pokemon_flute_when_useful(battle)
        self._rocket_boss_when_useful(battle)
        self._hand_items_when_useful(battle)
        self._red_card_when_useful(battle)
        self._silver_when_useful(battle)
        self._dark_chase_when_useful(battle)
        self._team_supporters_when_useful(battle)
        self._complex_supporters_when_useful(battle)
        if battle.finished:
            battle.end_turn()
            return
        if battle.finished:
            battle.end_turn()
            return
        self._disruption_when_useful(battle)
        self._kids_room_when_useful(battle)
        self._energy_plunder_when_useful(battle)
        self._watch_over_when_useful(battle)
        self._clemonts_backpack_when_useful(battle)
        self._full_heal_when_useful(battle)
        self._potion_when_useful(battle)
        self._super_potion_when_useful(battle)
        self._defensive_trainers_when_useful(battle)
        self._draw_refresh_when_useful(battle)
        self._draw_stadium_when_useful(battle)
        self._discard_fossil_when_useful(battle)
        self._attach_attack_tools_when_useful(battle)
        if p.active and p.active.can_attack:
            viable = [a for a in battle.available_attacks(p.active, p.all_in_play())
                      if battle.can_pay_energy(p.active, a, foe.active, attack_supporter=p.active_damage_supporter)
                      and battle.has_attack_resources(p,a)
                      and (a.effect != 'hexing_flight' or p.active.entered_active_at == battle.turn)]
            barry = self._barry_attack(battle)
            if barry and self._damage_supporter_ko(battle, viable) is None:
                attack, supporter = barry
                battle.play_trainer(supporter)
                self._execute_selected(battle, attack)
                return
            if viable:
                self._execute_attack(battle, viable)
                return
        if not self._broken_bellow_before_pass(battle):
            battle.end_turn()

    def _execute_attack(self, battle: Battle, viable: list[Attack]):
        if self._execute_lorelei_target_ko(battle, viable):
            return
        selected = self._choose_attack(battle, viable)
        boosted = self._damage_supporter_ko(battle, viable, allow_tempo=True)
        if boosted:
            selected, supporter = boosted
            battle.play_trainer(supporter)
        self._execute_selected(battle, selected)

    def _execute_lorelei_target_ko(self, battle: Battle, viable: list[Attack]) -> bool:
        action = self._lorelei_target_ko(battle, viable)
        if action is None:
            return False
        attack, supporter, target = action
        battle.play_trainer(supporter)
        battle.attack(attack, target=target)
        return True

    def _execute_selected(self, battle: Battle, selected: Attack):
        self._iris_drayden_when_useful(battle, selected)
        self._will_when_useful(battle, selected)
        sacrifice = self._chase_order_sacrifice(battle, selected)
        if sacrifice is None:
            battle.attack(selected)
        else:
            battle.attack(selected, sacrifice=sacrifice)

    def _choose_attack(self, battle: Battle, viable: list[Attack]) -> Attack:
        player = battle.players[battle.current]
        opponent = battle.players[1 - battle.current]
        return max(viable, key=lambda a: self.attack_utility(
            player.active, opponent.active, player.bench, a))

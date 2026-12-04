"""Explainable event counters for the audited 0.9 technical simulator.

Only aggregate actual, logged actions. A line without a matching event is never
silently interpreted as a move; the log protocol may be expanded in future.
"""
from __future__ import annotations
from collections import Counter
import re

ATTACK = re.compile(r'^P([01]) (.+?) uses (.+?), (\d+) damage')
DIVING = re.compile(r'^P([01]) (.+?) Diving Icicles: discards')
TRAINER = re.compile(r'^P([01]) plays (.+)$')
ENERGY = re.compile(r'^P([01]) ([^:]+): \+1 (grass|fire|water|lightning|psychic|fighting|darkness|metal|colorless) to ')
DARKNESS_EFFECT = re.compile(r'^P([01]) (Dawn|Cursed Jewel|Villainous Delivery):')
DARKNESS_COUNTERS = {'Dawn': 'dawn_transfers', 'Cursed Jewel': 'cursed_jewel_triggers',
                     'Villainous Delivery': 'villainous_delivery_retreats'}
LIGHTNING_EFFECT = re.compile(r'^P([01]) (Light Ball|High-Voltage Cannon|Voltaic Bullet|Thundertail):')
LIGHTNING_COUNTERS = {'Light Ball': 'light_ball_boosts', 'High-Voltage Cannon': 'high_voltage_bonuses',
                      'Voltaic Bullet': 'voltaic_bench_hits', 'Thundertail': 'thundertail_discards'}
CONTROL_EFFECT = re.compile(r'^P([01]) (Dark Chase|Find a Friend|Leap Over|Clean Hit):')
CONTROL_COUNTERS = {'Dark Chase': 'dark_chase_switches', 'Find a Friend': 'find_a_friend_searches',
                    'Leap Over': 'leap_over_bench_hits', 'Clean Hit': 'clean_hit_bonuses'}
TURN = re.compile(r'^Turn \d+, P([01])$')
EVOLUTION = re.compile(r'^P([01]) (?:evolves |Rare Candy:)')
KO = re.compile(r'^P[01] (?:Active|Bench|bench)?\s?KO .+; P([01]) score (\d+)$')


def count_logged_actions(events: list[str]) -> dict[int, dict]:
    stats = {0: Counter(), 1: Counter()}
    attacks = {0: Counter(), 1: Counter()}
    trainers = {0: Counter(), 1: Counter()}
    attacks_by_pokemon={0:Counter(),1:Counter()}
    damage_by_pokemon={0:Counter(),1:Counter()}
    damage_by_attack={0:Counter(),1:Counter()}
    last_turn_owner = None
    last_turn_attacked = False
    last_score = {0:0,1:0}

    def finish_turn():
        if last_turn_owner is not None and not last_turn_attacked:
            stats[last_turn_owner]['turns_without_attack'] += 1

    for event in events:
        finish = re.match(r'^P([01]) IA tática: ', event)
        if finish:
            side = int(finish.group(1))
            stats[side]['tactical_verified_finishes' if 'vitória imediata' in event else 'tactical_point_trade_overrides'] += 1
            continue
        observed = {
            'Watch Over':'watch_over_heals',
            'Leftovers':'leftovers_heals',
            'Protective Poncho':'protective_poncho_preventions',
            'Steel Apron':'steel_apron_condition_protections',
            'Disguise':'disguise_activations',
            'Lum Berry':'lum_berry_cures',
            'Clear Veil':'clear_veil_preventions',
            'Lucky Mittens':'lucky_mittens_resolutions',
            'Penny':'penny_resolutions',
            'Looker':'looker_reveals',
            'Hiker':'hiker_reorders',
            'Morty':'morty_reorders',
            'Elesa':'elesa_tool_returns',
            "Team Rocket's Thieving Machine":'thieving_machine_steals',
            'Poison Barb':'poison_barb_poisonings',
            'Rescue Scarf':'rescue_scarf_resolutions',
            'Big Air Balloon':'big_air_balloon_retreats',
            'Sitrus Berry':'sitrus_berry_heals',
            'Big Malasada':'big_malasada_resolutions',
            'Super Potion':'super_potion_heals',
            'Soothing Lullaby':'soothing_lullaby_sleeps',
            'Soothing Lullaby check':'soothing_lullaby_checks',
            'Supernatural Feather':'supernatural_feather_resolutions',
            'Immunity':'immunity_condition_protections',
            'Dede-Circuit':'dede_circuit_resolutions',
            'Shredding Claw':'shredding_claw_resolutions',
            'Cosmic Tackle':'cosmic_tackle_ability_bonuses',
        }
        detail = re.match(r'^P([01]) ([^:]+): ', event)
        if detail and detail.group(2) in observed:
            stats[int(detail.group(1))][observed[detail.group(2)]] += 1
            continue
        match = TURN.match(event)
        if match:
            finish_turn()
            last_turn_owner = int(match.group(1))
            last_turn_attacked = False
            stats[last_turn_owner]['turns'] += 1
            continue
        match = ATTACK.match(event)
        if match:
            side, pokemon, name, damage = match.groups()
            side = int(side)
            stats[side]['attacks'] += 1
            attacks[side][name] += 1
            attacks_by_pokemon[side][pokemon] += 1
            # This is the logged attack amount, not net effective damage: KO
            # overkill, Bench effects and damage prevention are not inferred.
            damage_by_pokemon[side][pokemon] += int(damage)
            damage_by_attack[side][name] += int(damage)
            last_turn_attacked = True
            continue
        match = DIVING.match(event)
        if match:
            side,pokemon=int(match.group(1)),match.group(2)
            stats[side]['attacks'] += 1
            attacks[side]['Diving Icicles'] += 1
            attacks_by_pokemon[side][pokemon] += 1
            # Attack damage is targeted and may be prevented; do not infer
            # actual effective damage from this discarding log.
            last_turn_attacked=True
            continue
        match = TRAINER.match(event)
        if match:
            side = int(match.group(1))
            stats[side]['trainers'] += 1
            trainers[side][match.group(2)] += 1
            continue
        match = ENERGY.match(event)
        if match:
            side, source, _energy = match.groups()
            stats[int(side)]['energy_attached'] += 1
            if source == 'manual energy':
                stats[int(side)]['manual_energy'] += 1
            else:
                stats[int(side)]['effect_energy'] += 1
                if source in ('Toasty Toss', 'Thunderclap Flash'):
                    stats[int(side)][{'Toasty Toss': 'toasty_toss_attachments',
                                      'Thunderclap Flash': 'thunderclap_flash_attachments'}[source]] += 1
                if source == 'Fantasia Force':
                    stats[int(side)]['fantasia_force_attachments'] += 1
                if source == 'Rika':
                    stats[int(side)]['rika_fighting_attached'] += 1
                if source == 'Amass' and _energy in ('metal', 'fighting'):
                    stats[int(side)][f'amass_{_energy}_attached'] += 1
                if source in ('Electrocreation', 'Charge'):
                    key = 'electrocreation_attachments' if source == 'Electrocreation' else 'charge_attachments'
                    stats[int(side)][key] += 1
            continue
        match = EVOLUTION.match(event)
        if match:
            side = int(match.group(1))
            stats[side]['evolutions'] += 1
            if 'Rare Candy:' in event:
                stats[side]['rare_candy'] += 1
            continue
        # New Water-batch effects are counted only when their *observed log*
        # exists. Transfers are NOT Zone attachments and Checkup is NOT attack.
        if event.startswith('Pokémon Checkup: Poison -> P'):
            victim = int(event.split('-> P', 1)[1][0])
            stats[1-victim]['poison_ticks'] += 1
            continue
        if event.startswith('Pokémon Checkup: Burn -> P'):
            victim = int(event.split('-> P', 1)[1][0])
            stats[1-victim]['burn_ticks'] += 1
            continue
        if event.startswith(('P0 Mega Burning:', 'P1 Mega Burning:', 'P0 Sunny Scorching:', 'P1 Sunny Scorching:')):
            if event.endswith(' now Burned'):
                stats[int(event[1])]['burn_applications'] += 1
            elif event.endswith(' discards 1 Fire Energy'):
                stats[int(event[1])]['mega_burning_discards'] += 1
            continue
        if event.startswith(('P0 Tongue Whip:', 'P1 Tongue Whip:')):
            stats[int(event[1])]['tongue_whip_hits'] += 1
            continue
        if event.startswith(('P0 Flame Patch:', 'P1 Flame Patch:')):
            stats[int(event[1])]['flame_patch_recoveries'] += 1
            continue
        if event.startswith(('P0 Sudden Duplication:', 'P1 Sudden Duplication:')):
            stats[int(event[1])]['sudden_duplication_benches'] += 1
            continue
        if event.startswith(('P0 Shifting Stream:', 'P1 Shifting Stream:')):
            stats[int(event[1])]['shifting_stream_switches'] += 1
            continue
        if event.startswith(('P0 Splash of Darkness:', 'P1 Splash of Darkness:')):
            stats[int(event[1])]['splash_retreat_locks'] += 1
            continue
        if event.startswith(('P0 Soothing Shore:', 'P1 Soothing Shore:')):
            counts = stats[int(event[1])]
            counts['soothing_shore_heals'] += 1
            counts['soothing_shore_healed_hp'] += int(event.split(' heals ', 1)[1].split(' ', 1)[0])
            continue
        if event.startswith(('P0 Rising Road:', 'P1 Rising Road:', 'P0 Teleport:', 'P1 Teleport:')):
            key = 'rising_road_switches' if 'Rising Road:' in event else 'teleport_switches'
            stats[int(event[1])][key] += 1
            continue
        if event.startswith(('P0 Dig Up:', 'P1 Dig Up:')):
            stats[int(event[1])]['dig_up_tools_retrieved'] += int(event.split(' retrieves ',1)[1].split(' ',1)[0])
            continue
        if event.startswith(('P0 Metal Scrum:', 'P1 Metal Scrum:', 'P0 Metal Core Barrier:', 'P1 Metal Core Barrier:')):
            key = 'metal_scrum' if 'Metal Scrum:' in event else 'metal_core_barrier'
            if ' prevents ' in event:
                stats[int(event[1])][key + '_damage_prevented'] += int(event.split(' prevents ',1)[1].split(' ',1)[0])
            else:
                stats[int(event[1])][key + '_expirations'] += 1
            continue
        if event.startswith(('P0 Koraidon ex — Legendary Drive:', 'P1 Koraidon ex — Legendary Drive:')):
            counts = stats[int(event[1])]
            counts['koraidon_legendary_drive_switches'] += 1
            counts['koraidon_legendary_drive_energy_moved'] += int(event.rsplit(' transfers ', 1)[1].split(' ', 1)[0])
            continue
        if event.startswith(('P0 World Wrecker:', 'P1 World Wrecker:')):
            stats[int(event[1])]['world_wrecker_discards'] += int(event.split(' discards ', 1)[1].split(' ', 1)[0])
            continue
        if event.startswith(('P0 Earthquake:', 'P1 Earthquake:')):
            amount = int(event.split(': ', 1)[1].split(' ', 1)[0])
            counts = stats[int(event[1])]
            counts['earthquake_own_bench_damage'] += amount
            counts['earthquake_own_bench_hits'] += int(amount > 0)
            continue
        if event.startswith(('P0 Continuous Steps:', 'P1 Continuous Steps:')):
            counts = stats[int(event[1])]
            heads = int(event.split(': ', 1)[1].split(' ', 1)[0])
            counts['continuous_steps_heads'] += heads
            counts['continuous_steps_coins'] += heads + 1
            continue
        if event.startswith(('P0 Rabbit Jumping:', 'P1 Rabbit Jumping:')):
            side = int(event[1])
            _, rolls = event.split(': ', 1)
            heads, tosses = rolls.split(' heads out of ', 1)
            stats[side]['rabbit_jumping_heads'] += int(heads)
            stats[side]['rabbit_jumping_coins'] += int(tosses)
            stats[side]['rabbit_jumping_bonus_coins'] += int(tosses) - 2
            continue
        if event.startswith(('P0 Serena: searches ', 'P1 Serena: searches ')):
            stats[int(event[1])]['serena_mega_searches'] += 1
            continue
        if event.startswith(('P0 Dual Impact: +40 with ', 'P1 Dual Impact: +40 with ')):
            stats[int(event[1])]['dual_impact_stadium_boosts'] += 1
            continue
        if event.startswith(('P0 Traveling Merchant:', 'P1 Traveling Merchant:')):
            stats[int(event[1])]['traveling_merchant_tools_drawn'] += int(event.split(' takes ', 1)[1].split(' ', 1)[0])
            continue
        if event.startswith(('P0 Iono:', 'P1 Iono:')):
            counts = stats[int(event[1])]
            count = event.split(' redraws ')
            counts['iono_own_cards_redrawn'] += int(count[1].split(';', 1)[0])
            counts['iono_foe_cards_redrawn'] += int(count[2])
            continue
        if event.startswith(('P0 Sightseer:', 'P1 Sightseer:')):
            stats[int(event[1])]['sightseer_stage1_drawn'] += int(event.split(' takes ',1)[1].split(' ',1)[0])
            continue
        if event.startswith(('P0 Quick Growth:', 'P1 Quick Growth:', 'P0 Quick-Grow Extract:', 'P1 Quick-Grow Extract:')):
            key = 'quick_grow_extract_evolutions' if 'Quick-Grow Extract:' in event else 'quick_growth_evolutions'
            stats[int(event[1])][key] += 1
            stats[int(event[1])]['evolutions'] += 1
            continue
        if event.startswith(('P0 Sunny Wind:', 'P1 Sunny Wind:', 'P0 Erika:', 'P1 Erika:')):
            key = 'sunny_wind_healed_hp' if 'Sunny Wind:' in event else 'erika_healed_hp'
            stats[int(event[1])][key] += int(event.split(' heals ',1)[1].split(' ',1)[0])
            continue
        if event.startswith(('P0 Honey Gather:', 'P1 Honey Gather:')):
            stats[int(event[1])]['honey_gather_created'] += 1
            continue
        if event.startswith(('P0 Time Recall:', 'P1 Time Recall:')):
            stats[int(event[1])]['time_recall_attacks'] += 1
            continue
        if event.startswith(('P0 Long-Neck Hammering:', 'P1 Long-Neck Hammering:')):
            stats[int(event[1])]['long_neck_bench_damage'] += int(event.split(': ',1)[1].split(' ',1)[0])
            continue
        if event.startswith(('P0 Sunny Heal:', 'P1 Sunny Heal:', 'P0 Sweet Honey:', 'P1 Sweet Honey:')):
            key = 'sunny_heal_hp' if 'Sunny Heal:' in event else 'sweet_honey_healed_hp'
            stats[int(event[1])][key] += int(event.split(' heals ',1)[1].split(' ',1)[0])
            continue
        if event.startswith(('P0 Critical Bloom:', 'P1 Critical Bloom:')):
            stats[int(event[1])]['critical_bloom_conditions'] += 1
            continue
        if event.startswith(('P0 Crushing Rampage:', 'P1 Crushing Rampage:')):
            stats[int(event[1])]['crushing_rampage_cards_discarded'] += int(event.split(' discards ',1)[1].split(' ',1)[0])
            continue
        if event.startswith(('P0 Lillie:', 'P1 Lillie:')):
            stats[int(event[1])]['lillie_healed_hp'] += int(event.split(' heals ',1)[1].split(' ',1)[0])
            continue
        if event.startswith(('P0 Heavy Helmet:', 'P1 Heavy Helmet:')):
            stats[int(event[1])]['heavy_helmet_damage_prevented'] += int(event.split(' prevents ',1)[1].split(' ',1)[0])
            continue
        meteor = re.match(r'^P([01]) (Draco Meteor|Draconic Meteor): (\d+) selection\(s\), (\d+) damage to P[01] (Active|Bench) ', event)
        if meteor:
            side, name, count, nominal, spot = meteor.groups()
            key = 'draco_meteor' if name == 'Draco Meteor' else 'draconic_meteor'
            stats[int(side)][key+'_selections'] += int(count)
            stats[int(side)][key+'_'+spot.lower()+'_damage'] += int(nominal)
            continue
        if ' — Carefree Steps: ' in event and event.startswith(('P0 ', 'P1 ')):
            counts = stats[int(event[1])]
            counts['carefree_steps_flips'] += 1
            if ': heads,' in event:
                counts['carefree_steps_preventions'] += 1
            continue
        if event.startswith(('P0 Will: guarantees heads', 'P1 Will: guarantees heads')):
            stats[int(event[1])]['will_heads_guaranteed'] += 1
            continue
        if event.startswith(('P0 Celestic Town Elder: recovers ', 'P1 Celestic Town Elder: recovers ')):
            stats[int(event[1])]['celestic_recovered_basics'] += 1
            continue
        if event.startswith(('P0 Rapid Smashers:', 'P1 Rapid Smashers:')) and event.endswith('now Confused'):
            stats[int(event[1])]['rapid_smashers_confusions'] += 1
            continue
        if event.startswith(('P0 Confusion: tails', 'P1 Confusion: tails')):
            stats[int(event[1])]['confusion_attacks_failed'] += 1
            continue
        if event.startswith(('P0 Terminating Tail:', 'P1 Terminating Tail:')):
            counts = stats[int(event[1])]
            counts['terminating_tail_discards'] += 1
            if event.endswith('now Poisoned'):
                counts['terminating_tail_poison_applications'] += 1
            continue
        if event.startswith(('P0 Chase Order: discards', 'P1 Chase Order: discards')):
            stats[int(event[1])]['chase_order_discards'] += 1
            continue
        if event.startswith(('P0 Clutch: ', 'P1 Clutch: ')) and event.endswith('cannot retreat next turn'):
            stats[int(event[1])]['clutch_locks'] += 1
            continue
        if event.startswith(('P0 Piercing Spin: ', 'P1 Piercing Spin: ')) and ' Bench ' in event:
            stats[int(event[1])]['piercing_spin_bench_hits'] += 1
            continue
        trainer_activity = (
            (' Fossil played: ', 'fossils_played'),
            (' Fossil discarded: ', 'fossils_discarded'),
            (' Genome Converter Y: moves ', 'genome_converter_y_moves'),
            (' Psychic Blaster: ', 'psychic_blaster_uses'),
            (' Lusamine: recovers ', 'lusamine_plays'),
            (' Volkner: recovers ', 'volkner_plays'),
            (' Lt. Surge: moves ', 'lt_surge_moves'),
            (' Wallace: ', 'wallace_evolutions'),
            (' Bounded Field: Weakness ×2', 'bounded_field_doubles'),
            (' Dark Pendant: P', 'dark_pendant_shuffles'),
            (' Mesagoza: finds ', 'mesagoza_searches'),
            (' Elemental Switch: moves ', 'elemental_switch_moves'),
            (' Electric Generator: heads', 'electric_generator_heads'),
            (' Electric Generator: tails', 'electric_generator_tails'),
            (' Red Card: P', 'red_card_uses'),
            (' Giovanni: +10 damage', 'giovanni_boosts'),
            (' Blaine: +30 damage', 'blaine_boosts'),
            (' Lorelei: +30 damage to opposing Active', 'lorelei_active_boosts'),
            (' Lorelei: +30 damage to opposing Bench', 'lorelei_bench_boosts'),
            (' Nemona: +80 damage', 'nemona_boosts'),
            (' Koga returns ', 'koga_returns'),
            (' Ilima returns ', 'ilima_returns'),
            (' Acerola: transfers ', 'acerola_transfers'),
            (' Cynthia: +50 damage', 'cynthia_boosts'),
            (' Hau: +30 damage', 'hau_boosts'),
            (' Barry: saves ', 'barry_discounts'),
            (' Red: +20 damage', 'red_supporter_boosts'),
        )
        event_kind = next((key for marker, key in trainer_activity
                           if event.startswith(('P0'+marker, 'P1'+marker))), None)
        if event_kind:
            stats[int(event[1])][event_kind] += 1
            continue
        if event.startswith(('P0 Fragrant Forest: puts ', 'P1 Fragrant Forest: puts ')):
            stats[int(event[1])]['fragrant_forest_searches'] += 1
            continue
        if event.startswith(('P0 Energized Leaves: +60', 'P1 Energized Leaves: +60')):
            stats[int(event[1])]['energized_leaves_bonuses'] += 1
            continue
        if event.startswith(('P0 Strange Singing:', 'P1 Strange Singing:')):
            stats[int(event[1])]['strange_singing_searches'] += 1
            continue
        if event.startswith(('P0 Flower Shield:', 'P1 Flower Shield:')):
            stats[int(event[1])]['flower_shield_actions'] += 1
            continue
        if event.startswith(('P0 Diantha:', 'P1 Diantha:')):
            counts = stats[int(event[1])]
            counts['diantha_healing'] += int(event.split(' heals ', 1)[1].split(' ', 1)[0])
            counts['diantha_psychic_discarded'] += int(event.split('; discards ', 1)[1].split(' ', 1)[0])
            continue
        if event.startswith(('P0 Confuse Ray:', 'P1 Confuse Ray:', 'P0 Psybeam:', 'P1 Psybeam:')):
            stats[int(event[1])]['confusion_applied'] += 1
            continue
        if event.startswith(('P0 Soothing Wind:', 'P1 Soothing Wind:')):
            stats[int(event[1])]['soothing_wind_actions'] += 1
            continue
        if event.startswith(('P0 Slicing Snipe:', 'P1 Slicing Snipe:', 'P0 Jump Blues:', 'P1 Jump Blues:')):
            counts = stats[int(event[1])]
            key = 'slicing_snipe' if 'Slicing Snipe:' in event else 'jump_blues'
            counts[key + '_bench_hits'] += 1
            counts[key + '_bench_damage'] += int(event.split(': ', 1)[1].split(' ', 1)[0])
            continue
        if event.startswith(('P0 Double Headbutt:', 'P1 Double Headbutt:')):
            heads = int(event.split(': ', 1)[1].split(' ', 1)[0])
            stats[int(event[1])][f'double_headbutt_{heads}_heads'] += 1
            continue
        if event.startswith(('P0 Thunder Shock:', 'P1 Thunder Shock:')) and event.endswith('now Paralyzed'):
            stats[int(event[1])]['thunder_shock_paralyses'] += 1
            continue
        if event.startswith(('P0 Electrispark:', 'P1 Electrispark:')):
            counts = stats[int(event[1])]
            counts['electrispark_bench_hits'] += 1
            counts['electrispark_bench_damage'] += int(event.split(': ', 1)[1].split(' ', 1)[0])
            continue
        if event.startswith(('P0 Lightning Accelerator:', 'P1 Lightning Accelerator:')):
            stats[int(event[1])]['lightning_accelerator_bonus'] += int(event.split(': +', 1)[1].split(' ', 1)[0])
            continue
        if event.startswith(("P0 Clemont's Backpack:", "P1 Clemont's Backpack:")):
            stats[int(event[1])]['clemonts_backpack_uses'] += 1
            continue
        fighting = re.match(r'^P([01]) (Fighting Coach|Fighting Fist|Fighting Pulse|Korrina|Arena of Antiquity): \+(\d+)', event)
        if fighting:
            side, effect_name, amount = fighting.groups()
            stats[int(side)][effect_name.lower().replace(' ', '_') + '_bonus_damage'] += int(amount)
            continue
        if event.startswith(('P0 Teary Attack:', 'P1 Teary Attack:')):
            stats[int(event[1])]['teary_debuffs' if event.endswith('next turn') else 'teary_damage_reductions'] += 1
            continue
        if event.startswith(('P0 Stretch Kick:', 'P1 Stretch Kick:')):
            stats[int(event[1])]['stretch_kick_bench_hits'] += 1
            continue
        if event.startswith(('P0 Signs of Evolution: 1', 'P1 Signs of Evolution: 1')):
            stats[int(event[1])]['signs_of_evolution_hits'] += 1
            continue
        if event.startswith(('P0 Rocky Helmet:', 'P1 Rocky Helmet:', 'P0 Reflexive Retaliation:', 'P1 Reflexive Retaliation:')):
            stats[int(event[1])]['rocky_helmet_hits' if 'Rocky Helmet' in event else 'reflexive_retaliation_hits'] += 1
            continue
        if event.startswith(('P0 Stiffen:', 'P1 Stiffen:')):
            stats[int(event[1])]['stiffen_uses'] += 1
            continue
        if event.startswith(('P0 Hiking Trail: draws ', 'P1 Hiking Trail: draws ')):
            stats[int(event[1])]['hiking_trail_draw_events'] += 1
            stats[int(event[1])]['hiking_trail_cards_drawn'] += int(event.split(' draws ', 1)[1].split(' ', 1)[0])
            continue
        if event.startswith(('P0 Twilight Poison:', 'P1 Twilight Poison:')):
            stats[int(event[1])]['twilight_poison_applications'] += 1
            continue
        if event.startswith(('P0 Astonish: heads, reveals', 'P1 Astonish: heads, reveals')):
            stats[int(event[1])]['astonish_shuffles'] += 1
            continue
        if event.startswith(('P0 Labyrinth of Shadows:', 'P1 Labyrinth of Shadows:')):
            stats[int(event[1])]['labyrinth_locks'] += 1
            continue
        match = CONTROL_EFFECT.match(event)
        if match:
            side, name = match.groups()
            stats[int(side)][CONTROL_COUNTERS[name]] += 1
            continue
        match = LIGHTNING_EFFECT.match(event)
        if match:
            side, name = match.groups()
            stats[int(side)][LIGHTNING_COUNTERS[name]] += 1
            continue
        match = DARKNESS_EFFECT.match(event)
        if match:
            side, name = match.groups()
            stats[int(side)][DARKNESS_COUNTERS[name]] += 1
            continue
        if event.startswith(('P0 Wash Out:', 'P1 Wash Out:')):
            stats[int(event[1])]['wash_out_transfers'] += 1
            continue
        if event.startswith(('P0 Eevee Bag heals ', 'P1 Eevee Bag heals ')):
            stats[int(event[1])]['eevee_bag_heal_actions'] += 1
            continue
        if event.startswith(('P0 Eevee Bag: ', 'P1 Eevee Bag: ')):
            stats[int(event[1])]['eevee_bag_boost_actions'] += 1
            continue
        if event.startswith(('P0 Order Pad:', 'P1 Order Pad:', 'P0 Arven:', 'P1 Arven:')):
            side = int(event[1])
            name = 'order_pad' if event[3:].startswith('Order Pad:') else 'arven'
            stats[side][name + '_uses'] += 1
            if '; found ' in event:
                kind = event.split('; found ', 1)[1].split()[0]
                stats[side][name + '_' + kind + '_found'] += 1
            continue
        if event.startswith(('P0 Pokémon Communication:', 'P1 Pokémon Communication:')):
            stats[int(event[1])]['pokemon_communication_uses'] += 1
            continue
        if event.startswith(('P0 Misty:', 'P1 Misty:')):
            stats[int(event[1])]['misty_uses'] += 1
            continue
        if event.startswith('Pokémon Checkup: P') and ' Snowy Terrain ->' in event:
            owner=int(event[len('Pokémon Checkup: P')])
            stats[owner]['snowy_terrain_triggers'] += 1
            continue
        if event.startswith('Greninja — Water Shuriken:'):
            target = re.search(r'to P([01])', event)
            if target:
                stats[1-int(target.group(1))]['water_shuriken'] += 1
            continue
        if 'Darkrai ex — Nightmare Aura:' in event:
            target = re.search(r'to P([01])', event)
            if target:
                stats[1-int(target.group(1))]['nightmare_aura'] += 1
            continue
        if event.startswith('Deceptive Needle:'):
            target = re.search(r'to P([01])', event)
            if target:
                stats[1-int(target.group(1))]['deceptive_needle'] += 1
            continue
        match = KO.match(event)
        if match:
            side, score = int(match.group(1)), int(match.group(2))
            stats[side]['knockouts'] += 1
            stats[side]['points_scored'] += max(0,score-last_score[side])
            last_score[side]=score
            continue
        if event.startswith(('P0 retreats into ', 'P1 retreats into ')):
            stats[int(event[1])]['retreats'] += 1
            continue
        if ' switches P' in event and event.startswith(('P0 ', 'P1 ')):
            stats[int(event[1])]['switch_effects'] += 1
            continue
    finish_turn()
    return {side: {
        'counts': dict(stats[side]),
        'attacks_by_name': dict(attacks[side]),
        'trainers_by_name': dict(trainers[side]),
        'attacks_by_pokemon': dict(attacks_by_pokemon[side]),
        'reported_damage_by_pokemon': dict(damage_by_pokemon[side]),
        'reported_damage_by_attack': dict(damage_by_attack[side]),
    } for side in (0, 1)}


def merge_telemetry(accumulator: dict, game_stats: dict[int, dict], reverse: bool) -> None:
    for named_side in ('left', 'right'):
        player = (1 if reverse else 0) if named_side == 'left' else (0 if reverse else 1)
        src = game_stats[player]
        for field in ('counts', 'attacks_by_name', 'trainers_by_name', 'attacks_by_pokemon', 'reported_damage_by_pokemon', 'reported_damage_by_attack'):
            accumulator[named_side][field].update(src[field])


def new_telemetry() -> dict:
    return {side:{k:Counter() for k in ('counts','attacks_by_name','trainers_by_name','attacks_by_pokemon','reported_damage_by_pokemon','reported_damage_by_attack')}
            for side in ('left','right')}


def serialize_telemetry(data: dict) -> dict:
    return {side:{field:dict(values) for field,values in parts.items()}
            for side,parts in data.items()}


def duration_distribution(rounds: list[dict]) -> dict[str, int]:
    bins = Counter()
    for r in rounds:
        n = r['half_turns']
        group = ('1–5' if n <= 5 else '6–10' if n <= 10 else
                 '11–15' if n <= 15 else '16–20' if n <= 20 else '21+')
        bins[group] += 1
    return {name: bins[name] for name in ('1–5','6–10','11–15','16–20','21+')}

"""Conservative paired continuation sampling. Only permute unseen draw piles
when both original rosters contain explicitly reviewed order-neutral effects.
Hands, public state, energy preview and deck multisets remain unchanged.
Never treat this as a posterior over the opponent's hand or full information set.
"""
from random import Random
from collections import Counter

SAFE_TRAINERS=frozenset(('','research','pokeball','copycat','irida','misty','cyrus','sabrina','center_lady','potion','giant_cape','elegant_cape','rare_candy','x_speed','leaf','giovanni','red_supporter','blue_defense','adaman_defense','jasmine_defense','cheren_defense','hala_defense','pokemon_communication','eevee_bag','fishing_net','fossil','rocky_helmet','poison_barb','big_air_balloon','lum_berry','lucky_mittens','volkner','lusamine','will','starting_plains','lucky_egg','iono','red_card','mars','lillie','erika','diantha','repel','max_repel','professor_turo','budding_expeditioner','flame_patch','wally','field_blower','eviolite','leaf_cape','leftovers','sitrus_berry','metal_core_barrier','steel_apron','heavy_helmet','protective_poncho','ancient_booster_capsule','small_balloon','inflatable_boat'))
SAFE_ABILITIES=frozenset(('','water_shuriken','wash_out','ice_maker','volt_charge','aqua_charge','electrocreation','honey_gather','sunny_heal','watch_over','dark_chase','shifting_stream','rising_road','roar_in_unison','dragon_blessing','reckless_shearing','broken_space_bellow','energy_plunder','strange_singing','legendary_drive','disguise','soothing_wind','powerful_friends'))
SAFE_ATTACKS=frozenset(('','heal_self_30','coin_bonus_30','discard_fire_1_burn','stadium_plus_40','burn_if_stadium','both_benches_times_20','snipe_all_bench_20','fire_extra_2_plus_60','discard_self_fire_2','discard_self_fire_1','recoil_50','discard_self_lightning_1','mirror_shot','lightning_each_plus_20','discard_all_self_energy','discard_2_lightning','snipe_10_bench','lightning_board_4_plus_70','poison_and_sleep','trainer_lock_next_turn','evolution_plus_80','basic_plus_50','sleep_active','bench_plus_30','snipe_20_bench','recoil_20','discard_opponent_supporter','item_lock_next_turn','discard_2_global_random','water_snipe_130_discard','ice_blade','frenzied_blade','merciless_strike','against_ex_plus_30','own_point_bonus_30','scar_charged_smash','sunny_wind','insatiable_striking','paralyze_coin','coin_paralyze','poison_active','heal_self_20','recoil_10'))

# Reviewed 0.9.23.1 blockers: these effects consume/draw/search/shuffle,
# damage, heal, modify energy or other public state; no retained top ordering.
# Pokedex/Rotom/Hiker/Morty/Mythical Slab/Penny and unknown effects remain blocked.
SAFE_TRAINERS |= frozenset(('clemont','clemonts_backpack','training_area','arena_of_antiquity','korrina','lucky_ice_pop','deceptive_needle','light_ball','serenas_choice','blues_provocation','may','rainbow_cave','wally_colorless','professor_sada','fragrant_forest'))
SAFE_ABILITIES |= frozenset(('fighting_coach','nightmare_aura','flame_aura','ignition','legendary_pulse','villainous_delivery','fur_coat'))
SAFE_ATTACKS |= frozenset(('snipe_all_bench_10','bench_only_30','extra_fighting_plus_50','teary_attack','mega_burst','scorching_interruption','tail_strike','both_active_energy_5','chase_order','three_coins_20_each'))

def blockers(b):
    bad=set()
    for p in b.players:
        for c in p.starting_roster:
            if c.effect not in SAFE_TRAINERS:bad.add('trainer:'+c.effect)
            if c.ability not in SAFE_ABILITIES:bad.add('ability:'+c.ability)
            for a in c.attacks:
                if a.effect not in SAFE_ATTACKS:bad.add('attack:'+a.effect)
    # Generated cards or external modifications are not covered by roster review.
    for p in b.players:
        if not Counter(p.deck)<=Counter(p.starting_roster):bad.add('deck_outside_roster')
    return sorted(bad)

def sample_future(b,seed,enabled):
    """Called only AFTER exact state/choice verification. Common random seeds
    for baseline and every intervention. Shuffling never consumes battle RNG.
    A skipped shuffle still provides a new future coin continuation.
    """
    bad=blockers(b) if enabled else []
    if enabled and not bad and not any(len(set(p.deck))>1 for p in b.players):bad=['insufficient_distinct_cards']
    if enabled and not bad:
        rng=Random(seed ^ 0x96C41)
        for p in b.players:rng.shuffle(p.deck)
        mode='draw_order'
    else:mode='rng_only'
    b.rng.seed(seed)
    return mode,bad

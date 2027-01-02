"""Full native continuation research contract; no app integration.

Input is an actual Python Battle between-turn checkpoint. Scope: decks with one to three ordered Zone resource types and ordered mixed attachments with ordinary evolutions and parameterized trainer and mobility effects, with explicitly supported abilities, Tools and Stadium effects,
and parameterized attack, Tool and passive families. A deterministic test pilot drives both backends, NOT the standard IA.
"""
import ast
import inspect
import textwrap
import ctypes
import struct
from array import array
import hashlib
import json
from collections import Counter
from dataclasses import fields
from random import Random
from operator import itemgetter,eq
from time import perf_counter
from battle_engine import Attack,Battle,Card,InPlay,Player,MAX_TURNS

KINDS=('grass','fire','water','lightning','psychic','fighting','darkness','metal','colorless')
IDS={v:i for i,v in enumerate(KINDS)}
# Card classification is separate from attachable energy. Metadata does not
# relax the existing whitelist of executable effects.
CARD_TYPES=(*KINDS,'dragon')
CARD_IDS={v:i for i,v in enumerate(CARD_TYPES)}
# These tags have no active consumers in the existing effect whitelist.
# Any new effect or tag remains rejected until separately validated.
INERT_TAGS=frozenset(('ancient','future','ultra_beasts','dual_type'))
def metadata_blockers(c):
    errors=set()
    if any(type(t) is not str or t not in INERT_TAGS for t in c.tags):errors.add('tags')
    if (c.element not in CARD_IDS or c.second_type and
            (c.second_type not in CARD_IDS or c.second_type==c.element) or
            ('dual_type' in c.tags and not c.second_type)):
        errors.add('second_type' if c.second_type or 'dual_type' in c.tags else 'card_type')
    return errors

VERSION=830
LEGACY_RESOURCE_WIDTH=8
MAX_RESOURCE_WIDTH=len(KINDS)
MAX_WORDS=2048
EFFECTS=('', 'coin_bonus_30','bench_plus_30','heal_self_30','draw_1','rabbit_jumping','slam_20_twice','two_coins_30_each','three_coins_20_each','psychic_blaster','tail_strike','stadium_plus_40')
# (base flips, per supporting ability, typed-energy index or -1, per-head damage or -1 printed, add/replace)
COIN_RULES={'coin_bonus_30':(1,0,-1,30,1),'rabbit_jumping':(2,3,-1,-1,0),'slam_20_twice':(2,0,-1,20,0),'two_coins_30_each':(2,0,-1,30,0),'three_coins_20_each':(3,0,-1,20,0),'psychic_blaster':(0,0,IDS['psychic'],-1,0),'tail_strike':(1,0,-1,20,1)}
# Shared direct modifiers; source indexes are protocol enums, not card branches.
DAMAGE_RULES={
 'opponent_energy_plus_30':(1,-1,30,0),'both_active_energy_5':(2,5,60,0),
 'opponent_ability_plus_40':(3,1,40,0),'basic_plus_50':(4,1,50,0),
 'evolution_plus_80':(5,1,80,0),'against_ex_plus_30':(6,1,30,0),
 'gold_breaker':(6,1,90,0),'own_point_bonus_30':(7,-1,30,0),
 'both_benches_times_20':(8,-1,20,1),'frenzied_blade':(8,-1,20,0),
 'feisty_flames':(9,1,70,0),'scar_charged_smash':(9,1,60,0),
 'merciless_strike':(10,1,50,0),'brave_buddies':(11,1,50,0),
 'extra_fighting_plus_50':(12,3,50,0),'power_press_fighting':(12,4,60,0),
 'fire_extra_2_plus_60':(13,4,60,0),'lightning_each_plus_20':(14,-1,20,0),
 'lightning_board_4_plus_70':(15,4,70,0),'psychic_board_plus_20':(16,-1,20,0),
 'enhanced_blade':(17,1,30,0),'own_tools_times_40':(18,-1,40,1),
}
# Discard mode: 0 none, 1 typed, 2 random units, 3 all. Typed cost is validated.
DISCARD_RULES={'discard_self_fire_1':(1,1,IDS['fire']),'discard_self_fire_2':(1,2,IDS['fire']),
 'discard_self_lightning_1':(1,1,IDS['lightning']),'discard_2_lightning':(1,2,IDS['lightning']),
 'discard_1_self_random':(2,1,-1),'discard_2_self_random':(2,2,-1),'discard_all_self_energy':(3,0,-1)}
# Post-hit nonlethal self-effects: healing, own draw, opposing draw.
AFTER_RULES={'sunny_wind':(20,0,0),'dual_draw':(0,1,1)}
RECOIL_RULES={'recoil_10':(10,0),'recoil_20':(20,0),'recoil_50':(50,0),'head_smash_recoil':(50,1)}
# Grant mode: 0 conditional Zone, 1 fixed typed grant, 2 requires matching Zone.
# amount, element, grant mode, top-of-deck discard count, until-tails damage.
ATTACH_ATTACKS={'zone_lightning_to_self':(1,IDS['lightning'],2,0,0),'amass_fighting_2':(2,IDS['fighting'],1,0,0),
 'amass_metal_1':(1,IDS['metal'],1,0,0),'growth_spurt':(1,IDS['grass'],1,0,0),'synthesis':(2,IDS['grass'],1,0,0),
 'training':(1,IDS['fighting'],0,0,0),'crushing_rampage':(0,-1,0,2,0),'world_wrecker':(0,-1,0,1,0),
 'shredding_claw':(0,-1,0,0,50)}
# Shared non-damaging search / shuffle attacks: immutable predicate code.
SEARCH_ATTACKS={'search_eevee_evolution':1,'search_rockruff_evolution':2,'find_friend_any':3,
 'call_family_basic':4,'search_colorless_1':5,'astonish_shuffle':6}
MOBILITY_ATTACKS={'teleport':1,'push_down':2,'volt_switch':3}
# Ranked bench allocations, locked before RNG: (slots/coins, typed grant).
BENCH_GRANTS={'secret_guidance':(3,IDS['psychic'])}
# Recovery threshold from the existing user's engine; zero = no temporary state.
SLEEP_RULES={'sleep_active':1,'soothing_lullaby':2}
EFFECTS=(*EFFECTS,*DAMAGE_RULES,*DISCARD_RULES,*AFTER_RULES,*RECOIL_RULES,*ATTACH_ATTACKS,*SEARCH_ATTACKS,*MOBILITY_ATTACKS,*BENCH_GRANTS,*SLEEP_RULES)
# Random indexed deck search masks are reused by attack and trainer families.
SEARCH_TRAINERS={'gladion':32,'cabbie_stadium_search':64,'juliana_stage2_search':128}
def search_mask(c):
    pokemon=c.kind=='pokemon'
    return (int(pokemon and c.evolves_from.casefold()=='eevee')|
            int(pokemon and c.evolves_from.casefold()=='rockruff')<<1|
            int(pokemon)<<2|int(pokemon and c.stage==0)<<3|
            int(pokemon and c.has_type('colorless'))<<4|int(Battle.gladion_matches(c))<<5|
            int(Battle.targeted_search_matches('cabbie_stadium_search',c))<<6|
            int(Battle.targeted_search_matches('juliana_stage2_search',c))<<7)

PASSIVE={'':0,'jumping_coach':1,'reflexive_retaliation':2,'fur_coat':3,'safeguard_ex':4,'legendary_pulse':5,'body_trap':6,
 'volt_charge':7,'aqua_charge':8,'electrocreation':9,'ice_maker':10,'roar_in_unison':11,'watch_over':12,
 'sunny_heal':13,'mach_draw':14,'ignition':15,'thunderclap_flash':16,'energy_plunder':17,'wash_out':18,
 'immunity':19,'metal_scrum':20,'flame_aura':21,'nightmare_aura':22}
# Shared activated profiles: energy type (-1 any), self=1 or active=2, amount, recoil, heal, draw.
ABILITY_RULES={'volt_charge':(3,1,1,0,0,0),'aqua_charge':(2,1,1,0,0,0),'electrocreation':(3,2,1,0,0,0),
 'ice_maker':(2,2,1,0,0,0),'roar_in_unison':(6,1,2,30,0,0),'watch_over':(-1,0,0,0,20,0),
 'sunny_heal':(-1,0,0,0,30,0),'mach_draw':(-1,0,0,0,0,1)}

TRAINERS={('supporter','research'):1,('item','potion'):2,('item','pokeball'):3,('supporter','serenas_choice'):4,('supporter','copycat'):5,('item','x_speed'):6,('item','red_card'):7,('item','super_potion'):8,('supporter','sabrina'):9,('supporter','cyrus'):10,('item','repel'):11,('item','max_repel'):12,('supporter','leaf'):13,('stadium','abandoned_station'):14,('stadium','arcade'):15,('stadium','hiking_trail'):16,('stadium','soothing_shore'):17,('stadium','training_area'):18,('stadium','peculiar_plaza'):19,('item','sweet_honey'):20,('item','lucky_ice_pop'):21,('item','big_malasada'):22,('item','full_heal'):23,('supporter','center_lady'):24,('supporter','erika'):25,('supporter','lillie'):26,('supporter','irida'):27,('supporter','poke_mart_guy'):28,('supporter','rising_star'):29}
# Tool profiles share HP, defense, retreat, retaliation, expiration and KO hooks.
# hp, hp-stage, hp-type, reduction, reduction-stage, reduction-type, minimum retreat,
# retreat discount, retreat-stage, retreat-type, reaction damage, minimum hit, lifecycle, KO hook.
def tool_rule(hp=0,hs=-1,ht=-1,defense=0,ds=-1,dt=-1,dr=0,retreat=0,rs=-1,rt=-1,reaction=0,hit=1,end=0,ko=0):
    return (hp,hs,ht,defense,ds,dt,dr,retreat,rs,rt,reaction,hit,end,ko)
TOOL_RULES={
 'eviolite':tool_rule(defense=20,ds=0),'giant_cape':tool_rule(hp=20),
 'elegant_cape':tool_rule(hp=30,hs=1),'leaf_cape':tool_rule(hp=30,ht=IDS['grass']),
 'small_balloon':tool_rule(retreat=1,rs=0),'inflatable_boat':tool_rule(retreat=1,rt=IDS['water']),
 'big_air_balloon':tool_rule(retreat=10,rs=2),'heavy_helmet':tool_rule(defense=20,dr=3),
 'steel_apron':tool_rule(defense=10,dt=IDS['metal']),'metal_core_barrier':tool_rule(defense=50,dt=IDS['metal'],end=2),
 'leftovers':tool_rule(end=1),'sitrus_berry':tool_rule(end=3),
 'rocky_helmet':tool_rule(reaction=20),'giant_bomb':tool_rule(reaction=80,hit=120,end=4),
 'lucky_egg':tool_rule(ko=1),'rescue_scarf':tool_rule(ko=2),'lucky_mittens':tool_rule(ko=3),
 'light_ball':tool_rule(),
}
TRAINERS.update({('tool',effect):30+i for i,effect in enumerate(TOOL_RULES)})
TRAINERS.update({('supporter','gladion'):48,('supporter','cabbie_stadium_search'):49,
 ('supporter','juliana_stage2_search'):50,('item','hand_scope'):51,('item','pokedex'):52,
 ('item','rotom_dex'):53,('item','mythical_slab'):54,('item','fishing_net'):55,
 ('supporter','blues_provocation'):56,('supporter','skyla'):57,('supporter','lyra'):58,('supporter','lana'):59,('item','pokemon_flute'):60,('tool','clear_veil'):61})
TOOL_RULES['clear_veil']=tool_rule()
# (draw flips, hand cap, draw count or zero=fill, end floor, water heal, psychic retreat, stage1 damage)
STADIUM_RULES={'abandoned_station':(1,10,1,0,0,0,0),'arcade':(3,7,0,0,0,0,0),'hiking_trail':(0,0,0,3,0,0,0),'soothing_shore':(0,0,0,0,20,0,0),'training_area':(0,0,0,0,0,0,10),'peculiar_plaza':(0,0,0,0,0,2,0)}
# heal amount, mode (0 fixed, 1 heads until tails, 2 return on heads), required element, stage, group
HEAL_RULES={'sweet_honey':(20,1,-1,-1,0),'lucky_ice_pop':(20,2,-1,-1,0),
 'big_malasada':(10,0,-1,-1,0),'center_lady':(30,0,-1,-1,0),
 'erika':(50,0,IDS['grass'],-1,0),'lillie':(60,0,-1,2,0),'irida':(40,0,IDS['water'],-1,1)}
DRAW_STADIUMS={e:1<<TRAINERS[('stadium',e)] for e,r in STADIUM_RULES.items() if r[0]}
# Shared mobility parameters: required opposing stage (-1 any, -2 no switch),
# damaged-only target, retreat discount. No card-specific transition implementation.
BLUE_NAMES=('Venusaur','Charizard','Blastoise','Pidgeot')
MOBILITY={'sabrina':(-1,0,0),'cyrus':(-1,1,0),'repel':(0,0,0),'max_repel':(2,0,0),'x_speed':(-2,0,1),'leaf':(-2,0,2)}

# Compile only narrowly recognized, already supplied reference operations.
# Names, typed amounts, and membership predicates are read from the existing
# Python source; Rust receives only numeric descriptors. Other shapes remain
# unsupported rather than approximating them.
def _source_tree(fn):
    return ast.parse(textwrap.dedent(inspect.getsource(fn)))

def _effect_branch(node,owner):
    if not isinstance(node,ast.If):return None
    test=node.test
    if (isinstance(test,ast.Compare) and ast.unparse(test.left)==owner+'.effect'
            and len(test.ops)==1 and isinstance(test.ops[0],ast.Eq)
            and isinstance(test.comparators[0],ast.Constant) and type(test.comparators[0].value) is str):
        return test.comparators[0].value
    return None

def compile_reference_operations():
    grants={};deltas={}
    for node in ast.walk(_source_tree(Battle._play_trainer_effect)):
        effect=_effect_branch(node,'card')
        if not effect or len(node.body)!=5:continue
        first,default,reject,remove,loop=node.body
        if not (isinstance(first,ast.Assign) and len(first.targets)==1 and ast.unparse(first.targets[0])=='candidates'
                and isinstance(first.value,ast.Call) and isinstance(first.value.func,ast.Attribute)
                and ast.unparse(first.value.func.value)=='self' and [ast.unparse(a) for a in first.value.args]==['p']
                and not first.value.keywords):continue
        if ast.unparse(default)!="if target is None:\n    target = candidates[0] if candidates else None":continue
        if not (isinstance(reject,ast.If) and ast.unparse(reject.test)=='not any((target is mon for mon in candidates))'
                and len(reject.body)==1 and isinstance(reject.body[0],ast.Raise) and not reject.orelse):continue
        if ast.unparse(remove)!='p.hand.remove(card)':continue
        if not (isinstance(loop,ast.For) and ast.unparse(loop.iter).startswith('range(') and
                isinstance(loop.iter,ast.Call) and len(loop.iter.args)==1 and not loop.iter.keywords
                and isinstance(loop.iter.args[0],ast.Constant) and type(loop.iter.args[0].value) is int
                and 1<=loop.iter.args[0].value<=8 and len(loop.body)==1 and not loop.orelse):continue
        expr=loop.body[0]
        if not isinstance(expr,ast.Expr) or not isinstance(expr.value,ast.Call):continue
        call=expr.value
        if ast.unparse(call.func)!='self._zone_attach' or len(call.args)!=4 or call.keywords:continue
        if [ast.unparse(a) for a in call.args[:2]]!=['i','target']:continue
        if not all(isinstance(a,ast.Constant) and type(a.value) is str for a in call.args[2:]):continue
        resource=call.args[2].value
        # Existing grant path must be nonterminal for supported profiles.
        if resource not in KINDS[:8] or resource in ('fire','darkness'):continue
        predicate=getattr(Battle,first.value.func.attr)
        body=_source_tree(predicate).body[0].body
        if len(body)!=1 or not isinstance(body[0],ast.Return) or not isinstance(body[0].value,ast.ListComp):continue
        comp=body[0].value
        if len(comp.generators)!=1 or ast.unparse(comp.elt)!='mon':continue
        gen=comp.generators[0]
        if ast.unparse(gen.target)!='mon' or ast.unparse(gen.iter)!='player.all_in_play()' or len(gen.ifs)!=1:continue
        pred=gen.ifs[0]
        if not (isinstance(pred,ast.Compare) and ast.unparse(pred.left)=='mon.card.name'
                and len(pred.ops)==1 and isinstance(pred.ops[0],ast.In) and isinstance(pred.comparators[0],ast.Tuple)
                and all(isinstance(x,ast.Constant) and type(x.value) is str for x in pred.comparators[0].elts)):continue
        grants[effect]=(predicate,IDS[resource],loop.iter.args[0].value)
    for node in ast.walk(_source_tree(Battle.attack)):
        effect=_effect_branch(node,'selected')
        if not effect or len(node.body)!=1 or not isinstance(node.body[0],ast.For):continue
        loop=node.body[0]
        if ast.unparse(loop.target)!='victim' or ast.unparse(loop.iter)!='me.bench' or len(loop.body)!=5 or loop.orelse:continue
        first,shield,prevent,commit,log=loop.body
        if not (isinstance(first,ast.Assign) and len(first.targets)==1 and ast.unparse(first.targets[0])=='amount'
                and isinstance(first.value,ast.Call) and isinstance(first.value.func,ast.Attribute)
                and ast.unparse(first.value.func.value)=='self' and [ast.unparse(a) for a in first.value.args]==['me.active','victim']
                and [ast.unparse(a) for a in first.value.keywords]==['include_disguise=False']):continue
        if (ast.unparse(shield),ast.unparse(prevent),ast.unparse(commit))!=(
                'amount = self._apply_disguise(i, victim, amount)','amount = self._carefree_damage(i, victim, amount)','victim.damage += amount'):continue
        if not isinstance(log,ast.Expr) or not isinstance(log.value,ast.Call) or ast.unparse(log.value.func)!='self.log.append':continue
        fn=getattr(Battle,first.value.func.attr)
        # Only immutable recipient metadata and state flags held at defaults in
        # this preflight contract. No dynamic reads or RNG in the descriptor.
        body=_source_tree(fn).body[0].body
        if len(body)!=1 or not isinstance(body[0],ast.Return):continue
        expr=body[0].value
        if any(isinstance(x,(ast.Call,ast.Subscript,ast.NamedExpr)) for x in ast.walk(expr)):continue
        if any(ast.unparse(x) not in {'attacker.teary_reduction','recipient.ability','recipient.disguise_ready'} for x in ast.walk(expr) if isinstance(x,ast.Attribute)):continue
        deltas[effect]=fn
    if len(grants)>8 or len(deltas)>8:raise ValueError('Reference operation capacity')
    return grants,deltas

# Keep exact historical synthetic generation for regression seeds.
FIXTURE_EFFECTS=EFFECTS
FIXTURE_TRAINERS=tuple(TRAINERS)
GRANT_PROFILES,GROUP_PROFILES=compile_reference_operations()
for i,effect in enumerate(GRANT_PROFILES):
    TRAINERS[('supporter',effect)]=62+i
EFFECTS=(*EFFECTS,*GROUP_PROFILES)

def grant_target(effect,player):
    profile=GRANT_PROFILES.get(effect)
    if profile is None:return None
    return next(iter(profile[0](player)),None)

def grant_mask(card):
    if card.kind!='pokemon':return 0
    player=Player([],('water',),active=InPlay(card))
    return sum(1<<i for i,(predicate,_,_) in enumerate(GRANT_PROFILES.values()) if predicate(player))

def group_deltas(effect,attacker,cards):
    fn=GROUP_PROFILES.get(effect)
    if fn is None:return ()
    values=tuple(fn(InPlay(attacker),InPlay(c),include_disguise=False) if c.kind=='pokemon' else 0 for c in cards)
    if not all(type(x) is int and 0<=x<=500 for x in values):raise ValueError('Invalid reference delta')
    return values

# Generated entries and hand-count metrics are compiled from the supplied
# reference, not inferred from names or from the registered deck list.
def compile_virtual_operations():
    generated={};metrics={}
    for node in ast.walk(_source_tree(Battle.use_ability)):
        if not isinstance(node,ast.If) or len(node.body)!=4:continue
        test=node.test
        if not (isinstance(test,ast.Compare) and ast.unparse(test.left)=='effect'
                and len(test.ops)==1 and isinstance(test.ops[0],ast.Eq)
                and isinstance(test.comparators[0],ast.Constant) and type(test.comparators[0].value) is str):continue
        guard,append,stamp,log=node.body
        if not (isinstance(guard,ast.If) and ast.unparse(guard.test)=='target is not None or len(own.hand) >= 10'
                and len(guard.body)==1 and isinstance(guard.body[0],ast.Raise) and not guard.orelse):continue
        if not (isinstance(append,ast.Expr) and isinstance(append.value,ast.Call) and ast.unparse(append.value.func)=='own.hand.append'
                and len(append.value.args)==1 and not append.value.keywords):continue
        card=append.value.args[0]
        if not isinstance(card,ast.Call) or ast.unparse(card.func)!='Card':continue
        if ast.unparse(stamp)!='pokemon.ability_used_turn = self.turn':continue
        if not isinstance(log,ast.Expr) or not isinstance(log.value,ast.Call) or ast.unparse(log.value.func)!='self.log.append':continue
        try:entry=Card(*(ast.literal_eval(arg) for arg in card.args),**{k.arg:ast.literal_eval(k.value) for k in card.keywords})
        except (TypeError,ValueError,KeyError):continue
        if entry.kind!='item' or entry.tags!=('rental',) or ('item',entry.effect) not in TRAINERS:continue
        generated[test.comparators[0].value]=entry
    for node in ast.walk(_source_tree(Battle.attack)):
        effect=_effect_branch(node,'selected')
        if not effect or len(node.body)!=3:continue
        count,damage,log=node.body
        if not (isinstance(count,ast.Assign) and len(count.targets)==1 and ast.unparse(count.targets[0])=='count'
                and isinstance(count.value,ast.Call) and ast.unparse(count.value.func)=='sum'
                and len(count.value.args)==1 and not count.value.keywords and isinstance(count.value.args[0],ast.GeneratorExp)):continue
        gen=count.value.args[0]
        if len(gen.generators)!=1 or ast.unparse(gen.generators[0].target)!='card' or ast.unparse(gen.generators[0].iter)!='me.hand' or gen.generators[0].ifs:continue
        terms=gen.elt.values if isinstance(gen.elt,ast.BoolOp) and isinstance(gen.elt.op,ast.And) else [gen.elt]
        checks=[]
        for term in terms:
            if not (isinstance(term,ast.Compare) and isinstance(term.left,ast.Attribute) and ast.unparse(term.left.value)=='card'
                    and term.left.attr in ('effect','name','kind') and len(term.ops)==1 and isinstance(term.ops[0],ast.Eq)
                    and isinstance(term.comparators[0],ast.Constant) and type(term.comparators[0].value) is str):break
            checks.append((term.left.attr,term.comparators[0].value))
        if len(checks)!=len(terms):continue
        if not (isinstance(damage,ast.Assign) and len(damage.targets)==1 and ast.unparse(damage.targets[0])=='damage'
                and isinstance(damage.value,ast.BinOp) and isinstance(damage.value.op,ast.Mult)
                and isinstance(damage.value.left,ast.Constant) and type(damage.value.left.value) is int and 1<=damage.value.left.value<=90
                and ast.unparse(damage.value.right)=='count'):continue
        if not isinstance(log,ast.Expr) or not isinstance(log.value,ast.Call) or ast.unparse(log.value.func)!='self.log.append':continue
        metrics[effect]=(tuple(checks),damage.value.left.value)
    if len(generated)>8 or len(metrics)>8:raise ValueError('Virtual operation capacity')
    return generated,metrics

FIXTURE_PASSIVES=tuple(PASSIVE)
VIRTUAL_PROFILES,HAND_PROFILES=compile_virtual_operations()
for i,effect in enumerate(VIRTUAL_PROFILES):PASSIVE[effect]=23+i
EFFECTS=(*EFFECTS,*HAND_PROFILES)
VIRTUAL_CARDS=frozenset(VIRTUAL_PROFILES.values())

def hand_mask(card):
    return sum(1<<i for i,(checks,_) in enumerate(HAND_PROFILES.values()) if all(getattr(card,k)==v for k,v in checks))

def hand_metric(attack):
    return next(((1<<i,n) for i,(effect,(_,n)) in enumerate(HAND_PROFILES.items()) if effect==attack.effect),(0,0))

# Restricted extraction of already-existing reference transition families.
# The pilot deliberately uses only opposing-object removal, not its alternate
# stadium/own-object modes; this is not an unrestricted action API.
def compile_board_operations():
    conditional={};gifts={};transfers={};strip={}
    tree=_source_tree(Battle.attack)
    for node in ast.walk(tree):
        if not isinstance(node,ast.If):continue
        test=node.test
        if (isinstance(test,ast.BoolOp) and isinstance(test.op,ast.And) and len(test.values)==2
                and ast.unparse(test.values[1])=='me.active.entered_active_at != self.turn'
                and len(node.body)==4 and ast.unparse(node.body[-2])=='self.end_turn()'
                and isinstance(node.body[-1],ast.Return)
                and all(isinstance(x,ast.Expr) and isinstance(x.value,ast.Call) and ast.unparse(x.value.func)=='self.log.append' for x in node.body[:2])):
            effect=_effect_branch(ast.If(test=test.values[0],body=[],orelse=[]),'selected')
            if effect:conditional[effect]=1
        if ast.unparse(test)!='selected.effect in zone_gifts' or len(node.body)!=10:continue
        assignment,guard,eligible,choice,loop,*tail=node.body
        if ast.unparse(eligible)!='eligible = me.bench' or not isinstance(choice,ast.If):continue
        if ast.unparse(choice.test)!='bench_targets is None' or len(choice.body)!=1:continue
        ranked=ast.unparse(choice.body[0])
        if not ranked.startswith('recipients = sorted(eligible, key=lambda mon: (len(mon.energy), -mon.max_hp))[:'):continue
        limit=choice.body[0].value.slice.upper
        if not isinstance(limit,ast.Constant) or type(limit.value) is not int or not 1<=limit.value<=3:continue
        if ast.unparse(loop)!='for mon in recipients:\n    self._zone_attach(i, mon, energy, selected.name)\n    if self.finished:\n        break':continue
        if [ast.unparse(x) for x in tail[-3:]]!=['self._resolve_attack_knockouts()','self.end_turn()','return']:continue
        if not isinstance(assignment,ast.Assign) or not isinstance(assignment.value,ast.IfExp) or ast.unparse(assignment.targets[0])!='energy':continue
        val=assignment.value
        if not all(isinstance(x,ast.Constant) and x.value in KINDS[:8] for x in (val.body,val.orelse)):continue
        branch=_effect_branch(ast.If(test=val.test,body=[],orelse=[]),'selected')
        pool=next((x.value for x in ast.walk(tree) if isinstance(x,ast.Assign) and ast.unparse(x.targets[0])=='zone_gifts'),None)
        if not isinstance(pool,ast.Tuple) or len(pool.elts)!=2 or not all(isinstance(x,ast.Constant) and type(x.value) is str for x in pool.elts):continue
        if branch not in [x.value for x in pool.elts] or not isinstance(guard,ast.If):continue
        for x in pool.elts:
            kind=val.body.value if x.value==branch else val.orelse.value
            if kind in ('fire','darkness'):continue
            if ast.unparse(guard.test)==f"energy == {kind!r} and {kind!r} not in me.energy_types":required=1
            elif ast.unparse(guard.test)==f"energy == {val.body.value!r} and {val.body.value!r} not in me.energy_types" and kind!=val.body.value:required=0
            else:continue
            gifts[x.value]=(limit.value,IDS[kind],required)
    for node in ast.walk(_source_tree(Battle._play_trainer_effect)):
        effect=_effect_branch(node,'card')
        if not effect:continue
        if len(node.body)==9:
            source,select,guard,amount,remove,drain,extend,refresh,log=node.body
            if not (isinstance(source,ast.Assign) and ast.unparse(source.targets[0])=='donors' and isinstance(source.value,ast.Call)
                    and isinstance(source.value.func,ast.Attribute) and ast.unparse(source.value.func.value)=='self'
                    and [ast.unparse(x) for x in source.value.args]==['p'] and not source.value.keywords):continue
            if not isinstance(amount,ast.Assign) or ast.unparse(amount.targets[0])!='amount' or not isinstance(amount.value,ast.Call) or ast.unparse(amount.value.func)!='target.energy.count':continue
            args=amount.value.args
            if len(args)!=1 or not isinstance(args[0],ast.Constant) or args[0].value not in KINDS[:8]:continue
            kind=args[0].value
            if [ast.unparse(x) for x in (remove,drain,extend,refresh)]!=['p.hand.remove(card)',f'target.energy[:] = [kind for kind in target.energy if kind != {kind!r}]',f'p.active.energy.extend([{kind!r}] * amount)','self._refresh_soothing_wind(i)']:continue
            if ast.unparse(select)!=f'if target is None:\n    target = max(donors, key=lambda m: m.energy.count({kind!r}), default=None)':continue
            if not isinstance(guard,ast.If) or not isinstance(log,ast.Expr):continue
            fn=getattr(Battle,source.value.func.attr);body=_source_tree(fn).body[0].body
            if len(body)!=2 or not isinstance(body[0],ast.If) or not isinstance(body[0].test,ast.BoolOp) or not isinstance(body[1],ast.Return):continue
            checks=body[0].test.values
            if len(checks)!=2 or ast.unparse(checks[0])!='not player.active' or not isinstance(checks[1],ast.Compare):continue
            name=checks[1]
            if ast.unparse(name.left)!='player.active.card.name' or len(name.ops)!=1 or not isinstance(name.ops[0],ast.NotEq) or not isinstance(name.comparators[0],ast.Constant):continue
            if ast.unparse(body[1])!=f"return [mon for mon in player.bench if mon.card.has_type({kind!r}) and {kind!r} in mon.energy]":continue
            transfers[effect]=(fn,name.comparators[0].value,IDS[kind])
        elif len(node.body)==12:
            if (ast.unparse(node.body[0])=='found = [x for x in opp.all_in_play() + p.all_in_play() if x.tool is not None]'
                and ast.unparse(node.body[4])=='if target is None:\n    target = found[0]'
                and ast.unparse(node.body[7])=='p.hand.remove(card)'
                and ast.unparse(node.body[8])=='owner = i if target in p.all_in_play() else 1 - i'
                and ast.unparse(node.body[9])=='self._discard_tool(owner, target)'
                and isinstance(node.body[11],ast.If) and ast.unparse(node.body[11].test)=='target.damage >= target.max_hp'
                and len(node.body[11].body)==1 and isinstance(node.body[11].body[0],ast.Expr)
                and isinstance(node.body[11].body[0].value,ast.Call) and ast.unparse(node.body[11].body[0].value.func)=='self._damage_target'):
                strip[effect]=1
    if len(transfers)>8 or len(strip)>1:raise ValueError('Board operation capacity')
    return conditional,gifts,transfers,strip

ENTRY_PROFILES,GIFT_PROFILES,TRANSFER_PROFILES,STRIP_PROFILES=compile_board_operations()
EFFECTS=(*EFFECTS,*ENTRY_PROFILES,*GIFT_PROFILES)
for i,effect in enumerate(TRANSFER_PROFILES):TRAINERS[('item',effect)]=70+i
for effect in STRIP_PROFILES:TRAINERS[('item',effect)]=78

def transfer_mask(card):
    return sum(1<<i for i,(_,name,_) in enumerate(TRANSFER_PROFILES.values()) if card.kind=='pokemon' and card.name==name)

# Source-derived bounded field modifiers and random-target damage profiles.
def compile_field_random_operations():
    fields={};random_board={};random_bench={}
    setter=_source_tree(Battle._set_stadium)
    getter=_source_tree(InPlay.hp_without_tool.fget).body[0].body
    if len(getter)==1 and isinstance(getter[0],ast.Return):
        expr=getter[0].value
        if isinstance(expr,ast.BinOp) and isinstance(expr.op,ast.Add) and ast.unparse(expr.left)=='self.card.hp' and isinstance(expr.right,ast.IfExp):
            rule=expr.right;test=rule.test
            if (isinstance(test,ast.BoolOp) and isinstance(test.op,ast.And) and len(test.values)==2
                and isinstance(test.values[0],ast.Attribute) and ast.unparse(test.values[0].value)=='self'
                and isinstance(test.values[1],ast.Compare) and ast.unparse(test.values[1].left)=='self.card.stage'
                and len(test.values[1].ops)==1 and isinstance(test.values[1].ops[0],ast.Eq)
                and isinstance(test.values[1].comparators[0],ast.Constant) and isinstance(rule.body,ast.Constant)
                and type(rule.body.value) is int and 1<=rule.body.value<=50 and ast.unparse(rule.orelse)=='0'):
                flag=test.values[0].attr;stage=test.values[1].comparators[0].value
                for node in ast.walk(setter):
                    if not isinstance(node,ast.Assign) or len(node.targets)!=1 or not isinstance(node.value,ast.Call) or ast.unparse(node.value.func)!='bool' or len(node.value.args)!=1:continue
                    cond=node.value.args[0]
                    if not isinstance(cond,ast.BoolOp) or len(cond.values)!=2 or ast.unparse(cond.values[0])!='stadium':continue
                    effect=_effect_branch(ast.If(test=cond.values[1],body=[],orelse=[]),'stadium')
                    if effect and any(isinstance(x,ast.Assign) and ast.unparse(x.targets[0])==f'mon.{flag}' and ast.unparse(x.value)==ast.unparse(node.targets[0]) for x in ast.walk(setter)):
                        fields[effect]=(flag,stage,rule.body.value)
    from battle_engine import METEOR_PROFILES
    source={ast.unparse(n) for n in ast.walk(_source_tree(Battle._resolve_meteor)) if isinstance(n,ast.Assign)}
    if {'board = them.all_in_play()','rolls, unit = METEOR_PROFILES[attack.effect]',
        'counts = Counter((self.rng.choice(range(len(board))) for _ in range(rolls)))','amount = times * unit',
        'amount = self._attack_damage_to(1 - i, mon, amount, me.active.card, apply_weakness=index == 0)'}<=source:
        random_board={e:(n,v) for e,(n,v) in METEOR_PROFILES.items() if type(n) is int and type(v) is int and 1<=n<=8 and 1<=v<=250}
    for node in ast.walk(_source_tree(Battle.attack)):
        if not isinstance(node,ast.If) or not isinstance(node.test,ast.BoolOp) or not isinstance(node.test.op,ast.And) or len(node.test.values)!=2 or ast.unparse(node.test.values[1])!='them.bench' or len(node.body)!=4:continue
        effect=_effect_branch(ast.If(test=node.test.values[0],body=[],orelse=[]),'selected')
        target,amount,commit,log=node.body
        if not effect or ast.unparse(target)!='victim = self.rng.choice(them.bench)' or ast.unparse(commit)!='victim.damage += amount':continue
        if not isinstance(amount,ast.Assign) or ast.unparse(amount.targets[0])!='amount' or not isinstance(amount.value,ast.Call) or ast.unparse(amount.value.func)!='self._attack_damage_to':continue
        call=amount.value
        if len(call.args)!=4 or call.keywords or [ast.unparse(a) for a in (call.args[0],call.args[1],call.args[3])]!=['1 - i','victim','me.active.card']:continue
        n=call.args[2]
        if isinstance(n,ast.Constant) and type(n.value) is int and 1<=n.value<=250:random_bench[effect]=n.value
    if len(fields)>1:raise ValueError('Field modifier capacity')
    return fields,random_board,random_bench

FIELD_HP_PROFILES,RANDOM_BOARD_PROFILES,RANDOM_BENCH_PROFILES=compile_field_random_operations()
for effect in FIELD_HP_PROFILES:
    TRAINERS[('stadium',effect)]=79
    STADIUM_RULES[effect]=(0,0,0,0,0,0,0)
EFFECTS=(*EFFECTS,*RANDOM_BOARD_PROFILES,*RANDOM_BENCH_PROFILES)
FIELD_HP_FLAGS=frozenset(flag for flag,_,_ in FIELD_HP_PROFILES.values())

def compile_scoped_operations():
    """Numeric primitives derived from existing local reference; reject unknown shapes."""
    shield={};recover={};chance={};reset={};remove={}
    body=_source_tree(Battle.poncho_on_bench).body[0].body
    if len(body)==1 and isinstance(body[0],ast.Return) and isinstance(body[0].value,ast.Call):
        call=body[0].value
        if ast.unparse(call.func)=='bool' and len(call.args)==1 and isinstance(call.args[0],ast.BoolOp):
            cond=call.args[0].values
            if len(cond)==3 and ast.unparse(cond[0])=='target.tool' and ast.unparse(cond[2])=='any((target is mon for mon in player.bench))':
                effect=_effect_branch(ast.If(test=cond[1],body=[],orelse=[]),'target.tool')
                if effect:shield[effect]=1
    tree=_source_tree(Battle._play_trainer_effect)
    for node in ast.walk(tree):
        effect=_effect_branch(node,'card')
        if effect and len(node.body)==6:
            guard,consume,dec,append,refresh,log=node.body
            if isinstance(dec,ast.AugAssign) and isinstance(dec.op,ast.Sub) and ast.unparse(dec.value)=='1':
                for kind in KINDS[:8]:
                    if (ast.unparse(dec.target)==f"p.energy_discard[{kind!r}]" and ast.unparse(consume)=='p.hand.remove(card)'
                        and ast.unparse(append)==f'p.active.energy.append({kind!r})'
                        and ast.unparse(refresh)=='self._refresh_soothing_wind(i)'
                        and isinstance(guard,ast.If) and ast.unparse(guard.test)==f"not p.active or not p.active.card.has_type({kind!r}) or p.energy_discard[{kind!r}] <= 0"
                        and len(guard.body)==1 and isinstance(guard.body[0],ast.Raise) and not guard.orelse):
                        recover[effect]=IDS[kind]
        if effect and len(node.body)==7:
            pool,default,guard,consume,flip,log,grant=node.body
            if not (isinstance(grant,ast.If) and ast.unparse(grant.test)=='heads' and len(grant.body)==1 and not grant.orelse
                    and ast.unparse(default)=='if target is None and candidates:\n    target = candidates[0]'
                    and isinstance(guard,ast.If) and ast.unparse(guard.test)=='not any((target is mon for mon in candidates))'
                    and len(guard.body)==1 and isinstance(guard.body[0],ast.Raise)
                    and ast.unparse(consume)=='p.hand.remove(card)' and isinstance(flip,ast.Assign)
                    and ast.unparse(flip.targets[0])=='heads' and isinstance(flip.value,ast.Call)
                    and ast.unparse(flip.value.func)=='self._effect_coin' and len(flip.value.args)==2
                    and ast.unparse(flip.value.args[0])=='i'):continue
            expr=grant.body[0]
            if not isinstance(expr,ast.Expr) or not isinstance(expr.value,ast.Call):continue
            call=expr.value
            if ast.unparse(call.func)!='self._zone_attach' or len(call.args)!=4 or call.keywords or [ast.unparse(x) for x in call.args[:2]]!=['i','target']:continue
            kind=call.args[2]
            if isinstance(kind,ast.Constant) and kind.value in KINDS[:8] and ast.unparse(pool)==f'candidates = [mon for mon in p.bench if mon.card.has_type({kind.value!r})]':
                chance[effect]=IDS[kind.value]
        if not isinstance(node,ast.If) or len(node.body)!=9:continue
        consume,_,count,extend,clear,shuffle,draw,_,_=node.body
        if [ast.unparse(x) for x in (consume,extend,clear,shuffle,draw)]!=['p.hand.remove(card)','opp.deck.extend(opp.hand)','opp.hand.clear()','self.rng.shuffle(opp.deck)','self.draw(1 - i, draw_count)']:continue
        if not isinstance(count,ast.Assign) or ast.unparse(count.targets[0])!='draw_count' or not isinstance(count.value,ast.IfExp):continue
        rule=count.value;effect=_effect_branch(ast.If(test=rule.test,body=[],orelse=[]),'card')
        if not effect or not isinstance(rule.orelse,ast.Constant) or type(rule.orelse.value) is not int or not 1<=rule.orelse.value<=7:continue
        cap=rule.orelse.value
        if ast.unparse(rule.body)==f'max(0, {cap} - opp.points)':reset[effect]=cap
    for node in ast.walk(_source_tree(Battle.attack)):
        effect=_effect_branch(node,'selected')
        if not effect or len(node.body)!=2:continue
        pool,cond=node.body
        if ast.unparse(pool)!="supporters = [c for c in them.hand if c.kind == 'supporter']":continue
        if not isinstance(cond,ast.If) or ast.unparse(cond.test)!='supporters' or len(cond.body)!=3 or cond.orelse:continue
        if [ast.unparse(x) for x in cond.body[:2]]==['chosen = supporters[0]','them.hand.remove(chosen)']:
            remove[effect]=1
    if any(len(x)>1 for x in (shield,recover,chance,reset,remove)):raise ValueError('Scoped operation capacity')
    return shield,recover,chance,reset,remove

BENCH_SHIELD,RECOVER_RESOURCE,CHANCE_RESOURCE,RESET_HAND,REMOVE_HAND=compile_scoped_operations()
for effect in BENCH_SHIELD:
    TRAINERS[('tool',effect)]=80
    TOOL_RULES[effect]=tool_rule()
for effect in RECOVER_RESOURCE:TRAINERS[('item',effect)]=81
for effect in CHANCE_RESOURCE:TRAINERS[('item',effect)]=82
for effect in RESET_HAND:TRAINERS[('supporter',effect)]=83
EFFECTS=(*EFFECTS,*REMOVE_HAND)
SCOPED_PARAMETERS={**RECOVER_RESOURCE,**CHANCE_RESOURCE,**RESET_HAND}

def scoped_item_target(effect,p):
    if effect in RECOVER_RESOURCE:
        kind=KINDS[RECOVER_RESOURCE[effect]]
        return p.active if p.active and p.active.card.has_type(kind) and p.energy_discard[kind]>0 else None
    if effect in CHANCE_RESOURCE:
        kind=KINDS[CHANCE_RESOURCE[effect]]
        return next((m for m in p.bench if m.card.has_type(kind)),None)
    return None

def compile_skip_operation():
    # The intermediate may be absent from the physical roster. Only the
    # caller's canonical lineage supplies the relationship.
    body=_source_tree(Battle.rare_candy).body[0].body
    required={'p.hand.remove(candy)','p.discarded_items.append(candy)','p.hand.remove(evolution)',
              'target.pre_evolutions.append(target.card.physical_card())','target.card = evolution',
              'target.clear_active_effects()','target.evolved_at = self.turn'}
    if not required<={ast.unparse(n) for n in body}:return None
    for n in ast.walk(_source_tree(Battle.rare_candy)):
        if isinstance(n,ast.Compare) and ast.unparse(n.left)=='candy.effect' and len(n.ops)==1 and isinstance(n.ops[0],ast.NotEq):
            if len(n.comparators)==1 and isinstance(n.comparators[0],ast.Constant) and type(n.comparators[0].value) is str:
                return n.comparators[0].value
    return None

SKIP_OPERATION=compile_skip_operation()
if SKIP_OPERATION:TRAINERS[('item',SKIP_OPERATION)]=84

def roster_lineage(rosters,canonical):
    if not any(c.kind=='item' and c.effect==SKIP_OPERATION for roster in rosters for c in roster):return None
    require(canonical is not None,'Canonical lineage required for skipped evolution')
    relevant={c.evolves_from.casefold() for roster in rosters for c in roster if c.kind=='pokemon' and c.stage==2}
    return tuple(sorted((k,canonical[k].casefold()) for k in relevant if k in canonical and canonical[k]))

def valid_stack(m,cat,owner):
    stack=m.pre_evolutions;stage=m.card.stage
    if len(stack)==stage:
        return all(c.kind=='pokemon' and c.stage==k for k,c in enumerate(stack)) and all(
            child.evolves_from.casefold()==parent.name.casefold() for parent,child in zip(stack,(*stack[1:],m.card)))
    return bool(stage==2 and len(stack)==1 and stack[0].kind=='pokemon' and stack[0].stage==0
                and cat.lineage_map.get(m.card.evolves_from.casefold(),'')==stack[0].name.casefold()
                and cat.skip_rosters[owner])

def compile_filtered_operations():
    """Extract bounded filters from the existing local search loops, not card data."""
    result={}
    def predicate(expr,var):
        # Accepted metadata shapes, all evaluated against immutable catalog entries.
        if ast.unparse(expr)==f"{var}.kind == 'pokemon'":return ('all',None)
        if ast.unparse(expr)==f"{var}.kind == 'tool'":return ('tools',None)
        if isinstance(expr,ast.BoolOp) and isinstance(expr.op,ast.And) and len(expr.values)==2:
            a,b=expr.values
            if ast.unparse(a)==f"{var}.kind == 'pokemon'" and ast.unparse(b)==f'{var}.stage == 1':return ('stage1',None)
        if isinstance(expr,ast.BoolOp) and isinstance(expr.op,ast.And) and len(expr.values)==3:
            a,b,c=expr.values
            if ast.unparse(a)!=f"{var}.kind == 'pokemon'" or ast.unparse(b)!=f'{var}.stage == 0':return None
            if isinstance(c,ast.Compare) and ast.unparse(c.left)==f'{var}.hp' and len(c.ops)==1 and isinstance(c.ops[0],ast.LtE) and len(c.comparators)==1 and isinstance(c.comparators[0],ast.Constant) and type(c.comparators[0].value) is int:
                return ('basic_hp',c.comparators[0].value)
            if isinstance(c,ast.Call) and ast.unparse(c.func)==f'{var}.has_type' and len(c.args)==1 and isinstance(c.args[0],ast.Constant) and c.args[0].value in KINDS[:8]:
                return ('basic_type',c.args[0].value)
        if isinstance(expr,ast.Compare) and ast.unparse(expr.left)==f'{var}.name' and len(expr.ops)==1 and isinstance(expr.ops[0],ast.In) and len(expr.comparators)==1 and isinstance(expr.comparators[0],ast.Tuple):
            values=expr.comparators[0].elts
            if all(isinstance(x,ast.Constant) and type(x.value) is str for x in values):return ('names',tuple(x.value for x in values))
        return None
    def pool(n):
        if not isinstance(n,ast.Assign) or ast.unparse(n.targets[0])!='matching' or not isinstance(n.value,ast.ListComp):return None
        comp=n.value
        if len(comp.generators)!=1:return None
        gen=comp.generators[0]
        if ast.unparse(gen.iter)!='p.deck' or ast.unparse(comp.elt)!=ast.unparse(gen.target) or len(gen.ifs)!=1:return None
        return predicate(gen.ifs[0],ast.unparse(gen.target))
    def count(loop,mode):
        if not isinstance(loop,ast.For) or not isinstance(loop.iter,ast.Call) or ast.unparse(loop.iter.func)!='range' or len(loop.iter.args)!=1:return None
        n=loop.iter.args[0]
        if not isinstance(n,ast.Call) or ast.unparse(n.func)!='min' or len(n.args)!=3 or not isinstance(n.args[0],ast.Constant) or type(n.args[0].value) is not int or not 1<=n.args[0].value<=4:return None
        if [ast.unparse(x) for x in n.args[1:]]!=['len(matching)','10 - len(p.hand)']:return None
        if [ast.unparse(x) for x in loop.body[:4]]!=['chosen = self.rng.choice(matching)','matching.remove(chosen)','p.deck.remove(chosen)','p.hand.append(chosen)']:return None
        if mode and (len(loop.body)!=5 or ast.unparse(loop.body[4])!='drawn.append(chosen)'):return None
        return n.args[0].value
    for node in ast.walk(_source_tree(Battle._play_trainer_effect)):
        if not isinstance(node,ast.If):continue
        eff=_effect_branch(node,'card')
        if len(node.body)==4 and isinstance(node.body[0],ast.If) and ast.unparse(node.body[2])=='p.hand.remove(card)':
            split=node.body[0];first=_effect_branch(split,'card')
            test=node.test
            if first and isinstance(test,ast.Compare) and ast.unparse(test.left)=='card.effect' and len(test.ops)==1 and isinstance(test.ops[0],ast.In) and len(test.comparators)==1 and isinstance(test.comparators[0],ast.Tuple):
                names=[x.value for x in test.comparators[0].elts if isinstance(x,ast.Constant) and type(x.value) is str]
                n=count(node.body[3],False)
                if len(names)==2 and first in names and n and len(split.body)==len(split.orelse)==1:
                    for e,branch in [(first,split.body[0]),(next(x for x in names if x!=first),split.orelse[0])]:
                        f=pool(branch)
                        if f:result[e]=(f,n,0)
        if eff and len(node.body)==8 and ast.unparse(node.body[2])=='p.hand.remove(card)' and ast.unparse(node.body[3])=='drawn = []':
            f=pool(node.body[0]);n=count(node.body[4],True);returns=node.body[5]
            if f and n and isinstance(returns,ast.For) and ast.unparse(returns.iter)=='drawn' and [ast.unparse(x) for x in returns.body[2:]]==[
               'chosen = min(returns, key=lambda x: (x.stage, x.hp))','p.hand.remove(chosen)','p.deck.append(chosen)'] and ast.unparse(node.body[6])=='self.rng.shuffle(p.deck)':
                result[eff]=(f,n,1)
        if eff and len(node.body) in (7,8) and ast.unparse(node.body[1])=='p.hand.remove(card)':
            viewed=node.body[2]
            if isinstance(viewed,ast.Assign) and isinstance(viewed.value,ast.ListComp) and ast.unparse(viewed.targets[0])=='viewed':
                comp=viewed.value;gen=comp.generators[0]
                if ast.unparse(comp.elt)=='p.deck.pop()' and isinstance(gen.iter,ast.Call) and ast.unparse(gen.iter.func)=='range' and len(gen.iter.args)==1:
                    n=gen.iter.args[0];loop=node.body[-3]
                    if isinstance(n,ast.Call) and ast.unparse(n.func)=='min' and len(n.args)==2 and isinstance(n.args[0],ast.Constant) and type(n.args[0].value) is int and 1<=n.args[0].value<=4 and ast.unparse(n.args[1])=='len(p.deck)' and isinstance(loop,ast.For) and ast.unparse(loop.iter)=='viewed' and len(loop.body)==1 and isinstance(loop.body[0],ast.If):
                        cond=loop.body[0];tests=cond.test
                        if isinstance(tests,ast.BoolOp) and isinstance(tests.op,ast.And) and ast.unparse(tests.values[-1])=='len(p.hand) < 10':
                            rest=tests.values[:-1];expr=rest[0] if len(rest)==1 else ast.BoolOp(op=ast.And(),values=rest)
                            f=predicate(expr,'candidate')
                            if f and [ast.unparse(x) for x in cond.body]==['p.hand.append(candidate)','taken += 1'] and len(cond.orelse)==1:
                                append=ast.unparse(cond.orelse[0]);after=ast.unparse(node.body[-2])
                                if append=='p.deck.append(candidate)' and after=='self.rng.shuffle(p.deck)':result[eff]=(f,n.args[0].value,3)
                                elif append=='returned.append(candidate)' and after=='if returned:\n    p.deck.extend(returned)\n    self.rng.shuffle(p.deck)':result[eff]=(f,n.args[0].value,4)
        if eff and len(node.body)==2 and isinstance(node.body[0],ast.For) and ast.unparse(node.body[1])=='self.rng.shuffle(p.deck)':
            loop=node.body[0]
            if not isinstance(loop.iter,ast.Call) or ast.unparse(loop.iter.func)!='range' or len(loop.iter.args)!=1 or not isinstance(loop.iter.args[0],ast.Constant) or type(loop.iter.args[0].value) is not int or not 1<=loop.iter.args[0].value<=4 or len(loop.body)!=3:continue
            assignment=loop.body[0]
            if not isinstance(assignment,ast.Assign) or ast.unparse(assignment.targets[0])!='slots' or not isinstance(assignment.value,ast.ListComp):continue
            comp=assignment.value
            if len(comp.generators)!=1 or ast.unparse(comp.generators[0].iter)!='enumerate(p.deck)' or ast.unparse(comp.elt)!='j' or len(comp.generators[0].ifs)!=1:continue
            f=predicate(comp.generators[0].ifs[0],'c')
            if f and ast.unparse(loop.body[2])=='p.hand.append(p.deck.pop(self.rng.choice(slots)))':result[eff]=(f,loop.iter.args[0].value,2)
    if len(result)>8:raise ValueError('Filtered operation capacity')
    return result

FILTERED_PROFILES=compile_filtered_operations()
for effect in FILTERED_PROFILES:TRAINERS[('supporter',effect)]=85

def filtered_matches(card,descriptor):
    kind,value=descriptor
    if kind=='names':return card.name in value
    if kind=='tools':return card.kind=='tool'
    if card.kind!='pokemon':return False
    if kind=='all':return True
    if kind=='stage1':return card.stage==1
    if card.stage!=0:return False
    if kind=='basic_hp':return card.hp<=value
    if kind=='basic_type':return card.has_type(value)
    return False

def filtered_mask(card):
    return sum(1<<i for i,(f,_,_) in enumerate(FILTERED_PROFILES.values()) if filtered_matches(card,f))

def filtered_rule(card):
    return next(((1<<i,n,mode) for i,(effect,(_,n,mode)) in enumerate(FILTERED_PROFILES.items()) if card.effect==effect),(0,0,0))

def filtered_possible(effect,p):
    return effect in FILTERED_PROFILES and any(filtered_matches(c,FILTERED_PROFILES[effect][0]) for c in p.deck)

def compile_rotation_operation():
    body=_source_tree(Battle.use_stadium).body[0].body
    if [ast.unparse(x) for x in body[-5:-1]]!=['before = p.zone_energy','p.stadium_action_used = True','p.energy_discard[before] += 1','self._advance_zone(p)']:return None
    guard=body[-6]
    if not isinstance(guard,ast.If) or not isinstance(guard.test,ast.BoolOp):return None
    for x in guard.test.values:
        if isinstance(x,ast.Compare) and ast.unparse(x.left)=='self.stadium.effect' and len(x.ops)==1 and isinstance(x.ops[0],ast.NotEq) and len(x.comparators)==1 and isinstance(x.comparators[0],ast.Constant):
            return x.comparators[0].value
    return None

ROTATION_OPERATION=compile_rotation_operation()
if ROTATION_OPERATION:
    TRAINERS[('stadium',ROTATION_OPERATION)]=86
    STADIUM_RULES[ROTATION_OPERATION]=(0,0,0,0,0,0,0)

def field_hp(card):
    return FIELD_HP_PROFILES.get(card.effect,(None,-1,0))[1:]

class UnsupportedCheckpoint(ValueError):pass

class CountedRandom(Random):
    def __init__(self):
        super().__init__(0);self.words=0
    def getrandbits(self,k):
        if not 1<=k<=32:raise ValueError('Unsupported RNG width')
        self.words+=1
        return super().getrandbits(k)

class CountedBattle(Battle):
    def __init__(self,*args,lineage=None,**kwargs):
        self.lineage=lineage
        self.coin_count=0
        self.strip_ambiguous_targets=0
        self.strip_ambiguous_actions=0
        super().__init__(*args,**kwargs)
        rng=CountedRandom();rng.setstate(self.rng.getstate());self.rng=rng
    def _effect_coin(self,owner,source):
        self.coin_count+=1
        return super()._effect_coin(owner,source)

def require(ok,message):
    if not ok:raise UnsupportedCheckpoint(message)

def validate_card(c):
    require(type(c) is Card and all(type(getattr(c,n)) is str for n in ('id','name','kind','evolves_from','element','weakness','effect','ability','second_type'))
            and all(type(getattr(c,n)) is int for n in ('stage','hp','points','retreat')) and type(c.attacks) is tuple and type(c.tags) is tuple,
            'Unsupported immutable card schema')
    if (c.kind,c.effect) in TRAINERS:
        require(type(c) is Card and not c.tags and not c.second_type and not c.ability and not c.attacks,'Unsupported trainer metadata')
        return
    require(type(c) is Card and c.kind=='pokemon' and c.stage in (0,1,2) and bool(c.evolves_from)==bool(c.stage) and
        c.ability in PASSIVE and not c.effect and not metadata_blockers(c) and
        type(c.hp) is int and 1<=c.hp<=500 and type(c.points) is int and 1<=c.points<=3 and
        type(c.retreat) is int and 0<=c.retreat<=10 and c.element in CARD_IDS and
        (not c.weakness or c.weakness in CARD_IDS) and 1<=len(c.attacks)<=4,'Unsupported card')
    for a in c.attacks:
        require(type(a) is Attack and type(a.name) is str and type(a.effect) is str and a.effect in EFFECTS and
            type(a.damage) is int and 0<=a.damage<=500 and type(a.cost) is tuple and
            len(a.cost)<=10 and all(type(e) is str and e in IDS for e in a.cost),'Unsupported attack')
        mode,n,element=DISCARD_RULES.get(a.effect,(0,0,-1))
        require(mode!=1 or a.cost.count(KINDS[element])>=n,'Typed discard cost not guaranteed')

# Defaults are private, read-only sentinel data; all non-contract fields remain checked.
_PLAYER_FIELDS={'deck','energy_types','hand','active','bench','points','turns_taken','energy_used','retreated',
 'supporter_used','retreat_discount','stadium_used','stadium_action_used','draw_stadiums_used','discarded_items','discarded_tools',
 'energy_discard','discarded_pokemon','zone_energy','zone_next','starting_roster'}
_MON_FIELDS={'card','damage','energy','entered_at','entered_active_at','evolved_at','pre_evolutions','tool','ability_used_turn','status','sleep_coins'}|FIELD_HP_FLAGS
_PLAYER_DEFAULT=vars(Player([],('water',)))
_MON_DEFAULT=vars(InPlay(None))
_PLAYER_OTHER=tuple((k,v) for k,v in _PLAYER_DEFAULT.items() if k not in _PLAYER_FIELDS)
_MON_OTHER=tuple((k,v) for k,v in _MON_DEFAULT.items() if k not in _MON_FIELDS)
# Fixed schema projections: retain the same equality tests and ordering, without
# per-field generator overhead. Only used after the full schema key check.
_PLAYER_GET=itemgetter(*(k for k,_ in _PLAYER_OTHER))
_PLAYER_VALUES=tuple(v for _,v in _PLAYER_OTHER)
_MON_GET=itemgetter(*(k for k,_ in _MON_OTHER))
_MON_VALUES=tuple(v for _,v in _MON_OTHER)

def required_zone(c):
    return {KINDS[ATTACH_ATTACKS[a.effect][1]] for a in c.attacks if a.effect in ATTACH_ATTACKS and ATTACH_ATTACKS[a.effect][2]==2}|{KINDS[GIFT_PROFILES[a.effect][1]] for a in c.attacks if a.effect in GIFT_PROFILES and GIFT_PROFILES[a.effect][2]}

def zone_types(zone):
    kinds=(zone,) if type(zone) is str else zone
    require(type(kinds) is tuple and 1<=len(kinds)<=3 and all(type(k) is str and k in KINDS[:8] for k in kinds)
            and len(set(kinds))==len(kinds),'Unsupported energy zone')
    return kinds

def validate_zone(cards,zone):
    kinds=zone_types(zone)
    require(all(required_zone(c)<=set(kinds) for c in cards),'Required Energy Zone missing')

class CardIds:
    """Identity fast path, exact value lookup for equal independently allocated cards."""
    def __init__(self,cards,rosters):
        self.by_value={c:i for i,c in enumerate(cards)}
        self.by_identity={id(c):self.by_value[c] for roster in rosters for c in roster}
    def __getitem__(self,c):
        found=self.by_identity.get(id(c))
        return self.by_value[c] if found is None else found
    def __contains__(self,c):
        try:self[c];return True
        except (KeyError,TypeError):return False

class PreparedCatalog:
    """One bounded, immutable roster cache entry; never retains a Battle or mutable state."""
    def __init__(self,rosters,lineage=None):
        self.lineage=lineage
        require(lineage is None or type(lineage) is tuple and all(type(pair) is tuple and len(pair)==2 and all(type(x) is str and x==x.casefold() and x for x in pair) for pair in lineage) and len(dict(lineage))==len(lineage),'Invalid lineage schema')
        self.lineage_map=dict(lineage or ())
        # Keep strong references to exact frozen objects so identity cannot be recycled.
        self.rosters=tuple(tuple(roster) for roster in rosters)
        self.key=tuple(tuple(map(id,roster)) for roster in self.rosters)
        seen=set()
        for roster in self.rosters:
            require(len(roster)==20,'Unsupported roster length')
            for c in roster:
                if id(c) not in seen:validate_card(c);seen.add(id(c))
        self.rotation_present=any(c.kind=='stadium' and c.effect==ROTATION_OPERATION for roster in rosters for c in roster)
        self.skip_rosters=tuple(any(c.kind=='item' and c.effect==SKIP_OPERATION for c in roster) for roster in rosters)
        require(not any(self.skip_rosters) or lineage is not None,'Canonical lineage required')
        virtual=tuple(tuple(dict.fromkeys(VIRTUAL_PROFILES[c.ability] for c in roster if c.ability in VIRTUAL_PROFILES)) for roster in self.rosters)
        self.virtual_by_roster=tuple(frozenset(v) for v in virtual)
        self.virtual=frozenset(c for entries in virtual for c in entries)
        self.cards=tuple(dict.fromkeys(c for entries in (*self.rosters,*virtual) for c in entries))
        require(1<=len(self.cards)<=80,'Catalog size')
        self.ids=CardIds(self.cards,self.rosters)
        self.counts=tuple(Counter(self.ids[c] for c in roster) for roster in self.rosters)
        self.dense_counts=tuple(tuple(counts[k] for k in range(len(self.cards))) for counts in self.counts)
        self.missing_allowed=tuple(c.kind in ('supporter','stadium') for c in self.cards)
        self.missing_indices=tuple(i for i,allowed in enumerate(self.missing_allowed) if allowed)
        self.zone_requirements=tuple(frozenset().union(*(required_zone(c) for c in roster)) for roster in self.rosters)
        self._prefix=None;self._raw_prefix=None
    @property
    def prefix(self):
        if self._prefix is None:self._prefix=tuple(encode_catalog(self.cards,self.lineage_map))
        return self._prefix
    @property
    def raw_prefix(self):
        if self._raw_prefix is None:self._raw_prefix=array('i',self.prefix)
        return self._raw_prefix

class CatalogCache:
    def __init__(self):self.entry=None
    def prepare(self,b,fast_metadata=True):
        rosters=tuple(p.starting_roster for p in b.players)
        # A cache entry retains the exact immutable roster tuples. On a miss,
        # retain the original identity-key checks and full schema validation.
        if fast_metadata and self.entry is not None and all(a is z for a,z in zip(rosters,self.entry.rosters)) and len(rosters)==len(self.entry.rosters) and self.entry.lineage==b.lineage:
            return self.entry
        require(all(type(r) is tuple for r in rosters),'Unsupported roster schema')
        key=tuple(tuple(map(id,roster)) for roster in rosters)
        if self.entry is None or self.entry.key!=key or self.entry.lineage!=b.lineage:self.entry=PreparedCatalog(rosters,b.lineage)
        return self.entry

def preflight(b,cache=None,prepared=False,profile=None,fast_validation=True,fast_metadata=True,fast_state_checks=True,fast_inventory=True,fast_boundary=True):
    require(type(b) is CountedBattle and MAX_TURNS==30 and not b.finished and not b._in_turn
            and b.winner is None and type(b.rng) is CountedRandom and len(b.players)==2 and
            0<=b.turn<MAX_TURNS and b.first in (0,1) and b.current==(b.first+b.turn)%2,'Unsupported checkpoint boundary')
    t=perf_counter() if profile is not None else 0
    cat=(cache if cache is not None else CatalogCache()).prepare(b,fast_metadata=fast_metadata)
    if profile is not None:profile['catalog']=perf_counter()-t;t=perf_counter()
    cards,ids=cat.cards,cat.ids
    require(b.stadium is None or b.stadium in ids and b.stadium.effect in STADIUM_RULES,'Unsupported stadium')
    # Reuse only values derived from the current boundary, never mutable state across calls.
    stadium_idx=ids[b.stadium] if b.stadium is not None and fast_boundary else None
    expected_flags=tuple((flag,bool(b.stadium and FIELD_HP_PROFILES.get(b.stadium.effect,(None,))[0]==flag)) for flag in FIELD_HP_FLAGS) if fast_boundary else ()
    stadium_missing=0
    missing_total=None if fast_boundary and fast_validation else ([0]*len(cards) if fast_validation else Counter())
    for i,p in enumerate(b.players):
        require(type(p) is Player and type(p.energy_types) is tuple,'Unsupported energy zone')
        zones=zone_types(p.energy_types);state=vars(p)
        require(cat.zone_requirements[i]<=set(zones),'Required Energy Zone missing')
        require(state.keys()==_PLAYER_DEFAULT.keys() and (all(map(eq,_PLAYER_GET(state),_PLAYER_VALUES)) if fast_state_checks else all(state[k]==v for k,v in _PLAYER_OTHER)),'Unsupported player effect state')
        require(p.zone_next in zones and p.zone_energy in (None,*zones) and p.active is not None and
                len(p.bench)<=3 and len(p.hand)<=10 and 0<=p.points<3 and 0<=p.turns_taken<=30 and 0<=p.retreat_discount<=40,'Invalid board')
        require(all(k in KINDS and type(v) is int and 0<=v<=512 for k,v in p.energy_discard.items()) and sum(p.energy_discard.values())<=512,'Unsupported discarded energy')
        mons=p.all_in_play()
        physical=[*p.deck,*p.hand,*p.discarded_pokemon,*p.discarded_items,*p.discarded_tools]
        if fast_inventory and fast_validation:
            for m in mons:
                physical.extend(m.pre_evolutions);physical.append(m.card)
                if m.tool is not None:physical.append(m.tool)
        else:
            for m in mons:physical.extend((*m.pre_evolutions,m.card));physical.extend([m.tool] if m.tool is not None else [])
        if cat.virtual:
            # Generated entries have no initial physical copy. Bound their
            # current count by executed turns and admit only declared producers.
            generated=[c for c in physical if c in cat.virtual]
            require(all(c in cat.virtual_by_roster[i] for c in generated) and len(generated)<=4*p.turns_taken,'Invalid generated inventory')
            require(not any(c in cat.virtual for c in (*p.discarded_pokemon,*p.discarded_tools)),'Invalid generated location')
            physical=[c for c in physical if c not in cat.virtual]
        if fast_validation:
            # Dense immutable template, copied per call. Never cache current inventory.
            remaining=list(cat.dense_counts[i])
            try:
                if fast_inventory:
                    # Same strong-reference identity map and exact value fallback as
                    # CardIds.__getitem__; avoid per-entry Python method dispatch.
                    identity=ids.by_identity.get;by_value=ids.by_value
                    for c in physical:
                        k=identity(id(c))
                        if k is None:k=by_value[c]
                        remaining[k]-=1
                else:
                    for c in physical:remaining[ids[c]]-=1
            except (KeyError,TypeError):raise UnsupportedCheckpoint('Foreign physical card') from None
            if fast_metadata:
                # No negative count; total remaining must equal only the allowed remainder.
                valid=min(remaining)>=0 and sum(remaining)==sum(remaining[k] for k in cat.missing_indices)
            else:
                valid=all(n==0 or n>0 and allowed for n,allowed in zip(remaining,cat.missing_allowed))
            require(valid,'Physical inventory mismatch')
            if fast_boundary:
                if stadium_idx is not None:stadium_missing+=remaining[stadium_idx]
            elif b.stadium is not None:
                k=ids[b.stadium];missing_total[k]+=remaining[k]
        else:
            try:present=Counter(ids[c] for c in physical)
            except (KeyError,TypeError):raise UnsupportedCheckpoint('Foreign physical card') from None
            roster=cat.counts[i]
            missing=roster-present
            require(not (present-roster) and all(cards[k].kind in ('supporter','stadium') for k in missing),'Physical inventory mismatch')
            missing_total.update(missing)
        require(type(p.stadium_action_used) is bool and (not p.stadium_action_used or cat.rotation_present),'Unsupported rotation state')
        require(p.draw_stadiums_used<=DRAW_STADIUMS.keys(),'Unsupported stadium use state')
        require(all(c.kind=='tool' and c.effect in TOOL_RULES for c in p.discarded_tools),'Invalid tool discard')
        for m in mons:
            state=vars(m)
            require(type(m) is InPlay and state.keys()==_MON_DEFAULT.keys() and
                (all(map(eq,_MON_GET(state),_MON_VALUES)) if fast_state_checks else all(state[k]==v for k,v in _MON_OTHER)),'Unsupported in-play effect')
            if fast_boundary:
                for flag,expected in expected_flags:
                    require(getattr(m,flag) is expected,'Unsupported continuous modifier state')
            else:
                require(all(type(getattr(m,flag)) is bool and getattr(m,flag)==bool(b.stadium and FIELD_HP_PROFILES.get(b.stadium.effect,(None,))[0]==flag) for flag in FIELD_HP_FLAGS),'Unsupported continuous modifier state')
            require(type(m.status) is str and m.status in ('','asleep') and type(m.sleep_coins) is int
                    and m.sleep_coins in (1,2) and (m.status=='asleep' or m.sleep_coins==1)
                    and (m is p.active or not m.status)
                    and not (m.status and (m.ability=='immunity' or Battle.steel_apron_protects(m))),'Unsupported temporary state')
            require(m.tool is None or m.tool.kind=='tool' and m.tool.effect in TOOL_RULES,'Unsupported attached tool')
            require(type(m.damage) is int and 0<=m.damage<m.max_hp and len(m.energy)<=256 and -1<=m.ability_used_turn<b.turn and
                type(m.energy) is list and all(type(e) is str and e in KINDS for e in m.energy) and -1<=m.entered_at<=b.turn and -1<=m.entered_active_at<=b.turn and -1<=m.evolved_at<=b.turn and
                m.card.kind=='pokemon' and valid_stack(m,cat,i), 'Unsupported in-play values')
        if cat.skip_rosters[i]:require(sum(m.card.stage==2 and len(m.pre_evolutions)==1 for m in mons)<=sum(c.kind=='item' and c.effect==SKIP_OPERATION for c in p.discarded_items),'Skipped stack without consumed item')
    if fast_boundary and fast_validation:
        require(stadium_idx is None or stadium_missing>0,'Stadium inventory mismatch')
    else:
        require(b.stadium is None or missing_total[ids[b.stadium]]>0,'Stadium inventory mismatch')
    if profile is not None:profile['dynamic_validation']=perf_counter()-t
    return cat if prepared else (cards,ids)

def resource_width(b):
    """Fixed for one continuation; source categories remain unchanged.

    Extra attached/discarded resources are transported independently of the
    source list. Existing checkpoints retain their original frame layout.
    """
    extra=KINDS[LEGACY_RESOURCE_WIDTH:]
    return MAX_RESOURCE_WIDTH if any(
        any(p.energy_discard[e] for e in extra) or
        any(e in extra for m in p.all_in_play() for e in m.energy)
        for p in b.players) else LEGACY_RESOURCE_WIDTH

def player_row(p,ids,*,out=None,fast=False,width=LEGACY_RESOURCE_WIDTH):
    if width not in (LEGACY_RESOURCE_WIDTH,MAX_RESOURCE_WIDTH):raise ValueError('Invalid resource width')
    zone=p.energy_types[0]
    discarded=map(p.energy_discard.__getitem__,KINDS[:width]) if fast else (p.energy_discard[e] for e in KINDS[:width])
    result=[IDS[zone],p.points,p.turns_taken,int(p.energy_used),int(p.retreated),int(p.zone_energy is not None),len(p.energy_types),*(IDS[e] for e in p.energy_types),*([-1]*(3-len(p.energy_types))),-1 if p.zone_energy is None else IDS[p.zone_energy],IDS[p.zone_next],*discarded,int(p.supporter_used),p.retreat_discount,int(p.stadium_used)+2*int(p.stadium_action_used),sum(DRAW_STADIUMS[e] for e in p.draw_stadiums_used)]
    if out is not None:
        out.extend(result)
        result=out
    lookup=ids.__getitem__ if fast else None
    for seq in (p.deck,p.hand,p.discarded_pokemon,p.discarded_items,p.discarded_tools):
        if fast:
            result.append(len(seq));result.extend(map(lookup,seq))
        else:
            result.extend([len(seq),*(ids[c] for c in seq)])
    def mon(m):return [ids[m.card],m.damage,len(m.energy),*(IDS[e] for e in m.energy),m.entered_at,m.entered_active_at,m.evolved_at,m.ability_used_turn,m.sleep_coins if m.status else 0,-1 if m.tool is None else ids[m.tool],len(m.pre_evolutions),*(ids[c] for c in m.pre_evolutions)]
    result.append(int(p.active is not None))
    if p.active:result.extend(mon(p.active))
    result.append(len(p.bench))
    for m in p.bench:result.extend(mon(m))
    return result

def frame(b,ids,initial_coins,initial_words,width=LEGACY_RESOURCE_WIDTH):
    return [b.turn,b.current,b.first,-1 if b.winner is None else b.winner,int(b.finished),b.coin_count-initial_coins,b.rng.words-initial_words,-1 if b.stadium is None else ids[b.stadium],
            *player_row(b.players[0],ids,width=width),*player_row(b.players[1],ids,width=width)]

def tape_for(b):
    rng=Random();rng.setstate(b.rng.getstate())
    raw=rng.getrandbits(MAX_WORDS*32).to_bytes(MAX_WORDS*4,'little')
    return list(struct.unpack(f'<{MAX_WORDS}i',raw))

def encode_catalog(cards,lineage_map=None):
    lineage_map=lineage_map or {}
    out=[VERSION,len(cards)]
    names={name:i for i,name in enumerate(dict.fromkeys(c.name.casefold() for c in cards))}
    positions={c:i for i,c in enumerate(cards)}
    for c in cards:
        kind=TRAINERS.get((c.kind,c.effect),0)
        out.extend([kind,c.stage,names[c.name.casefold()],names.get(c.evolves_from.casefold(),-1),c.hp,c.points,c.retreat,CARD_IDS.get(c.element,0),CARD_IDS.get(c.second_type,-1),CARD_IDS[c.weakness] if c.weakness else -1,len(c.attacks),*MOBILITY.get(c.effect,(-2,0,0)),PASSIVE.get(c.ability,0),*STADIUM_RULES.get(c.effect,(0,0,0,0,0,0,0)),int(c.is_ex),int(Battle.targeted_search_matches('poke_mart_guy',c)),*HEAL_RULES.get(c.effect,(0,0,-1,-1,0)),*TOOL_RULES.get(c.effect,tool_rule()),int(c.name=='Pikachu ex'),search_mask(c),int(c.name in BLUE_NAMES)+2*int(c.name=='Araquanid'),*ABILITY_RULES.get(c.ability,(-1,0,0,0,0,0)),grant_mask(c),*GRANT_PROFILES.get(c.effect,(None,-1,0))[1:],int(c in VIRTUAL_CARDS),positions.get(VIRTUAL_PROFILES.get(c.ability),-1),hand_mask(c),transfer_mask(c),TRANSFER_PROFILES.get(c.effect,(None,None,-1))[2],*field_hp(c),SCOPED_PARAMETERS.get(c.effect,-1),names.get(lineage_map.get(c.evolves_from.casefold(),''),-1) if c.kind=='pokemon' and c.stage==2 else -1,filtered_mask(c),*filtered_rule(c)])
        for a in c.attacks:
            counts=Counter(a.cost)
            out.extend([len(a.cost),*(counts[e] for e in KINDS[:8]),a.damage,EFFECTS.index(a.effect),*COIN_RULES.get(a.effect,(0,0,-1,0,0)),*DAMAGE_RULES.get(a.effect,(0,0,0,0)),*DISCARD_RULES.get(a.effect,(0,0,-1)),*AFTER_RULES.get(a.effect,(0,0,0)),*RECOIL_RULES.get(a.effect,(0,0)),*ATTACH_ATTACKS.get(a.effect,(0,-1,0,0,0)),SEARCH_ATTACKS.get(a.effect,0),MOBILITY_ATTACKS.get(a.effect,0),*BENCH_GRANTS.get(a.effect,(0,-1)),SLEEP_RULES.get(a.effect,0)])
            delta=group_deltas(a.effect,c,cards);out.extend([len(delta),*delta,*hand_metric(a),ENTRY_PROFILES.get(a.effect,0),*GIFT_PROFILES.get(a.effect,(0,-1,0)),*RANDOM_BOARD_PROFILES.get(a.effect,(0,0)),RANDOM_BENCH_PROFILES.get(a.effect,0),REMOVE_HAND.get(a.effect,0)])
    return out

def pack(b,raw_array=False,cache=None,profile=None,rng_scratch=None,fast_bridge=True,rng_state=None,fast_validation=True,fast_metadata=True,fast_serialization=True,fast_state_checks=True,fast_inventory=True,fast_boundary=True):
    cat=preflight(b,cache,prepared=True,profile=profile,fast_validation=fast_validation,fast_metadata=fast_metadata,fast_state_checks=fast_state_checks,fast_inventory=fast_inventory,fast_boundary=fast_boundary);ids=cat.ids
    t=perf_counter() if profile is not None else 0
    direct=raw_array and fast_bridge
    out=cat.raw_prefix[:] if direct else list(cat.prefix)
    if profile is not None:profile['catalog_encoding']=perf_counter()-t;t=perf_counter()
    width=resource_width(b)
    if fast_serialization:
        state=[b.turn,b.current,b.first,-1 if b.stadium is None else ids[b.stadium],width]
        for p in b.players:player_row(p,ids,out=state,fast=True,width=width)
        state.append(MAX_WORDS)
    else:
        state=[b.turn,b.current,b.first,-1 if b.stadium is None else ids[b.stadium],width,*player_row(b.players[0],ids,width=width),*player_row(b.players[1],ids,width=width),MAX_WORDS]
    out.extend(array('i',state) if direct else state)
    if profile is not None:profile['state_serialization']=perf_counter()-t;t=perf_counter()
    if raw_array:
        rng=Random() if rng_scratch is None else rng_scratch;rng.setstate(b.rng.getstate() if rng_state is None else rng_state)
        if not direct:out=array('i',out)
        words=array('i');words.frombytes(rng.getrandbits(MAX_WORDS*32).to_bytes(MAX_WORDS*4,'little'))
        import sys
        if sys.byteorder!='little':words.byteswap()
        out.extend(words)
        if profile is not None:profile['rng_tape']=perf_counter()-t
        return out
    out.extend(tape_for(b))
    if profile is not None:profile['rng_tape']=perf_counter()-t
    return out

def best_attack(mon):
    if not mon.can_attack:return None
    paid=[a for a in mon.available_attacks if Battle.can_pay_energy(mon,a)]
    return max(paid,key=lambda a:a.damage+15*int(a.effect=='coin_bonus_30')) if paid else None

def switch_target(card,foe):
    stage,damaged,_=MOBILITY.get(card.effect,(-2,0,0))
    if stage==-2 or foe.active is None or stage>=0 and foe.active.card.stage!=stage:return None
    eligible=[m for m in foe.bench if not damaged or m.damage>0]
    return max(eligible,key=(lambda m:(m.damage,-(m.max_hp-m.damage))) if damaged else (lambda m:(len(m.energy),m.max_hp-m.damage)),default=None)

def heal_target(card,p):
    amount,mode,element,stage,group=HEAL_RULES.get(card.effect,(0,0,-1,-1,0))
    m=p.active
    if not amount:return None
    if group:return m if any(x.damage and KINDS[element] in x.energy for x in p.all_in_play()) else None
    return m if (m.damage or card.effect in ('big_malasada','center_lady') and m.has_special_condition) and (element<0 or m.card.element==KINDS[element]) and (stage<0 or m.card.stage==stage) else None

def own_switch_target(effect,p,foe):
    if effect=='blues_provocation' and any(m.card.name in BLUE_NAMES for m in p.all_in_play()):
        return min(foe.bench,key=lambda m:(m.max_hp-m.damage,m.card.points),default=None)
    if effect=='lana' and any(m.card.name=='Araquanid' for m in p.all_in_play()):
        return max(foe.bench,key=lambda m:(len(m.energy),m.max_hp-m.damage),default=None)
    if (effect=='skyla' and p.active.card.stage==1) or (effect=='lyra' and p.active.damage>0):
        return max(p.bench,key=lambda m:(len(m.energy),m.max_hp-m.damage),default=None)
    return None

def rising_target(p):
    if len({m.card.element for m in p.all_in_play()})<3 or not p.bench:return None
    return max(p.bench,key=lambda m:(len(m.energy),m.max_hp-m.damage))

def activate_family(b,p):
    for m in p.all_in_play():
        if b.finished:return
        effect=m.ability
        if m.ability_used_turn==b.turn:continue
        if effect=='energy_plunder' and any(x is not m and 'darkness' in x.energy for x in p.all_in_play()):
            b.use_ability(m)
        elif effect=='wash_out' and p.active.card.element=='water':
            for donor in p.bench:
                if donor.card.element=='water':
                    for _ in range(donor.energy.count('water')):b.use_ability(m,donor)
        elif effect in VIRTUAL_PROFILES:
            if len(p.hand)<10:b.use_ability(m)
        elif effect in ABILITY_RULES:
            zone,target,n,recoil,heal,draw=ABILITY_RULES[effect]
            if zone>=0 and p.energy_types[0]!=KINDS[zone]:continue
            if target==2 and p.active.card.element!=KINDS[zone]:continue
            if recoil and m.damage+recoil>=m.max_hp:continue
            if heal and not p.active.damage:continue
            if draw and (not p.deck or len(p.hand)>=10):continue
            b.use_ability(m)

def safe_strip_target(b,p,foe):
    # Existing reference selects the discard owner using dataclass equality,
    # not identity. Exclude ambiguous targets without mutating that reference.
    # The experimental pilot reports each exclusion; full action semantics for
    # those states are explicitly outside this contract.
    own=p.all_in_play();ambiguous=0
    for target in foe.all_in_play():
        if target.tool is None:continue
        if target in own:
            ambiguous+=1
            continue
        b.strip_ambiguous_targets+=ambiguous
        return target
    b.strip_ambiguous_targets+=ambiguous
    b.strip_ambiguous_actions+=int(ambiguous>0)
    return None

def pilot_turn(b):
    b.begin_turn();p=b.players[b.current];foe=b.players[1-b.current]
    stadium=next((c for c in p.hand if c.kind=='stadium' and (b.stadium is None or c.name.casefold()!=b.stadium.name.casefold())),None)
    if stadium is not None:
        b.play_stadium(stadium)
        if b.finished:b.end_turn();return
    if b.stadium is not None:
        flips,cap,*_=STADIUM_RULES[b.stadium.effect]
        if flips and p.deck and len(p.hand)<cap:b.use_stadium()
    supporter=next((c for c in p.hand if c.kind=='supporter' and (c.effect in ('research','copycat') or c.effect=='serenas_choice' and p.deck or switch_target(c,foe) is not None or c.effect=='leaf' and p.bench and p.active.can_retreat and best_attack(p.active) is None and p.active.card.retreat>0)),None)
    if supporter is not None:b.play_trainer(supporter,switch_target(supporter,foe))
    else:
        supporter=next((c for c in p.hand if c.kind=='supporter' and (heal_target(c,p) is not None or c.effect=='poke_mart_guy' and b.targeted_search_possible(c) or c.effect=='rising_star' and rising_target(p) is not None or own_switch_target(c.effect,p,foe) is not None or c.effect in SEARCH_TRAINERS and any(search_mask(x)&SEARCH_TRAINERS[c.effect] for x in p.deck) or grant_target(c.effect,p) is not None or c.effect in RESET_HAND and len(foe.hand)>max(0,RESET_HAND[c.effect]-foe.points) or filtered_possible(c.effect,p))),None)
        if supporter is not None:
            target=grant_target(supporter.effect,p) if supporter.effect in GRANT_PROFILES else rising_target(p) if supporter.effect=='rising_star' else own_switch_target(supporter.effect,p,foe) if supporter.effect in ('blues_provocation','skyla','lyra','lana') else None if supporter.effect in ('irida','poke_mart_guy',*SEARCH_TRAINERS,*RESET_HAND,*FILTERED_PROFILES) else p.active
            b.play_trainer(supporter,target)
    item=next((c for c in p.hand if c.kind=='item' and switch_target(c,foe) is not None),None)
    if item is not None:b.play_trainer(item,switch_target(item,foe))
    while any(c.kind=='pokemon' and c.stage==0 for c in p.deck):
        item=next((c for c in p.hand if c.effect=='pokeball'),None)
        if item is None:break
        b.play_trainer(item)
    if len(foe.hand)>3:
        red=next((c for c in p.hand if c.effect=='red_card'),None)
        if red is not None:b.play_trainer(red)
    # Reveal-only cards: private returned information deliberately unused by this fixed pilot.
    for c in tuple(p.hand):
        if ((c.effect=='hand_scope' and foe.hand) or
            (c.effect in ('pokedex','rotom_dex','mythical_slab') and p.deck) or
            (c.effect=='fishing_net' and any(Battle.fishing_net_matches(x) for x in p.discarded_pokemon))):
            b.play_trainer(c)
    for c in tuple(p.hand):
        if c.effect=='pokemon_flute' and len(foe.bench)<3 and any(x.kind=='pokemon' and x.stage==0 for x in foe.discarded_pokemon):
            b.play_trainer(c)
    for c in tuple(p.hand):
        if c.effect=='potion' and p.active.damage:b.play_trainer(c,p.active)
    for c in tuple(p.hand):
        if c.effect=='super_potion' and p.active.damage and p.active.energy:b.play_trainer(c,p.active)
    for effect in ('sweet_honey','lucky_ice_pop','big_malasada'):
        for _ in range(sum(c.effect==effect for c in p.hand)):
            c=next((c for c in p.hand if c.effect==effect),None)
            if c is not None and heal_target(c,p) is not None:b.play_trainer(c,p.active)
    for c in tuple(p.hand):
        if c.effect=='full_heal' and p.active.has_special_condition:b.play_trainer(c,p.active)
    for c in tuple(p.hand):
        if len(p.bench)<3 and c.kind=='pokemon' and c.stage==0:b.bench_basic(c)
    if p.turns_taken>1:
        if b.lineage is not None:
            line_map=dict(b.lineage)
            for m in p.all_in_play():
                if m.card.stage!=0 or m.entered_at==b.turn or m.evolved_at==b.turn:continue
                item=next((c for c in p.hand if c.kind=='item' and c.effect==SKIP_OPERATION),None)
                if item is None:break
                evo=next((c for c in p.hand if c.kind=='pokemon' and c.stage==2 and line_map.get(c.evolves_from.casefold(),'')==m.card.name.casefold() and c.hp>m.damage),None)
                if evo is not None:
                    b.rare_candy(item,m,evo,line_map)
                    if b.finished:b.end_turn();return
        for m in p.all_in_play():
            if m.entered_at==b.turn or m.evolved_at==b.turn:continue
            evo=next((c for c in p.hand if c.kind=='pokemon' and c.stage==m.card.stage+1 and c.evolves_from.casefold()==m.hand_parent() and c.hp>m.damage),None)
            if evo is not None:
                b.evolve(m,evo)
                if b.finished:b.end_turn();return
    for m in p.all_in_play():
        if m.tool is None:
            tool=next((c for c in p.hand if c.kind=='tool'),None)
            if tool is not None:b.equip_tool(tool,m)
    activate_family(b,p)
    if b.finished:b.end_turn();return
    for c in tuple(p.hand):
        if c.effect in STRIP_PROFILES:
            target=safe_strip_target(b,p,foe)
            if target is not None:
                b.play_trainer(c,target)
                if b.finished:b.end_turn();return
        elif c.effect in TRANSFER_PROFILES and TRANSFER_PROFILES[c.effect][0](p):
            b.play_trainer(c)
        elif c.effect in SCOPED_PARAMETERS:
            target=scoped_item_target(c.effect,p)
            if target is not None:
                b.play_trainer(c,target)
                if b.finished:b.end_turn();return
    if b.stadium and b.stadium.effect==ROTATION_OPERATION and p.zone_energy and not p.energy_used and not p.stadium_action_used and len(p.energy_types)>1 and p.active.card.has_type(p.zone_next) and not p.active.card.has_type(p.zone_energy):
        b.use_stadium()
    if not (b.turn==0 and b.current==b.first):b.attach(p.active)
    if b.finished:b.end_turn();return
    if p.active.can_retreat and best_attack(p.active) is None and p.bench:
        for c in tuple(p.hand):
            if c.kind=='item' and MOBILITY.get(c.effect,(-2,0,0))[2] and Battle.retreat_cost(p.active,p.bench,p.retreat_discount,b.stadium)>0:b.play_trainer(c)
    if p.active.can_retreat and best_attack(p.active) is None and len(p.active.energy)>=Battle.retreat_cost(p.active,p.bench,p.retreat_discount,b.stadium):
        choices=[(m,best_attack(m)) for m in p.bench]
        choices=[(m,a) for m,a in choices if a is not None]
        if choices:b.retreat(max(choices,key=lambda x:x[1].damage+15*int(x[1].effect=='coin_bonus_30'))[0])
    attack=best_attack(p.active)
    if attack:b.attack(attack)
    else:b.end_turn()

def rng_after(state,n,rng_scratch=None):
    rng=Random() if rng_scratch is None else rng_scratch;rng.setstate(state)
    if n:rng.getrandbits(n*32)
    return rng.getstate()

def reference(b,cache=None):
    _,ids=preflight(b,cache);start=b.coin_count;words=b.rng.words;state=b.rng.getstate()
    width=resource_width(b)
    trace=[frame(b,ids,start,words,width)]
    while not b.finished:
        pilot_turn(b);trace.append(frame(b,ids,start,words,width))
    consumed=trace[-1][6]
    if consumed>MAX_WORDS:raise ValueError('RNG tape exhausted')
    if rng_after(state,consumed)!=b.rng.getstate():raise ValueError('Unmodeled RNG consumption')
    return trace,b.rng.getstate()

class NativeRollout:
    def __init__(self,path):
        self.lib=ctypes.CDLL(str(path));self.fn=self.lib.rollout_830
        self.fn.argtypes=(ctypes.POINTER(ctypes.c_int32),ctypes.c_size_t,ctypes.POINTER(ctypes.c_int32),ctypes.c_size_t)
        self.fn.restype=ctypes.c_ssize_t
        self.out=(ctypes.c_int32*131072)()
        self.cache=CatalogCache();self.rng_scratch=Random(0)
    def __call__(self,b,profile=None,use_cache=True,reuse_rng=True,fast_bridge=True,fast_validation=True,fast_metadata=True,fast_serialization=True,fast_state_checks=True,fast_inventory=True,fast_boundary=True):
        from time import perf_counter
        t=perf_counter() if profile is not None else 0
        state=b.rng.getstate() if fast_bridge else None
        data=pack(b,raw_array=True,cache=self.cache if use_cache else None,profile=profile,rng_scratch=self.rng_scratch if reuse_rng else None,fast_bridge=fast_bridge,rng_state=state,fast_validation=fast_validation,fast_metadata=fast_metadata,fast_serialization=fast_serialization,fast_state_checks=fast_state_checks,fast_inventory=fast_inventory,fast_boundary=fast_boundary)
        if profile is not None:profile['preflight_pack_rng']=perf_counter()-t;t=perf_counter()
        if data.itemsize!=4:raise ValueError('Unsupported int32 buffer')
        arr=(ctypes.c_int32*len(data)).from_buffer(data)
        n=self.fn(arr,len(arr),self.out,len(self.out))
        if profile is not None:profile['native_call']=perf_counter()-t;t=perf_counter()
        if not 0<n<=len(self.out):raise ValueError('Native state rejected')
        i=0;frames=[]
        while i<n:
            size=self.out[i];i+=1
            if size<7 or size>n-i:raise ValueError('Invalid trace boundary')
            part=self.out[i:i+size];frames.append(part if fast_bridge else list(part));i+=size
        if len(frames)>MAX_TURNS+1 or frames[-1][4]!=1 or not 0<=frames[-1][5]<=frames[-1][6] or not 0<=frames[-1][6]<=MAX_WORDS:
            raise ValueError('Native incomplete result')
        result=frames,rng_after(b.rng.getstate() if state is None else state,frames[-1][6],self.rng_scratch if reuse_rng else None)
        if profile is not None:profile['decode_rng_restore']=perf_counter()-t
        return result

def fixture(seed,prefix=0,*,multi=False):
    """Synthetic, not competitive/meta decks; initialization uses real Python Battle."""
    rng=Random(seed^535_000)
    decks=[];zones=[]
    for side in (0,1):
        zone=rng.choice(KINDS[:8]);zones.append(zone);deck=[]
        all_trainers=list(FIXTURE_TRAINERS);cohort=seed%(len(all_trainers)+1)
        trainer_keys=[] if cohort==0 else [all_trainers[(cohort-1+j)%len(all_trainers)] for j in range(5)]
        if cohort==28:trainer_keys[-1]=('item','full_heal')
        if cohort==30:trainer_keys[-1]=('supporter','serenas_choice')
        for i in range(10-len(trainer_keys)):
            attacks=[]
            for j in range(1+rng.randrange(2)):
                cost=tuple(rng.choice((zone,'colorless')) for _ in range(rng.randrange(5)))
                damage=rng.randrange(0,91,10);effect=rng.choice(FIXTURE_EFFECTS)
                while effect in ATTACH_ATTACKS and ATTACH_ATTACKS[effect][2]==2 and KINDS[ATTACH_ATTACKS[effect][1]]!=zone:effect=rng.choice(FIXTURE_EFFECTS)
                if effect in SEARCH_ATTACKS or effect in BENCH_GRANTS or effect=='teleport':damage=0
                mode,n,element=DISCARD_RULES.get(effect,(0,0,-1))
                if mode==1:cost=(KINDS[element],)*n
                if seed%16==0:damage,effect=0,''  # explicit turn-limit draw
                attacks.append(Attack(f'fixture-{side}-{i}-{j}',cost,damage,effect))
            stage=(i%3 if seed%4 else 0)
            named=('tool','light_ball') in trainer_keys
            parent=('Pikachu ex' if named and i==1 else f'Fixture {side}-{i-1}') if stage else ''
            name='Pikachu ex' if named and i==0 else f'Fixture {side}-{i}'+(' ex' if i%3==2 and seed%2 else '')
            # Controlled synthetic search targets; parent identities preserve evolution links.
            if not named and i==0:name=('Eevee','Rockruff','Type: Null','Venusaur','Araquanid')[seed%5]
            if not named and i==1 and stage:
                parent=('Eevee','Rockruff','Type: Null','Venusaur','Araquanid')[seed%5]
                if seed%5==2:name='Silvally'
            c=Card(f'{side}-{i}',name,'pokemon',stage=stage,evolves_from=parent,hp=rng.randrange(50,151,10),
                points=rng.choice((1,1,1,2,3)),element=zone if seed%3==0 else rng.choice(KINDS),weakness=rng.choice(('',*KINDS)),
                retreat=rng.randrange(3),attacks=tuple(attacks),ability=FIXTURE_PASSIVES[(seed+i+side)%len(FIXTURE_PASSIVES)] if seed%4 and (i%3==0 or seed%5==0) else '')
            if (seed+i+side)%3==0:
                from dataclasses import replace
                secondary=CARD_TYPES[(CARD_IDS[c.element]+1+(seed+i)% (len(CARD_TYPES)-1))%len(CARD_TYPES)]
                c=replace(c,second_type=secondary,tags=('dual_type',))
            elif (seed+i+side)%4==0:
                from dataclasses import replace
                c=replace(c,tags=(('ancient','future','ultra_beasts')[i%3],))
            deck.extend((c,c))
        if trainer_keys:
            for k,e in trainer_keys:
                c=Card(f'{side}-{e}',{'super_potion':'Super Potion','max_repel':'Max Repel','full_heal':'Full Heal'}.get(e,f'Fixture {side}-{e}'),k,effect=e)
                deck.extend((c,c))
        decks.append(deck)
    configured=[(z,) for z in zones]
    if multi:
        sampler=Random(seed^780_000)
        for i,z in enumerate(zones):
            configured[i]=(z,*sampler.sample([e for e in KINDS[:8] if e!=z],1+(seed+i)%2))
    def fresh():return CountedBattle(*decks,*configured,seed=seed,force_first=seed%2)
    b=fresh()
    for _ in range(prefix):
        pilot_turn(b)
        if b.finished:return fresh()
    return b

def digest(result):
    trace,rng=result
    return hashlib.sha256(json.dumps([trace,rng],separators=(',',':'),allow_nan=False).encode()).hexdigest()



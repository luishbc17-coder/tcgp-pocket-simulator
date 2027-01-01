"""Full native continuation research contract; no app integration.

Input is an actual Python Battle between-turn checkpoint. Scope: mono-energy decks with ordinary evolutions and parameterized trainer and mobility effects, no abilities/tools/stadium,
and parameterized fixed/board/energy-based coin attacks. A deterministic test pilot drives both backends, NOT the standard IA.
"""
import ctypes
import struct
from array import array
import hashlib
import json
from collections import Counter
from dataclasses import fields
from random import Random
from battle_engine import Attack,Battle,Card,InPlay,Player,MAX_TURNS

KINDS=('grass','fire','water','lightning','psychic','fighting','darkness','metal','colorless')
IDS={v:i for i,v in enumerate(KINDS)}
VERSION=585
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
}
# Discard mode: 0 none, 1 typed, 2 random units, 3 all. Typed cost is validated.
DISCARD_RULES={'discard_self_fire_1':(1,1,IDS['fire']),'discard_self_fire_2':(1,2,IDS['fire']),
 'discard_self_lightning_1':(1,1,IDS['lightning']),'discard_2_lightning':(1,2,IDS['lightning']),
 'discard_1_self_random':(2,1,-1),'discard_2_self_random':(2,2,-1),'discard_all_self_energy':(3,0,-1)}
# Post-hit nonlethal self-effects: healing, own draw, opposing draw.
AFTER_RULES={'sunny_wind':(20,0,0),'dual_draw':(0,1,1)}
EFFECTS=(*EFFECTS,*DAMAGE_RULES,*DISCARD_RULES,*AFTER_RULES)
PASSIVE={'':0,'jumping_coach':1}
TRAINERS={('supporter','research'):1,('item','potion'):2,('item','pokeball'):3,('supporter','serenas_choice'):4,('supporter','copycat'):5,('item','x_speed'):6,('item','red_card'):7,('item','super_potion'):8,('supporter','sabrina'):9,('supporter','cyrus'):10,('item','repel'):11,('item','max_repel'):12,('supporter','leaf'):13,('stadium','abandoned_station'):14,('stadium','arcade'):15,('stadium','hiking_trail'):16,('stadium','soothing_shore'):17,('stadium','training_area'):18,('stadium','peculiar_plaza'):19,('item','sweet_honey'):20,('item','lucky_ice_pop'):21,('item','big_malasada'):22,('item','full_heal'):23,('supporter','center_lady'):24,('supporter','erika'):25,('supporter','lillie'):26,('supporter','irida'):27,('supporter','poke_mart_guy'):28,('supporter','rising_star'):29}
# (draw flips, hand cap, draw count or zero=fill, end floor, water heal, psychic retreat, stage1 damage)
STADIUM_RULES={'abandoned_station':(1,10,1,0,0,0,0),'arcade':(3,7,0,0,0,0,0),'hiking_trail':(0,0,0,3,0,0,0),'soothing_shore':(0,0,0,0,20,0,0),'training_area':(0,0,0,0,0,0,10),'peculiar_plaza':(0,0,0,0,0,2,0)}
# heal amount, mode (0 fixed, 1 heads until tails, 2 return on heads), required element, stage, group
HEAL_RULES={'sweet_honey':(20,1,-1,-1,0),'lucky_ice_pop':(20,2,-1,-1,0),
 'big_malasada':(10,0,-1,-1,0),'center_lady':(30,0,-1,-1,0),
 'erika':(50,0,IDS['grass'],-1,0),'lillie':(60,0,-1,2,0),'irida':(40,0,IDS['water'],-1,1)}
DRAW_STADIUMS={e:1<<TRAINERS[('stadium',e)] for e,r in STADIUM_RULES.items() if r[0]}
# Shared mobility parameters: required opposing stage (-1 any, -2 no switch),
# damaged-only target, retreat discount. No card-specific transition implementation.
MOBILITY={'sabrina':(-1,0,0),'cyrus':(-1,1,0),'repel':(0,0,0),'max_repel':(2,0,0),'x_speed':(-2,0,1),'leaf':(-2,0,2)}

class UnsupportedCheckpoint(ValueError):pass

class CountedRandom(Random):
    def __init__(self):
        super().__init__(0);self.words=0
    def getrandbits(self,k):
        if not 1<=k<=32:raise ValueError('Unsupported RNG width')
        self.words+=1
        return super().getrandbits(k)

class CountedBattle(Battle):
    def __init__(self,*args,**kwargs):
        self.coin_count=0
        super().__init__(*args,**kwargs)
        rng=CountedRandom();rng.setstate(self.rng.getstate());self.rng=rng
    def _effect_coin(self,owner,source):
        self.coin_count+=1
        return super()._effect_coin(owner,source)

def require(ok,message):
    if not ok:raise UnsupportedCheckpoint(message)

def validate_card(c):
    if (c.kind,c.effect) in TRAINERS:
        require(type(c) is Card and not c.tags and not c.ability and not c.attacks,'Unsupported trainer metadata')
        return
    require(type(c) is Card and c.kind=='pokemon' and c.stage in (0,1,2) and bool(c.evolves_from)==bool(c.stage) and
        c.ability in PASSIVE and not c.effect and not c.tags and not c.second_type and
        type(c.hp) is int and 1<=c.hp<=500 and type(c.points) is int and 1<=c.points<=3 and
        type(c.retreat) is int and 0<=c.retreat<=10 and c.element in IDS and
        (not c.weakness or c.weakness in IDS) and 1<=len(c.attacks)<=4,'Unsupported card')
    for a in c.attacks:
        require(type(a) is Attack and a.effect in EFFECTS and
            type(a.damage) is int and 0<=a.damage<=500 and type(a.cost) is tuple and
            len(a.cost)<=10 and all(e in IDS for e in a.cost),'Unsupported attack')
        mode,n,element=DISCARD_RULES.get(a.effect,(0,0,-1))
        require(mode!=1 or a.cost.count(KINDS[element])>=n,'Typed discard cost not guaranteed')

def catalog(b):
    cards=list(dict.fromkeys(c for p in b.players for c in p.starting_roster))
    for c in cards:validate_card(c)
    require(1<=len(cards)<=80,'Catalog size')
    return cards,{c:i for i,c in enumerate(cards)}

def preflight(b):
    require(type(b) is CountedBattle and MAX_TURNS==30 and not b.finished and not b._in_turn
            and b.winner is None and type(b.rng) is CountedRandom and
            0<=b.turn<MAX_TURNS and b.current==(b.first+b.turn)%2,'Unsupported checkpoint boundary')
    cards,ids=catalog(b)
    require(b.stadium is None or b.stadium in ids and b.stadium.effect in STADIUM_RULES,'Unsupported stadium')
    missing_total=Counter()
    supported={'deck','energy_types','hand','active','bench','points','turns_taken','energy_used','retreated',
               'supporter_used','retreat_discount','stadium_used','draw_stadiums_used','discarded_items','energy_discard','discarded_pokemon','zone_energy','zone_next','starting_roster'}
    mon_fields={'card','damage','energy','entered_at','entered_active_at','evolved_at','pre_evolutions'}
    for p in b.players:
        require(type(p) is Player and len(p.energy_types)==1 and p.energy_types[0] in KINDS[:8],'Unsupported energy zone')
        zone=p.energy_types[0];default=Player([],p.energy_types)
        require(set(vars(p))==set(vars(default)) and all(getattr(p,f.name)==getattr(default,f.name)
            for f in fields(Player) if f.name not in supported),'Unsupported player effect state')
        require(p.zone_next==zone and p.zone_energy in (None,zone) and p.active is not None and
                len(p.bench)<=3 and len(p.hand)<=10 and 0<=p.points<3 and 0<=p.turns_taken<=30 and 0<=p.retreat_discount<=40,'Invalid board')
        require(all(k==zone or v==0 for k,v in p.energy_discard.items()) and 0<=p.energy_discard[zone]<=60,'Unsupported discarded energy')
        physical=[*p.deck,*p.hand,*p.discarded_pokemon,*p.discarded_items,*[c for m in p.all_in_play() for c in (*m.pre_evolutions,m.card)]]
        present,roster=Counter(physical),Counter(p.starting_roster)
        require(not (present-roster) and all(c.kind in ('supporter','stadium') for c in roster-present) and
                all(c in ids for c in physical),'Physical inventory mismatch')
        missing_total.update(roster-present)
        require(p.draw_stadiums_used<=DRAW_STADIUMS.keys(),'Unsupported stadium use state')
        for m in p.all_in_play():
            default_mon=InPlay(m.card)
            require(type(m) is InPlay and set(vars(m))==set(vars(default_mon)) and
                all(getattr(m,f.name)==getattr(default_mon,f.name) for f in fields(InPlay) if f.name not in mon_fields),
                'Unsupported in-play effect')
            require(type(m.damage) is int and 0<=m.damage<m.max_hp and len(m.energy)<=30 and
                all(e==zone for e in m.energy) and -1<=m.entered_at<=b.turn and -1<=m.entered_active_at<=b.turn and -1<=m.evolved_at<=b.turn and
                len(m.pre_evolutions)==m.card.stage and all(c.kind=='pokemon' and c.stage==k for k,c in enumerate(m.pre_evolutions)) and
                all(child.evolves_from.casefold()==parent.name.casefold() for parent,child in zip(m.pre_evolutions,(*m.pre_evolutions[1:],m.card))), 'Unsupported in-play values')
    require(b.stadium is None or missing_total[b.stadium]>0,'Stadium inventory mismatch')
    return cards,ids

def player_row(p,ids):
    zone=p.energy_types[0]
    result=[IDS[zone],p.points,p.turns_taken,int(p.energy_used),int(p.retreated),int(p.zone_energy is not None),p.energy_discard[zone],int(p.supporter_used),p.retreat_discount,int(p.stadium_used),sum(DRAW_STADIUMS[e] for e in p.draw_stadiums_used)]
    for seq in (p.deck,p.hand,p.discarded_pokemon,p.discarded_items):
        result.extend([len(seq),*(ids[c] for c in seq)])
    def mon(m):return [ids[m.card],m.damage,len(m.energy),m.entered_at,m.entered_active_at,m.evolved_at,len(m.pre_evolutions),*(ids[c] for c in m.pre_evolutions)]
    result.append(int(p.active is not None))
    if p.active:result.extend(mon(p.active))
    result.append(len(p.bench))
    for m in p.bench:result.extend(mon(m))
    return result

def frame(b,ids,initial_coins,initial_words):
    return [b.turn,b.current,b.first,-1 if b.winner is None else b.winner,int(b.finished),b.coin_count-initial_coins,b.rng.words-initial_words,-1 if b.stadium is None else ids[b.stadium],
            *player_row(b.players[0],ids),*player_row(b.players[1],ids)]

def tape_for(b):
    rng=Random();rng.setstate(b.rng.getstate())
    raw=rng.getrandbits(MAX_WORDS*32).to_bytes(MAX_WORDS*4,'little')
    return list(struct.unpack(f'<{MAX_WORDS}i',raw))

def pack(b,raw_array=False):
    cards,ids=preflight(b)
    out=[VERSION,len(cards)]
    names={name:i for i,name in enumerate(dict.fromkeys(c.name.casefold() for c in cards))}
    for c in cards:
        kind=TRAINERS.get((c.kind,c.effect),0)
        out.extend([kind,c.stage,names[c.name.casefold()],names.get(c.evolves_from.casefold(),-1),c.hp,c.points,c.retreat,IDS.get(c.element,0),IDS[c.weakness] if c.weakness else -1,len(c.attacks),*MOBILITY.get(c.effect,(-2,0,0)),PASSIVE.get(c.ability,0),*STADIUM_RULES.get(c.effect,(0,0,0,0,0,0,0)),int(c.is_ex),int(Battle.targeted_search_matches('poke_mart_guy',c)),*HEAL_RULES.get(c.effect,(0,0,-1,-1,0))])
        for a in c.attacks:
            mask=0
            for e in a.cost:
                if e!='colorless':mask|=1<<IDS[e]
            out.extend([len(a.cost),mask,a.damage,EFFECTS.index(a.effect),*COIN_RULES.get(a.effect,(0,0,-1,0,0)),*DAMAGE_RULES.get(a.effect,(0,0,0,0)),*DISCARD_RULES.get(a.effect,(0,0,-1)),*AFTER_RULES.get(a.effect,(0,0,0))])
    out.extend([b.turn,b.current,b.first,-1 if b.stadium is None else ids[b.stadium],*player_row(b.players[0],ids),*player_row(b.players[1],ids),MAX_WORDS])
    if raw_array:
        rng=Random();rng.setstate(b.rng.getstate());out=array('i',out)
        words=array('i');words.frombytes(rng.getrandbits(MAX_WORDS*32).to_bytes(MAX_WORDS*4,'little'))
        import sys
        if sys.byteorder!='little':words.byteswap()
        out.extend(words);return out
    out.extend(tape_for(b));return out

def best_attack(mon):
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
    if group:return m if p.energy_types[0]==KINDS[element] and any(x.damage and x.energy for x in p.all_in_play()) else None
    return m if m.damage and (element<0 or m.card.element==KINDS[element]) and (stage<0 or m.card.stage==stage) else None

def rising_target(p):
    if len({m.card.element for m in p.all_in_play()})<3 or not p.bench:return None
    return max(p.bench,key=lambda m:(len(m.energy),m.max_hp-m.damage))

def pilot_turn(b):
    b.begin_turn();p=b.players[b.current];foe=b.players[1-b.current]
    stadium=next((c for c in p.hand if c.kind=='stadium' and (b.stadium is None or c.name.casefold()!=b.stadium.name.casefold())),None)
    if stadium is not None:b.play_stadium(stadium)
    if b.stadium is not None:
        flips,cap,*_=STADIUM_RULES[b.stadium.effect]
        if flips and p.deck and len(p.hand)<cap:b.use_stadium()
    supporter=next((c for c in p.hand if c.kind=='supporter' and (c.effect in ('research','copycat') or c.effect=='serenas_choice' and p.deck or switch_target(c,foe) is not None or c.effect=='leaf' and p.bench and best_attack(p.active) is None and p.active.card.retreat>0)),None)
    if supporter is not None:b.play_trainer(supporter,switch_target(supporter,foe))
    else:
        supporter=next((c for c in p.hand if c.kind=='supporter' and (heal_target(c,p) is not None or c.effect=='poke_mart_guy' and b.targeted_search_possible(c) or c.effect=='rising_star' and rising_target(p) is not None)),None)
        if supporter is not None:
            target=rising_target(p) if supporter.effect=='rising_star' else None if supporter.effect in ('irida','poke_mart_guy') else p.active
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
    for c in tuple(p.hand):
        if c.effect=='potion' and p.active.damage:b.play_trainer(c,p.active)
    for c in tuple(p.hand):
        if c.effect=='super_potion' and p.active.damage and p.active.energy:b.play_trainer(c,p.active)
    for effect in ('sweet_honey','lucky_ice_pop','big_malasada'):
        for _ in range(sum(c.effect==effect for c in p.hand)):
            c=next((c for c in p.hand if c.effect==effect),None)
            if c is not None and heal_target(c,p) is not None:b.play_trainer(c,p.active)
    for c in tuple(p.hand):
        if len(p.bench)<3 and c.kind=='pokemon' and c.stage==0:b.bench_basic(c)
    if p.turns_taken>1:
        for m in p.all_in_play():
            if m.entered_at==b.turn or m.evolved_at==b.turn:continue
            evo=next((c for c in p.hand if c.kind=='pokemon' and c.stage==m.card.stage+1 and c.evolves_from.casefold()==m.hand_parent() and c.hp>m.damage),None)
            if evo is not None:b.evolve(m,evo)
    if not (b.turn==0 and b.current==b.first):b.attach(p.active)
    if best_attack(p.active) is None and p.bench:
        for c in tuple(p.hand):
            if c.kind=='item' and MOBILITY.get(c.effect,(-2,0,0))[2] and Battle.retreat_cost(p.active,p.bench,p.retreat_discount,b.stadium)>0:b.play_trainer(c)
    if best_attack(p.active) is None and len(p.active.energy)>=Battle.retreat_cost(p.active,p.bench,p.retreat_discount,b.stadium):
        choices=[(m,best_attack(m)) for m in p.bench]
        choices=[(m,a) for m,a in choices if a is not None]
        if choices:b.retreat(max(choices,key=lambda x:x[1].damage+15*int(x[1].effect=='coin_bonus_30'))[0])
    attack=best_attack(p.active)
    if attack:b.attack(attack)
    else:b.end_turn()

def rng_after(state,n):
    rng=Random();rng.setstate(state)
    if n:rng.getrandbits(n*32)
    return rng.getstate()

def reference(b):
    _,ids=preflight(b);start=b.coin_count;words=b.rng.words;state=b.rng.getstate()
    trace=[frame(b,ids,start,words)]
    while not b.finished:
        pilot_turn(b);trace.append(frame(b,ids,start,words))
    consumed=trace[-1][6]
    if consumed>MAX_WORDS:raise ValueError('RNG tape exhausted')
    if rng_after(state,consumed)!=b.rng.getstate():raise ValueError('Unmodeled RNG consumption')
    return trace,b.rng.getstate()

class NativeRollout:
    def __init__(self,path):
        self.lib=ctypes.CDLL(str(path));self.fn=self.lib.rollout_585
        self.fn.argtypes=(ctypes.POINTER(ctypes.c_int32),ctypes.c_size_t,ctypes.POINTER(ctypes.c_int32),ctypes.c_size_t)
        self.fn.restype=ctypes.c_ssize_t
        self.out=(ctypes.c_int32*65536)()
    def __call__(self,b,profile=None):
        from time import perf_counter
        t=perf_counter() if profile is not None else 0
        data=pack(b,raw_array=True)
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
            frames.append(list(self.out[i:i+size]));i+=size
        if len(frames)>MAX_TURNS+1 or frames[-1][4]!=1 or not 0<=frames[-1][5]<=frames[-1][6] or not 0<=frames[-1][6]<=MAX_WORDS:
            raise ValueError('Native incomplete result')
        result=frames,rng_after(b.rng.getstate(),frames[-1][6])
        if profile is not None:profile['decode_rng_restore']=perf_counter()-t
        return result

def fixture(seed,prefix=0):
    """Synthetic, not competitive/meta decks; initialization uses real Python Battle."""
    rng=Random(seed^535_000)
    decks=[];zones=[]
    for side in (0,1):
        zone=rng.choice(KINDS[:8]);zones.append(zone);deck=[]
        all_trainers=list(TRAINERS);cohort=seed%(len(all_trainers)+1)
        trainer_keys=[] if cohort==0 else [all_trainers[(cohort-1+j)%len(all_trainers)] for j in range(5)]
        if cohort==28:trainer_keys[-1]=('item','full_heal')
        for i in range(10-len(trainer_keys)):
            attacks=[]
            for j in range(1+rng.randrange(2)):
                cost=tuple(rng.choice((zone,'colorless')) for _ in range(rng.randrange(5)))
                damage=rng.randrange(0,91,10);effect=rng.choice(EFFECTS)
                mode,n,element=DISCARD_RULES.get(effect,(0,0,-1))
                if mode==1:cost=(KINDS[element],)*n
                if seed%16==0:damage,effect=0,''  # explicit turn-limit draw
                attacks.append(Attack(f'fixture-{side}-{i}-{j}',cost,damage,effect))
            stage=(i%3 if seed%4 else 0)
            parent=f'Fixture {side}-{i-1}' if stage else ''
            c=Card(f'{side}-{i}',f'Fixture {side}-{i}'+(' ex' if i%3==2 and seed%2 else ''),'pokemon',stage=stage,evolves_from=parent,hp=rng.randrange(50,151,10),
                points=rng.choice((1,1,1,2,3)),element=rng.choice(KINDS),weakness=rng.choice(('',*KINDS)),
                retreat=rng.randrange(3),attacks=tuple(attacks),ability='jumping_coach' if seed%4 and i%3==0 else '')
            deck.extend((c,c))
        if trainer_keys:
            for k,e in trainer_keys:
                c=Card(f'{side}-{e}',{'super_potion':'Super Potion','max_repel':'Max Repel','full_heal':'Full Heal'}.get(e,f'Fixture {side}-{e}'),k,effect=e)
                deck.extend((c,c))
        decks.append(deck)
    def fresh():return CountedBattle(*decks,(zones[0],),(zones[1],),seed=seed,force_first=seed%2)
    b=fresh()
    for _ in range(prefix):
        pilot_turn(b)
        if b.finished:return fresh()
    return b

def digest(result):
    trace,rng=result
    return hashlib.sha256(json.dumps([trace,rng],separators=(',',':'),allow_nan=False).encode()).hexdigest()



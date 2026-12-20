"""Opt-in early-turn trainer alternatives. Defer means run the original policy.
All targets are public; Sabrina uses the engine's default opponent-choice proxy.
No change to historical agents, and no card-specific model memorization by ID.
"""
from dataclasses import replace
from action_learning import _clip

TACTIC_FEATURES=('defer','misty','cyrus','sabrina','heal','tool','target_active','target_hp','target_energy','target_points','heal_amount','hp_bonus','survival_crossing','damage_before','damage_after','ko_after','finish_after','threat_before','threat_after','ready_after','future_value','own_hand','supporter_cost','energy_zone_match')
TACTIC_EFFECTS=('misty','cyrus','sabrina','center_lady','potion','irida','giant_cape','elegant_cape')
BUCKETS=('energy','retreat','supporter','supporter','tactic:misty','tactic:control','tactic:heal','tactic:tool','tactic:control','tactic:tool')

def tactic_options(b,p):
    if b.finished or not p.active or p.trainer_locked:return []
    foe=b.players[1-b.current]
    if not foe.active:return []
    out=[];seen=set()
    for i,c in enumerate(p.hand):
        e=c.effect
        if e not in TACTIC_EFFECTS or e in seen:continue
        if c.kind=='supporter' and p.supporter_used or c.kind=='item' and p.item_locked:continue
        seen.add(e)
        if e=='misty' and c.kind=='supporter' and 'water' in p.energy_types:
            out.extend((i,j) for j,m in enumerate(p.all_in_play()) if m.card.has_type('water'))
        elif e=='cyrus' and c.kind=='supporter':
            out.extend((i,j+1) for j,m in enumerate(foe.bench) if m.damage>0 and not any(x==m for x in foe.bench[:j]))
        elif e=='sabrina' and c.kind=='supporter' and foe.bench:out.append((i,-1))
        elif e=='irida' and c.kind=='supporter' and any(m.damage and 'water' in m.energy for m in p.all_in_play()):out.append((i,0))
        elif e in ('center_lady','potion') and c.kind==('supporter' if e=='center_lady' else 'item'):
            out.extend((i,j) for j,m in enumerate(p.all_in_play()) if m.damage>0 or (e=='center_lady' and m.has_special_condition))
        elif e in ('giant_cape','elegant_cape') and c.kind=='tool' and not b.tools_locked():
            out.extend((i,j) for j,m in enumerate(p.all_in_play()) if not m.tool and (e!='elegant_cape' or m.card.stage==1))
    return out

def effect_group(e):
    return 'control' if e in ('cyrus','sabrina') else 'heal' if e in ('center_lady','potion','irida') else 'tool' if e in ('giant_cape','elegant_cape') else e

def target(b,p,choice):
    i,j=choice;c=p.hand[i];foe=b.players[1-b.current]
    if c.effect=='sabrina':return c,max(foe.bench,key=lambda m:(len(m.energy),m.max_hp-m.damage))
    return c,(foe if c.effect=='cyrus' else p).all_in_play()[j]

def tactic_name(b,p,choice):
    if choice is None:return 'Política calibrada (adiar)'
    c,m=target(b,p,choice);return f'{c.name} → {m.card.name}'

def execute_tactic(b,p,choice):
    if choice is None:return
    if tuple(choice) not in tactic_options(b,p):raise ValueError('Ação tática ilegal')
    c,m=target(b,p,choice)
    if c.kind=='tool':b.equip_tool(c,m)
    elif c.effect in ('sabrina','irida'):b.play_trainer(c)
    else:b.play_trainer(c,target=m)

def tactic_vector(pilot,b,p,choice):
    foe=b.players[1-b.current];a=p.active;enemy=foe.active
    c,m=target(b,p,choice) if choice is not None else (None,a)
    e=c.effect if c else '';projected=a;defender=enemy;bench=list(p.bench)
    heal=bonus=0
    if e in ('cyrus','sabrina'):defender=m
    elif e=='misty':
        # One extra Water is a planning proxy, not a guaranteed coin result.
        z=replace(m,energy=[*m.energy,'water'])
        if m is a:projected=z
        else:bench=[z if x is m else x for x in bench]
    elif e=='irida':
        heal=sum(min(40,x.damage) for x in p.all_in_play() if 'water' in x.energy)
        if 'water' in a.energy:projected=replace(a,damage=max(0,a.damage-40))
    elif e in ('center_lady','potion'):
        heal=min(m.damage,30 if e=='center_lady' else 20)
        if m is a:projected=replace(a,damage=a.damage-heal)
    elif e in ('giant_cape','elegant_cape'):
        bonus=20 if e=='giant_cape' else 30
        if m is a:projected=replace(a,tool=c)
    pre=pilot._forecast(b,a,enemy,p.bench,owner=p);post=pilot._forecast(b,projected,defender,bench,owner=p)
    threat=pilot._threat(b,a,foe)
    # Threat after switch is only a nominal attack estimate on the new defender.
    after=threat if defender is enemy else max((pilot.predicted_damage(defender,projected,atk,len(foe.bench),stadium=b.stadium) for atk in defender.available_attacks if b.can_pay_energy(defender,atk,projected)),default=0)
    hp=a.max_hp-a.damage;hp2=projected.max_hp-projected.damage
    future=max((atk.damage for atk in m.available_attacks),default=0)/150
    return [_clip(x) for x in (choice is None,e=='misty',e=='cyrus',e=='sabrina',e in ('center_lady','potion','irida'),e in ('giant_cape','elegant_cape'),m is a,(m.max_hp-m.damage)/max(1,m.max_hp),len(m.energy)/4,m.card.points/3,heal/40,bonus/30,hp<=threat and hp2>after,pre['damage']/150,post['damage']/150,post['ko'],post['ko'] and (p.points+defender.card.points>=3 or not foe.bench),threat/150,after/150,post['attack'] is not None,future,len(p.hand)/10,bool(c and c.kind=='supporter'),bool(c and e=='misty' and 'water' in p.energy_types))]

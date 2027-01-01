"""Research-only coarse future evaluator: one winner per cached native block.

Plain deterministic attack candidates stay compact through attachment/payment,
damage, KO, opportunity penalties and stable argmax. Special effects retain
the exact Python evaluator. Support bonus and all actual game logic stay Python.
"""
import ctypes
from collections import Counter
from battle_engine import Attack,Card,InPlay
from planning_agent import PlanningAgentV0910,PlanningAgentV0914

KINDS=('grass','fire','water','lightning','psychic','fighting','darkness','metal','colorless')
IDS={v:i for i,v in enumerate(KINDS)}
W=27
CAPACITY=4096
ORIGINAL=PlanningAgentV0910._future_best

def solve_python(zone,rows):
    best=None
    for i,r in enumerate(rows):
        owned,req=r[:9],r[9:18]
        total,base,hp,points,flags,reduce,penalty,group,attack=r[18:]
        dmg=max(0,base-30) if flags&1 else base
        if dmg>0 and flags&2:dmg=2*dmg if flags&4 else dmg+20
        dmg=0 if flags&8 else max(0,dmg-reduce)
        ko=int(dmg>=hp and dmg>0)
        raw=9*min(dmg,hp)+ko*(1500+550*max(0,points-1))
        for attach in (0,1):
            if sum(owned)+attach<total or any(owned[j]+(attach if j==zone else 0)<req[j] for j in range(9)):continue
            score=raw-penalty-30*attach;order=(group,attach,attack)
            if best is None or score>best[2] or (score==best[2] and order<best[4]):
                best=(i,attach,score,ko,order)
    return (-1,0,0,0) if best is None else best[:4]

class NativeFuture:
    def __init__(self,path):
        self.lib=ctypes.CDLL(str(path));self.fn=self.lib.future_530
        self.fn.argtypes=(ctypes.POINTER(ctypes.c_int32),ctypes.c_size_t,ctypes.POINTER(ctypes.c_int32),ctypes.c_size_t)
        self.fn.restype=ctypes.c_int32
        self.out=(ctypes.c_int32*4)()
    def __call__(self,zone,rows):
        flat=[zone,len(rows)]+[x for row in rows for x in row]
        a=(ctypes.c_int32*len(flat))(*flat)
        if self.fn(a,len(flat),self.out,4)!=0:raise ValueError('Native future block rejected input')
        i,attach,score,ko=self.out
        if not -1<=i<len(rows) or attach not in (0,1) or ko not in (0,1):raise ValueError('Native winner')
        return i,attach,score,ko

def counts(seq):
    if len(seq)>255 or any(type(x) is not str or x not in IDS for x in seq):return None
    c=Counter(seq)
    return tuple(c[x] for x in KINDS)

def plain_row(mon,enemy,attack,stadium,penalty,group,j,owned):
    # Guard every field that can affect the exact empty-effect forecast.
    if (type(mon) is not InPlay or type(enemy) is not InPlay or type(attack) is not Attack
        or type(mon.card) is not Card or type(enemy.card) is not Card or attack.effect!=''
        or mon.tool is not None or enemy.tool is not None or enemy.disguise_ready
        or type(mon.stompy_jammed) is not bool or owned is None
        or type(attack.damage) is not int or not 0<=attack.damage<=10000
        or type(attack.cost) is not tuple or type(enemy.card.points) is not int
        or not 0<=enemy.card.points<=10):return None
    hp=enemy.max_hp-enemy.damage
    if type(hp) is not int or not 1<=hp<=10000:return None
    req=counts(attack.cost)
    if req is None:return None
    if not 0<=penalty<=10000 or penalty*10!=int(penalty*10):return None
    flags=int(mon.teary_reduction)
    flags|=2*int(mon.card.has_type(enemy.card.weakness))
    flags|=4*int(bool(stadium and stadium.effect=='bounded_field' and not mon.card.is_mega_ex))
    flags|=8*int(mon.card.is_ex and enemy.ability=='safeguard_ex')
    reduction=20*(int(enemy.ability=='fur_coat')+int(enemy.stiffened))+30*int(enemy.scorching_guard)
    return (*owned,*req[:8],0,len(attack.cost)+int(mon.stompy_jammed),attack.damage,hp,enemy.card.points,
            flags,reduction,int(penalty*10),group,j)

def make_candidate(original,evo,method,idx,active_idx,enemy_ko,retreat_cost,attach,attack,score,ko):
    return {'score':round(score,3),'attack':attack.name,'pokemon':evo.name,
        'attacher':original.card.name if attach else None,'evolution_in_hand':method!='none',
        'evolution_method':method,'requires_switch':idx!=active_idx and not enemy_ko,
        'retreat_energy_paid':retreat_cost,'future_attachment':bool(attach),'projected_ko':bool(ko)}

class FutureBlock:
    def __init__(self,native=None,capacity=CAPACITY):
        self.native=native;self.backend=native or solve_python;self.capacity=capacity;self.cache={}
        self.stats=dict(future_calls=0,block_calls=0,cache_hits=0,backend_calls=0,native_calls=0,
            rows=0,plain_candidates=0,special_candidates=0,max_cache_entries=0,fallbacks=0)
    def winner(self,zone,rows):
        self.stats['block_calls']+=1;self.stats['rows']+=len(rows)
        key=(zone,tuple(rows))
        if key in self.cache:
            self.stats['cache_hits']+=1;return self.cache[key]
        self.stats['backend_calls']+=1;self.stats['native_calls']+=int(self.native is not None)
        val=self.backend(zone,rows)
        if len(self.cache)>=self.capacity:self.cache.clear()
        self.cache[key]=val
        self.stats['max_cache_entries']=max(self.stats['max_cache_entries'],len(self.cache))
        return val

    def evaluate(self,agent,own,active_idx,enemy,player,zone,enemy_reply_damage,enemy_ko):
        self.stats['future_calls']+=1
        if (type(zone) is not str or zone not in IDS or type(enemy) is not InPlay
            or any(type(m) is not InPlay or type(m.energy) is not list for m in own)):
            self.stats['fallbacks']+=1
            return ORIGINAL(agent,own,active_idx,enemy,player,zone,enemy_reply_damage,enemy_ko)
        if enemy.max_hp<=enemy.damage:
            return ORIGINAL(agent,own,active_idx,enemy,player,zone,enemy_reply_damage,enemy_ko)
        stadium=getattr(agent._context_battle,'stadium',None)
        rows=[];metadata=[];best=None;best_order=None;group=-1
        def consider(row,order):
            nonlocal best,best_order
            if best is None or row['score']>best['score'] or (row['score']==best['score'] and order<best_order):
                best,best_order=row,order
        for idx,original in enumerate(own[:agent.MAX_OWN_BRANCHES]):
            if idx==active_idx and enemy_ko or original.damage>=original.max_hp:continue
            retreat_cost=0
            if idx!=active_idx and not enemy_ko:
                retreat_cost=agent._retreat_cost(own[active_idx])
                if len(own[active_idx].energy)<retreat_cost:continue
            owned=counts(original.energy)
            for evo,method in agent._known_evolutions(original,player):
                group+=1
                mon=original if evo is original.card else agent._clone(original)
                if mon is not original:mon.card=evo
                if mon.max_hp<=mon.damage:continue
                cost=(agent.RETREAT_PENALTY+17*retreat_cost) if idx!=active_idx and not enemy_ko else 0
                penalty=cost+(8 if method=='regular' else 15 if method=='rare_candy' else 0)+(6 if enemy_ko else 0)
                special=[]
                for j,attack in enumerate(mon.available_attacks):
                    row=plain_row(mon,enemy,attack,stadium,penalty,group,j,owned)
                    if row is None:special.append((j,attack))
                    else:
                        rows.append(row)
                        metadata.append((original,evo,method,idx,retreat_cost,attack,group,j))
                        self.stats['plain_candidates']+=2
                if special:
                    # Evaluate all exceptional effects in the original order.
                    for attach in (False,True):
                        projected=agent._clone(original);projected.card=evo
                        if attach:projected.energy.append(zone)
                        for j,attack in special:
                            self.stats['special_candidates']+=1
                            if not agent._payable(projected,attack):continue
                            _,raw,ko=agent._attack_effect_value(projected,enemy,attack,len(own)-1)
                            value=raw-cost-(3 if attach else 0)
                            if method=='regular':value-=8
                            elif method=='rare_candy':value-=15
                            if enemy_ko:value-=6
                            consider(make_candidate(original,evo,method,idx,active_idx,enemy_ko,retreat_cost,attach,attack,value,ko),
                                     (group,int(attach),j))
        if rows:
            if len(rows)>4096:
                self.stats['fallbacks']+=1
                return ORIGINAL(agent,own,active_idx,enemy,player,zone,enemy_reply_damage,enemy_ko)
            i,attach,score,ko=self.winner(IDS[zone],rows)
            if i!=-1:
                original,evo,method,idx,retreat_cost,attack,g,j=metadata[i]
                consider(make_candidate(original,evo,method,idx,active_idx,enemy_ko,retreat_cost,attach,attack,score/10,ko),(g,attach,j))
        support,sources=agent._future_support_bonus(own,enemy,player,zone)
        if best is None:
            return {'score':round(support,3),'attack':'nenhum ataque legal alcançável','pokemon':'—',
                    'evolution_in_hand':False,'ability_options':sources,'projected_ability_value':round(support,3)}
        return {**best,'score':round(best['score']+support,3),'ability_options':sources,
                'projected_ability_value':round(support,3)}

    def agent_class(self,base):
        from neural195 import Neural195Direct
        if base not in (PlanningAgentV0914,Neural195Direct):return base
        if base._future_best is not ORIGINAL:raise ValueError('Frozen future scorer changed')
        block=self
        class Projected(base):
            def _future_best(self,*args,**kwargs):
                return block.evaluate(self,*args,**kwargs)
        return Projected

"""Learn the starting Active from complete paired games.

Only pre-game information known to the owner: opening hand, own list, Energy
Zone configuration and first-player flag. No opponent information or RNG.
"""
from collections import Counter
from hashlib import sha256
from math import isfinite,sqrt
import numpy as np
from battle_engine import Battle,RuleError,default_opening
from battle_audit import assert_state
from turn_combo import FastDrawPilot,fast_draw_policy
from strategic_agent import StrategicAgentV097

NAME='Abertura aprendida · experimental'
# Functional—not identity—features. Interactions distinguish tempo going first.
ATTRS=('hp','points','retreat','one_damage','two_damage','max_damage','free_damage',
       'one_attack','two_attack','free_attack','free_lock','energy_setup','free_setup',
       'card_setup','draw_ability','active_evolve','defense','passive_accel',
       'evolution_count','stage1_in_hand','candy_in_hand','evolution_power',
       'has_mega_line','all_basic','bench_max_one','bench_hp','other_evolution',
       'bench_energy_setup_target','hand_support','hand_mobility')
FEATURES=tuple('delta_'+k for k in ATTRS)+tuple('first_'+k for k in ATTRS)+tuple('other_basic_'+k for k in ('count','ex','setup','evolution'))+('bias','first_flag')
ENERGY_SETUP={'zone_water_to_two_bench','zone_psychic_to_two_bench','splashy_toss','crackly_toss','growth_spurt','synthesis','amass_metal_1','amass_fighting_2','secret_guidance','skys_blessing','energizer_wheel','psy_turbo_one_psychic','fantasia_force'}
CARD_SETUP={'draw_1','call_family_basic','search_eevee_evolution','find_friend_any','search_rockruff_evolution','search_colorless_1'}
ACTIVE_DRAW={'legendary_pulse','strange_singing','villainous_delivery'}
DEFENSE={'fur_coat','safeguard_ex','sticky_membrane','disguise'}
PASSIVE_ACCEL={'nightmare_aura','flame_aura','thunderclap_flash','ice_maker','roar_in_unison','aqua_charge','volt_charge','electrocreation'}

def basics(hand):
    out={}
    for c in hand:
        if c.kind=='pokemon' and c.stage==0:out.setdefault(c.id,c)
    return list(out.values())

def _line(c,roster):
    one=[x for x in roster if x.kind=='pokemon' and x.stage==1 and x.evolves_from.casefold()==c.name.casefold()]
    names={x.name.casefold() for x in one}
    two=[x for x in roster if x.kind=='pokemon' and x.stage==2 and x.evolves_from.casefold() in names]
    return one,two

def _cost(a,zone):
    return len(a.cost) if all(e=='colorless' or e in zone for e in a.cost) else 99

def _dmg(c,zone,max_cost):
    return max((min(220,a.damage) for a in c.attacks if _cost(a,zone)<=max_cost),default=0)

def _stats(c,hand,roster,zone):
    stage1,stage2=_line(c,roster);offspring=stage1+stage2
    rest=list(hand);rest.remove(c)
    bench=[x for x in rest if x.kind=='pokemon' and x.stage==0][:3]
    ready=lambda n:any(_cost(a,zone)<=n for a in c.attacks)
    setup=lambda effects,n:any(a.effect in effects and _cost(a,zone)<=n for a in c.attacks)
    cards1={x.id for x in stage1};cards2={x.id for x in stage2}
    return [float(v) for v in (
        c.hp/180,c.points/3,c.retreat/4,_dmg(c,zone,1)/120,_dmg(c,zone,2)/150,_dmg(c,zone,6)/220,_dmg(c,zone,0)/100,
        ready(1),ready(2),ready(0),setup({'item_lock_next_turn'},0),setup(ENERGY_SETUP,1),setup(ENERGY_SETUP,0),
        setup(CARD_SETUP,1),c.ability in ACTIVE_DRAW,c.ability=='boosted_evolution',c.ability in DEFENSE,c.ability in PASSIVE_ACCEL,
        min(4,len(offspring))/4,any(x.id in cards1 for x in rest),any(x.id in cards2 for x in rest) and any(x.effect=='rare_candy' for x in rest),
        max((_dmg(x,zone,6) for x in offspring),default=0)/220,any(x.is_mega_ex for x in offspring),not offspring,
        max((_dmg(x,zone,1) for x in bench),default=0)/120,max((x.hp for x in bench),default=0)/180,
        any(_line(x,roster)[0] for x in bench),sum(x.has_type(c.element) for x in bench)/3,
        sum(x.kind=='supporter' for x in rest)/5,sum(x.effect in ('leaf','x_speed','inflatable_boat','small_balloon','big_air_balloon') for x in rest)/5
    )]

def vector(prior,alt,hand,roster,zone,first):
    a=_stats(prior,hand,roster,zone);b=_stats(alt,hand,roster,zone)
    d=[x-y for x,y in zip(b,a)]
    other=[c for c in hand if c.kind=='pokemon' and c.stage==0]
    return d+[x*float(first) for x in d]+[len(other)/5,sum(c.is_ex for c in other)/5,sum(any(a.effect in ENERGY_SETUP for a in c.attacks) for c in other)/5,sum(bool(_line(c,roster)[0]) for c in other)/5,1.,float(first)]


def collect_case(a,z,za,zz,line,profile,model,seed,index):
    reverse=(index//2)%2==1;side=int(reverse);first=side if index%2==0 else 1-side
    args=(z,a,zz,za) if reverse else (a,z,za,zz)
    info={}
    def capture(hand,roster,zone,goes_first):
        choices=basics(hand)
        prior=default_opening(choices)
        info.update(hand=hand,roster=roster,zone=zone,first=goes_first,prior=prior,choices=choices)
        return prior
    # Each alternative recreates exactly the same original opening hand and
    # draw order using the same seed. Only the designated Active changes.
    def play(selector):
        callbacks=[None,None];callbacks[side]=selector
        b=Battle(*args,seed=seed,force_first=first,opening_selectors=callbacks)
        agents=[FastDrawPilot(line,profile,model),StrategicAgentV097(line)]
        if reverse:agents.reverse()
        assert_state(b,'abertura')
        while not b.finished:
            agents[b.current].play_turn(b);assert_state(b,'abertura fim de turno')
        return b,int(b.winner==side)
    baseline,win=play(capture)
    if len(info['choices'])<2:return None,1
    reference,replay_win=play(None)
    if replay_win!=win or baseline.log!=reference.log:raise ValueError('Replay de abertura divergiu')
    prior=info['prior'];rows=[];runs=2
    for alt in info['choices']:
        if alt.id==prior.id:continue
        def choose(hand,roster,zone,goes_first):
            if hand!=info['hand'] or roster!=info['roster'] or zone!=info['zone'] or goes_first!=info['first']:raise ValueError('Mão inicial divergiu')
            return next(c for c in hand if c.id==alt.id)
        _,result=play(choose);runs+=1
        rows.append(dict(features=vector(prior,alt,info['hand'],info['roster'],info['zone'],info['first']),
                         reference=win,alternative=result,prior=prior.id,challenger=alt.id))
    return dict(seed=seed,first=info['first'],alternatives=rows),runs


def fit_opening(groups,reference_id):
    def reserved(g):return int(sha256(str(g['seed']).encode()).hexdigest(),16)%3==0
    seen=set()
    for g in groups:
        if type(g.get('seed')) is not int or g['seed'] in seen or not 1<=len(g.get('alternatives',[]))<=4:raise ValueError('Grupo de abertura inválido')
        seen.add(g['seed'])
        for r in g['alternatives']:
            if len(r['features'])!=len(FEATURES) or not all(type(y) in (int,float) and isfinite(y) and abs(y)<=10 for y in r['features']) or r['reference'] not in (0,1) or r['alternative'] not in (0,1):raise ValueError('Rótulo inválido')
    train=[g for g in groups if not reserved(g)];cal=[g for g in groups if reserved(g)]
    if len(train)<150 or len(cal)<60:raise ValueError('Aberturas insuficientes')
    # One total weight per game, regardless of number of possible Basics.
    x=[];y=[];weights=[]
    for g in train:
        for r in g['alternatives']:
            x.append(r['features']);y.append(r['alternative']-r['reference']);weights.append(1/len(g['alternatives']))
    x=np.asarray(x);y=np.asarray(y);q=np.asarray(weights)
    w=np.linalg.solve(x.T@(x*q[:,None])+np.diag([18.]*(len(FEATURES)-2)+[8.,8.]),x.T@(q*y))
    def chosen(groups):
        out=[]
        for g in groups:
            a=max(g['alternatives'],key=lambda r:float(np.dot(r['features'],w)))
            out.append((float(np.dot(a['features'],w)),a['alternative']-a['reference']))
        return out
    cand=chosen(cal);scores=np.asarray([a for a,_ in cand]);outcome=np.asarray([b for _,b in cand])
    table=[]
    for cutoff in sorted({.001,*[max(.001,float(x)) for x in np.quantile(scores,[.35,.5,.65,.8,.9])] }):
        use=scores>=cutoff;n=int(use.sum());up=int((outcome[use]>0).sum());down=int((outcome[use]<0).sum())
        k=max(1,up+down);p=up/k;z=1.96
        lower=(p+z*z/(2*k)-z*sqrt(p*(1-p)/k+z*z/(4*k*k)))/(1+z*z/k)
        table.append(dict(cutoff=cutoff,cases=n,up=up,down=down,lower=lower,gain=(up-down)/max(1,n)))
    ok=[r for r in table if r['cases']>=60 and r['up']+r['down']>=30 and r['lower']>.5]
    best=max(ok,key=lambda r:r['up']-r['down']) if ok else None
    return dict(schema=1,features=list(FEATURES),weights=w.tolist(),cutoff=best['cutoff'] if best else None,
                reference_id=reference_id,train=len(train),calibration=len(cal),table=table,train_pairs=len(y))


def opening_policy(planner,model):
    from self_play import policy_id
    base=fast_draw_policy(planner)
    if (model.get('schema')!=1 or model.get('features')!=list(FEATURES) or model.get('reference_id')!=policy_id(base)
        or len(model.get('weights',[]))!=len(FEATURES) or not all(type(v) in (int,float) and isfinite(v) and abs(v)<10 for v in model['weights'])
        or type(model.get('cutoff')) not in (int,float) or not 0<model['cutoff']<1):
        raise ValueError('Modelo de abertura não calibrado ou referência diferente')
    return dict(planner,name=NAME,opening=model)


class OpeningPilot(FastDrawPilot):
    def __init__(self,line,profile,model,opening):
        super().__init__(line,profile,model)
        self.opening=opening
    def _allow_opening_change(self,hand,roster,zone,first,prior,alt,score,features):
        return True
    def select_opening(self,hand,roster,zone,first):
        choices=basics(hand);prior=default_opening(choices)
        if len(choices)<2:return prior
        self.pilot_counts['opening_choices']+=1
        candidates=[(c,vector(prior,c,hand,roster,zone,first)) for c in choices if c.id!=prior.id]
        alt,features=max(candidates,key=lambda x:sum(w*v for w,v in zip(self.opening['weights'],x[1])))
        score=sum(w*v for w,v in zip(self.opening['weights'],features))
        if score>=self.opening['cutoff'] and self._allow_opening_change(hand,roster,zone,first,prior,alt,score,features):
            self.pilot_counts['opening_changes']+=1
            self.pilot_counts['opening_first_changes' if first else 'opening_second_changes']+=1
            return alt
        return prior

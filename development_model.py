"""Early manual-energy development learned from exact single-action replays.

The owner sees its hand, starting list, zone forecast and public board. Neither
opponent hidden cards nor shuffled deck order are used in action features.
"""
from collections import Counter
from dataclasses import replace
from hashlib import sha256
from math import isfinite,sqrt
from random import Random
import numpy as np
from battle_engine import Battle,RuleError
from battle_audit import assert_state
from action_learning import legal,index_of
from opening_model import (OpeningPilot,opening_policy,ENERGY_SETUP,CARD_SETUP,PASSIVE_ACCEL)
from strategic_agent import StrategicAgentV097
from pilot_ablation import _state

NAME='Desenvolvimento aprendido · experimental'
MAX_OWN_TURNS=4
ATTRS=('active','hp','hp_fraction','points','stage','energy','retreat','passive_accel',
       'now_damage','now_value','now_ko','now_ready','now_setup','next_damage','next_value',
       'missing','missing_delta','evolution_power','evolution_gap','evolution_gap_delta',
       'known_evo','known_candy','evo_count','evo_hp','evo_points','evo_setup',
       'target_threat','target_danger','energy_at_risk','spare_energy','type_needed',
       'ready_before','value_added','future_added','target_is_other_type','retreat_ready')
BOARD=('own_turn','first','own_points','foe_points','bench_count','hand_count','active_hp',
       'active_threat','active_danger','active_energy','active_damage','active_setup','foe_hp',
       'foe_energy','foe_points_value','known_mobility','total_energy','energy_types')
INTERACTIONS=('active','energy','now_damage','now_value','now_ready','missing_delta','evolution_gap_delta',
              'known_evo','target_danger','energy_at_risk','spare_energy','value_added','future_added','retreat_ready')
FEATURES=tuple('delta_'+k for k in ATTRS)+tuple('danger_'+k for k in INTERACTIONS)+tuple('early_'+k for k in INTERACTIONS)+BOARD+('bias',)

def gap(cost,energy,zone):
    """Manual attachments required; 8 denotes an unavailable typed cost."""
    have=Counter(energy);need=Counter(e for e in cost if e!='colorless')
    lacks={e:max(0,n-have[e]) for e,n in need.items()}
    if any(n and e not in zone for e,n in lacks.items()):return 8
    return min(8,max(sum(lacks.values()),len(cost)-len(energy),0))

def _gap(card,energy,zone):
    return min((gap(a.cost,energy,zone) for a in card.attacks),default=8)

def _setup(m):
    return any(a.effect in ENERGY_SETUP|CARD_SETUP|{'item_lock_next_turn'} for a in m.card.attacks)

def _evolutions(m,p,b):
    # Available line shapes from the known starting list, plus hand. No deck
    # order or rival information. Known hand gets its own explicit feature.
    c=m.card;pool={x.id:x for x in (*p.starting_roster,*p.hand) if x.kind=='pokemon'}
    one=[x for x in pool.values() if x.stage==c.stage+1 and x.evolves_from.casefold()==c.name.casefold()]
    two=[x for x in pool.values() if x.stage==c.stage+2 and any(x.evolves_from.casefold()==y.name.casefold() for y in one)]
    # Rare Candy can skip a stage only with the actual registered evolution line.
    return one,two

def _features(pilot,b,p,foe,m,threat):
    board=p.all_in_play();others=[x for x in board if x is not m]
    en=list(m.energy);plus=[*en,p.selected_energy];zone=p.energy_types
    projected=replace(m,energy=plus)
    before=pilot._forecast(b,m,foe.active,others,promoted=m is not p.active,owner=p)
    after=pilot._forecast(b,projected,foe.active,others,promoted=m is not p.active,owner=p)
    nxt=p.zone_next or p.selected_energy
    next0=pilot._forecast(b,replace(m,energy=[*en,nxt]),foe.active,others,promoted=m is not p.active,future=True)
    next1=pilot._forecast(b,replace(m,energy=[*plus,nxt]),foe.active,others,promoted=m is not p.active,future=True)
    one,two=_evolutions(m,p,b);forms=one+two
    # Highest relevant potential attack (damage or functional setup) plus
    # energy gap. Avoid treating a 0-damage engine/evolution as a big attacker.
    def power(c):return max((max(a.damage,35 if a.effect in ENERGY_SETUP|CARD_SETUP else 0) for a in c.attacks if gap(a.cost,[],zone)<8),default=0)
    best=max(forms,key=lambda c:(power(c),- _gap(c,plus,zone),c.hp),default=m.card)
    g0,g1=_gap(m.card,en,zone),_gap(m.card,plus,zone)
    e0,e1=_gap(best,en,zone),_gap(best,plus,zone)
    known=any(c in p.hand for c in one);candy=any(c in p.hand for c in two) and any(c.effect=='rare_candy' for c in p.hand) and not p.item_locked
    hp=m.max_hp-m.damage;danger=m is p.active and threat>=hp
    retreat=b.retreat_cost(m,others,p.retreat_discount if m is p.active else 0,b.stadium)
    return np.array([
        m is p.active,hp/220,hp/max(1,m.max_hp),m.card.points/3,m.card.stage/2,len(en)/6,retreat/5,m.ability in PASSIVE_ACCEL,
        after['damage']/180,after['value']/300,after['ko'],after['attack'] is not None,
        after['attack'] is not None and _setup(m),next1['damage']/180,next1['value']/300,
        g1/8,(g0-g1)/3,power(best)/220,e1/8,(e0-e1)/3,known,candy,min(4,len(forms))/4,best.hp/220,best.points/3,
        any(a.effect in ENERGY_SETUP|CARD_SETUP for a in best.attacks),threat/220 if m is p.active else 0,danger,
        (len(en)+1)/6*danger,max(0,len(plus)-max((len(a.cost) for a in best.attacks),default=0))/6,
        any(a.cost.count(p.selected_energy)>en.count(p.selected_energy) for a in best.attacks),
        before['attack'] is not None,(after['value']-before['value'])/300,(next1['value']-next0['value'])/300,
        not m.card.has_type(p.selected_energy),len(en)<retreat<=len(plus)
    ],dtype=float)

def choices(pilot,b,p,prior):
    if (b is None or p.turns_taken>MAX_OWN_TURNS or not p.bench or prior is None or not legal(b,p,'energy',prior)
        or p.selected_energy is None or not b.players[1-b.current].active):return []
    foe=b.players[1-b.current]
    # Do not intervene on attachment-triggered effects or specialized psychic
    # target hook; these are handled separately by the existing engine.
    if any(m.ability in ('nightmare_aura','flame_aura','soothing_wind','flower_shield') for m in p.all_in_play()):return []
    threat=pilot._threat(b,p.active,foe)
    a=p.active;hp=a.max_hp-a.damage;danger=threat>=hp
    activehit=pilot._forecast(b,a,foe.active,p.bench,owner=p)
    activeplus=pilot._forecast(b,replace(a,energy=[*a.energy,p.selected_energy]),foe.active,p.bench,owner=p)
    if prior is a:
        if activeplus['ko'] and not activehit['ko']:return []
        if activehit['attack'] is None and activeplus['attack'] is not None and _setup(a) and not danger:return []
    board=[p.turns_taken/4,b.first==b.current,p.points/3,foe.points/3,len(p.bench)/3,len(p.hand)/10,
           hp/220,threat/220,danger,len(a.energy)/6,activehit['damage']/180,_setup(a),
           (foe.active.max_hp-foe.active.damage)/220,len(foe.active.energy)/6,foe.active.card.points/3,
           any(c.effect in ('leaf','x_speed','inflatable_boat','small_balloon','big_air_balloon') for c in p.hand),
           sum(len(m.energy) for m in p.all_in_play())/12,len(p.energy_types)/3]
    before=_features(pilot,b,p,foe,prior,threat)
    out=[]
    for alt in p.all_in_play():
        if alt is prior:continue
        delta=_features(pilot,b,p,foe,alt,threat)-before
        idx=[ATTRS.index(k) for k in INTERACTIONS]
        v=np.concatenate((delta,delta[idx]*danger,delta[idx]*(p.turns_taken<=2),board,[1.]))
        out.append((alt,v.tolist()))
    return out

def collect_case(a,z,za,zz,line,profile,model,opening,seed,index):
    side=(index//2)%2;first=side if index%2==0 else 1-side
    decks=(z,a) if side else (a,z);zones=(zz,za) if side else (za,zz)
    info={};rng=Random(seed^0x771B1)
    def play(branch=False,slot=None):
        class Probe(OpeningPilot):
            def __init__(self):
                super().__init__(line,profile,model,opening);self.ordinal=0;self.eligible=0;self.verified=False
            def select_energy_target(self,p):
                prior=super().select_energy_target(p)
                b=self._context_battle
                self.ordinal+=1
                if branch:
                    if self.ordinal==info['ordinal']:
                        if _state(b)!=info['_snapshot'] or index_of(p,prior)!=info['prior']:raise ValueError('Prefixo energia divergente')
                        self.verified=True
                        return p.all_in_play()[slot]
                    return prior
                opts=choices(self,b,p,prior)
                if opts:
                    self.eligible+=1
                    if rng.randrange(self.eligible)==0:
                        info.update(ordinal=self.ordinal,prior=index_of(p,prior),_snapshot=_state(b),
                                    first=b.first==b.current,turn=p.turns_taken,prior_active=prior is p.active,
                                    options=[dict(slot=index_of(p,x),features=v,prior=prior.card.id,challenger=x.card.id) for x,v in opts])
                return prior
        probe=Probe();agents=[StrategicAgentV097(line),StrategicAgentV097(line)];agents[side]=probe
        callbacks=[None,None];callbacks[side]=probe.select_opening
        b=Battle(*decks,*zones,seed=seed,force_first=first,opening_selectors=callbacks)
        assert_state(b,'energia início')
        while not b.finished:
            agents[b.current].play_turn(b);assert_state(b,'energia fim turno')
        if branch and not probe.verified:raise ValueError('Prefixo energia não alcançado')
        return b,int(b.winner==side)
    baseline,win=play()
    if not info:return None,1
    ref,replay=play(True,info['prior'])
    if ref.log!=baseline.log or replay!=win:raise ValueError('Replay referência energia divergente')
    rows=[]
    for opts in info['options']:
        _,result=play(True,opts['slot'])
        rows.append(dict(opts,reference=win,alternative=result))
    return dict(seed=seed,first=info['first'],turn=info['turn'],prior_active=info['prior_active'],alternatives=rows),2+len(rows)

def fit_development(groups,reference_id):
    def reserved(g):return int(sha256(str(g['seed']).encode()).hexdigest(),16)%3==0
    seen=set()
    for g in groups:
        if type(g.get('seed')) is not int or g['seed'] in seen or not 1<=len(g.get('alternatives',[]))<=3:raise ValueError('Grupos de energia inválidos')
        seen.add(g['seed'])
        for r in g['alternatives']:
            if len(r['features'])!=len(FEATURES) or not all(type(y) in (int,float) and isfinite(y) and abs(y)<=10 for y in r['features']) or r['reference'] not in (0,1) or r['alternative'] not in (0,1):raise ValueError('Rótulo inválido')
    train=[g for g in groups if not reserved(g)];cal=[g for g in groups if reserved(g)]
    if len(train)<150 or len(cal)<60:raise ValueError('Energia: dados insuficientes')
    x=[];y=[];q=[]
    for g in train:
        for r in g['alternatives']:
            x.append(r['features']);y.append(r['alternative']-r['reference']);q.append(1/len(g['alternatives']))
    x=np.asarray(x);y=np.asarray(y);q=np.asarray(q)
    w=np.linalg.solve(x.T@(x*q[:,None])+np.diag([24.]*(len(FEATURES)-1)+[12.]),x.T@(q*y))
    cand=[]
    for g in cal:
        a=max(g['alternatives'],key=lambda r:float(np.dot(r['features'],w)))
        cand.append((float(np.dot(a['features'],w)),a['alternative']-a['reference']))
    scores=np.asarray([a for a,_ in cand]);outcome=np.asarray([b for _,b in cand]);table=[]
    for cutoff in sorted({.001,*[max(.001,float(x)) for x in np.quantile(scores,[.4,.5,.6,.7,.8,.9,.95])]}):
        use=scores>=cutoff;n=int(use.sum());up=int((outcome[use]>0).sum());down=int((outcome[use]<0).sum())
        k=max(1,up+down);p=up/k;z=1.96
        lower=(p+z*z/(2*k)-z*sqrt(p*(1-p)/k+z*z/(4*k*k)))/(1+z*z/k)
        table.append(dict(cutoff=cutoff,cases=n,up=up,down=down,lower=lower,gain=(up-down)/max(1,n)))
    ok=[r for r in table if r['cases']>=60 and r['up']+r['down']>=30 and r['lower']>.5]
    best=max(ok,key=lambda r:r['up']-r['down']) if ok else None
    return dict(schema=1,features=list(FEATURES),weights=w.tolist(),cutoff=best['cutoff'] if best else None,
                reference_id=reference_id,train=len(train),calibration=len(cal),table=table,train_pairs=len(y))

def development_policy(planner,opening,development):
    from self_play import policy_id
    base=opening_policy(planner,opening)
    if (development.get('schema')!=1 or development.get('features')!=list(FEATURES) or development.get('reference_id')!=policy_id(base)
        or len(development.get('weights',[]))!=len(FEATURES) or not all(type(v) in (int,float) and isfinite(v) and abs(v)<10 for v in development['weights'])
        or type(development.get('cutoff')) not in (int,float) or not 0<development['cutoff']<1):
        raise ValueError('Modelo de desenvolvimento não calibrado ou referência diferente')
    return dict(base,name=NAME,development=development)

class DevelopmentPilot(OpeningPilot):
    def __init__(self,line,profile,model,opening,development):
        super().__init__(line,profile,model,opening);self.development=development
    def _allow_development_change(self,b,p,prior,alt,score,features):
        return True
    def select_energy_target(self,p):
        prior=super().select_energy_target(p)
        b=self._context_battle;opts=choices(self,b,p,prior)
        if not opts:return prior
        self.pilot_counts['development_choices']+=1
        score,alt,features=max(((sum(w*x for w,x in zip(self.development['weights'],v)),m,v) for m,v in opts),key=lambda x:x[0])
        if score>=self.development['cutoff'] and self._allow_development_change(b,p,prior,alt,score,features):
            self.pilot_counts['development_changes']+=1
            self.pilot_counts['development_to_bench' if alt is not p.active else 'development_to_active']+=1
            return alt
        return prior

# Proof search is an independent ablation. The integrated policy can also be
# evaluated with just the opening model, without requiring uncalibrated energy.
from winning_turn import WinProofPilot,PROOF_SCHEMA
INTEGRATED_NAME='Pilotagem integrada · experimental'
def integrated_policy(planner,opening,development=None):
    from self_play import policy_id
    base=development_policy(planner,opening,development) if development is not None else opening_policy(planner,opening)
    return dict(base,name=INTEGRATED_NAME,integrated={'schema':PROOF_SCHEMA,'reference_id':policy_id(base)})

def _proof_feasible(b):
    """Cheap necessary-condition screen for the integrated policy.
    Ignore defender energy taxes, retreat expenses and status; include a
    possible Barry discount even without the card. Thus only skip when no
    allowlisted attack could be paid, or no damage attachment can matter.
    """
    from tactical_finish import _SAFE
    p=b.players[b.current];board=p.all_in_play()
    can_attach=not p.energy_used and p.selected_energy and not (b.turn==0 and b.first==b.current)
    if can_attach and any(m.ability in ('nightmare_aura','flame_aura') for m in board):return True
    for mon in board:
        energies=[*mon.energy]+([p.selected_energy] if can_attach else [])
        projected=replace(mon,energy=energies,stompy_jammed=False)
        if any(a.effect in _SAFE and b.can_pay_energy(projected,a,attack_supporter='barry') for a in b.available_attacks(mon,board)):return True
    return False

class IntegratedPilot(DevelopmentPilot,WinProofPilot):
    def __init__(self,line,profile,model,opening,development=None):
        super().__init__(line,profile,model,opening,development)
    def select_energy_target(self,p):
        if self.development is None:return OpeningPilot.select_energy_target(self,p)
        return super().select_energy_target(p)
    def _after_setup(self,b):
        if not _proof_feasible(b):
            from turn_combo import FastDrawPilot
            self.pilot_counts['integrated_proof_skipped']+=1
            return FastDrawPilot._after_setup(self,b)
        return super()._after_setup(b)

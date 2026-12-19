"""Bounded strategic turn prefixes + exact suffix, paired hypothetical futures.
Experimental reference is the integrated pilot. All live decisions use known
own information/public board; full hidden states only in offline replay checks.
"""
from dataclasses import dataclass,replace
from copy import deepcopy
from random import Random
from hashlib import sha256
from math import isfinite,sqrt
import json
import numpy as np
from battle_engine import Battle
from battle_audit import assert_state
from development_model import IntegratedPilot,_proof_feasible
from winning_turn import _possible
from turn_combo import _public_preview,_advance,_moves,_supports,_resume,CandidateRejected
from monte_carlo import _decode,_hypotheses,sampled_battle,_seed,_value
from strategic_agent import StrategicAgentV097
from position_value import FEATURES as VALUE_FEATURES
from training_agent import Profile

NAME='Planejamento estratégico · experimental'
LEARNED_NAME='Sequências aprendidas · experimental'
GUIDED_NAME='Planejamento guiado · experimental'
SCHEMA=1
SAMPLES=3
HORIZON=3
MAX_ATTEMPTS=3
FEATURES=('pressure','protection','actions','energy','retreat','trainer','control','heal','boost',
          'turn','own_points','foe_points','hand','bench','foe_bench','root_hp','root_energy','root_threat',
          'root_damage','delta_damage','delta_hp','delta_threat','delta_bench_ready','delta_energy',
          'delta_ko','delta_risk','delta_points','supporter_spent','bias')

@dataclass(frozen=True)
class Plan:
    intent:str
    actions:tuple
    features:tuple

def eligible(b):
    p,f=b.players[b.current],b.players[1-b.current]
    if b.finished or not p.active or not f.active or not 2<=b.turn<=17 or not p.bench:return False
    # Protect existing deterministic win search; not only a score guard.
    if _possible(b) and _proof_feasible(b):return False
    if any(m.ability in ('nightmare_aura','flame_aura','soothing_wind','flower_shield') for m in p.all_in_play()):return False
    if p.trainer_locked:return False
    support=any(c.effect in ('leaf','x_speed','cyrus','potion','center_lady','irida','giovanni','red_supporter','barry','iris','korrina','eevee_bag') for c in p.playable_hand())
    return support or (not p.retreated and p.active.can_retreat and b.retreat_cost(p.active,p.bench,p.retreat_discount,b.stadium)<=len(p.active.energy)+1)

def _stats(pilot,v):
    p,f=v.players[v.current],v.players[1-v.current]
    a=p.active;hp=a.max_hp-a.damage
    hit=pilot._forecast(v,a,f.active,p.bench,owner=p)
    dmg=hit['damage']+ (v.damage_supporter_bonus(p.active_damage_supporter,f.active,a.card) if hit['attack'] else 0)
    if hit['attack'] and a.card.evolves_from.casefold()=='eevee':dmg+=p.eevee_attack_bonus
    if hit['attack'] and p.korrina_boost and a.card.has_type('fighting'):dmg+=30
    ko=hit['ko'] # no nominal-damage proof
    # cheap public threat proxy; exact futures decide commitment
    opp=f.active;rest=f.bench
    threat=pilot._forecast(v,opp,a,rest,future=True)['damage']
    for e in f.energy_types:
        projected=replace(opp,energy=[*opp.energy,e])
        threat=max(threat,pilot._forecast(v,projected,a,rest,future=True)['damage'])
    ready=0.
    for m in p.bench:
        z=pilot._forecast(v,m,f.active,[x for x in p.all_in_play() if x is not m],promoted=True,future=True)
        ready+=min(100,z['damage'])/100
    risk=float(threat+10*a.poisoned+20*a.burned>=hp)
    return (min(dmg,f.active.max_hp-f.active.damage),hp,threat,ready,sum(len(m.energy) for m in p.all_in_play()),float(ko),risk,p.points+0.,len(a.energy))

def _score(v,path,x,intent):
    p,f=v.players[v.current],v.players[1-v.current]
    damage,hp,threat,ready,energy,ko,risk,points,_=x
    spend=sum(k=='trainer' for k,e,s in path)
    if intent=='pressure':
        return damage+ko*(85+35*f.active.card.points)+.13*hp-.13*threat-35*risk+12*ready+6*energy+150*points-9*spend
    return .55*damage+45*ko+.42*hp-.28*threat-(65+30*p.active.card.points)*risk+32*ready+12*energy+150*points-9*spend

def _features(root,initial,v,x,path,intent):
    p,f=root.players[root.current],root.players[1-root.current];q=v.players[v.current]
    d=[a-b for a,b in zip(x,initial)]
    effects={e for k,e,s in path if k=='trainer'}
    return (float(intent=='pressure'),float(intent=='protection'),len(path)/3,
        float(any(k=='energy' for k,e,s in path)),float(any(k=='retreat' for k,e,s in path)),len(effects)/2,
        float('cyrus' in effects),float(bool(effects&{'potion','irida','center_lady'})),
        float(bool(effects&{'giovanni','red_supporter','barry','iris','korrina','eevee_bag'})),
        root.turn/15,p.points/3,f.points/3,len(p.hand)/10,len(p.bench)/3,len(f.bench)/3,
        initial[1]/150,initial[8]/4,initial[2]/150,initial[0]/150,
        d[0]/150,d[1]/150,d[2]/150,d[3]/3,d[4]/4,d[5],d[6],d[7]/3,
        float(q.supporter_used and not p.supporter_used),1.)

def plans(pilot,b):
    if not eligible(b):return []
    root=_public_preview(b);initial=_stats(pilot,root)
    beam=[((),root,initial)];by_intent={k:[] for k in ('pressure','protection')};seen=set()
    for depth in range(3):
        nxt=[]
        for path,v,x in beam:
            if v.finished:continue
            p=v.players[v.current]
            moves=list(_moves(v))
            if not any(k=='trainer' and e!='x_speed' for k,e,s in path):
                moves+=list(_supports(v))
                if p.active.damage and not p.item_locked and any(c.effect=='potion' for c in p.playable_hand()):
                    moves.append(('trainer','potion',0))
            for move in moves:
                if move[0]=='trainer' and move in path:continue
                route=path+(move,)
                if route in seen:continue
                seen.add(route)
                w=_advance(v,move)
                if w is None or w.finished:continue
                y=_stats(pilot,w)
                nxt.append((route,w,y))
        if not nxt:break
        beam=[]
        for intent in by_intent:
            ranked=sorted(nxt,key=lambda r:_score(r[1],r[0],r[2],intent),reverse=True)
            # Beam diversity: one top row per intent; cap two total.
            if ranked[0][0] not in [row[0] for row in beam]:beam.append(ranked[0])
            # Real combined prefixes only, with at least two distinct action kinds
            # (trainer+trainer allowed where both effects are distinct).
            for route,w,y in ranked[:5]:
                if len(route)<2 or (len({k for k,e,s in route})<2 and len({e for k,e,s in route})<2):continue
                if initial[5] and not y[5]:continue
                if initial[0]>=30 and y[0]<initial[0]*.65 and y[6]>=initial[6]:continue
                gain=_score(w,route,y,intent)-_score(root,(),initial,intent)
                if gain>=8:by_intent[intent].append((gain,route,w,y))
    out=[]
    for intent,rows in by_intent.items():
        for gain,route,w,y in sorted(rows,key=lambda r:(r[0],-len(r[1])),reverse=True):
            if route not in [p.actions for p in out]:
                out.append(Plan(intent,route,_features(root,initial,w,y,route,intent)));break
    return out

def reference(line,base):
    return IntegratedPilot(line,Profile(**base['profile']),base['model'],base['opening'],base.get('development'))

def _branch(sim,side,base,line,path,horizon=None):
    ref=reference(line,base);ref._context_battle=sim;ref._turn_sequence_events=[]
    _resume(ref,sim,path,speculative=True)
    assert_state(sim,'sequência prefixo e restante')
    agents=[StrategicAgentV097(line),StrategicAgentV097(line)];agents[side]=ref
    steps=0
    while not sim.finished and (horizon is None or steps<horizon):
        agents[sim.current].play_turn(sim);assert_state(sim,'sequência futuro');steps+=1
    return sim

def collect_case(left,right,zl,zr,line,base,seed,offset,sample_pool=None):
    side=(offset//2)%2;first=side if offset%2==0 else 1-side
    decks=(right,left) if side else (left,right);zones=(zr,zl) if side else (zl,zr)
    rng=Random(seed^0x53286);info={}
    class Probe(IntegratedPilot):
        attempts=0;eligible_count=0
        def _after_setup(self,b):
            if eligible(b) and self.attempts<MAX_ATTEMPTS:
                self.attempts+=1;opts=plans(self,b)
                if opts:
                    self.eligible_count+=1
                    if rng.randrange(self.eligible_count)==0:info.update(state=deepcopy(b),plans=opts,turn=b.turn)
            return super()._after_setup(b)
    p=Probe(line,Profile(**base['profile']),base['model'],base['opening'],base.get('development'))
    agents=[StrategicAgentV097(line),StrategicAgentV097(line)];agents[side]=p
    cb=[None,None];cb[side]=p.select_opening
    b=Battle(*decks,*zones,seed=seed,force_first=first,opening_selectors=cb)
    assert_state(b,'sequência início')
    while not b.finished:
        agents[b.current].play_turn(b);assert_state(b,'sequência original')
    if not info:return None,1
    state=info['state'];win=int(b.winner==side)
    r=_branch(deepcopy(state),side,base,line,())
    if r.log!=b.log or r.winner!=b.winner or r.rng.getstate()!=b.rng.getstate() or r.players!=b.players:raise ValueError('Replay de sequência divergente')
    rows=[]
    for plan in info['plans']:
        try:alt=_branch(deepcopy(state),side,base,line,plan.actions)
        except CandidateRejected: 
            # Unexpected live prefix rejection must be investigated, not labelled.
            raise ValueError('Plano determinístico recusado no replay')
        rows.append(dict(intent=plan.intent,features=list(plan.features),actions=[list(x) for x in plan.actions],delta=int(alt.winner==side)-win,identical=alt.log==b.log))
    runs=2+len(rows)
    # Two complete additional hypothetical futures, paired by the same prior.
    # They inform the fit only; actual calibration labels remain independent.
    if sample_pool:
        own,belief=_hypotheses(state,side,sample_pool)
        if belief:
            for n in range(2):
                sim=sampled_battle(state,side,own,belief,(seed^0x78C9A)+n*104729)
                ref=_branch(deepcopy(sim),side,base,line,())
                ref_win=int(ref.winner==side);runs+=1
                for plan,row in zip(info['plans'],rows):
                    alt=_branch(deepcopy(sim),side,base,line,plan.actions)
                    row.setdefault('sample_deltas',[]).append(int(alt.winner==side)-ref_win);runs+=1
    return dict(seed=seed,turn=info['turn'],reference_win=win,alternatives=rows),runs

def fit(groups,reference_id):
    seen=set()
    for g in groups:
        if type(g.get('seed')) is not int or g['seed'] in seen or not 1<=len(g['alternatives'])<=2:raise ValueError('Grupo inválido')
        seen.add(g['seed'])
        for a in g['alternatives']:
            if a['delta'] not in (-1,0,1) or len(a.get('sample_deltas',[])) not in (0,2) or any(v not in (-1,0,1) for v in a.get('sample_deltas',[])) or len(a['features'])!=len(FEATURES) or any(type(x) not in (float,int) or not isfinite(x) or abs(x)>10 for x in a['features']):raise ValueError('Rótulo inválido')
    def reserved(g):return int(sha256(str(g['seed']).encode()).hexdigest(),16)%3==0
    train=[g for g in groups if not reserved(g)];cal=[g for g in groups if reserved(g)]
    x=[];y=[];q=[]
    for g in train:
        for a in g['alternatives']:
            samples=a.get('sample_deltas',[]);x.append(a['features']);y.append((a['delta']+sum(samples))/(1+len(samples)));q.append(1/len(g['alternatives']))
    w=np.zeros(len(FEATURES))
    if x:
        x=np.asarray(x);y=np.asarray(y);q=np.asarray(q)
        w=np.linalg.solve(x.T@(x*q[:,None])+np.eye(len(FEATURES))*18,x.T@(q*y))
    pairs=[]
    for g in cal:
        a=max(g['alternatives'],key=lambda a:np.dot(a['features'],w))
        pairs.append((float(np.dot(a['features'],w)),a['delta']))
    table=[]
    for cut in (.005,.015,.03,.05,.075,.1,.15):
        v=[d for s,d in pairs if s>=cut];up=v.count(1);down=v.count(-1);n=max(1,up+down);p=up/n;z=2.69
        low=(p+z*z/(2*n)-z*sqrt(p*(1-p)/n+z*z/(4*n*n)))/(1+z*z/n)
        table.append(dict(cutoff=cut,n=len(v),up=up,down=down,lower=low))
    ok=[r for r in table if len(train)>=150 and r['n']>=60 and r['up']+r['down']>=30 and r['lower']>.5]
    best=max(ok,key=lambda r:r['up']-r['down']) if ok else None
    train_max=[max(float(np.dot(a['features'],w)) for a in g['alternatives']) for g in train]
    # Budget threshold derived exclusively from training scores: top 40%.
    search_floor=float(np.quantile(train_max,.60)) if train_max else 1.
    return dict(schema=SCHEMA,features=list(FEATURES),reference_id=reference_id,weights=w.tolist(),cutoff=best['cutoff'] if best else None,train=len(train),calibration=len(cal),table=table,search_floor=search_floor)

def strategic_policy(base,gate,belief,mode='search'):
    from self_play import policy_id
    if not base.get('integrated') or base.get('strategic_sequence') or base.get('coordinated'):raise ValueError('Referência integrada obrigatória')
    if gate.get('schema')!=SCHEMA or gate.get('reference_id')!=policy_id(base) or gate.get('features')!=list(FEATURES):raise ValueError('Referência de sequência incompatível')
    w=gate.get('weights',[]);c=gate.get('cutoff')
    if len(w)!=len(FEATURES) or any(type(v) not in (int,float) or not isfinite(v) or abs(v)>10 for v in w) or (c is not None and (type(c) not in (int,float) or not 0<c<=1)):raise ValueError('Modelo de sequência inválido')
    if mode=='guided' and (type(gate.get('search_floor')) not in (int,float) or not isfinite(gate['search_floor'])):raise ValueError('Limiar de orçamento inválido')
    if mode not in ('learned','search','guided'):raise ValueError('Modo de sequência inválido')
    if len(belief.get('weights',[]))!=len(VALUE_FEATURES) or any(type(v) not in (int,float) or not isfinite(v) or abs(v)>20 for v in belief['weights']) or not belief.get('pool') or not belief.get('cards'):raise ValueError('Hipóteses inválidas')
    return dict(base,name={'search':NAME,'learned':LEARNED_NAME,'guided':GUIDED_NAME}[mode],strategic_sequence=dict(schema=SCHEMA,mode=mode,gate=gate,belief=belief))

class StrategicSequencePilot(IntegratedPilot):
    def __init__(self,line,base,config):
        super().__init__(line,Profile(**base['profile']),base['model'],base['opening'],base.get('development'))
        self.base=base;self.config=config;self.attempts=0;self.searched=False
        r=config['belief'];self.pool=_decode(json.dumps(dict(cards=r['cards'],pool=r['pool']),sort_keys=True,separators=(',',':')))
    def _select(self,b):
        gate=self.config['gate'];mode=self.config['mode']
        if self.searched or self.attempts>=MAX_ATTEMPTS or (mode=='learned' and gate['cutoff'] is None) or not eligible(b):return None
        self.attempts+=1;opts=plans(self,b)
        if not opts:return None
        self.pilot_counts['strategic_plan_attempts']+=1
        score=lambda x:sum(a*w for a,w in zip(x.features,gate['weights']))
        if mode=='learned':
            best=max(opts,key=score)
            if score(best)<gate['cutoff']:return None
            self.searched=True
            return best
        if mode=='guided':
            best=max(opts,key=score)
            if score(best)<gate['search_floor']:
                self.pilot_counts['strategic_plan_budget_skipped']+=1;return None
            opts=[best]
        side=b.current;own,belief=_hypotheses(b,side,self.pool)
        if not belief:
            self.pilot_counts['strategic_plan_no_belief']+=1;return None
        self.searched=True;self.pilot_counts['strategic_plan_searches']+=1
        # Both strategic intents compare with the identical integrated suffix;
        # horizon includes three subsequent player turns (rival, own, rival).
        seed=_seed(b,side)^0x5E273;diff=[[] for x in opts];weights=self.config['belief']['weights']
        for n in range(SAMPLES):
            sim=sampled_battle(b,side,own,belief,seed+n*104729)
            r=_value(_branch(deepcopy(sim),side,self.base,self.line_map,(),HORIZON),side,weights)
            for i,plan in enumerate(opts):
                try:v=_value(_branch(deepcopy(sim),side,self.base,self.line_map,plan.actions,HORIZON),side,weights)
                except CandidateRejected:
                    self.pilot_counts['strategic_plan_invalid']+=1
                    diff[i]=None;continue
                if diff[i] is not None:diff[i].append(v-r)
                self.pilot_counts['strategic_plan_pairs']+=1
        chosen=[(sum(d)/SAMPLES,i) for i,d in enumerate(diff) if d is not None and len(d)==SAMPLES and sum(d)/SAMPLES>=.10 and sum(x>.02 for x in d)>=2 and min(d)>=-.05]
        return opts[max(chosen)[1]] if chosen else None
    def _after_setup(self,b):
        plan=self._select(b)
        if plan is None:return super()._after_setup(b)
        self.pilot_counts['strategic_plan_committed']+=1;self.pilot_counts['strategic_plan_'+plan.intent]+=1
        self.pilot_counts['strategic_plan_actions']+=len(plan.actions)
        # Reuse live integrated suffix, without recursive plan selection.
        # _resume invokes self._after_setup, but searched is already true.
        return _resume(self,b,plan.actions)

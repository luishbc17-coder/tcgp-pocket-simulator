"""v0.9.22: interpretable pairwise preference model, not a win predictor.
Only verified one-action interventions are training labels. Public/own features
contain no card identifiers, opponent hand, deck order, seed or final outcome.
A learned decision is limited to the historical and experimental legal proposals.
"""
from dataclasses import replace
import board_features as board_obs
from math import exp, isfinite
from random import Random
from collections import Counter
from training_agent import TrainingPilot, Profile
from strategic_agent import StrategicAgentV097

from memory_versions import ACTION_MEMORY_VERSION as VERSION
FEATURES=('active','hp_fraction','energy','points','damage','ko','finish','threat','danger','next_value','retreat_cost','ready','no_attach','remaining_points','rival_points','bench_count','own_hand','status','damage_when_behind','danger_when_losing','energy_when_ready','future_when_no_damage','active_damage','active_danger')
N=len(FEATURES)
MIN_LABELS=12

def _clip(x,lo=-3.,hi=3.):return max(lo,min(hi,float(x)))
def _sigmoid(x):return 1/(1+exp(-_clip(x,-40,40)))
def index_of(p,m):return next((i for i,x in enumerate(p.all_in_play()) if x is m),None)

def legal(b,p,kind,m):
    if not p.active or b.finished:return False
    if kind=='energy':
        return not p.energy_used and bool(p.selected_energy) and not (b.turn==0 and b.current==b.first) and (m is None or any(x is m for x in p.all_in_play()))
    if m is None:return True
    return (not p.retreated and p.active.can_retreat and any(x is m for x in p.bench) and
            len(p.active.energy)>=b.retreat_cost(p.active,p.bench,p.retreat_discount,b.stadium))

def legacy_choice(pilot,b,p,kind):
    # Same agent instance retains known deck configuration; the old methods
    # may add telemetry but do not perform an action or consume RNG.
    return (StrategicAgentV097.select_energy_target(pilot,p) if kind=='energy'
            else StrategicAgentV097._retreat_option(pilot,b))

def vector(pilot,b,p,kind,m):
    foe=b.players[1-b.current]; board=p.all_in_play()
    if not board or not foe.active:raise ValueError('Campo incompleto')
    ix=index_of(p,m); target=m if m is not None else p.active
    if kind=='retreat':
        rows=pilot._routes(b,p,foe,cards=False)
        row=next(r for r in rows if r['index']==(ix or 0))
    else:
        projected=list(board)
        if ix is not None:projected[ix]=replace(m,energy=[*m.energy,p.selected_energy])
        row=pilot._best_route(pilot._routes(b,p,foe,projected,cards=False))
    hp=max(0,board_obs.remaining_hp(target))/max(1,target.max_hp)
    damage=min(row['damage'],max(0,foe.active.max_hp-foe.active.damage))/150
    danger=float(row['danger']); active=float(target is p.active); ready=float(row['attack'] is not None)
    en=(board_obs.energy_count(target)+(kind=='energy' and m is not None))/4
    future=row['next_turn']/105; behind=float(p.points<foe.points)
    return [_clip(x) for x in (active,hp,en,board_obs.stakes_scale(target.card.points),damage,float(row['ko']),float(row['finish']),row['threat']/150,danger,future,row['cost']/3,ready,float(kind=='energy' and m is None),(3-p.points)/3,board_obs.score_scale(foe.points),board_obs.bench_scale(p.bench),len(p.hand)/10,float(board_obs.status_flag(target.status)),damage*behind,danger*float(foe.points+target.card.points>=3),en*ready,future*(1-min(1,damage)),active*damage,active*danger)]

def difference(a,b):return [x-y for x,y in zip(a,b)]

def validate_model(model):
    if not isinstance(model,dict) or model.get('schema')!=1 or model.get('features')!=list(FEATURES):raise ValueError('Modelo de ações incompatível')
    if not isinstance(model.get('heads'),dict):raise ValueError('Cabeças ausentes')
    for k in ('energy','retreat')+tuple(k for k in ('supporter','tactic') if k in model['heads']):
        h=model['heads'].get(k,{})
        if type(h.get('n')) is not int or h['n']<0 or not isinstance(h.get('weights'),list) or len(h['weights'])!=N or any(type(x) not in (int,float) or not isfinite(x) or abs(x)>20 for x in h['weights']):raise ValueError('Pesos inválidos')
        if 'threshold' in h and (type(h['threshold']) not in (int,float) or not .5<=h['threshold']<=.95):raise ValueError('Limiar de módulo inválido')
    if model.get('active_exploration'):
        from action_explore import TRAINER_FEATURES,KINDS
        if model.get('trainer_features')!=list(TRAINER_FEATURES) or 'supporter' not in model['heads']:raise ValueError('Características de apoiador incompatíveis')
        if any(k not in KINDS for k in model.get('enabled_heads',KINDS)):raise ValueError('Módulos inválidos')
    if 'tactic' in model['heads']:
        from action_tactics import TACTIC_FEATURES
        if model.get('tactic_features')!=list(TACTIC_FEATURES) or not model.get('active_exploration'):raise ValueError('Características táticas incompatíveis')
    if model.get('adaptive_schema') is not None:
        from action_adaptive import VARIANTS,PAIRS
        if model['adaptive_schema']!=1 or not model.get('active_exploration'):raise ValueError('Avaliador adaptativo incompatível')
        for h in model['heads'].values():
            a=h.get('adaptive',{});v=a.get('variant');w=a.get('weights');c=a.get('cutoff')
            if v not in VARIANTS or not isinstance(w,list) or len(w)!=(2*N+len(PAIRS) if v.startswith('nonlinear') else N) or any(type(x) not in (int,float) or not isfinite(x) or abs(x)>20 for x in w):raise ValueError('Pesos adaptativos inválidos')
            if c is not None and (type(c) not in (int,float) or not isfinite(c) or c<=0 or c>1000):raise ValueError('Corte adaptativo inválido')
    elif any('adaptive' in h for h in model['heads'].values()):raise ValueError('Esquema adaptativo ausente')
    threshold=model.get('threshold')
    if type(threshold) not in (int,float) or not .5<=threshold<=.95:raise ValueError('Limiar inválido')
    return model

def fit(labels,seed=1,threshold=.65):
    """Regularized pairwise logistic ranking. One unit per independent game;
    positive vectors point toward the preferred action. No observational wins.
    """
    heads={}; rng=Random(seed)
    for kind in ('energy','retreat'):
        rows=[];seen=set()
        for x in labels:
            if x.get('status')!='verified' or x.get('decision')!=kind or x.get('feature_schema')!=1:continue
            if not x.get('verified', False) or x.get('actual') not in ('left','right','draw') or x.get('counterfactual') not in ('left','right','draw'):continue
            if (x.get('actual')=='left')==(x.get('counterfactual')=='left'):continue
            key=(x.get('deck'),x.get('rival'),x.get('seed'))
            if key in seen:continue
            v=x.get('feature_difference')
            if not isinstance(v,list) or len(v)!=N or any(type(y) not in (int,float) or not isfinite(y) or abs(y)>6 for y in v):continue
            seen.add(key);rows.append([y*(1 if x['actual']=='left' else -1) for y in v])
        w=[0.]*N
        if rows:
            # Balanced symmetric pairs; fixed L2 penalty and full-batch gradient.
            for _ in range(100):
                grad=[0.]*N
                for v in rows:
                    e=1-_sigmoid(sum(a*b for a,b in zip(w,v)))
                    for j,y in enumerate(v):grad[j]+=e*y
                w=[_clip(a+.6*(g/len(rows)-.08*a),-10,10) for a,g in zip(w,grad)]
        heads[kind]=dict(n=len(rows),weights=w,training_preference_accuracy=(sum(sum(a*b for a,b in zip(w,v))>0 for v in rows)/len(rows) if rows else None))
    return validate_model(dict(schema=1,features=list(FEATURES),heads=heads,threshold=threshold,minimum_labels=MIN_LABELS))

class ActionPilot(TrainingPilot):
    def __init__(self,line_map=None,profile=None,model=None):
        super().__init__(line_map,profile,record=False);self.model=validate_model(model);self.action_counts=self.pilot_counts
    def choose(self,b,p,kind,candidate):
        self._calibrated_choice=candidate
        h=self.model['heads'][kind]
        if b is None or h['n']<MIN_LABELS or not p.active or not b.players[1-b.current].active:return candidate
        if not getattr(self.profile,'energy' if kind=='energy' else 'mobility'):return candidate
        prior=legacy_choice(self,b,p,kind)
        if prior is candidate or not legal(b,p,kind,prior) or not legal(b,p,kind,candidate):return candidate
        self.action_counts[kind+'_compared']+=1
        a=vector(self,b,p,kind,candidate);z=vector(self,b,p,kind,prior)
        # Never replace an immediate projected finishing route with a nonfinish.
        if a[6] and not z[6]:return candidate
        prob=_sigmoid(sum(x*y for x,y in zip(h['weights'],difference(a,z))))
        if prob<=1-self.model['threshold']:
            self.action_counts[kind+'_overrides']+=1
            return prior
        return candidate
    def _routes(self,b,p,foe,board=None,*,cards=True):
        # Exact memo only during one pure decision (no actions or RNG consumed).
        # All InPlay fields are included; identity is not used as a state key.
        cache=getattr(self,'_projection_cache',None)
        if cache is None:return super()._routes(b,p,foe,board,cards=cards)
        board=board or p.all_in_play()
        if cards and not any(c.effect in ('leaf','x_speed') for c in p.playable_hand()):cards=False
        key=(cards,tuple(tuple(tuple(v) if isinstance(v,list) else v for v in vars(m).values()) for m in board))
        if key not in cache:cache[key]=super()._routes(b,p,foe,board,cards=cards)
        return cache[key]
    def select_energy_target(self,p):
        self._projection_cache={}
        try:return self.choose(self._context_battle,p,'energy',super().select_energy_target(p))
        finally:self._projection_cache=None
    def _retreat_option(self,b):
        self._projection_cache={}
        try:return self.choose(b,b.players[b.current],'retreat',super()._retreat_option(b))
        finally:self._projection_cache=None

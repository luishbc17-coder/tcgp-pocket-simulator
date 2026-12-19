"""Experimental final-action arbitration; a single contract for ordinary energy
and retreat. A calibrated head may override a legal baseline, never the proof
or already committed sequences. No fit or hidden-information access in play.
"""
from dataclasses import dataclass
from math import isfinite, sqrt
from hashlib import sha256
from random import Random
import numpy as np
from action_learning import FEATURES as BASE_FEATURES, vector, legal, index_of, difference
from development_model import IntegratedPilot
from battle_engine import Battle
from battle_audit import assert_state
from pilot_ablation import _state
from strategic_agent import StrategicAgentV097

NAME='Coordenação de decisões · experimental'
KINDS=('energy','retreat')
FEATURES=tuple('delta_'+f for f in BASE_FEATURES)+(
    'early_active','early_energy','early_future','behind_damage','terminal_risk',
    'active_cost','secondary_ready','secondary_hp','secondary_stage','bias')

@dataclass(frozen=True)
class Alternative:
    slot: int | None
    features: tuple

def options(pilot,b,kind,prior):
    p=b.players[b.current];foe=b.players[1-b.current]
    if kind not in KINDS or b.finished or not p.active or not foe.active or not p.bench:
        return []
    if not legal(b,p,kind,prior) or (kind=='energy' and prior is None):return []
    if not getattr(pilot.profile,'energy' if kind=='energy' else 'mobility'):return []
    if kind=='energy' and any(m.ability in ('nightmare_aura','flame_aura') for m in p.all_in_play()):return []
    if kind=='retreat' and p.retreated:return []
    # Keep a real prior retreat or stay action; avoid hypothetical discounts.
    candidates=p.all_in_play() if kind=='energy' else [None,*p.bench]
    a=vector(pilot,b,p,kind,prior);out=[]
    old=prior if prior is not None else p.active
    for m in candidates:
        if m is prior or not legal(b,p,kind,m):continue
        z=vector(pilot,b,p,kind,m)
        if (a[6] and not z[6]) or (a[5] and not z[5] and not a[8]):continue
        if a[11] and not z[11] and a[4]>=.20 and (not a[8] or z[8]):continue
        d=difference(z,a);early=max(0,5-p.turns_taken)/5
        new=m if m is not None else p.active
        out.append(Alternative(index_of(p,m),tuple(d+[early*d[0],early*d[2],early*d[9],
            float(p.points<foe.points)*d[4],d[19],d[0]*a[10],
            (1-z[0])*z[11]-(1-a[0])*a[11],(1-z[0])*z[1]-(1-a[0])*a[1],
            ((1-z[0])*new.card.stage-(1-a[0])*old.card.stage)/2,1.])))
    return out

def validate(model,reference_id):
    if not isinstance(model,dict) or model.get('schema')!=1 or model.get('features')!=list(FEATURES) or model.get('reference_id')!=reference_id:
        raise ValueError('Coordenação: referência ou características incompatíveis')
    heads=model.get('heads')
    if not isinstance(heads,dict) or set(heads)!=set(KINDS):raise ValueError('Coordenação: módulos inválidos')
    for h in heads.values():
        if not isinstance(h,dict):raise ValueError('Coordenação: módulo inválido')
        w=h.get('weights');c=h.get('cutoff')
        if not isinstance(w,list) or len(w)!=len(FEATURES) or any(type(x) not in (float,int) or not isfinite(x) or abs(x)>10 for x in w):raise ValueError('Coordenação: pesos inválidos')
        if c is not None and (type(c) not in (float,int) or not isfinite(c) or not 0<c<=1):raise ValueError('Coordenação: limiar inválido')
    return model

def coordinated_policy(base,model):
    from self_play import policy_id
    if not base.get('integrated') or base.get('coordinated'):raise ValueError('Referência integrada obrigatória')
    return dict(base,name=NAME,coordinated=validate(model,policy_id(base)))

class CoordinatedPilot(IntegratedPilot):
    def __init__(self,line,profile,model,opening,development,coordinated):
        super().__init__(line,profile,model,opening,development)
        self.coordinated=coordinated
    def _coordinate_action(self,b,kind,proposed):
        h=self.coordinated['heads'][kind]
        if h['cutoff'] is None:return proposed
        opts=options(self,b,kind,proposed)
        if not opts:return proposed
        self.pilot_counts['coord_'+kind+'_compared']+=1
        best=max(opts,key=lambda a:sum(x*y for x,y in zip(h['weights'],a.features)))
        if sum(x*y for x,y in zip(h['weights'],best.features))<h['cutoff']:return proposed
        self.pilot_counts['coord_'+kind+'_changed']+=1
        return None if best.slot is None else b.players[b.current].all_in_play()[best.slot]

def collect_case(left,right,zl,zr,line,base,seed,offset,kind):
    from training_agent import Profile
    side=(offset//2)%2;first=side if offset%2==0 else 1-side
    decks=(right,left) if side else (left,right);zones=(zr,zl) if side else (zl,zr)
    rng=Random(seed^0x5841E);info={}
    def play(branch=False,slot=None):
        class Probe(IntegratedPilot):
            def __init__(self):
                super().__init__(line,Profile(**base['profile']),base['model'],base['opening'],base.get('development'))
                self.ordinal=0;self.eligible=0;self.verified=False
            def _coordinate_action(self,b,k,prior):
                if k!=kind:return prior
                self.ordinal+=1;p=b.players[b.current]
                if branch:
                    if self.ordinal==info['ordinal']:
                        if _state(b)!=info['snapshot'] or index_of(p,prior)!=info['prior']:
                            raise ValueError('Prefixo da coordenação divergente')
                        self.verified=True
                        m=None if slot is None else p.all_in_play()[slot]
                        if not legal(b,p,k,m):raise ValueError('Intervenção ilegal')
                        return m
                    return prior
                opts=options(self,b,k,prior)
                if opts:
                    self.eligible+=1
                    if rng.randrange(self.eligible)==0:
                        info.update(ordinal=self.ordinal,snapshot=_state(b),prior=index_of(p,prior),
                                    choices=opts,turn=p.turns_taken,behind=p.points<b.players[1-b.current].points)
                return prior
        probe=Probe();agents=[StrategicAgentV097(line),StrategicAgentV097(line)];agents[side]=probe
        callbacks=[None,None];callbacks[side]=probe.select_opening
        b=Battle(*decks,*zones,seed=seed,force_first=first,opening_selectors=callbacks)
        assert_state(b,'coord início')
        while not b.finished:
            agents[b.current].play_turn(b);assert_state(b,'coord fim turno')
        if branch and not probe.verified:raise ValueError('Prefixo não alcançado')
        return b,int(b.winner==side)
    original,win=play()
    if not info:return None,1
    repeat,ref=play(True,info['prior'])
    if repeat.log!=original.log or win!=ref:raise ValueError('Replay original divergente')
    rows=[]
    for alt in info['choices']:
        _,result=play(True,alt.slot)
        rows.append(dict(slot=alt.slot,features=list(alt.features),delta=result-win))
    return dict(seed=seed,kind=kind,turn=info['turn'],behind=info['behind'],reference_win=win,alternatives=rows),2+len(rows)

def fit(groups,reference_id):
    heads={};seen=set()
    for g in groups:
        if g['seed'] in seen or g['kind'] not in KINDS or not 1<=len(g['alternatives'])<=3:raise ValueError('Grupo inválido')
        seen.add(g['seed'])
        for a in g['alternatives']:
            if a['delta'] not in (-1,0,1) or len(a['features'])!=len(FEATURES) or any(type(v) not in (int,float) or not isfinite(v) or abs(v)>10 for v in a['features']):raise ValueError('Rótulo inválido')
    for kind in KINDS:
        rows=[g for g in groups if g['kind']==kind]
        def reserved(g):return int(sha256(str(g['seed']).encode()).hexdigest(),16)%3==0
        train=[g for g in rows if not reserved(g)]
        cal=[g for g in rows if reserved(g)]
        x=[];y=[];q=[]
        for g in train:
            for a in g['alternatives']:
                x.append(a['features']);y.append(a['delta']);q.append(1/len(g['alternatives']))
        w=np.zeros(len(FEATURES))
        if x:
            x=np.asarray(x);y=np.asarray(y);q=np.asarray(q)
            w=np.linalg.solve(x.T@(x*q[:,None])+np.eye(len(FEATURES))*18,x.T@(q*y))
        pairs=[]
        for g in cal:
            a=max(g['alternatives'],key=lambda a:float(np.dot(a['features'],w)))
            pairs.append((float(np.dot(a['features'],w)),a['delta']))
        # Fixed grid set before outcomes; use one selection per game, including ties.
        table=[]
        for c in (.005,.015,.03,.05,.075,.1,.15):
            vals=[v for s,v in pairs if s>=c];up=vals.count(1);down=vals.count(-1)
            k=max(1,up+down);p=up/k;z=2.69 # conservative for seven candidate cutoffs
            lower=(p+z*z/(2*k)-z*sqrt(p*(1-p)/k+z*z/(4*k*k)))/(1+z*z/k)
            table.append(dict(cutoff=c,n=len(vals),up=up,down=down,lower=lower))
        ok=[r for r in table if len(train)>=100 and r['n']>=50 and r['up']+r['down']>=25 and r['lower']>.5]
        best=max(ok,key=lambda r:r['up']-r['down']) if ok else None
        heads[kind]=dict(weights=w.tolist(),cutoff=best['cutoff'] if best else None,train=len(train),calibration=len(cal),table=table)
    return validate(dict(schema=1,features=list(FEATURES),reference_id=reference_id,heads=heads),reference_id)

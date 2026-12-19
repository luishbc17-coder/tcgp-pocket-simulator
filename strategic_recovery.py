"""Learn a single high-impact preparation from two-turn and full-game replays.
Only public/own features at inference. One decision opportunity per game; the
frozen integrated pilot executes the remaining turn and all following turns.
"""
from dataclasses import dataclass
from math import isfinite
from development_model import IntegratedPilot,_proof_feasible,gap
from winning_turn import _possible
from turn_combo import _public_preview,_advance,_moves,_supports,_apply
from strategic_sequence import _stats,_score,_features,FEATURES as PREFIX_FEATURES
from training_agent import Profile

NAME='Recuperação estratégica · experimental'
SCHEMA=1
FEATURES=(*PREFIX_FEATURES,'development','energy_progress','own_stakes','enemy_stakes',
          'own_ready','own_bench_energy','enemy_bench_energy','own_status','enemy_status',
          'root_risk','root_ko','action_retreat','action_energy','action_cyrus','action_heal','action_boost')
AURAS={'nightmare_aura','flame_aura','soothing_wind','flower_shield'}

@dataclass(frozen=True)
class Proposal:
    intent:str
    action:tuple
    features:tuple


def _energy_progress(root,move):
    k,_,slot=move
    if k!='energy' or not slot:return 0.
    p=root.players[root.current];m=p.all_in_play()[slot]
    gains=[]
    for a in m.available_attacks:
        before=gap(a.cost,m.energy,p.energy_types);after=gap(a.cost,[*m.energy,p.selected_energy],p.energy_types)
        if 0<=after<before<=3 and a.damage>=30:
            gains.append(min(1.,a.damage/100)/(after+1))
    return max(gains,default=0.)


def proposals(pilot,b):
    p,f=b.players[b.current],b.players[1-b.current]
    if b.finished or not p.active or not f.active or not p.bench or not 2<=b.turn<=19:return []
    if _possible(b) and _proof_feasible(b):return [] # preserve terminal proof
    if any(m.ability in AURAS for m in p.all_in_play()):return []
    root=_public_preview(b);initial=_stats(pilot,root)
    # Cheap state screen: genuine immediate pressure or useful bench investment.
    if initial[0]<=0 and initial[2]<20 and not any(m.energy for m in p.bench):return []
    moves=[m for m in _moves(root) if m[0]!='trainer']
    moves.extend(m for m in _supports(root) if m[1]!='leaf')
    if not p.item_locked and not p.trainer_locked and any(c.effect=='potion' for c in p.playable_hand()):
        moves.extend(('trainer','potion',j) for j,m in enumerate(p.all_in_play()) if m.damage)
    best={}
    for a in moves:
        v=_advance(root,a)
        if v is None or v.finished:continue
        y=_stats(pilot,v);progress=_energy_progress(root,a)
        # A guaranteed/forecast KO is not discarded for speculative defence.
        if initial[5] and not y[5]:continue
        intents=[]
        press=_score(v,(a,),y,'pressure')-_score(root,(),initial,'pressure')
        defend=_score(v,(a,),y,'protection')-_score(root,(),initial,'protection')
        if press>=12 and (y[0]-initial[0]>=20 or y[5]>initial[5]):intents.append(('pressure',press))
        if initial[2]+10*p.active.poisoned+20*p.active.burned>=.75*initial[1] and (y[6]<initial[6] or y[1]-y[2]>=initial[1]-initial[2]+25) and defend>=8:
            intents.append(('protection',defend))
        if progress and initial[0]>=20 and y[0]>=initial[0] and y[6]<=initial[6]:
            intents.append(('development',100*progress+10*(y[3]-initial[3])))
        for intent,score in intents:
            if intent in best and best[intent][0]>=score:continue
            x=(*_features(root,initial,v,y,(a,),intent),float(intent=='development'),progress,
               p.active.card.points/3,f.active.card.points/3,initial[3]/3,
               sum(len(m.energy) for m in p.bench)/6,sum(len(m.energy) for m in f.bench)/6,
               float(p.active.has_special_condition),float(f.active.has_special_condition),initial[6],initial[5],
               float(a[0]=='retreat'),float(a[0]=='energy'),float(a[1]=='cyrus'),
               float(a[1] in ('potion','center_lady','irida')),float(a[0]=='trainer' and a[1] not in ('cyrus','potion','center_lady','irida')))
            best[intent]=(score,Proposal(intent,a,tuple(float(z) for z in x)))
    out=[]
    for intent in ('protection','pressure','development'):
        if intent in best and best[intent][1].action not in [r.action for r in out]:out.append(best[intent][1])
    return out


def validate(model,reference_id):
    if not isinstance(model,dict) or model.get('schema')!=SCHEMA or model.get('reference_id')!=reference_id or model.get('features')!=list(FEATURES):raise ValueError('Recuperação: referência incompatível')
    w=model.get('weights');cut=model.get('cutoff')
    if not isinstance(w,list) or len(w)!=len(FEATURES) or any(type(x) not in (int,float) or not isfinite(x) or abs(x)>10 for x in w):raise ValueError('Recuperação: pesos inválidos')
    if cut is not None and (type(cut) not in (int,float) or not isfinite(cut) or not 0<cut<=1):raise ValueError('Recuperação: limiar inválido')
    return model


def recovery_policy(base,model):
    from self_play import policy_id
    if not base.get('integrated') or any(base.get(k) for k in ('regression_guard','strategic_recovery','strategic_sequence','coordinated','archetype_strategy')):raise ValueError('Recuperação exige referência integrada sem empilhamento')
    return dict(base,name=NAME,strategic_recovery=validate(model,policy_id(base)))


def choose(opts,model):
    if not opts or model['cutoff'] is None:return None
    score=lambda row:sum(a*w for a,w in zip(row.features,model['weights']))
    best=max(opts,key=score)
    return best if score(best)>=model['cutoff'] else None


class StrategicRecoveryPilot(IntegratedPilot):
    def __init__(self,line,base,model):
        super().__init__(line,Profile(**base['profile']),base['model'],base['opening'],base.get('development'))
        self.recovery=model;self.recovery_seen=False

    def _after_setup(self,b):
        if not self.recovery_seen and self.recovery['cutoff'] is not None:
            opts=proposals(self,b)
            if opts:
                self.recovery_seen=True
                self.pilot_counts['recovery_opportunities']+=1
                row=choose(opts,self.recovery)
                if row is not None:
                    _apply(b,(row.action,))
                    self.pilot_counts['recovery_committed']+=1
                    self.pilot_counts['recovery_'+row.intent]+=1
                    if b.finished:
                        if b._in_turn:b.end_turn()
                        return
        return super()._after_setup(b)

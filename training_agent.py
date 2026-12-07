"""Opt-in parameterized pilot. Does not change any previous agent."""
from dataclasses import dataclass, asdict
from pilot_ablation_agents import AblationPilot
from decision_pilot import DecisionPilot
from strategic_agent import StrategicAgentV097

@dataclass(frozen=True)
class Profile:
    mobility: bool=True
    energy: bool=False
    margin: int=32
    damage_guard: float=.8
    damage_weight: float=1.2
    threat_weight: float=.8
    future_weight: float=.7
    cost_weight: float=1.3
    energy_margin: int=24
    def __post_init__(self):
        if type(self.mobility) is not bool or type(self.energy) is not bool: raise ValueError('Flags inválidas')
        for name,lo,hi in [('margin',16,100),('damage_guard',0,1),('damage_weight',.5,2),('threat_weight',.4,1.5),('future_weight',.2,1.5),('cost_weight',.5,2),('energy_margin',0,100)]:
            v=getattr(self,name)
            if type(v) not in (int,float) or not lo<=v<=hi: raise ValueError(f'Parâmetro inválido: {name}')
    def export(self): return asdict(self)

CONTROL=Profile(mobility=False,energy=False)

def public_state(b):
    p,foe=b.players[b.current],b.players[1-b.current]
    def board(x):
        return [dict(id=m.card.id,hp=m.max_hp-m.damage,energy=list(m.energy),status=m.status,points=m.card.points) for m in x.all_in_play()]
    return dict(turn=b.turn,own=board(p),opponent=board(foe),own_points=p.points,opponent_points=foe.points,
                hand=[c.id for c in p.hand],selected_energy=p.selected_energy,energy_used=p.energy_used,
                supporter_used=p.supporter_used,retreated=p.retreated,retreat_discount=p.retreat_discount,
                trainer_locked=p.trainer_locked,item_locked=p.item_locked,zone_next=p.zone_next,energy_types=list(p.energy_types))

class TrainingPilot(AblationPilot):
    def __init__(self,line_map=None,profile=None,record=True):
        super().__init__(line_map); self.profile=profile or Profile(); self.mobility=self.profile.mobility; self.energy=self.profile.energy
        self.record=record; self.training_records=[]; self._training_notes=None
    def _evaluate(self,b,p,foe,active,bench,*,cost=0,items=0,supporter=False,promoted=False):
        r=super()._evaluate(b,p,foe,active,bench,cost=cost,items=items,supporter=supporter,promoted=promoted)
        q=self.profile
        # Adjust interpretable terms of the old score without modifying damage/legality.
        danger_penalty=(55+35*active.card.points+(100 if foe.points+active.card.points>=3 else 0)) if r['danger'] else 0
        useful=min(r['damage'],max(0,foe.active.max_hp-foe.active.damage))
        r['score']+= (q.damage_weight-1)*useful-(q.threat_weight-1)*(.14*min(r['hp'],r['threat'])+danger_penalty)+(.28*(q.future_weight-1))*r['next_turn']-17*(q.cost_weight-1)*cost
        return r
    def _best_route(self,rows):
        stay=rows[0]; q=self.profile
        if stay['finish'] or not q.mobility: return stay
        eligible=[stay]
        for r in rows[1:]:
            # Protect a useful attack. A projected finishing move is exempt.
            if not r['finish'] and stay['damage']>=20 and r['damage']<stay['damage']*q.damage_guard: continue
            if r['finish'] or r['score']>=stay['score']+q.margin: eligible.append(r)
        return max(eligible,key=lambda r:r['score'])
    def _note(self,decision,chosen,alternatives,reason):
        super()._note(decision,chosen,alternatives,reason)
        if self._training_notes is not None and decision in ('mobility','retreat','energy_projection'):
            self._training_notes.append(dict(decision=decision,chosen=chosen,alternatives=list(alternatives[:24]),alternatives_total=len(alternatives)))
    def _record_call(self,b,kind,func):
        if not self.record or b is None or len(self.training_records)>=64: return func()
        p=b.players[b.current]; board=p.all_in_play(); state=public_state(b); self._training_notes=[]
        try:
            result=func(); notes=self._training_notes
            target=p.active if kind=='discount' and p.retreated and not state['retreated'] else result
            idx=next((i for i,m in enumerate(board) if m is target),None)
            if kind=='retreat' and target is None and board:idx=0
            for n in notes:
                if len(self.training_records)>=64: break
                self.training_records.append(dict(state=state,chosen_index=idx,**n))
            return result
        finally: self._training_notes=None
    def _leaf_retreat_when_useful(self,battle):
        if not self.mobility: return StrategicAgentV097._leaf_retreat_when_useful(self,battle)
        return self._record_call(battle,'discount',lambda:DecisionPilot._leaf_retreat_when_useful(self,battle))
    def _retreat_option(self,battle):
        if not self.mobility: return StrategicAgentV097._retreat_option(self,battle)
        return self._record_call(battle,'retreat',lambda:DecisionPilot._retreat_option(self,battle))
    def select_energy_target(self,p):
        if not self.energy: return StrategicAgentV097.select_energy_target(self,p)
        b=self._context_battle
        def choose():
            # Old energy policy is a fallback. Require calibrated improvement.
            legacy=StrategicAgentV097.select_energy_target(self,p)
            if b is None or not p.active or not p.selected_energy: return legacy
            foe=b.players[1-b.current]
            if not foe.active:return legacy
            from dataclasses import replace
            board=p.all_in_play(); options=[]
            for i,m in enumerate(board):
                projected=list(board); projected[i]=replace(m,energy=[*m.energy,p.selected_energy])
                route=self._best_route(self._routes(b,p,foe,projected)); options.append(dict(route,index=i,name=m.card.name,score=route['score']+(7 if m is legacy else 0)))
            best=max(options,key=lambda r:r['score']); prior=next((r for r in options if board[r['index']] is legacy),None)
            if prior and best['score']<prior['score']+self.profile.energy_margin: best=prior
            if legacy is None and best['score']<self._best_route(self._routes(b,p,foe))['score']+self.profile.energy_margin:return None
            self._note('energy_projection',best['name'],options,'Calibração de ganho mínimo de energia.')
            return board[best['index']]
        return self._record_call(b,'energy',choose)

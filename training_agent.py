"""Opt-in parameterized pilot. Does not change any previous agent."""
import board_features as board_obs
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
    trainer: bool=False
    copycat_margin: int=2
    heal_priority: bool=True
    def __post_init__(self):
        if any(type(getattr(self,k)) is not bool for k in ("mobility","energy","trainer","heal_priority")): raise ValueError('Flags inválidas')
        for name,lo,hi in [('margin',16,100),('damage_guard',0,1),('damage_weight',.5,2),('threat_weight',.4,1.5),('future_weight',.2,1.5),('cost_weight',.5,2),('energy_margin',0,100),('copycat_margin',1,5)]:
            v=getattr(self,name)
            if type(v) not in (int,float) or not lo<=v<=hi: raise ValueError(f'Parâmetro inválido: {name}')
    def export(self): return asdict(self)

CONTROL=Profile(mobility=False,energy=False)

def active_profile(p):return p.mobility or p.energy or p.trainer

def effective_key(p):
    d=p.export()
    if not p.mobility:
        for k in ('margin','damage_guard'):d.pop(k)
    if not p.energy:d.pop('energy_margin')
    if not (p.energy or p.mobility):
        for k in ('damage_weight','threat_weight','future_weight','cost_weight'):d.pop(k)
    if not p.trainer:
        for k in ('copycat_margin','heal_priority'):d.pop(k)
    return tuple(sorted(d.items()))


def public_state(b):
    p,foe=b.players[b.current],b.players[1-b.current]
    def board(x):
        return [dict(id=m.card.id,hp=board_obs.remaining_hp(m),energy=list(m.energy),status=m.status,points=m.card.points) for m in x.all_in_play()]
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

    def _budding_expeditioner_when_useful(self,battle):
        super()._budding_expeditioner_when_useful(battle)
        if not self.profile.trainer or battle.finished:return
        p,foe=battle.players[battle.current],battle.players[1-battle.current]
        if p.supporter_used or p.trainer_locked or not p.active or not foe.active:return
        hand=p.playable_hand()
        # A projected immediate finishing Cyrus target takes priority over draw,
        # but only for a plain, payable attack and a damaged opposing Bench.
        cyrus=next((c for c in hand if c.effect=='cyrus'),None)
        if cyrus and not p.active.has_special_condition and not p.active.mirror_shot_pending:
            plain=[a for a in p.active.available_attacks if not a.effect and battle.has_attack_resources(p,a)]
            hit=self._forecast(battle,p.active,foe.active,p.bench,owner=p)
            if not (hit['ko'] and (p.points+foe.active.card.points>=3 or not foe.bench)):
                options=[]
                for j,m in enumerate(foe.bench,1):
                    if m.damage<=0 or p.points+m.card.points<3 or m.disguise_ready:continue
                    damage=max((self.predicted_damage(p.active,m,a,len(p.bench),stadium=battle.stadium) for a in plain if battle.can_pay_energy(p.active,a,m)),default=0)
                    if damage>=m.max_hp-m.damage:options.append((j,m,damage))
                if options:
                    j,target,damage=max(options,key=lambda x:x[2]-(x[1].max_hp-x[1].damage))
                    if self.record and len(self.training_records)<64:
                        self.training_records.append(dict(state=public_state(battle),chosen_index=j,decision='supporter_control',chosen=cyrus.name,alternatives=[dict(index=0,name='Manter alvo',score=hit['damage'])]+[dict(index=i,name=m.card.name,score=d) for i,m,d in options],alternatives_total=1+len(options)))
                    battle.play_trainer(cyrus,target=target);return
        # Preserve other special supporter lines rather than consume their turn.
        if any(c.kind=='supporter' and c.effect not in ('research','copycat','irida') for c in hand):return
        if (self._damage_supporter_ko(battle) is not None or self._barry_attack(battle) is not None
            or self._reserve_will_for_psychic_blaster(battle) or self._lorelei_target_ko(battle) is not None):return
        research=next((c for c in hand if c.effect=='research'),None)
        copycat=next((c for c in hand if c.effect=='copycat'),None)
        irida=next((c for c in hand if c.effect=='irida'),None)
        state=public_state(battle) if self.record else None
        choices=[dict(name='Deferir à política antiga',index=0,score=0)]
        choice=None; idx=0
        # Research retains the existing hand; Copycat exchanges it. Only public
        # hand size and own known cards are used, never hidden opponent contents.
        if research and p.deck and len(p.hand)<=5:
            choices.append(dict(name=research.name,index=1,score=min(2,len(p.deck))))
        if copycat and p.deck:
            remaining=[c for c in p.hand if c is not copycat]
            critical=sum(c.kind=='pokemon' and c.stage>0 and any(m.card.name.casefold()==c.evolves_from.casefold() for m in p.all_in_play()) for c in remaining)
            final_size=min(10,len(foe.hand),len(p.deck)+len(remaining))
            net=final_size-len(remaining)
            score=net-2*critical
            choices.append(dict(name=copycat.name,index=2,score=score,net_draw=net,known_evolutions=critical))
            if research and critical==0 and score>=min(2,len(p.deck))+self.profile.copycat_margin:
                choice=copycat;idx=2
        if irida and self.profile.heal_priority and 'water' in p.active.energy and p.active.damage:
            hp=p.active.max_hp-p.active.damage; healed=min(40,p.active.damage)
            threat=self._threat(battle,p.active,foe)
            hit=self._forecast(battle,p.active,foe.active,p.bench,owner=p)
            # Avoid spending a supporter merely to heal when a finishing attack exists.
            if hp<=threat<hp+healed and not (hit['ko'] and (p.points+foe.active.card.points>=3 or not foe.bench)):
                choices.append(dict(name=irida.name,index=3,score=healed,threat=threat,hp=hp));choice=irida;idx=3
        if self.record and len(choices)>1 and len(self.training_records)<64:
            self.training_records.append(dict(state=state,chosen_index=idx,decision='supporter',chosen=choice.name if choice else 'Política antiga',alternatives=choices,alternatives_total=len(choices)))
        choice=self._supporter_decision(battle,choice)
        if choice is not None:battle.play_trainer(choice)

    def _supporter_decision(self,battle,choice):
        """Opt-in decision hook; historical profiles remain exactly unchanged."""
        return choice

    def _elegant_cape_when_useful(self,battle):
        if self.profile.trainer and self.profile.heal_priority and not battle.finished:
            p,foe=battle.players[battle.current],battle.players[1-battle.current]
            m=p.active; cape=next((c for c in p.playable_hand() if c.effect=='elegant_cape'),None)
            if cape and m and m.card.stage==1 and not m.tool and foe.active:
                hp=m.max_hp-m.damage; threat=self._threat(battle,m,foe)
                if hp<=threat<hp+30:
                    if self.record and len(self.training_records)<64:
                        candidates=[dict(index=i,name=x.card.name,score=int(x is m),hp=x.max_hp-x.damage) for i,x in enumerate(p.all_in_play()) if x.card.stage==1 and not x.tool]
                        self.training_records.append(dict(state=public_state(battle),chosen_index=0,decision='tool_protection',chosen=m.card.name,alternatives=candidates,alternatives_total=len(candidates)))
                    battle.try_equip(cape,m);return
        super()._elegant_cape_when_useful(battle)

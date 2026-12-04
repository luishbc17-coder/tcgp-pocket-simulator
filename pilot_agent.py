"""Opt-in resource/retreat pilot; evaluates legal moves using visible information."""
from dataclasses import replace
from battle_engine import Battle
from strategic_agent import StrategicAgentV097


class TempoPilot(StrategicAgentV097):
    policy_name = 'tempo_pilot_v1'

    def _note(self, decision, chosen, alternatives, reason):
        b = self._context_battle
        if b is None or getattr(b,'trace',True) is None:
            return
        super()._note(decision,chosen,alternatives,reason)

    def play_turn(self,battle):
        side=battle.current
        self.turn_at_start=battle.turn
        before=len(battle.log)
        self.decision_records.clear()
        try:
            return super().play_turn(battle)
        finally:
            if self.decision_records:
                # Leaf/X Speed may test a retreat before acting. Keep only the
                # final comparison, identify actual actions via engine events.
                selected={}
                for note in self.decision_records:
                    if note['decision'] in ('energy','retreat'):
                        selected[note['decision']]=note
                logs=battle.log[before:]
                actions={'energy':next((x for x in logs if x.startswith(f'P{side} manual energy:')),None),
                         'retreat':next((x for x in logs if x.startswith(f'P{side} retreats into ')),None)}
                if not hasattr(battle,'pilot_notes'):
                    battle.pilot_notes=[]
                for key,event in actions.items():
                    if key in selected or event:
                        row=selected.get(key,{'decision':key,'turn':self.turn_at_start,'player':side,
                                              'reason':'Ação executada pela rotina específica da carta.',
                                              'chosen':None,'alternatives':[]})
                        if event and key=='retreat' and row.get('chosen')!=event.split('retreats into ',1)[-1]:
                            row={**row,'alternatives':[],'chosen':None,
                                 'reason':'Recuo executado pela rotina de um Apoiador antes da comparação normal.'}
                        battle.pilot_notes.append({**row,'executed':event})
            elif getattr(battle,'trace',True) is not None:
                logs=battle.log[before:]
                for key,prefix in [('energy',f'P{side} manual energy:'),('retreat',f'P{side} retreats into ')]:
                    event=next((x for x in logs if x.startswith(prefix)),None)
                    if event:
                        if not hasattr(battle,'pilot_notes'):
                            battle.pilot_notes=[]
                        battle.pilot_notes.append(dict(decision=key,turn=self.turn_at_start,player=side,
                             executed=event,chosen=None,alternatives=[],reason='Ação executada pela rotina específica da carta.'))

    def _position(self,battle):
        self.turn_at_start=battle.turn
        return battle.players[battle.current],battle.players[1-battle.current]

    def _damage(self, attacker, opponent, attack, own_bench, rival_bench, stadium):
        if attack.effect in ('both_benches_times_20','frenzied_blade'):
            amount=20*(len(own_bench)+len(rival_bench))
            amount+=attack.damage if attack.effect=='frenzied_blade' else 0
            attack=replace(attack,damage=amount,effect='')
        return self.predicted_damage(attacker,opponent,attack,len(own_bench),stadium=stadium)

    @staticmethod
    def _hp(mon):
        return mon.max_hp-mon.damage

    def _hit(self,att,defender,bench,enemy_bench,battle,*,promoted=False):
        best=(0.,0.,False,None)
        if not att.can_attack:
            return best
        for a in Battle.available_attacks(att,[att,*bench]):
            if a.effect=='hexing_flight' and not promoted and att.entered_active_at!=battle.turn:
                continue
            if not battle.can_pay_energy(att,a,defender):
                continue
            damage=self._damage(att,defender,a,bench,enemy_bench,battle.stadium)
            ko=damage>=self._hp(defender) and a.effect not in ('coin_bonus_30','three_coins_20_each',
                    'continuous_steps','psychic_blaster','water_snipe_130_discard')
            value=min(damage,self._hp(defender))+(110+25*defender.card.points if ko else 0)
            if a.effect in ('search_eevee_evolution','draw_1','search_rockruff_evolution'):
                value+=17
            if a.effect in ('zone_water_to_two_bench','zone_psychic_to_two_bench'):
                value+=18*min(2,len(bench))
            if a.effect=='snipe_20_bench' and enemy_bench:
                value+=10
            if att.ability=='snowy_terrain':
                value+=9
            if a.effect in ('recoil_10','recoil_20','recoil_50'):
                recoil=int(a.effect.rsplit('_',1)[1])
                value-=recoil*.5+((100 if not ko else 35) if recoil>=self._hp(att) else 0)
            if value>best[0]:
                best=(value,damage,ko,a.name)
        return best

    def _risk(self,att,defender,own_bench,rival_bench,battle):
        _,damage,_,_=self._hit(defender,att,rival_bench,own_bench,battle)
        # A deterministic forecast of charged attacks, not a claim about the
        # opponent's next play. Bench snipes are not counted as Active damage.
        if defender.ability=='snowy_terrain':
            damage+=20
        if defender.tool and defender.tool.effect=='deceptive_needle' and defender.card.has_type('darkness'):
            damage+=10
        return damage

    def _situation(self,active,bench,foe,battle,*,promoted=False,cost=0):
        value,damage,ko,attack=self._hit(active,foe.active,bench,foe.bench,battle,promoted=promoted)
        threat=0 if ko else self._risk(active,foe.active,bench,foe.bench,battle)
        losing=threat>=self._hp(active)
        # Higher prize liability and investing in a soon-KO'd board have a cost.
        score=value-.17*min(self._hp(active),threat)-(33+22*active.card.points if losing else 0)-16*cost
        if active.ability=='snowy_terrain' and not losing:
            score+=16
        return dict(name=active.card.name,attack=attack,score=round(score,2),damage=round(damage),
                    threat=round(threat),hp=self._hp(active),possible_ko_next=ko,
                    imminent_ko=losing,retreat_cost=cost)

    def select_energy_target(self,player):
        b=self._context_battle
        if b is None or not player.active or not player.selected_energy:
            return super().select_energy_target(player)
        p,foe=self._position(b)
        if not foe.active:
            return super().select_energy_target(player)
        def baseline():
            # Legacy priority is retained unless the new lookahead identifies
            # a material improvement on today's public board.
            return StrategicAgentV097.select_energy_target(self,p)

        legacy=baseline()
        mon=p.all_in_play()
        energy=p.selected_energy
        options=[]
        active=p.active
        old=self._situation(active,p.bench,foe,b)
        for i,target in enumerate(mon):
            hypothetical=replace(target,energy=[*target.energy,energy])
            now=hypothetical if i==0 else active
            bench=[hypothetical if m is target else m for m in p.bench]
            row=self._situation(now,bench,foe,b)
            via=None
            if not p.retreated and now.can_retreat:
                need=b.retreat_cost(now,bench,p.retreat_discount,b.stadium)
                if len(now.energy)>=need:
                    for j,other in enumerate(bench):
                        rest=[x for k,x in enumerate(bench) if k!=j]+[replace(now,energy=now.energy[need:])]
                        route=self._situation(other,rest,foe,b,promoted=True,cost=need)
                        if route['score']>row['score']+15:
                            row=route
                            via=other.card.name
            # On an otherwise stable board, estimate whether today's manual
            # Energy unlocks a real attack next turn, including evolution in hand.
            upcoming=[]
            for c in p.hand:
                if c.kind=='pokemon' and c.stage==target.card.stage+1 and c.evolves_from.casefold()==target.card.name.casefold():
                    upcoming.append(c)
            next_type=p.zone_next or energy
            now_cards=[target.card,*upcoming]
            later=0.
            for card in now_cards:
                after=replace(hypothetical,card=card,energy=[*hypothetical.energy,next_type])
                without=replace(after,energy=[*target.energy,next_type])
                for a in card.attacks:
                    if b.can_pay_energy(after,a,foe.active) and not b.can_pay_energy(without,a,foe.active):
                        dmg=self._damage(after,foe.active,a,p.bench,foe.bench,b.stadium)
                        later=max(later,min(43,dmg*.37))
            if i==0 and row['imminent_ko'] and via is None:
                later=0
            score=row['score']+later+(9 if target is legacy else 0)
            options.append({**row,'name':target.card.name,'index':i,'score':round(score,2),'next_turn_bonus':round(later,2),
                            'via':via,'energy':energy})
        best=max(options,key=lambda r:r['score'])
        fallback=next((opt for opt in options if mon[opt['index']] is legacy),None)
        # Avoid relocating Energy for tiny or strictly speculative score changes.
        if fallback and (best['score']<fallback['score']+16 or
                         best['damage']<=fallback['damage'] and not fallback['imminent_ko']
                         and not best['via'] and best['next_turn_bonus']<fallback['next_turn_bonus']+22):
            best=fallback
        elif legacy is None and best['score']<old['score']+15:
            self._note('energy','não anexar',options,'Nenhum alvo ganhou ataque ou progresso suficiente nesta estimativa.')
            return None
        self._note('energy',best['name'],options,
            (f'Anexar {energy}; rota para {best["via"]}.' if best['via'] else
             f'Anexar {energy}; dano do Ativo estimado em {best["damage"]}, resposta visível em {best["threat"]}.')
            +' A pontuação inclui preparo para o próximo turno.')
        return mon[best['index']]

    def _retreat_option(self,battle):
        p,foe=self._position(battle)
        if not p.active or not p.active.can_retreat or p.retreated or not p.bench or not foe.active:
            return None
        need=battle.retreat_cost(p.active,p.bench,p.retreat_discount,battle.stadium)
        if len(p.active.energy)<need:
            return None
        stay=self._situation(p.active,p.bench,foe,battle)
        options=[{**stay,'name':'manter '+p.active.card.name}]
        for j,other in enumerate(p.bench):
            rest=[x for k,x in enumerate(p.bench) if k!=j]+[replace(p.active,energy=p.active.energy[need:])]
            options.append({**self._situation(other,rest,foe,battle,promoted=True,cost=need),'index':j})
        best=max(options,key=lambda r:r['score'])
        if (best is options[0] or best['score']<stay['score']+20
                or (stay['possible_ko_next'] and not best['possible_ko_next'])
                or (not best['attack'] and (not stay['imminent_ko'] or best['imminent_ko']))):
            self._note('retreat','manter ativo',options,'O ganho estimado não compensa perder Energia ou o ataque disponível.')
            return None
        self._note('retreat',best['name'],options,
            f'Recuo custa {need} Energia; dano estimado muda de {stay["damage"]} para {best["damage"]}.')
        return p.bench[best['index']]

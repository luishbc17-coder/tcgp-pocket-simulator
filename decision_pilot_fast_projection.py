"""Experimental v0.9.21 public-board tactical policy.

Uses bounded deterministic projections, not full two-turn rollouts. All actual
moves go through the audited engine. The historical strategic policy is unchanged.
"""
from collections import Counter
from copy import copy
from dataclasses import replace
from strategic_agent import StrategicAgentV097
from battle_engine import Battle

# Effects for which an expected damage estimate must not be treated as a sure KO.
_UNCERTAIN = {'coin_bonus_30','three_coins_20_each','continuous_steps','psychic_blaster',
              'water_snipe_130_discard','ice_blade','rabbit_jumping','draco_meteor',
              'supernatural_feather','hexing_flight','frenzied_blade','both_benches_times_20'}

class DecisionPilotFastProjection(StrategicAgentV097):
    policy_name = 'decision_fast_projection'

    def __init__(self,line_map=None):
        super().__init__(line_map)
        self.pilot_counts=Counter()

    def _forecast(self, b, attacker, defender, bench, *, promoted=False, future=False, owner=None):
        """No RNG, no hidden rival hand/deck. Damage is an estimate, not engine replay."""
        # Strict identity cache only inside one non-mutating energy decision.
        # Hold strong references so Python cannot recycle object IDs.
        cache=getattr(self,'_energy_forecast_cache',None)
        if cache is not None:
            refs=(attacker,defender,*bench)
            key=(tuple(map(id,refs)),promoted,future,id(owner) if owner is not None else None)
            cached=cache.get(key)
            if cached is not None:
                self.pilot_counts['forecast_cache_hits']+=1
                return cached[1].copy()
        best={'value':0.,'damage':0.,'ko':False,'attack':None}
        if not attacker or not defender or not attacker.can_attack:
            return best
        for a in Battle.available_attacks(attacker,[attacker,*bench]):
            if a.effect=='hexing_flight' and not promoted and attacker.entered_active_at!=b.turn:
                continue
            if not b.can_pay_energy(attacker,a,defender,attack_supporter=owner.active_damage_supporter if owner and not future else ''):
                continue
            if owner is not None and not future and not b.has_attack_resources(owner,a):
                continue
            dmg=self.predicted_damage(attacker,defender,a,len(bench),stadium=b.stadium)
            if a.effect in ('water_snipe_130_discard','ice_blade','draco_meteor','supernatural_feather'):
                # These may target other slots; don't infer Active KO from nominal damage.
                dmg=0.
            remaining=max(0,defender.max_hp-defender.damage)
            ko=(dmg>=remaining>0 and a.effect not in _UNCERTAIN and not attacker.mirror_shot_pending
                and attacker.status!='confused' and not defender.disguise_ready)
            value=min(dmg,remaining)+((115+40*defender.card.points) if ko else 0)
            if attacker.status=='confused' or attacker.mirror_shot_pending:
                value*=.55
            # Retain some value for setup attacks without relying on nominal damage.
            if a.effect in ('search_eevee_evolution','search_rockruff_evolution','find_friend_any','draw_1','call_family_basic'):
                value+=22
            if a.effect in ('growth_spurt','synthesis','amass_metal_1','amass_fighting_2','zone_water_to_two_bench','zone_psychic_to_two_bench','fantasia_force'):
                value+=25
            if a.effect=='discard_all_self_energy':
                value-=12*len(attacker.energy)
            elif a.effect=='discard_2_self_random':
                value-=12*min(2,len(attacker.energy))
            if a.effect in ('recoil_10','recoil_20','recoil_50'):
                recoil=int(a.effect.rsplit('_',1)[1]); value-=recoil*.6
                if recoil>=attacker.max_hp-attacker.damage: value-=180
            if best['attack'] is None or value>best['value']:
                best=dict(value=value,damage=dmg,ko=ko,attack=a.name)
        if cache is not None:
            cache[key]=(refs,best.copy())
        return best

    def _threat(self,b,active,foe,*,ko=False):
        """Maximum visible response with zero or one additional zone energy.
        A KO may expose a new Active. Ignore future draws and hidden hand entirely.
        """
        # Compute invariant board and retreat feasibility once, rather than
        # for every potential bench promotion and projected energy.
        board=foe.all_in_play()
        attackers=foe.bench if ko else [foe.active,*foe.bench]
        damage=0.
        bench_energy_allowed=True
        bench_can_promote=True
        if not ko and foe.bench:
            if not foe.active.can_retreat:
                bench_can_promote=False
            else:
                retreat_cost=b.retreat_cost(foe.active,foe.bench,0,b.stadium)
                available=len(foe.active.energy)
                bench_can_promote=available+1>=retreat_cost
                bench_energy_allowed=available>=retreat_cost
        # Identical energy types produce identical projected attackers.
        energy_options=(None,*dict.fromkeys(foe.energy_types))
        for m in attackers:
            if m is None: continue
            on_bench=not ko and m is not foe.active
            if on_bench and not bench_can_promote: continue
            bench=[x for x in board if x is not m and (not ko or x is not foe.active)]
            options=(None,) if on_bench and not bench_energy_allowed else energy_options
            asleep=m.status in ('asleep','paralyzed')
            bonus=20 if m.ability=='snowy_terrain' else 0
            promoted=m is not foe.active
            for e in options:
                if e is None and not asleep:
                    projected=m
                else:
                    projected=copy(m)
                    projected.energy=[*m.energy]+([e] if e else [])
                    if asleep: projected.status=''
                hit=self._forecast(b,projected,active,bench,promoted=promoted,future=True)
                candidate=hit['damage']+bonus
                if candidate>damage:
                    damage=candidate
        return damage

    @staticmethod
    def _evolution_index(p):
        evolutions={}
        for card in p.hand:
            if card.kind=='pokemon':
                evolutions.setdefault((card.stage,card.evolves_from.casefold()),[]).append(card)
        return evolutions

    def _next_value(self,b,active,bench,p,foe,*,active_doomed=False,evolutions=None):
        """Approximate next own attack after one manual energy and known evolution."""
        best=0.
        zone=p.zone_next or p.selected_energy
        board=[active,*bench]
        # Reuse the caller's ordered lookup across projected energy targets.
        if evolutions is None:
            evolutions=self._evolution_index(p)
        if active_doomed:
            bench_access=.68
        else:
            retreat=b.retreat_cost(active,bench,p.retreat_discount,b.stadium)
            bench_access=.68 if active.can_retreat and len(active.energy)>=retreat else .20
        for m in board:
            cards=[m.card,*evolutions.get((m.card.stage+1,m.card.name.casefold()),())]
            rest=[x for x in board if x is not m]
            access=(.35 if active_doomed else 1.) if m is active else bench_access
            for c in cards:
                if c is m.card and zone is None:
                    future=m
                else:
                    future=copy(m)
                    future.card=c
                    future.energy=[*m.energy]+([zone] if zone else [])
                    if c is not m.card: future.clear_active_effects()
                f=self._forecast(b,future,foe.active,rest,promoted=m is not active,future=True)
                best=max(best,min(105.,max(0.,f['value']))*access)
        return best

    def _evaluate(self,b,p,foe,active,bench,*,cost=0,items=0,supporter=False,promoted=False,evolutions=None):
        hit=self._forecast(b,active,foe.active,bench,promoted=promoted,owner=p)
        risk=self._threat(b,active,foe,ko=hit['ko'])
        hp=active.max_hp-active.damage
        # A known KO that finishes the game dominates resource savings.
        finish=hit['ko'] and (p.points+foe.active.card.points>=3 or not foe.bench)
        danger=risk+10*active.poisoned+20*active.burned>=hp
        penalty=(55+35*active.card.points+(100 if foe.points+active.card.points>=3 else 0)) if danger else 0
        future=self._next_value(b,active,bench,p,foe,active_doomed=danger,evolutions=evolutions)
        score=hit['value']-.14*min(hp,risk)-penalty+.28*future-17*cost-8*items-24*supporter
        if finish: score+=1000
        return dict(name=active.card.name,score=round(score,4),attack=hit['attack'],damage=hit['damage'],
                    threat=risk,hp=hp,ko=hit['ko'],danger=danger,finish=finish,next_turn=round(future,2),cost=cost)

    def _routes(self,b,p,foe,board=None,*,cards=True,evolutions=None):
        board=board or p.all_in_play(); active,*bench=board
        rows=[dict(self._evaluate(b,p,foe,active,bench,evolutions=evolutions),index=0,leaf=False,speeds=0)]
        if p.retreated or not active.can_retreat or not bench: return rows
        hand=p.playable_hand() if cards else []
        leaf=not p.supporter_used and any(c.effect=='leaf' and c.kind=='supporter' for c in hand)
        speeds=min(2,sum(c.effect=='x_speed' and c.kind=='item' for c in hand)) if not p.item_locked else 0
        base=b.retreat_cost(active,bench,p.retreat_discount,b.stadium)
        for l in range(int(leaf)+1):
            for s in range(speeds+1):
                need=b.retreat_cost(active,bench,p.retreat_discount+2*l+s,b.stadium)
                if need>len(active.energy) or (l+s and need==base): continue
                if s and b.retreat_cost(active,bench,p.retreat_discount+2*l+s-1,b.stadium)==need: continue
                if l and b.retreat_cost(active,bench,p.retreat_discount+s,b.stadium)==need: continue
                old=replace(active,energy=list(active.energy[need:])); old.clear_active_effects()
                for i,m in enumerate(bench,1):
                    rest=[x for j,x in enumerate(bench,1) if j!=i]+[old]
                    row=self._evaluate(b,p,foe,m,rest,cost=need,items=s,supporter=bool(l),promoted=True,evolutions=evolutions)
                    rows.append(dict(row,index=i,leaf=bool(l),speeds=s))
        return rows

    @staticmethod
    def _best_route(rows):
        stay=rows[0]; best=max(rows,key=lambda r:r['score'])
        if stay['finish']: return stay
        if best['index'] and best['score']>=stay['score']+16 and not (stay['finish'] and not best['finish']):
            return best
        return stay

    def _leaf_retreat_when_useful(self,battle):
        p,foe=battle.players[battle.current],battle.players[1-battle.current]
        if battle.finished or not p.active or not foe.active or p.retreated or not p.bench: return
        # Called twice by the unchanged tactical turn routine. Before manual
        # attachment, avoid spending mobility on an uncertain preparation move.
        rows=self._routes(battle,p,foe); best=self._best_route(rows)
        self.pilot_counts['mobility_evaluations']+=1
        if not best['index'] or not (best['leaf'] or best['speeds']): return
        before_energy=not p.energy_used and not (battle.turn==0 and battle.first==battle.current)
        if before_energy and not best['finish'] and best['score']<rows[0]['score']+55: return
        dest=p.bench[best['index']-1]
        if best['leaf']:
            battle.play_trainer(next(c for c in p.playable_hand() if c.effect=='leaf'))
            self.pilot_counts['leaf_used_for_retreat']+=1
        for _ in range(best['speeds']):
            battle.play_trainer(next(c for c in p.playable_hand() if c.effect=='x_speed'))
            self.pilot_counts['x_speed_used_for_retreat']+=1
        battle.retreat(dest)
        self.pilot_counts['discounted_retreats']+=1
        self._note('mobility',dest.card.name,rows,'Desconto e recuo executados pelo motor; compara dano, ameaça e preparo.')

    def _retreat_option(self,battle):
        p,foe=battle.players[battle.current],battle.players[1-battle.current]
        if not p.active or not foe.active or not p.bench or p.retreated: return None
        rows=self._routes(battle,p,foe,cards=False); best=self._best_route(rows)
        self._note('retreat',best['name'],rows,'Compara manter ativo e recuo com ameaça estimada e custo de energia.')
        return p.bench[best['index']-1] if best['index'] else None

    def select_energy_target(self,p):
        # Cache lifetime is exactly one decision: no battle state mutations here.
        self._energy_forecast_cache={}
        try:
            return self._select_energy_target_uncached(p)
        finally:
            self._energy_forecast_cache=None

    def _select_energy_target_uncached(self,p):
        b=self._context_battle
        if b is None or not p.active or not p.selected_energy: return super().select_energy_target(p)
        foe=b.players[1-b.current]
        if not foe.active: return super().select_energy_target(p)
        legacy=super().select_energy_target(p)
        board=p.all_in_play(); options=[]
        evolutions=self._evolution_index(p)
        for i,m in enumerate(board):
            projected=list(board); projected[i]=replace(m,energy=[*m.energy,p.selected_energy])
            route=self._best_route(self._routes(b,p,foe,projected,evolutions=evolutions))
            # Reward typed energy progress, but not energy on a doomed Active.
            score=route['score']+(7 if m is legacy else 0)
            options.append(dict(route,name=m.card.name,index=i,score=score,route=route['name']))
        best=max(options,key=lambda r:r['score'])
        prior=next((x for x in options if board[x['index']] is legacy),None)
        if prior and best['score']<prior['score']+12: best=prior
        if legacy is None:
            stay=self._best_route(self._routes(b,p,foe,evolutions=evolutions))
            if best['score']<stay['score']+12: return None
        self.pilot_counts['energy_evaluations']+=1
        if board[best['index']] is not legacy: self.pilot_counts['energy_changed_from_legacy']+=1
        self._note('energy_projection',best['name'],options,'Energia avaliada junto com recuo, ameaça e ataque do próximo turno.')
        return board[best['index']]

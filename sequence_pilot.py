"""Opt-in bounded turn planner. Public-board projections, not hidden-information
rollouts. Commit only a legal deterministic preparation prefix; ordinary attack
selection and the rest of the turn remain with the frozen adaptive pilot.
"""
from dataclasses import replace
from action_explore import ExplorationPilot
from action_learning import legal
from tactical_finish import _AttackPreview, _NonDeterministic
from battle_engine import RuleError

PLANNER_SCHEMA=2
BEAM=8
MARGIN=22


def _preview(real):
    # The original preview creates empty hidden zones and a non-random RNG.
    v=_AttackPreview(real);p=v.players[v.current];src=real.players[real.current]
    p.hand=list(src.hand)
    for flag in ('trainer_locked','item_locked','zone_next','turns_taken','will_pending'):
        setattr(p,flag,getattr(src,flag))
    v.players[1-v.current].energy_types=real.players[1-real.current].energy_types
    return v


def _card(p,e):
    return next((c for c in p.playable_hand() if c.effect==e and
                 ((c.kind=='item' and not p.item_locked) or (c.kind=='supporter' and not p.supporter_used))),None)


def _prefix(view,plan):
    p=view.players[view.current];board=p.all_in_play()
    if plan['attach'] is not None:
        view.attach(board[plan['attach']])
        if view.finished:return
    if plan['dest']:
        if plan['leaf']:view.play_trainer(_card(p,'leaf'))
        for _ in range(plan['speeds']):view.play_trainer(_card(p,'x_speed'))
        view.retreat(board[plan['dest']])
    if plan['heal']:
        c=_card(p,plan['heal'])
        if plan['heal']=='potion':view.play_trainer(c,p.active)
        else:view.play_trainer(c)


def _make_view(b,plan):
    v=_preview(b)
    try:
        _prefix(v,plan)
        return None if v.finished else v
    except (RuleError,_NonDeterministic,AttributeError,IndexError,TypeError):
        # An unsupported deterministic preview is not a legal proposal.
        return None


class SequencePilot(ExplorationPilot):
    """Learned policy supplies the attachment prior; beam ranks short sequences.
    No policy weights are changed; no true RNG is used to evaluate alternatives.
    """
    def __init__(self,line,profile,model):
        super().__init__(line,profile,model)
        self._sequence_turn=None
        self._sequence_phases=set()

    def _winning_ability(self,b):
        """Try a single public knockout, optionally after evolution or Candy."""
        p,enemy=b.players[b.current],b.players[1-b.current]
        targets=[i for i,m in enumerate(enemy.all_in_play())
                 if m.max_hp-m.damage<=20 and (p.points+m.card.points>=3 or (i==0 and not enemy.bench))]
        if not targets:
            return False
        candy=_card(p,'rare_candy')
        forms=[c for c in p.hand if c.kind=='pokemon' and c.ability=='water_shuriken']
        def apply(view,slot,evo,use_candy,dest):
            own=view.players[view.current]
            source=own.all_in_play()[slot]
            target=view.players[1-view.current].all_in_play()[dest]
            if use_candy:
                view.rare_candy(candy,source,evo,self.line_map)
            elif evo:
                view.evolve(source,evo)
            if not view.finished:
                view.use_ability(source,target)
        for evo in [None]+forms:
            for slot,mon in enumerate(p.all_in_play()):
                if evo is None and mon.ability!='water_shuriken':
                    continue
                use_candy=bool(evo and evo.stage==2 and mon.card.stage==0)
                if use_candy and not candy:
                    continue
                for dest in targets:
                    v=_preview(b)
                    self.pilot_counts['ability_finish_checks']+=1
                    try:
                        apply(v,slot,evo,use_candy,dest)
                    except (RuleError,_NonDeterministic):
                        continue
                    if v.finished and v.winner==b.current:
                        apply(b,slot,evo,use_candy,dest)
                        self.pilot_counts['ability_finishes']+=1
                        self.pilot_counts['finish_evolutions']+=int(bool(evo))
                        self.pilot_counts['finish_candy']+=int(use_candy)
                        return True
        return False

    def _guzma_when_useful(self,battle,*,urgent_only=False):
        # First hook after begin_turn. The caller checks finished immediately.
        if urgent_only and not battle.finished and self._winning_ability(battle):
            return
        return super()._guzma_when_useful(battle,urgent_only=urgent_only)

    def _plans(self,b,prior):
        p=b.players[b.current];foe=b.players[1-b.current]
        board=p.all_in_play();can_attach=legal(b,p,'energy',None)
        # Attachment-triggered damage/shield effects can change the table;
        # let the ordinary policy handle these rather than approximate them.
        if can_attach and any(m.ability in ('nightmare_aura','flame_aura','soothing_wind','flower_shield') for m in board):return []
        indices=list(range(len(board))) if can_attach else [None]
        if can_attach and prior is None:indices.append(None)
        leaf=bool(_card(p,'leaf'));speeds=min(2,sum(c.effect=='x_speed' and c.kind=='item' for c in p.playable_hand())) if not p.item_locked else 0
        if p.trainer_locked:speeds=0
        out=[]
        for a in indices:
            initial=dict(attach=a,dest=0,leaf=False,speeds=0,heal=None,cost=0)
            v=_make_view(b,initial)
            if v is None:continue
            q=v.players[v.current];active=q.active;bench=q.bench
            routes=[initial]
            if not q.retreated and active.can_retreat and bench:
                base=v.retreat_cost(active,bench,q.retreat_discount,v.stadium)
                # Pareto filter: different payments/consumptions are useful;
                # never spend a card that does not reduce the payment.
                for l in range(int(leaf)+1):
                    for s in range(speeds+1):
                        need=v.retreat_cost(active,bench,q.retreat_discount+2*l+s,v.stadium)
                        if need>len(active.energy) or ((l or s) and need==base):continue
                        if l and v.retreat_cost(active,bench,q.retreat_discount+s,v.stadium)==need:continue
                        if s and v.retreat_cost(active,bench,q.retreat_discount+2*l+s-1,v.stadium)==need:continue
                        routes.extend(dict(initial,dest=i,leaf=bool(l),speeds=s,cost=need) for i in range(1,len(board)))
            for r in routes:
                # Cheap public-board score for beam pruning; exact prefix
                # is replayed below before the expensive strategic evaluation.
                target=q.all_in_play()[r['dest']]
                others=[m for m in q.all_in_play() if m is not target]
                hit=self._forecast(v,target,v.players[1-v.current].active,others,promoted=bool(r['dest']),owner=q)
                cheap=hit['value']-17*r['cost']-24*r['leaf']-8*r['speeds']
                if hit['ko'] and (q.points+foe.active.card.points>=3 or not foe.bench):cheap+=1000
                out.append(dict(r,cheap=cheap))
        # Retain every stay/attachment branch; only prune retreat routes.
        stays=[x for x in out if not x['dest']]
        moves=sorted((x for x in out if x['dest']),key=lambda x:(-x['cheap'],x['attach']!=prior))[:BEAM]
        candidates=stays+moves
        full=[]
        for r in candidates:
            v=_make_view(b,r)
            if v is None:continue
            q=v.players[v.current];f=v.players[1-v.current]
            def evaluate(view,plan):
                own=view.players[view.current];opp=view.players[1-view.current]
                # Costs refer to the actual prefix, not an extra hypothetical retreat.
                info=self._evaluate(view,own,opp,own.active,own.bench,cost=plan['cost'],items=plan['speeds']+int(plan['heal']=='potion'),supporter=plan['leaf'] or plan['heal']=='irida')
                return dict(plan,**{k:info[k] for k in ('score','finish','danger','damage','attack','threat','hp')})
            full.append(evaluate(v,r))
            # A single deterministic healing action is enough for this first
            # version. Do not enumerate repeated potions or random healing.
            for effect in ('potion','irida'):
                if not _card(q,effect) or not q.active.damage:continue
                if effect=='irida' and 'water' not in q.active.energy:continue
                heal=dict(r,heal=effect);hv=_make_view(b,heal)
                if hv is not None:full.append(evaluate(hv,heal))
        return full

    def _leaf_retreat_when_useful(self,b):
        p=b.players[b.current];foe=b.players[1-b.current]
        if b.finished or not p.active or not foe.active:return
        can_attach=legal(b,p,'energy',None)
        phase='before_energy' if can_attach else 'after_energy'
        turn=(b.turn,b.current)
        if turn!=self._sequence_turn:self._sequence_turn=turn;self._sequence_phases.clear()
        # Expensive search only if a relevant mobility/healing card is legal.
        relevant=(p.bench and not p.retreated and p.active.can_retreat and (_card(p,'leaf') or _card(p,'x_speed'))) or (p.active.damage and (_card(p,'potion') or _card(p,'irida')))
        if not relevant and can_attach and p.bench and not p.retreated and p.active.can_retreat:
            # Include ordinary retreats when one attachment could unlock a KO.
            cost=b.retreat_cost(p.active,p.bench,p.retreat_discount,b.stadium)
            relevant=cost<=len(p.active.energy)+1 and any(
                a.damage>=foe.active.max_hp-foe.active.damage
                and len(a.cost)<=len(m.energy)+1 for m in p.bench for a in m.card.attacks)
        if phase in self._sequence_phases or not relevant:return super()._leaf_retreat_when_useful(b)
        self._sequence_phases.add(phase)
        # Use learned attachment as reference, but do not count speculative
        # decisions as executed learned overrides.
        prior=None
        if can_attach:
            counts=self.pilot_counts.copy()
            old_context=self._context_battle;self._context_battle=b
            try:target=super().select_energy_target(p)
            finally:
                self._context_battle=old_context
                self.pilot_counts.clear();self.pilot_counts.update(counts)
            prior=next((i for i,m in enumerate(p.all_in_play()) if m is target),None)
        plans=self._plans(b,prior)
        self.pilot_counts['sequence_searches']+=1
        self.pilot_counts['sequence_candidates']+=len(plans)
        def keep(reason):
            self.pilot_counts['sequence_skip_'+reason]+=1
            return super(SequencePilot,self)._leaf_retreat_when_useful(b)
        if not plans:return keep('empty')
        refs=[r for r in plans if r['attach']==prior and not r['heal'] and not r['dest']]
        if not refs:return keep('no_reference')
        ref=refs[0]
        best=max(plans,key=lambda r:(r['score'],r['attach']==prior,not r['dest'],not r['heal']))
        # Don't trade an immediate payoff for speculative preparation. Healing
        # alone requires a change in survival estimate; early attach alone is
        # deferred to the standard attachment hook.
        useful=bool(best['dest'] or best['heal']) and best['attack'] is not None
        if best['heal'] and not best['dest'] and not (ref['danger'] and not best['danger']):useful=False
        if ref['finish'] or (ref['damage']>=20 and best['damage']<ref['damage']*.8 and (not ref['danger'] or best['danger'])):useful=False
        if not useful:return keep('guard' if best['dest'] or best['heal'] else 'stay')
        if best['score']<ref['score']+MARGIN:return keep('margin')
        if _make_view(b,best) is None:return keep('invalid')
        # Execute the verified deterministic prefix using the live audited API.
        # Never force an attack forecast: subsequent abilities/Trainers may
        # change the table, so the original attack phase chooses afresh.
        _prefix(b,best)
        self.pilot_counts['sequence_committed']+=1
        self.pilot_counts['sequence_attach']+=int(best['attach'] is not None)
        self.pilot_counts['sequence_retreat']+=int(bool(best['dest']))
        self.pilot_counts['sequence_leaf']+=int(best['leaf'])
        self.pilot_counts['sequence_speed']+=best['speeds']
        self.pilot_counts['sequence_heal']+=int(bool(best['heal']))
        self.pilot_counts['sequence_changed_learned_target']+=int(can_attach and best['attach']!=prior)
        self._note('sequence',str({k:best[k] for k in ('attach','dest','leaf','speeds','heal','attack')}),plans,'Busca limitada em prefixos legais; ataque reavaliado pelo motor.')

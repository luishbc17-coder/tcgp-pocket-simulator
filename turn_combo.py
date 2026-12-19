"""A bounded comparison of combined turn preparations, with exact suffix replay.

Uses the same sampled public-information belief model as Monte Carlo, but
replays the complete remainder of the turn with the frozen reference pilot.
Draw branches can revisit evolution and newly available abilities before
resuming the ordinary policy. All live actions use the audited engine.
"""
from copy import deepcopy
from state_clone import clone_player
from dataclasses import replace
from battle_engine import RuleError, NAMED_DAMAGE_SUPPORTERS
from battle_audit import assert_state, StateInvariantError
from tactical_finish import _AttackPreview, _NoRandom, _NonDeterministic
from sequence_pilot import SequencePilot
from monte_carlo import rollout_policy, _decode, _hypotheses, sampled_battle, _seed, _value
from strategic_agent import StrategicAgentV097
import json

NAME = 'Turno combinado · experimental'
FAST_NAME = 'Evolução rápida · experimental'
SCHEMA = 2
SAMPLES = 6
HORIZON = 2
MAX_SEARCHES = 2
MARGIN = .12
DRAW = ('research', 'copycat', 'iono')
BOOSTS = {'giovanni', 'red_supporter', 'barry', 'iris', 'korrina', *NAMED_DAMAGE_SUPPORTERS}


def combo_policy(planner, memory, gameplay, value):
    prepared = rollout_policy(planner, memory, gameplay, value)
    payload = dict(prepared['rollout'], schema=SCHEMA, samples=SAMPLES, horizon=HORIZON, max_searches=MAX_SEARCHES)
    return dict(planner, name=NAME, combo=payload)


def _public_preview(real):
    # Keep every public flag/defense/zone size-independent effect. No hidden
    # card ID, order, opponent next energy or actual RNG is carried forward.
    side = real.current
    p, f = real.players[side], real.players[1-side]
    a = clone_player(replace(p, deck=[], starting_roster=()))
    z = clone_player(replace(f, deck=[], hand=[], starting_roster=(), zone_next=None))
    v = _AttackPreview.__new__(_AttackPreview)
    v.players = [a,z] if side == 0 else [z,a]
    v.current = side
    v.first = real.first
    v.turn = real.turn
    v.finished = False
    v.winner = None
    v.stadium = real.stadium
    v._in_turn = True
    v.log = []
    v.rng = _NoRandom()
    return v


def _trainer(p, effect):
    return next((c for c in p.playable_hand()
                 if c.effect == effect
                 and not (c.kind == 'supporter' and p.supporter_used)
                 and not (c.kind == 'item' and p.item_locked)), None)


def _apply(b, actions):
    """Actions use board slots in the state immediately preceding each action."""
    for kind, effect, slot in actions:
        if b.finished:break
        p, foe = b.players[b.current], b.players[1-b.current]
        if kind == 'energy':b.attach(p.all_in_play()[slot])
        elif kind == 'retreat':b.retreat(p.all_in_play()[slot])
        else:
            card = _trainer(p,effect)
            if card is None:raise RuleError('Combined preparation no longer legal')
            if effect == 'cyrus':b.play_trainer(card,target=foe.all_in_play()[slot])
            elif effect in ('potion','center_lady'):b.play_trainer(card,target=p.all_in_play()[slot])
            elif effect == 'eevee_bag':b.play_trainer(card,option='boost')
            else:b.play_trainer(card)


def _advance(v, action):
    # Clone the public board, not the live RNG; deepcopy cannot query _NoRandom.
    w = _public_preview(v)
    try:
        _apply(w,(action,))
        return w
    except StateInvariantError:
        raise
    except (RuleError,_NonDeterministic):
        return None


def _supports(v):
    p, f = v.players[v.current], v.players[1-v.current]
    for e in ('cyrus','leaf','irida','center_lady','giovanni','red_supporter','barry','iris','korrina',*sorted(NAMED_DAMAGE_SUPPORTERS)):
        c = _trainer(p,e)
        if c is None:continue
        if e == 'cyrus':
            for j,m in enumerate(f.bench,1):
                if m.damage:yield ('trainer',e,j)
        elif e == 'center_lady':
            if p.active.damage or p.active.has_special_condition:yield ('trainer',e,0)
        elif e == 'irida':
            if any(m.damage and 'water' in m.energy for m in p.all_in_play()):yield ('trainer',e,None)
        elif e == 'leaf':
            if p.bench and not p.retreated and p.active.can_retreat:yield ('trainer',e,None)
        elif e in BOOSTS:
            if e in NAMED_DAMAGE_SUPPORTERS and not any(m.card.name in NAMED_DAMAGE_SUPPORTERS[e][1] for m in p.all_in_play()):continue
            yield ('trainer',e,None)
    if _trainer(p,'eevee_bag') and any(m.card.evolves_from.casefold()=='eevee' for m in p.all_in_play()):
        yield ('trainer','eevee_bag',None)


def _moves(v):
    p = v.players[v.current]
    if not p.energy_used and p.selected_energy and not (v.turn == 0 and v.first == v.current):
        for j,_ in enumerate(p.all_in_play()):yield ('energy','',j)
    if p.bench and not p.retreated and p.active.can_retreat:
        cost = v.retreat_cost(p.active,p.bench,p.retreat_discount,v.stadium)
        if cost <= len(p.active.energy):
            for j,_ in enumerate(p.bench,1):yield ('retreat','',j)
        elif _trainer(p,'x_speed') and cost <= len(p.active.energy)+1:
            yield ('trainer','x_speed',None)


def _rank(pilot,v,actions):
    p,f = v.players[v.current],v.players[1-v.current]
    if v.finished:
        return 10000 if v.winner==v.current else -10000
    if not p.active or not f.active:return -10000
    # The cheap rank is only for proposing candidates; the exact suffix
    # subsequently executes attacks, conditions and knockouts in the engine.
    hit=pilot._forecast(v,p.active,f.active,p.bench,owner=p)
    hp=f.active.max_hp-f.active.damage
    bonus=0
    if hit['attack']:
        bonus=v.damage_supporter_bonus(p.active_damage_supporter,f.active,p.active.card)
        if p.active.card.evolves_from.casefold()=='eevee':bonus+=p.eevee_attack_bonus
        if p.korrina_boost and p.active.card.has_type('fighting'):bonus+=30
    expected=hit['damage']+bonus
    ko=hit['ko'] or (bonus>0 and hit['damage']>0 and expected>=hp and f.active.card.points and not f.active.disguise_ready)
    if ko and (p.points+f.active.card.points>=3 or not f.bench):
        extra=500
    elif ko:extra=100+40*f.active.card.points
    else:extra=0
    # Costs disfavor spending a Supporter/retreat for negligible board change.
    trainer=sum(kind=='trainer' for kind,_,_ in actions)
    retreat=sum(kind=='retreat' for kind,_,_ in actions)
    energy=sum(kind=='energy' for kind,_,_ in actions)
    future=sum(min(3,len(m.energy)) for m in p.all_in_play())
    return min(hp,max(0,expected))+extra+8*future+min(100,p.active.max_hp-p.active.damage)*.1-9*trainer-6*retreat-2*energy+200*p.points


def tactical_candidate(pilot,b):
    root=_public_preview(b)
    support=list(_supports(root))
    if not support:return None
    # Short beam: moves can precede or follow a trainer. Keep trainer-free
    # paths for comparison and prune with a fixed cheap public score.
    seen=set();beam=[((),root,_rank(pilot,root,()))];rows=list(beam)
    for _ in range(3):
        nxt=[]
        for path,v,_score in beam:
            if v.finished:continue
            moves=list(_moves(v))
            if not any(a[0]=='trainer' and a[1]!='x_speed' for a in path):moves+=list(_supports(v))
            for action in moves:
                if action[0]=='trainer' and action[1]=='x_speed' and any(a[1]=='x_speed' for a in path):continue
                childpath=(*path,action)
                if childpath in seen:continue
                seen.add(childpath)
                w=_advance(v,action)
                if w is not None:
                    nxt.append((childpath,w,_rank(pilot,w,childpath)))
        if not nxt:break
        # Keep best trainer paths AND paths without them, regardless of order.
        def has_trainer(row):return any(k=='trainer' and e!='x_speed' for k,e,_ in row[0])
        beam=sorted(nxt,key=lambda row:row[2],reverse=True)
        beam=[r for r in beam if has_trainer(r)][:5]+[r for r in beam if not has_trainer(r)][:3]
        rows.extend(beam)
    plain=max(r[2] for r in rows if not any(k=='trainer' and e!='x_speed' for k,e,_ in r[0]))
    combined=[r for r in rows if any(k=='trainer' and e!='x_speed' for k,e,_ in r[0])]
    if not combined:return None
    best=max(combined,key=lambda r:(r[2],-len(r[0])))
    if best[2]<plain+20:return None
    return best[0]


def draw_candidate(b):
    p,f=b.players[b.current],b.players[1-b.current]
    if p.supporter_used or p.trainer_locked or not p.deck:return None
    hand=p.playable_hand()
    def live(c):
        if c.kind=='pokemon':
            if c.stage==0:return len(p.bench)<3
            return any(c.evolves_from.casefold()==m.card.name.casefold() for m in p.all_in_play())
        return c.kind=='item' and c.effect!='rare_candy' and not p.item_locked
    research=_trainer(p,'research')
    copycat=_trainer(p,'copycat')
    iono=_trainer(p,'iono')
    # Avoid shuffling a critical evolution or consuming a marginal redraw.
    # Prefer Copycat over Research when the gain is clear; seek a new
    # evolution after drawing before moving to the energy/attack phase.
    if copycat and len(f.hand)>=max(3,len(hand)+1) and not any(live(c) for c in hand if c is not copycat):
        return (('trainer','copycat',None),)
    if research and len(hand)<=7 and (not p.supporter_used):
        # Evaluate earlier sequencing even if Research was the baseline.
        if any(m.card.stage<2 for m in p.all_in_play()) or _trainer(p,'misty'):
            return (('trainer','research',None),)
    if iono and len(hand)>=3 and not any(live(c) for c in hand if c is not iono):
        return (('trainer','iono',None),)
    return None


class CandidateRejected(RuleError):
    """Only a speculative preparation was illegal; not a reference failure."""


def _resume(agent,sim,actions,*,speculative=False):
    if actions:
        try:
            _apply(sim,actions)
        except StateInvariantError:
            raise
        except RuleError as exc:
            if not speculative:raise
            raise CandidateRejected(str(exc)) from exc
        if sim.finished:
            if sim._in_turn:sim.end_turn()
            return
        if actions[0][1] in DRAW:
            from planning_agent import PlanningAgentV0912
            setup=PlanningAgentV0912(agent.line_map)
            setup._execute_planned_evolutions(sim)
            if not sim.finished:setup._execute_planned_abilities(sim)
            if sim.finished:
                if sim._in_turn:sim.end_turn()
                return
    agent._after_setup(sim)


class CombinedPilot(SequencePilot):
    def __init__(self,line,profile,model,config):
        super().__init__(line,profile,model)
        if config.get('schema')!=SCHEMA or (config['samples'],config['horizon'],config['max_searches'])!=(SAMPLES,HORIZON,MAX_SEARCHES):
            raise ValueError('Configuração de turno combinado incompatível')
        self.config=config
        self.pool=_decode(json.dumps(dict(cards=config['cards'],pool=config['pool']),sort_keys=True,separators=(',',':')))
        self.combo_searches=0

    def _branch(self,sim,actions,side):
        agent=SequencePilot(self.line_map,self.profile,self.model)
        agent._context_battle=sim
        agent._turn_sequence_events=[]
        _resume(agent,sim,actions,speculative=True)
        assert_state(sim,'Turno combinado prefixo e restante')
        others=[StrategicAgentV097(self.line_map),StrategicAgentV097(self.line_map)]
        for _ in range(HORIZON):
            if sim.finished:break
            others[sim.current].play_turn(sim)
            assert_state(sim,'Turno combinado futuro')
        return _value(sim,side,self.config['weights'])

    def _after_setup(self,b):
        p,f=b.players[b.current],b.players[1-b.current]
        if self.combo_searches>=MAX_SEARCHES or b.finished or p.trainer_locked or not p.active or not f.active:
            return super()._after_setup(b)
        # At most one tactical and one draw challenger per search.
        try:
            draw=draw_candidate(b)
            relevant=any(c.effect in ('cyrus','leaf','irida','center_lady','eevee_bag',*BOOSTS)
                         for c in p.playable_hand())
            tactical=tactical_candidate(self,b) if relevant else None
        except StateInvariantError:
            raise
        except (RuleError,_NonDeterministic):
            self.pilot_counts['combo_invalid_candidate']+=1
            return super()._after_setup(b)
        candidates=[x for x in (tactical,draw) if x]
        if not candidates:return super()._after_setup(b)
        side=b.current
        own,belief=_hypotheses(b,side,self.pool)
        if not belief:
            self.pilot_counts['combo_no_hypothesis']+=1
            return super()._after_setup(b)
        self.combo_searches+=1
        self.pilot_counts['combo_searches']+=1
        self.pilot_counts['combo_candidates']+=len(candidates)
        delta=[[] for _ in candidates]
        seed=_seed(b,side)^0xC0B10
        for i in range(SAMPLES):
            sim=sampled_battle(b,side,own,belief,seed+104729*i)
            # A broken reference or inconsistent sample is a failed experiment.
            ref=self._branch(deepcopy(sim),(),side)
            for j,actions in enumerate(candidates):
                try:
                    v=self._branch(deepcopy(sim),actions,side)
                except StateInvariantError:
                    raise
                except CandidateRejected as e:
                    self.pilot_counts['combo_invalid']+=1
                    self.pilot_counts['combo_invalid_'+type(e).__name__]+=1
                    return super()._after_setup(b)
                delta[j].append(v-ref)
                self.pilot_counts['combo_pairs']+=1
        eligible=[(sum(ds)/len(ds),j) for j,ds in enumerate(delta)
                  if sum(ds)/len(ds)>=MARGIN and sum(d>.02 for d in ds)>=4 and sum(d<-.02 for d in ds)<=1]
        if not eligible:return super()._after_setup(b)
        _,idx=max(eligible)
        actions=candidates[idx]
        self.pilot_counts['combo_committed']+=1
        self.pilot_counts['combo_actions']+=len(actions)
        self.pilot_counts['combo_draw' if actions[0][1] in DRAW else 'combo_tactical']+=1
        return self._commit(b,actions)

    def _commit(self,b,actions):
        # Same prefix as the winning branch; do not recursively enter search.
        old=self.combo_searches
        self.combo_searches=MAX_SEARCHES
        try:return _resume(self,b,actions)
        finally:self.combo_searches=old


def fast_draw_policy(planner):
    """Freeze a lightweight ablation of the combined pilot's draw step."""
    if not planner.get('planner') or any(planner.get(k) for k in ('position','specialist','rollout','combo','fast_draw','selective','direct','opening','win_proof','development','integrated')):
        raise ValueError('Prepare a Planejadora geral.')
    from self_play import policy_id
    return dict(planner,name=FAST_NAME,fast_draw=dict(schema=1,reference_id=policy_id(planner)))


class FastDrawPilot(SequencePilot):
    """Cheap challenger: revisit evolution after an early draw without rollouts."""
    def _after_setup(self,b):
        p=b.players[b.current]
        candidate=draw_candidate(b)
        if not candidate:return super()._after_setup(b)
        effect=candidate[0][1]
        # Own remaining card multiset is known to its owner; no draw order or
        # opponent hidden card identities are consulted.
        if p.turns_taken<=1:return super()._after_setup(b)
        cardset=sorted(p.deck,key=lambda c:c.id)
        candy=any(c.effect=='rare_candy' for c in p.hand+cardset) and not p.item_locked
        def matches(c,m):
            return c.kind=='pokemon' and ((c.stage==m.card.stage+1 and c.evolves_from.casefold()==m.card.name.casefold()) or
                           (candy and c.stage==2 and m.card.stage==0 and self.line_map.get(c.evolves_from.casefold(),'').casefold()==m.card.name.casefold()))
        target=any(m.entered_at!=b.turn and m.evolved_at!=b.turn and any(matches(c,m) for c in cardset) for m in p.all_in_play())
        if not target:return super()._after_setup(b)
        # Leave all competing combat/healing/specialized Supporters to the
        # ordinary policy; do not consume one just to search for a new card.
        if any(c.kind=='supporter' and c.effect not in DRAW for c in p.hand):return super()._after_setup(b)
        if effect=='research' and len(p.hand)>5:return super()._after_setup(b)
        self.pilot_counts['fast_draw']+=1
        _apply(b,candidate)
        if not b.finished:
            from planning_agent import PlanningAgentV0912
            setup=PlanningAgentV0912(self.line_map)
            setup._execute_planned_evolutions(b)
            if not b.finished:setup._execute_planned_abilities(b)
        if b.finished:
            if b._in_turn:b.end_turn()
            return
        return super()._after_setup(b)

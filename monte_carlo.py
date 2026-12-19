"""Bounded, information-limited paired rollouts of energy and retreat decisions.

The real opponent roster, hidden card identities/order and live RNG are never
inputs. Hypothetical hands/draw piles are sampled from the imported deck pool
conditioned on visible cards and public zone sizes. Unknown spent cards are
sampled away. This is an approximate belief model, not an exact posterior.
"""
from collections import Counter
from copy import deepcopy
from state_clone import clone_player
from dataclasses import asdict,replace
from functools import lru_cache
from hashlib import sha256
from math import exp,isfinite
from random import Random
import json
from battle_engine import Battle,Card,Attack,RuleError,validate_deck
from battle_audit import assert_state
from matchup_compatibility import load_compiled_deck
from strategic_agent import StrategicAgentV097
from sequence_pilot import SequencePilot
from action_learning import legal,vector
from training_agent import public_state
from position_value import features,FEATURES

NAME='Monte Carlo · experimental'
SCHEMA=1
SAMPLES=6
HORIZON=2  # two full turns after the current attack
MAX_SEARCHES=2
ORDER_EFFECTS={'pokedex','rotom','hiker','morty','mythical_slab','penny'}


def rollout_policy(planner,memory,gameplay,value):
    if not planner.get('planner') or any(planner.get(k) for k in ('position','specialist','rollout','combo','fast_draw','selective','direct','opening','win_proof','development','integrated')):
        raise ValueError('Prepare a Planejadora geral.')
    w=value.get('weights',[])
    if value.get('schema')!=1 or value.get('features')!=list(FEATURES) or len(w)!=len(FEATURES) or any(type(x) not in (int,float) or not isfinite(x) or abs(x)>20 for x in w):
        raise ValueError('Avaliador de posições incompatível')
    pool=[];cards={};seen=set()
    for d in memory['decks']:
        try:
            compiled=load_compiled_deck(d,gameplay)
            zone=tuple(sorted(d['energy_types']))
            validate_deck(compiled,zone)
        except (KeyError,TypeError,ValueError):continue
        ids=sorted(c.id for c in compiled);key=tuple(ids),zone
        if key in seen:continue
        seen.add(key)
        cards.update({c.id:asdict(c) for c in compiled})
        pool.append(dict(cards=ids,zone=list(zone)))
        if len(pool)>=80:break
    if not pool:raise ValueError('Nenhuma lista compatível para as hipóteses.')
    if value.get('target')!='left_win' or not 0<=value['brier']<value['baseline']<=1:
        raise ValueError('O avaliador precisa superar a referência.')
    from self_play import policy_id
    return dict(planner,name=NAME,rollout=dict(schema=SCHEMA,pool=pool,cards=cards,weights=list(w),
                                               samples=SAMPLES,horizon=HORIZON,max_searches=MAX_SEARCHES,reference_id=policy_id(planner)))


@lru_cache(maxsize=4)
def _decode(encoded):
    raw=json.loads(encoded)
    cards={}
    for k,c in raw['cards'].items():
        c['attacks']=tuple(Attack(**{**a,'cost':tuple(a['cost'])}) for a in c['attacks'])
        c['tags']=tuple(c['tags'])
        cards[k]=Card(**c)
    return tuple((tuple(cards[k] for k in x['cards']),tuple(x['zone'])) for x in raw['pool'])


def visible_cards(p,own):
    # Board and discard piles are public. Own hand is visible to its pilot.
    out=[c for m in p.all_in_play() for c in (*m.pre_evolutions,m.card)]
    out.extend(m.tool for m in p.all_in_play() if m.tool)
    for k in ('discarded_pokemon','discarded_items','discarded_tools','discarded_bench_cards'):
        out.extend(getattr(p,k))
    if own:out.extend(p.hand)
    return out


def _remaining(roster,visible,n):
    needed=Counter(c.id for c in visible)
    result=[]
    for c in roster:
        if needed[c.id]>0:needed[c.id]-=1
        else:result.append(c)
    return result if not any(needed.values()) and len(result)>=n else None


def _hypotheses(real,side,pool):
    own,foe=real.players[side],real.players[1-side]
    roster=tuple(own.starting_roster)  # own original list is known
    if not roster or any(c.effect in ORDER_EFFECTS for c in roster):return None,[]
    unseen=_remaining(roster,visible_cards(own,True),len(own.deck))
    if unseen is None:return None,[]
    visible=visible_cards(foe,False)
    count=len(foe.deck)+len(foe.hand)
    candidates=[]
    for cards,zone in pool:
        if tuple(sorted(foe.energy_types))!=zone:continue
        rest=_remaining(cards,visible,count)
        if rest is not None:candidates.append((cards,rest))
    return (roster,unseen),candidates


def sampled_battle(real,side,own_context,candidates,seed):
    rng=Random(seed)
    own=real.players[side];foe=real.players[1-side]
    roster,unseen=own_context
    own_draw=rng.sample(unseen,len(own.deck))
    enemy_roster,enemy_unseen=rng.choice(candidates)
    enemy_hidden=rng.sample(enemy_unseen,len(foe.hand)+len(foe.deck))
    n=len(foe.hand)
    # replace overrides every private zone and opponent future energy preview
    # BEFORE copying. No actual opponent Card/ordering is used.
    a=clone_player(replace(own,deck=own_draw,hand=list(own.hand),starting_roster=roster))
    b=clone_player(replace(foe,deck=enemy_hidden[n:],hand=enemy_hidden[:n],starting_roster=enemy_roster,
                       zone_next=rng.choice(foe.energy_types)))
    sim=Battle.__new__(Battle)
    sim.players=[a,b] if side==0 else [b,a]
    sim.current=real.current;sim.first=real.first;sim.turn=real.turn
    sim.finished=False;sim.winner=None;sim._in_turn=True
    sim.log=[];sim.stadium=real.stadium
    sim.rng=Random(seed ^ 0x13AE1)
    return sim


def _seed(real,side):
    # Stable public decision seed, independent of the live RNG and hidden list.
    p=real.players[side];foe=real.players[1-side]
    public=(real.turn,side,real.first,public_state(real),len(p.deck),len(foe.deck),len(foe.hand),
            tuple(c.id for c in visible_cards(foe,False)))
    return int.from_bytes(sha256(repr(public).encode()).digest()[:8],'big')


def _close_current(sim,kind,index,agent):
    p=sim.players[sim.current]
    if index is not None:
        target=p.all_in_play()[index]
        if kind=='energy':
            sim.attach(target)
        else:
            sim.retreat(target)
    if sim.finished:
        if sim._in_turn:sim.end_turn()
        return
    if kind=='energy':
        # Approximation: skip intervening trainers/abilities, then let the
        # strategic pilot choose a legal retreat and attack.
        dest=agent._retreat_option(sim)
        if dest is not None and legal(sim,p,'retreat',dest):sim.retreat(dest)
    foe=sim.players[1-sim.current]
    if p.active and foe.active and p.active.can_attack:
        options=[a for a in sim.available_attacks(p.active,p.all_in_play())
                 if sim.can_pay_energy(p.active,a,foe.active,attack_supporter=p.active_damage_supporter)
                 and sim.has_attack_resources(p,a)
                 and (a.effect!='hexing_flight' or p.active.entered_active_at==sim.turn)]
        if options:
            agent._execute_attack(sim,options)
            return
    sim.end_turn()


def _value(sim,side,weights):
    if sim.finished:return 1. if sim.winner==side else .5 if sim.winner is None else 0.
    current=sim.current
    try:
        sim.current=side
        z=sum(a*b for a,b in zip(features(public_state(sim)),weights))
        return 1/(1+exp(-max(-30,min(30,z))))
    finally:sim.current=current


def continuation(sim,side,kind,index,line,weights,horizon):
    agents=[StrategicAgentV097(line),StrategicAgentV097(line)]
    _close_current(sim,kind,index,agents[side])
    assert_state(sim,'Monte Carlo prefixo')
    for _ in range(horizon):
        if sim.finished:break
        agents[sim.current].play_turn(sim)
        assert_state(sim,'Monte Carlo futuro')
    return _value(sim,side,weights)


class MonteCarloPilot(SequencePilot):
    def __init__(self,line,profile,model,rollout):
        super().__init__(line,profile,model)
        if rollout.get('schema')!=SCHEMA or (rollout['samples'],rollout['horizon'],rollout['max_searches'])!=(SAMPLES,HORIZON,MAX_SEARCHES):
            raise ValueError('Configuração Monte Carlo incompatível')
        self.rollout=rollout
        self.pool=_decode(json.dumps(dict(cards=rollout['cards'],pool=rollout['pool']),sort_keys=True,separators=(',',':')))
        self.searches=0;self.last_turn=None

    def _search(self,b,p,k,prior):
        if (b is None or b.finished or not b._in_turn or not p.active or
            not b.players[1-b.current].active or not p.bench or self.searches>=MAX_SEARCHES or
            self.last_turn==b.turn or b.turn<2 or not legal(b,p,k,prior)):
            return prior
        if k=='energy' and prior is None:return prior
        # Do not plan around speculative attachment-triggered effects.
        if k=='energy' and any(m.ability in ('nightmare_aura','flame_aura','soothing_wind','flower_shield') for m in p.all_in_play()):return prior
        a=vector(self,b,p,k,prior)
        if a[6] or a[5]:return prior
        choices=[]
        options=p.all_in_play() if k=='energy' else [None,*p.bench]
        for target in options:
            if target is prior or not legal(b,p,k,target):continue
            z=vector(self,b,p,k,target)
            if a[11] and not z[11] or z[8]>a[8] or z[4]<a[4]-.13 or z[9]<a[9]-.20:continue
            # Choose a single plausible challenger. Preserve useful damage.
            score=3*z[4]+z[9]+1.5*z[11]+2*z[5]-z[8]-.3*z[10]
            choices.append((score,target))
        if not choices:return prior
        alt=max(choices,key=lambda x:x[0])[1]
        side=b.current;own_context,candidates=_hypotheses(b,side,self.pool)
        if not candidates:
            self.pilot_counts['rollout_no_hypothesis']+=1
            return prior
        self.searches+=1;self.last_turn=b.turn
        self.pilot_counts['rollout_searches']+=1
        self.pilot_counts['rollout_matching_lists']+=len(candidates)
        def ix(target):return next((i for i,m in enumerate(p.all_in_play()) if m is target),None)
        root=_seed(b,side);deltas=[]
        try:
            for i in range(SAMPLES):
                scenario=sampled_battle(b,side,own_context,candidates,root+104729*i)
                values=[continuation(deepcopy(scenario),side,k,ix(target),self.line_map,self.rollout['weights'],HORIZON) for target in (prior,alt)]
                deltas.append(values[1]-values[0])
                self.pilot_counts['rollout_pairs']+=1
        except (RuleError,ValueError,TypeError,AttributeError,IndexError,KeyError):
            self.pilot_counts['rollout_invalid']+=1
            return prior
        # This gate is a heuristic, not a statistical confidence interval.
        if sum(deltas)/len(deltas)>=.12 and sum(d>.02 for d in deltas)>=4 and sum(d<-.02 for d in deltas)<=1:
            self.pilot_counts['rollout_'+k+'_changes']+=1
            return alt
        return prior

    def select_energy_target(self,p):
        prior=super().select_energy_target(p)
        return self._search(self._context_battle,p,'energy',prior)

    def _retreat_option(self,b):
        prior=super()._retreat_option(b)
        return self._search(b,b.players[b.current],'retreat',prior)

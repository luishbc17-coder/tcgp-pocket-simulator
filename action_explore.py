"""Active exploration of one legal decision; exact prefix, optional new continuation.
The RNG used to select a state/alternative is separate from the battle RNG.
No hidden opponent cards or deck order are features or candidate-selection inputs.
"""
from collections import defaultdict
from random import Random
from math import isfinite
from hashlib import sha256
from battle_audit import AuditedBattle
from pilot_ablation import _state
from strategic_agent import StrategicAgentV097
from training_agent import TrainingPilot, Profile, public_state
from action_learning import (ActionPilot, FEATURES, N, MIN_LABELS, _clip, _sigmoid,
                             vector, difference, legal, legacy_choice,index_of, validate_model)

from action_uncertainty import sample_future
from action_tactics import TACTIC_FEATURES,tactic_options,tactic_vector,tactic_name,execute_tactic,effect_group

KINDS=('energy','retreat','supporter','tactic')
PROFILE_FLAG={'energy':'energy','retreat':'mobility','supporter':'trainer','tactic':'trainer'}
TRAINER_FEATURES=('defer','research','copycat','irida','net_draw','draw_count','critical_evolutions_lost','heal_total','heal_active','survival_crossing','hand_size','opponent_hand_size','deck_size','active_hp_fraction','active_energy','active_damage','active_threat','active_danger','own_points','foe_points','bench_count','critical_hand','draw_when_low','heal_when_danger')

def choice_index(p,k,m):
    if k=='tactic':return list(m) if m is not None else None
    if k=='supporter':return next((i for i,c in enumerate(p.hand) if c is m),None)
    return index_of(p,m)

def choice_at(p,k,i):return None if i is None else tuple(i) if k=='tactic' else (p.hand if k=='supporter' else p.all_in_play())[i]

def name(m,k):return None if m is None else m.name if k=='supporter' else m.card.name

def supporter_options(b,p):
    if b.finished or not p.active or p.supporter_used or p.trainer_locked:return []
    # Narrow hook after the calibrated policy's existing guard for other supporters.
    # Do not reorder Penny, Misty, Sabrina, Cyrus etc. here.
    cards=[];seen=set()
    for c in p.playable_hand():
        if c.kind!='supporter' or c.effect in seen:continue
        if c.effect=='research' and p.deck and len(p.hand)<=8:pass
        elif c.effect=='copycat' and len(b.players[1-b.current].hand)>0 and len(p.deck)+len(p.hand)>1:pass
        elif c.effect=='irida' and any(m.damage and 'water' in m.energy for m in p.all_in_play()):pass
        else:continue
        seen.add(c.effect);cards.append(c)
    return [None,*cards] if cards else []

def alternatives(pilot,b,p,k,chosen):
    if b is None or not p.active or not b.players[1-b.current].active:return []
    if k=='tactic':return [m for m in ([None] if chosen is not None else [])+tactic_options(b,p) if m!=chosen]
    if k=='supporter':
        opts=supporter_options(b,p)
        if not any(m is chosen for m in opts):return []
        return [m for m in opts if m is not chosen]
    if not legal(b,p,k,chosen):return []
    # Do not explore skipping free energy unless already one policy's proposal.
    opts=list(p.all_in_play()) if k=='energy' else [None,*p.bench]
    if k=='energy' and chosen is not None and legacy_choice(pilot,b,p,k) is None:opts.append(None)
    return [m for m in opts if m is not chosen and legal(b,p,k,m)]

def action_vector(pilot,b,p,k,m):
    if k=='tactic':return tactic_vector(pilot,b,p,m)
    if k!='supporter':return vector(pilot,b,p,k,m)
    foe=b.players[1-b.current];a=p.active;effect=m.effect if m is not None else ''
    remaining=[c for c in p.hand if c is not m]
    critical=sum(c.kind=='pokemon' and c.stage>0 and any(x.card.name.casefold()==c.evolves_from.casefold() for x in p.all_in_play()) for c in remaining)
    draw=min(2,len(p.deck),10-len(remaining)) if effect=='research' else min(10,len(foe.hand),len(p.deck)+len(remaining)) if effect=='copycat' else 0
    net=draw-len(remaining) if effect=='copycat' else draw
    heal=sum(min(40,x.damage) for x in p.all_in_play() if 'water' in x.energy) if effect=='irida' else 0
    ah=min(40,a.damage) if effect=='irida' and 'water' in a.energy else 0
    hp=a.max_hp-a.damage;threat=pilot._threat(b,a,foe);hit=pilot._forecast(b,a,foe.active,p.bench,owner=p);danger=float(hp<=threat)
    return [_clip(x) for x in (m is None,effect=='research',effect=='copycat',effect=='irida',net/5,draw/5,critical/3 if effect=='copycat' else 0,heal/120,ah/40,hp<=threat<hp+ah,len(p.hand)/10,len(foe.hand)/10,len(p.deck)/20,hp/max(1,a.max_hp),len(a.energy)/4,hit['damage']/150,threat/150,danger,p.points/3,foe.points/3,len(p.bench)/3,critical/3,draw/5*float(len(p.hand)<=3),heal/120*danger)]

def protected(pilot,b,p,k,a,z):
    if k=='tactic':return bool(a[16] and not z[16])
    if k!='supporter':return bool(a[6] and not z[6])
    foe=b.players[1-b.current];hit=pilot._forecast(b,p.active,foe.active,p.bench,owner=p)
    return bool(hit['ko'] and (p.points+foe.active.card.points>=3 or not foe.bench))

class ExplorationPilot(ActionPilot):
    """Evaluate additional legal actions; frozen trained weights, no online fitting."""
    def choose(self,b,p,k,chosen):
        self._calibrated_choice=chosen
        h=self.model['heads'].get(k,{})
        if b is None or h.get('n',0)<MIN_LABELS or k not in self.model.get('enabled_heads',KINDS):return chosen
        if not getattr(self.profile,PROFILE_FLAG[k]):return chosen
        opts=alternatives(self,b,p,k,chosen)
        if not opts:return chosen
        self.action_counts[k+'_compared']+=1
        adaptive=h.get('adaptive');threshold=h.get('threshold',self.model['threshold']);best=chosen;best_p=threshold
        if adaptive is not None:
            if adaptive['cutoff'] is None:return chosen
            from action_adaptive import score
            best_p=adaptive['cutoff']
        a=action_vector(self,b,p,k,chosen)
        for alt in opts:
            z=action_vector(self,b,p,k,alt)
            if protected(self,b,p,k,a,z):continue
            # Additional guard only for the new experimental policy: do not
            # discard a useful payable attack or safe projected KO merely on
            # a preference score. A public survival improvement can justify
            # sacrificing damage. Legacy policies and exploration remain intact.
            if adaptive is not None and k in ('energy','retreat'):
                if (a[5] and not z[5] and not a[8]) or (a[11] and not z[11] and a[4]>=.20 and (not a[8] or z[8])):
                    self.action_counts[k+'_guarded']+=1
                    continue
            delta=difference(z,a)
            q=score(h,delta) if adaptive is not None else _sigmoid(sum(x*y for x,y in zip(h['weights'],delta)))
            if q>best_p:best_p=q;best=alt
        if best is not chosen:self.action_counts[k+'_overrides']+=1
        return best
    def _supporter_decision(self,b,choice):return self.choose(b,b.players[b.current],'supporter',choice)
    def _early_tactic(self,b):
        if 'tactic' not in self.model['heads']:return
        p=b.players[b.current];execute_tactic(b,p,self.choose(b,p,'tactic',None))

def collect_active(left,right,zl,zr,line,seed,offset,profile,*,kind_filter=None,max_alternatives=2,repetitions=1,pilot_entry=None,rival_entry=None,review=False,resample=False):
    if not 1<=max_alternatives<=3 or repetitions not in (1,2,4,6):raise ValueError('Orçamento de exploração inválido')
    side=(offset//2)%2;first=side if offset%2==0 else 1-side
    decks=(right,left) if side else (left,right);zones=(zr,zl) if side else (zl,zr)
    rng=Random((seed+offset)^0x5A817);rec={};attempts=0;eligible=0;priority_total=0;priority_tier=0;overrides_seen=0;sample_modes={};sample_blockers=set()
    from self_play import make_agent
    model=pilot_entry.get('model') if pilot_entry else None
    if pilot_entry:profile=Profile(**pilot_entry['profile'])
    policy_class=ExplorationPilot if model and model.get('active_exploration') else ActionPilot if model else TrainingPilot
    rec_counts={}
    def run(branch=False,alternative=None,continuation=None):
        nonlocal attempts,eligible
        attempts+=1;verified=False
        class Probe(policy_class):
            def __init__(self):
                if model:super().__init__(line,profile,model)
                else:super().__init__(line,profile,record=False)
                self.ordinal=0;self.was_learned=False
            def probe(self,b,p,k,chosen):
                nonlocal eligible,verified,priority_total,priority_tier,overrides_seen
                if b is None or not getattr(profile,PROFILE_FLAG[k]):return chosen
                self.ordinal+=1
                if branch:
                    if self.ordinal!=rec['ordinal']:return chosen
                    if k!=rec['decision'] or _state(b)!=rec['_snapshot'] or choice_index(p,k,chosen)!=rec['chosen_index']:raise ValueError('Prefixo ou escolha divergente')
                    alt=choice_at(p,k,alternative)
                    if alt != chosen and k=='tactic' and alt not in alternatives(self,b,p,k,chosen) or k!='tactic' and alt is not chosen and not any(x is alt for x in alternatives(self,b,p,k,chosen)):raise ValueError('Alternativa não legal')
                    verified=True
                    if continuation is not None:
                        mode,bad=sample_future(b,continuation,resample);sample_modes[continuation]=mode;sample_blockers.update(bad)
                    return alt
                if self.was_learned:overrides_seen+=1
                focused=review and self.was_learned
                if kind_filter and k!=kind_filter.split(':')[0] and not focused:return chosen
                opts=alternatives(self,b,p,k,chosen)
                if k=='tactic' and kind_filter and ':' in kind_filter and not focused:opts=[x for x in opts if (x is None and chosen is not None and effect_group(p.hand[chosen[0]].effect)==kind_filter.split(':')[1]) or (x is not None and effect_group(p.hand[x[0]].effect)==kind_filter.split(':')[1])]
                if not opts:return chosen
                eligible+=1
                # Self-play gives genuinely learned overrides four times the
                # sampling weight; keep selection independent of future results.
                if pilot_entry is None and rng.randrange(eligible):return chosen
                a=action_vector(self,b,p,k,chosen);rng.shuffle(opts)
                opts=[x for x in opts if not protected(self,b,p,k,a,action_vector(self,b,p,k,x))]
                if not opts:return chosen
                if pilot_entry is not None:
                    tier=2 if focused else 1
                    if tier<priority_tier:return chosen
                    if tier>priority_tier:priority_tier=tier;priority_total=0
                    weight=4 if self.was_learned else 1
                    priority_total+=weight
                    if rng.randrange(priority_total)>=weight:return chosen
                # Always include the actual pre-override calibrated action when legal.
                reference=getattr(self,'_calibrated_choice',chosen)
                ref_index=choice_index(p,k,reference)
                if self.was_learned and review:
                    opts.sort(key=lambda x:choice_index(p,k,x)!=ref_index)
                rec.clear();rec.update(calibrated_index=ref_index if self.was_learned else None,ordinal=self.ordinal,decision=k,chosen_index=choice_index(p,k,chosen),chosen=tactic_name(b,p,chosen) if k=='tactic' else name(chosen,k),state=public_state(b),feature_schema=1,chosen_by_learned_override=self.was_learned,_snapshot=_state(b),options=[dict(alternative_index=choice_index(p,k,x),alternative=tactic_name(b,p,x) if k=='tactic' else name(x,k),feature_difference=difference(a,action_vector(self,b,p,k,x))) for x in opts[:max_alternatives]])
                return chosen
            def observed(self,b,p,k,choose):
                counts=getattr(self,'action_counts',{});before=counts.get(k+'_overrides',0)
                self._calibrated_choice=None
                chosen=choose();self.was_learned=counts.get(k+'_overrides',0)>before
                return self.probe(b,p,k,chosen)
            def select_energy_target(self,p):
                return self.observed(self._context_battle,p,'energy',lambda:super(Probe,self).select_energy_target(p))
            def _retreat_option(self,b):return self.observed(b,b.players[b.current],'retreat',lambda:super(Probe,self)._retreat_option(b))
            def _supporter_decision(self,b,choice):return self.observed(b,b.players[b.current],'supporter',lambda:super(Probe,self)._supporter_decision(b,choice))
            def _early_tactic(self,b):
                if not (kind_filter and kind_filter.startswith('tactic')) and not (model and 'tactic' in model['heads']):return
                p=b.players[b.current]
                execute_tactic(b,p,self.observed(b,p,'tactic',lambda:self.choose(b,p,'tactic',None) if model and model.get('active_exploration') else None))
        agents=[StrategicAgentV097(line),StrategicAgentV097(line)];agents[side]=Probe()
        if rival_entry:agents[1-side]=make_agent(line,rival_entry)
        for a,d in zip(agents,decks):
            if hasattr(a,'configure_own_deck'):a.configure_own_deck(d)
        b=AuditedBattle(*decks,*zones,seed=seed+offset,force_first=first,collect_trace=False)
        while not b.finished:agents[b.current].play_turn(b)
        if not branch:rec_counts.update({k:v for k,v in getattr(agents[side],'action_counts',{}).items() if k.endswith(('_compared','_overrides'))})
        return ('draw' if b.winner is None else 'left' if b.winner==side else 'right'),verified
    try:
        actual,_=run()
        if not rec:return dict(status='no_eligible_choice',actual=actual,runs_attempted=attempts,branches=[],baseline_action_counts=rec_counts,review_requested=review,overrides_seen=overrides_seen)
        baseline=[actual];continuation_seeds=[None]+[rng.randrange(1,2**31) for _ in range(repetitions-1)]
        for r in continuation_seeds[1:]:
            o,ok=run(True,rec['chosen_index'],r)
            if not ok:raise ValueError('Prefixo original não alcançado')
            baseline.append(o)
        branches=[]
        for x in rec['options']:
            cf=[]
            for r in continuation_seeds:
                o,ok=run(True,x['alternative_index'],r)
                if not ok:raise ValueError('Prefixo alternativo não alcançado')
                cf.append(o)
            delta=(sum(o=='left' for o in baseline)-sum(o=='left' for o in cf))/repetitions
            branches.append(dict({k:v for k,v in rec.items() if k not in ('_snapshot','options')},**x,status='verified',verified=True,actual=actual,counterfactual=cf[0],continuations=[dict(actual=a,counterfactual=b,rng_seed=r,mode=sample_modes.get(r,'original')) for a,b,r in zip(baseline,cf,continuation_seeds)],preference_delta=delta,paired_support=dict(chosen=sum(a=='left' and b!='left' for a,b in zip(baseline,cf)),alternative=sum(b=='left' and a!='left' for a,b in zip(baseline,cf)),equal=sum((a=='left')==(b=='left') for a,b in zip(baseline,cf)),n=repetitions),resampling_blockers=sorted(sample_blockers)))
        return dict(status='verified',actual=actual,runs_attempted=attempts,decision=rec['decision'],branches=branches,eligible_states_seen=eligible,baseline_action_counts=rec_counts,review_requested=review,overrides_seen=overrides_seen,review_selected=bool(rec.get('chosen_by_learned_override')),resampling_modes=dict((str(k),v) for k,v in sample_modes.items()),resampling_blockers=sorted(sample_blockers))
    except Exception as e:return dict(status='error',error=f'{type(e).__name__}: {e}',runs_attempted=attempts,branches=[],baseline_action_counts=rec_counts)

def preference(x):
    if x.get('status')!='verified' or x.get('verified') is not True or x.get('feature_schema')!=1 or x.get('decision') not in KINDS:return None
    v=x.get('feature_difference');valid=('left','right','draw')
    if not isinstance(v,list) or len(v)!=N or any(type(y) not in (int,float) or not isfinite(y) or abs(y)>6 for y in v):return None
    runs=x.get('continuations',[dict(actual=x.get('actual'),counterfactual=x.get('counterfactual'))])
    if not isinstance(runs,list) or not 1<=len(runs)<=6 or any(not isinstance(r,dict) or r.get('actual') not in valid or r.get('counterfactual') not in valid for r in runs):return None
    d=sum((r['actual']=='left')-(r['counterfactual']=='left') for r in runs)/len(runs)
    if not d:return None
    return [y*(1 if d>0 else -1) for y in v],abs(d)

def grouped(labels,k,robust=False):
    groups=defaultdict(list);seen=set()
    for x in labels:
        if x.get('decision')!=k:continue
        q=preference(x);key=(x.get('deck'),x.get('rival'),x.get('seed'));sub=(key,tuple(x.get('feature_difference',[])),str(x.get('alternative_index'))) if q else None
        if not q or sub in seen:continue
        seen.add(sub)
        if robust:
            n=len(x.get('continuations',[None]));q=(q[0],q[1]*n/(n+2))
        groups[key].append(q)
    return groups

def weights(groups):
    # Each game contributes at most one unit, even when it has multiple alternatives.
    rows=[(v,conf/len(g)) for g in groups.values() for v,conf in g];w=[0.]*N
    if rows:
        for _ in range(100):
            grad=[0.]*N
            for v,weight in rows:
                e=weight*(1-_sigmoid(sum(a*b for a,b in zip(w,v))))
                for j,y in enumerate(v):grad[j]+=e*y
            w=[_clip(a+.6*(g/len(groups)-.12*a),-10,10) for a,g in zip(w,grad)]
    return w

def fit_active(labels,*,directed=False,robust=False):
    heads={}
    for k in KINDS if directed else KINDS[:3]:
        gs=grouped(labels,k,robust);w=weights(gs);pred=[];folds=[]
        # Held-out deck in either role never enters that fold's fit. Score by pilot deck.
        for d in sorted({key[0] for key in gs},key=str):
            train={key:g for key,g in gs.items() if d not in key[:2]};test={key:g for key,g in gs.items() if key[0]==d}
            if len(train)<MIN_LABELS or not test:continue
            fw=weights(train);scores=[sum(a*b for a,b in zip(fw,v)) for g in test.values() for v,_ in g]
            pred.extend(scores);folds.append(dict(deck=d,train_games=len(train),test_games=len(test),pairs=len(scores),accuracy=sum(x>0 for x in scores)/len(scores)))
        # Calibration is on out-of-fold preference discrimination, NOT on final holdout games.
        table=[]
        for t in (.65,.75,.85,.9):
            confident=[s for s in pred if max(_sigmoid(s),1-_sigmoid(s))>=t]
            table.append(dict(threshold=t,pairs=len(confident),accuracy=sum(s>0 for s in confident)/len(confident) if confident else None))
        acceptable=[r for r in table if r['pairs']>=12 and r['accuracy']>=.65]
        threshold=acceptable[0]['threshold'] if acceptable else .85
        rows=[v for g in gs.values() for v,_ in g]
        heads[k]=dict(n=len(gs),pairs=len(rows),weights=w,threshold=threshold,training_preference_accuracy=sum(sum(a*b for a,b in zip(w,v))>0 for v in rows)/len(rows) if rows else None,deck_cv=folds,calibration=table,calibration_supported=bool(acceptable))
    return validate_model(dict(schema=1,features=list(FEATURES),trainer_features=list(TRAINER_FEATURES),heads=heads,threshold=.65,minimum_labels=MIN_LABELS,active_exploration=True,**({'reliability_weighting':'paired_delta_n_over_n_plus_2'} if robust else {}),**({'tactic_features':list(TACTIC_FEATURES)} if directed else {})))

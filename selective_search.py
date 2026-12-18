"""Offline counterfactual gate for expensive combined-turn decisions.

One source-game position per seed. Targets are differences in actual complete
simulator games, not estimated values or results of live hidden-card peeks.
"""
from copy import deepcopy
from collections import Counter
from math import isfinite
from hashlib import sha256
import numpy as np
from battle_engine import Battle,RuleError
from battle_audit import assert_state
from turn_combo import (FastDrawPilot,CombinedPilot,draw_candidate,tactical_candidate,
                        _resume,combo_policy,DRAW,BOOSTS)
from sequence_pilot import SequencePilot
from strategic_agent import StrategicAgentV097
from monte_carlo import _hypotheses,sampled_battle,_seed,_value

NAME='Busca seletiva · experimental'
FEATURES=('bias','draw','research','copycat','iono','cyrus','leaf','boost','other',
          'attach','retreat','actions','turn','points','enemy_points','hand','enemy_hand',
          'bench','enemy_bench','active_hp','enemy_hp','energy','enemy_energy',
          'damage','ko','threat','stage','evolution_in_hand','supporter_available',
          'energy_available','retreat_available')


def fast_choice(agent,b):
    p=b.players[b.current];candidate=draw_candidate(b)
    if not candidate or p.turns_taken<=1:return None
    effect=candidate[0][1]
    cards=sorted(p.deck,key=lambda c:c.id)
    candy=any(c.effect=='rare_candy' for c in p.hand+cards) and not p.item_locked
    def matches(c,m):
        return c.kind=='pokemon' and ((c.stage==m.card.stage+1 and c.evolves_from.casefold()==m.card.name.casefold()) or
                   (candy and c.stage==2 and m.card.stage==0 and agent.line_map.get(c.evolves_from.casefold(),'').casefold()==m.card.name.casefold()))
    if not any(m.entered_at!=b.turn and m.evolved_at!=b.turn and any(matches(c,m) for c in cards) for m in p.all_in_play()):return None
    if any(c.kind=='supporter' and c.effect not in DRAW for c in p.hand):return None
    if effect=='research' and len(p.hand)>5:return None
    return candidate


def challenger(agent,b):
    p,f=b.players[b.current],b.players[1-b.current]
    if b.finished or p.trainer_locked or not p.active or not f.active:return None
    # Avoid comparing identical draw choices. A tactical path can compete with
    # a fast draw; if no tactical challenger is proposed, try a different draw.
    if any(c.effect in ('cyrus','leaf','irida','center_lady','eevee_bag',*BOOSTS) for c in p.playable_hand()):
        x=tactical_candidate(agent,b)
        if x:return x
    x=draw_candidate(b)
    return x if x and x!=fast_choice(agent,b) else None


def vector(agent,b,actions):
    p,f=b.players[b.current],b.players[1-b.current];a,z=p.active,f.active
    e=next((effect for k,effect,_ in actions if k=='trainer' and effect!='x_speed'),'')
    hit=agent._forecast(b,a,z,p.bench,owner=p)
    threat=agent._threat(b,a,f)
    evo=sum(c.kind=='pokemon' and c.stage>0 and any(c.evolves_from.casefold()==m.card.name.casefold() for m in p.all_in_play()) for c in p.hand)
    # No card IDs, opponent concealed identities, actual RNG state, or seed.
    return [float(x) for x in (1,e in DRAW,e=='research',e=='copycat',e=='iono',e=='cyrus',e=='leaf',e in BOOSTS,e not in (*DRAW,'cyrus','leaf',*BOOSTS),
        any(k=='energy' for k,_,_ in actions),any(k=='retreat' for k,_,_ in actions),len(actions)/3,b.turn/20,p.points/3,f.points/3,len(p.hand)/10,len(f.hand)/10,
        len(p.bench)/3,len(f.bench)/3,(a.max_hp-a.damage)/200,(z.max_hp-z.damage)/200,len(a.energy)/5,len(z.energy)/5,
        min(250,hit['damage'])/250,hit['ko'],min(250,threat)/250,a.card.stage/2,evo/5,not p.supporter_used,not p.energy_used,not p.retreated)]


def _resume_branch(agent,b,actions):
    if not actions:return agent._after_setup(b)
    ref=SequencePilot(agent.line_map,agent.profile,agent.model)
    ref._context_battle=b;ref._turn_sequence_events=[]
    return _resume(ref,b,actions)


def collect_case(a,z,za,zz,line,profile,model,seed,index):
    reverse=(index//2)%2==1;side=int(reverse);first=side if index%2==0 else 1-side
    b=Battle(z,a,zz,za,seed=seed,force_first=first) if reverse else Battle(a,z,za,zz,seed=seed,force_first=first)
    # Alternate first, second, and third eligible turn across independent seeds.
    requested=1+index%3
    case={}
    class Probe(FastDrawPilot):
        seen=0
        def _after_setup(self,g):
            if not case:
                x=challenger(self,g)
                if x:
                    self.seen+=1
                    if self.seen==requested:
                        case.update(state=deepcopy(g),actions=x,features=vector(self,g,x),turn=g.turn)
            return super()._after_setup(g)
    def agents(probe=False):
        x=(Probe if probe else FastDrawPilot)(line,profile,model)
        y=StrategicAgentV097(line)
        return [y,x] if reverse else [x,y]
    def finish(g,aa):
        while not g.finished:
            aa[g.current].play_turn(g)
            assert_state(g,'coleta seletiva')
        return int(g.winner==side)
    base=finish(b,agents(True))
    if not case:return None,1
    g=case.pop('state')
    ref=deepcopy(g);aa=agents();aa[side]._context_battle=ref
    _resume_branch(aa[side],ref,());assert_state(ref,'replay referência')
    verified=finish(ref,aa)
    if verified!=base or ref.log!=b.log:raise ValueError('Replay de referência divergiu')
    aa=agents();_resume_branch(aa[side],g,case['actions']);assert_state(g,'contrafactual')
    alt=finish(g,aa)
    return dict(seed=seed,features=case['features'],turn=case['turn'],reference=base,alternative=alt,
                action=[list(v) for v in case['actions']]),3


def fit_gate(rows,reference_id):
    """Train shrinkage regression for signed win difference, calibrate separately."""
    def reserved(r):return int(sha256(str(r['seed']).encode()).hexdigest(),16)%3==0
    seen=set()
    for r in rows:
        seed=r.get('seed');x=r.get('features',[])
        if type(seed) is not int or seed in seen or len(x)!=len(FEATURES) or not all(type(v) in (int,float) and isfinite(v) and abs(v)<=10 for v in x) or r.get('reference') not in (0,1) or r.get('alternative') not in (0,1):raise ValueError('Rótulo inválido ou semente repetida')
        seen.add(seed)
    train=[r for r in rows if not reserved(r)];cal=[r for r in rows if reserved(r)]
    if len(train)<150 or len(cal)<60:raise ValueError('Evidência insuficiente para calibrar a busca.')
    x=np.asarray([r['features'] for r in train]);y=np.asarray([r['alternative']-r['reference'] for r in train])
    w=np.linalg.solve(x.T@x+np.diag([1]+[15]*(x.shape[1]-1)),x.T@y)
    xc=np.asarray([r['features'] for r in cal]);yc=np.asarray([r['alternative']-r['reference'] for r in cal]);s=xc@w
    table=[]
    for cut in sorted({0.,*np.quantile(s,[.5,.6,.7,.8,.9]).tolist()}):
        if cut<=0:continue
        ix=s>=cut;n=int(ix.sum());up=int((yc[ix]>0).sum());down=int((yc[ix]<0).sum())
        # Acceptance by net benefit, >= 30 discordant pairs, Wilson lower
        # bound > 1/2 on direction among changed outcomes. Exploratory cutoff.
        k=up+down;p=up/max(1,k);q=1.96
        lower=(p+q*q/(2*max(1,k))-q*np.sqrt(p*(1-p)/max(1,k)+q*q/(4*max(1,k)**2)))/(1+q*q/max(1,k))
        table.append(dict(cutoff=float(cut),cases=n,up=up,down=down,lower=float(lower),gain=(up-down)/max(1,n)))
    good=[t for t in table if t['cases']>=60 and t['up']+t['down']>=30 and t['lower']>.5]
    best=max(good,key=lambda t:t['up']-t['down']) if good else None
    return dict(schema=1,features=list(FEATURES),weights=w.tolist(),cutoff=best['cutoff'] if best else None,
                reference_id=reference_id,train=len(train),calibration=len(cal),table=table,
                train_up=int((y>0).sum()),train_down=int((y<0).sum()))


def selective_policy(planner,memory,gameplay,value,gate):
    from self_play import policy_id
    if not planner.get('planner') or any(planner.get(k) for k in ('position','specialist','rollout','combo','fast_draw','selective','direct','opening','win_proof','development','integrated')):raise ValueError('Prepare a Planejadora geral.')
    if (gate.get('schema')!=1 or gate.get('features')!=list(FEATURES) or gate.get('reference_id')!=policy_id(planner)
        or len(gate.get('weights',[]))!=len(FEATURES) or not all(type(v) in (int,float) and isfinite(v) and abs(v)<10 for v in gate['weights'])
        or type(gate.get('cutoff')) not in (int,float) or not 0<gate['cutoff']<1):
        raise ValueError('Modelo seletivo não calibrado ou referência diferente.')
    combo=combo_policy(planner,memory,gameplay,value)
    return dict(planner,name=NAME,selective=dict(gate=gate,combo=combo['combo']))


class SelectivePilot(FastDrawPilot):
    def __init__(self,line,profile,model,config):
        super().__init__(line,profile,model)
        self.gate=config['gate'];self.combo=CombinedPilot(line,profile,model,config['combo'])
        self.searches=0
    def _select(self,b):
        if self.searches>=2:return None
        actions=challenger(self,b)
        if not actions:return None
        x=vector(self,b,actions);s=sum(a*w for a,w in zip(x,self.gate['weights']))
        if s<self.gate['cutoff']:
            self.pilot_counts['selective_skipped']+=1
            return None
        side=b.current;own,belief=_hypotheses(b,side,self.combo.pool)
        if not belief:return None
        self.searches+=1;self.pilot_counts['selective_searches']+=1
        ds=[];seed=_seed(b,side)^0x571
        for i in range(6):
            game=sampled_battle(b,side,own,belief,seed+i*104729)
            vals=[]
            for prefix in ((),actions):
                sim=deepcopy(game);ref=FastDrawPilot(self.line_map,self.profile,self.model);ref._context_battle=sim
                _resume_branch(ref,sim,prefix);assert_state(sim,'seletiva')
                others=[StrategicAgentV097(self.line_map),StrategicAgentV097(self.line_map)]
                for _ in range(2):
                    if sim.finished:break
                    others[sim.current].play_turn(sim);assert_state(sim,'seletiva futura')
                vals.append(_value(sim,side,self.combo.config['weights']))
            ds.append(vals[1]-vals[0]);self.pilot_counts['selective_pairs']+=1
        if sum(ds)/6>=.12 and sum(d>.02 for d in ds)>=4 and sum(d<-.02 for d in ds)<=1:
            return actions
        return None

    def _after_setup(self,b):
        try:actions=self._select(b)
        except (RuleError,ValueError,TypeError,AttributeError,IndexError,KeyError):
            self.pilot_counts['selective_invalid']+=1
            actions=None
        if actions:
            self.pilot_counts['selective_changes']+=1
            return _resume_branch(self,b,actions)
        return super()._after_setup(b)

DIRECT_NAME='Decisão aprendida · experimental'

def direct_policy(planner,gate):
    from self_play import policy_id
    if not planner.get('planner') or any(planner.get(k) for k in ('position','specialist','rollout','combo','fast_draw','selective','direct','opening','win_proof','development','integrated')):raise ValueError('Prepare a Planejadora geral.')
    if gate.get('schema')!=1 or gate.get('features')!=list(FEATURES) or gate.get('reference_id')!=policy_id(planner) or len(gate.get('weights',[]))!=len(FEATURES) or not all(type(v) in (int,float) and isfinite(v) and abs(v)<10 for v in gate['weights']) or type(gate.get('cutoff')) not in (int,float) or not 0<gate['cutoff']<1:
        raise ValueError('Modelo seletivo não calibrado ou referência diferente.')
    return dict(planner,name=DIRECT_NAME,direct=gate)

class DirectPilot(FastDrawPilot):
    """Ablation: act on the frozen counterfactual score without rollouts."""
    def __init__(self,line,profile,model,gate):
        super().__init__(line,profile,model)
        self.gate=gate;self.changes=0
    def _after_setup(self,b):
        actions=None
        if self.changes<2:
            try:
                actions=challenger(self,b)
                if actions:
                    x=vector(self,b,actions)
                    if sum(a*w for a,w in zip(x,self.gate['weights']))<self.gate['cutoff']:actions=None
            except (RuleError,ValueError,TypeError,AttributeError,IndexError,KeyError):
                self.pilot_counts['direct_invalid_candidate']+=1
                actions=None
        if actions:
            self.changes+=1;self.pilot_counts['direct_changes']+=1
            return _resume_branch(self,b,actions)
        return super()._after_setup(b)

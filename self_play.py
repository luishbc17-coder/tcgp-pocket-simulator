"""Frozen policy league: deterministic assignments, no holdout feedback."""
from hashlib import sha256
import json
from training_agent import Profile, TrainingPilot
from strategic_agent import StrategicAgentV097
from action_learning import ActionPilot


def entry(name, profile=None, model=None):
    return dict(name=name, profile=profile, model=model)


def policy_id(e):
    parts=[e['profile'],e['model']]
    if e.get('planner'):parts.append(e['planner'])
    if e.get('position'):parts.append(e['position'])
    if e.get('specialist'):parts.append(e['specialist'])
    if e.get('rollout'):parts.append(e['rollout'])
    if e.get('combo'):parts.append(e['combo'])
    if e.get('fast_draw'):parts.append(e['fast_draw'])
    if e.get('selective'):parts.append(e['selective'])
    if e.get('direct'):parts.append(e['direct'])
    if e.get('opening'):parts.append(e['opening'])
    if e.get('win_proof'):parts.append(e['win_proof'])
    if e.get('development'):parts.append(e['development'])
    if e.get('integrated'):parts.append(e['integrated'])
    if e.get('coordinated'):parts.append(e['coordinated'])
    if e.get('strategic_sequence'):parts.append(e['strategic_sequence'])
    if e.get('archetype_strategy'):parts.append(e['archetype_strategy'])
    if e.get('regression_guard'):parts.append(e['regression_guard'])
    if e.get('strategic_recovery'):parts.append(e['strategic_recovery'])
    return sha256(json.dumps(parts,sort_keys=True,separators=(',',':')).encode()).hexdigest()[:16]


def make_agent(line,e):
    if e['profile'] is None:return StrategicAgentV097(line)
    p=Profile(**e['profile'])
    if e.get('planner'):
        from sequence_pilot import SequencePilot,PLANNER_SCHEMA
        if e['planner']!=PLANNER_SCHEMA or not e['model'] or not e['model'].get('active_exploration'):raise ValueError('Planejadora incompatível')
        if e.get('strategic_recovery'):
            from strategic_recovery import StrategicRecoveryPilot,recovery_policy
            from development_model import integrated_policy
            base={k:v for k,v in e.items() if k!='strategic_recovery'}
            planner={k:v for k,v in base.items() if k not in ('opening','development','integrated')}
            if integrated_policy(planner,base['opening'],base.get('development'))['integrated']!=base['integrated']:
                raise ValueError('Referência integrada incompatível')
            recovery_policy(base,e['strategic_recovery'])
            return StrategicRecoveryPilot(line,base,e['strategic_recovery'])
        if e.get('regression_guard'):
            from regression_guard import RegressionGuardPilot,guard_policy
            from development_model import integrated_policy
            base={k:v for k,v in e.items() if k!='regression_guard'}
            planner={k:v for k,v in base.items() if k not in ('opening','development','integrated')}
            if integrated_policy(planner,base['opening'],base.get('development'))['integrated']!=base['integrated']:
                raise ValueError('Referência integrada incompatível')
            guard_policy(base,e['regression_guard'])
            return RegressionGuardPilot(line,base,e['regression_guard'])
        if e.get('archetype_strategy'):
            from archetype_strategy import ArchetypeStrategyPilot,strategy_policy
            from development_model import integrated_policy
            base={k:v for k,v in e.items() if k!='archetype_strategy'}
            planner={k:v for k,v in base.items() if k not in ('opening','development','integrated')}
            if integrated_policy(planner,base['opening'],base.get('development'))['integrated']!=base['integrated']:raise ValueError('Referência integrada incompatível')
            cfg=e['archetype_strategy']
            if strategy_policy(base,cfg['mode'],cfg['selection'])['archetype_strategy']!=cfg:raise ValueError('Perfil estratégico incompatível')
            return ArchetypeStrategyPilot(line,base,cfg)
        if e.get('strategic_sequence'):
            from strategic_sequence import StrategicSequencePilot,strategic_policy
            from development_model import integrated_policy
            base={k:v for k,v in e.items() if k!='strategic_sequence'}
            planner={k:v for k,v in base.items() if k not in ('opening','development','integrated')}
            if integrated_policy(planner,base['opening'],base.get('development'))['integrated']!=base['integrated']:raise ValueError('Referência integrada incompatível')
            cfg=e['strategic_sequence']
            if strategic_policy(base,cfg['gate'],cfg['belief'],cfg['mode'])['strategic_sequence']!=cfg:raise ValueError('Configuração estratégica incompatível')
            return StrategicSequencePilot(line,base,cfg)
        if e.get('coordinated'):
            from coordinated_pilot import CoordinatedPilot,coordinated_policy
            base={k:v for k,v in e.items() if k!='coordinated'}
            from development_model import integrated_policy
            planner={k:v for k,v in base.items() if k not in ('opening','development','integrated')}
            if integrated_policy(planner,base['opening'],base.get('development'))['integrated']!=base['integrated']:raise ValueError('Referência integrada incompatível')
            coordinated_policy(base,e['coordinated'])
            return CoordinatedPilot(line,p,e['model'],e['opening'],e.get('development'),e['coordinated'])
        if e.get('integrated'):
            from development_model import IntegratedPilot,integrated_policy
            planner={k:v for k,v in e.items() if k not in ('opening','development','integrated')}
            if integrated_policy(planner,e['opening'],e.get('development'))['integrated']!=e['integrated']:raise ValueError('Referência integrada incompatível')
            return IntegratedPilot(line,p,e['model'],e['opening'],e.get('development'))
        if e.get('development'):
            from development_model import DevelopmentPilot,development_policy
            development_policy({k:v for k,v in e.items() if k not in ('opening','development')},e['opening'],e['development'])
            return DevelopmentPilot(line,p,e['model'],e['opening'],e['development'])
        if e.get('win_proof'):
            from winning_turn import WinProofPilot,proof_policy
            if proof_policy({k:v for k,v in e.items() if k!='win_proof'})['win_proof']!=e['win_proof']:raise ValueError('Referência de vitória incompatível')
            return WinProofPilot(line,p,e['model'])
        if e.get('opening'):
            from opening_model import OpeningPilot,opening_policy
            opening_policy({k:v for k,v in e.items() if k!='opening'},e['opening'])
            return OpeningPilot(line,p,e['model'],e['opening'])
        if e.get('selective'):
            from selective_search import SelectivePilot
            return SelectivePilot(line,p,e['model'],e['selective'])
        if e.get('direct'):
            from selective_search import DirectPilot
            return DirectPilot(line,p,e['model'],e['direct'])
        if e.get('fast_draw'):
            from turn_combo import FastDrawPilot
            if e['fast_draw'].get('schema')!=1:raise ValueError('Evolução rápida incompatível')
            return FastDrawPilot(line,p,e['model'])
        if e.get('combo'):
            from turn_combo import CombinedPilot
            return CombinedPilot(line,p,e['model'],e['combo'])
        if e.get('rollout'):
            from monte_carlo import MonteCarloPilot
            return MonteCarloPilot(line,p,e['model'],e['rollout'])
        if e.get('specialist'):
            from archetype_policy import SpecialistPilot
            return SpecialistPilot(line,p,e['model'],e['specialist'])
        if e.get('position'):
            from value_policy import ValuePilot
            return ValuePilot(line,p,e['model'],e['position'])
        return SequencePilot(line,p,e['model'])
    if e['model'] is None:return TrainingPilot(line,p,record=False)
    from action_explore import ExplorationPilot
    cls=ExplorationPilot if e['model'].get('active_exploration') else ActionPilot
    return cls(line,p,e['model'])


def league(profile, archives, candidate=None, generation=1, preferred=None):
    roster=[entry('campeã',profile),entry('estratégica')]
    for i,a in enumerate(archives):roster.append(entry(f'histórica_{i+1}',a['profile'],a['model']))
    if candidate is not None:roster.insert(0,entry(f'geração_{generation-1}',profile,candidate))
    if preferred is not None:roster.insert(0,preferred)
    unique={}
    for e in roster:unique.setdefault(policy_id(e),e)
    return list(unique.values())


def assign(roster,deck_index,group,prefer_primary=False):
    # In half the groups the latest learned model pilots; other groups rotate
    # among all calibrated/learned entries. Strategic can be an opponent.
    pilots=[e for e in roster if e['model'] is not None] or [roster[0]]
    left=(roster[0] if prefer_primary else pilots[0]) if group%2==0 else pilots[(group//2+deck_index)%len(pilots)]
    right=roster[(group//2+deck_index+group%2)%len(roster)]
    return left,right

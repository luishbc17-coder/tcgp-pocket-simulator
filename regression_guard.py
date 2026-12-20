"""First-intervention veto, learned from verified counterfactual full games.

Do not reset the guard at each turn. One opening OR development veto is
considered per game, matching the data collection protocol. No hidden game
state is used at inference. A head without calibration never vetoes.
"""
from math import isfinite
from development_model import IntegratedPilot, FEATURES as ENERGY_FEATURES
from opening_model import FEATURES as OPENING_FEATURES
from training_agent import Profile

NAME='Proteção de regressões · experimental'
KINDS=('opening','development')
FEATURES={'opening':tuple(OPENING_FEATURES)+('intervention_score',),
          'development':tuple(ENERGY_FEATURES)+('intervention_score',)}


def validate(model,reference_id):
    if not isinstance(model,dict) or model.get('schema')!=1 or model.get('reference_id')!=reference_id:
        raise ValueError('Proteção: referência incompatível')
    if model.get('features')!={k:list(v) for k,v in FEATURES.items()}:
        raise ValueError('Proteção: características incompatíveis')
    heads=model.get('heads')
    if not isinstance(heads,dict) or set(heads)!=set(KINDS):raise ValueError('Proteção: módulos inválidos')
    for k,h in heads.items():
        if not isinstance(h,dict):raise ValueError('Proteção: módulo inválido')
        w=h.get('weights');c=h.get('cutoff')
        if not isinstance(w,list) or len(w)!=len(FEATURES[k]) or any(type(x) not in (int,float) or not isfinite(x) or abs(x)>10 for x in w):
            raise ValueError('Proteção: pesos inválidos')
        if c is not None and (type(c) not in (int,float) or not isfinite(c) or not 0<c<=1):
            raise ValueError('Proteção: limiar inválido')
    return model


def guard_policy(base,model):
    from self_play import policy_id
    if not base.get('integrated') or any(base.get(k) for k in ('regression_guard','archetype_strategy','coordinated','strategic_sequence','strategic_recovery')):
        raise ValueError('Proteção exige uma referência integrada sem módulos adicionais')
    return dict(base,name=NAME,regression_guard=validate(model,policy_id(base)))


class RegressionGuardPilot(IntegratedPilot):
    def __init__(self,line,base,model):
        super().__init__(line,Profile(**base['profile']),base['model'],base['opening'],base.get('development'))
        self.guard=model
        self.guard_seen=False

    def _permit(self,kind,features,score):
        if self.guard_seen:return True
        self.guard_seen=True
        self.pilot_counts['regression_guard_'+kind+'_seen']+=1
        h=self.guard['heads'][kind]
        if h['cutoff'] is None:return True
        risk=sum(w*x for w,x in zip(h['weights'],[*features,score]))
        if risk>=h['cutoff']:
            self.pilot_counts['regression_guard_'+kind+'_veto']+=1
            return False
        return True

    def _allow_opening_change(self,hand,roster,zone,first,prior,alt,score,features):
        return self._permit('opening',features,score)

    def _allow_development_change(self,b,p,prior,alt,score,features):
        return self._permit('development',features,score)

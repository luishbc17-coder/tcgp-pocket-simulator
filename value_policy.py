"""Opt-in frozen value policy. Only public board and own hand enter the scorer."""
from math import exp,isfinite
from position_value import FEATURES,features
from training_agent import public_state
from sequence_pilot import SequencePilot,_make_view
from action_learning import legal,vector

NAME='Posicional · experimental'


def position_policy(planner,report):
    w=report.get('weights',[])
    if (not planner.get('planner') or report.get('schema')!=1 or
        report.get('features')!=list(FEATURES) or report.get('target')!='left_win' or
        not isinstance(w,list) or len(w)!=len(FEATURES) or
        any(type(x) not in (float,int) or not isfinite(x) or abs(x)>20 for x in w)):
        raise ValueError('Avaliador incompatível')
    if not 0<=report['brier']<report['baseline']<=1:
        raise ValueError('O avaliador não superou a referência na validação.')
    return dict(planner,name=NAME,position=dict(version=1,weights=list(w)))


class ValuePilot(SequencePilot):
    def __init__(self,line,profile,model,position):
        super().__init__(line,profile,model)
        if position['version']!=1:raise ValueError('Versão de pilotagem desconhecida')
        self.weights=position['weights']

    def estimate(self,view):
        z=sum(a*b for a,b in zip(features(public_state(view)),self.weights))
        return 1/(1+exp(-max(-30,min(30,z))))

    def _plans(self,b,prior):
        plans=super()._plans(b,prior)
        for plan in plans:
            v=_make_view(b,plan)
            if v is None:return plans
            plan['position_value']=self.estimate(v)
        ref=next((p for p in plans if p['attach']==prior and not p['dest'] and not p['heal']),None)
        if not ref:return plans
        # Limit correction to 12 tactical points. Preserve finishes and KOs.
        top=max(plans,key=lambda r:r['score'])
        if top['finish'] or top['damage']>=b.players[1-b.current].active.max_hp-b.players[1-b.current].active.damage:
            return plans
        self.pilot_counts['position_sequences']+=1
        for plan in plans:
            diff=plan['position_value']-ref['position_value']
            plan['score']+=max(-12,min(12,100*diff))
        if max(plans,key=lambda r:r['score']) is not top:
            self.pilot_counts['position_reranked']+=1
        return plans

    def select_energy_target(self,p):
        prior=super().select_energy_target(p)
        b=self._context_battle
        if not b or not p.bench or prior is None or prior is p.active or not legal(b,p,'energy',prior):
            return prior
        if any(m.ability in ('nightmare_aura','flame_aura','soothing_wind','flower_shield') for m in p.all_in_play()):
            return prior
        # Only break near ties. The feature map cannot distinguish two bench slots.
        # Avoid repeatedly charging an attacker whose attacks are already funded.
        foe=b.players[1-b.current].active
        if not foe or all(b.can_pay_energy(p.active,attack,foe) for attack in p.active.available_attacks):
            self.pilot_counts['position_funded_guard']+=1
            return prior
        a=vector(self,b,p,'energy',prior)
        if a[5] or a[6] or a[8]:return prior
        z=vector(self,b,p,'energy',p.active)
        if z[8] or z[4]<a[4] or z[11]<a[11] or z[9]<a[9] or z[10]>a[10]:return prior
        def preview(i):
            return _make_view(b,dict(attach=i,dest=0,heal=None))
        slot=next((i for i,m in enumerate(p.all_in_play()) if m is prior),None)
        if slot is None:return prior
        old=preview(slot)
        new=preview(0)
        if old is None or new is None:return prior
        self.pilot_counts['position_energy_checks']+=1
        if self.estimate(new)-self.estimate(old)<.03:return prior
        self.pilot_counts['position_energy_changes']+=1
        return p.active

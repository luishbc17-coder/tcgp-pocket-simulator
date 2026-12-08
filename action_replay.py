"""Verified preference collection; original and intervention share full prefix."""
from battle_audit import AuditedBattle
from pilot_ablation import _state
from strategic_agent import StrategicAgentV097
from training_agent import TrainingPilot, public_state
from action_learning import vector,difference,legal,legacy_choice,index_of

def collect_pair(left,right,zl,zr,line,seed,offset,profile,*,kind_filter=None):
    side=(offset//2)%2; first=side if offset%2==0 else 1-side
    decks=(right,left) if side else (left,right); zones=(zr,zl) if side else (zl,zr)
    rec={};attempts=0
    def run(branch):
        nonlocal attempts
        attempts+=1
        class Probe(TrainingPilot):
            def __init__(self):super().__init__(line,profile,record=False);self.ordinal=0
            def probe(self,b,p,kind,chosen):
                if b is None or not getattr(profile,'energy' if kind=='energy' else 'mobility'):return chosen
                self.ordinal+=1
                if branch:
                    if self.ordinal!=rec['ordinal']:return chosen
                    if kind!=rec['decision'] or _state(b)!=rec['_snapshot'] or index_of(p,chosen)!=rec['chosen_index']:raise ValueError('Prefixo ou escolha divergente')
                    i=rec['alternative_index'];alt=p.all_in_play()[i] if i is not None else None
                    if not legal(b,p,kind,alt):raise ValueError('Alternativa não legal')
                    rec['verified']=True;return alt
                if rec or (kind_filter and kind!=kind_filter) or not p.active or not b.players[1-b.current].active:return chosen
                alt=legacy_choice(self,b,p,kind)
                if alt is chosen or not legal(b,p,kind,alt) or not legal(b,p,kind,chosen):return chosen
                a,z=vector(self,b,p,kind,chosen),vector(self,b,p,kind,alt)
                rec.update(ordinal=self.ordinal,decision=kind,chosen_index=index_of(p,chosen),alternative_index=index_of(p,alt),chosen=chosen.card.name if chosen else None,alternative=alt.card.name if alt else None,state=public_state(b),feature_schema=1,feature_difference=difference(a,z),_snapshot=_state(b))
                return chosen
            def select_energy_target(self,p):return self.probe(self._context_battle,p,'energy',super().select_energy_target(p))
            def _retreat_option(self,b):return self.probe(b,b.players[b.current],'retreat',super()._retreat_option(b))
        agents=[StrategicAgentV097(line),StrategicAgentV097(line)];agents[side]=Probe()
        for a,d in zip(agents,decks):
            if hasattr(a,"configure_own_deck"):a.configure_own_deck(d)
        b=AuditedBattle(*decks,*zones,seed=seed+offset,force_first=first,collect_trace=False)
        while not b.finished:agents[b.current].play_turn(b)
        return 'draw' if b.winner is None else 'left' if b.winner==side else 'right'
    try:
        actual=run(False)
        if not rec:return dict(status='no_divergent_choice',actual=actual,runs_attempted=attempts)
        cf=run(True)
        return dict({k:v for k,v in rec.items() if k!='_snapshot'},status='verified' if rec.get('verified') else 'prefix_not_reached',actual=actual,counterfactual=cf,runs_attempted=attempts)
    except Exception as e:return dict(status='error',error=f'{type(e).__name__}: {e}',runs_attempted=attempts)

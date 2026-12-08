"""Bounded training-only paired interventions with exact prefix/RNG checks.
The historical agent proposes one alternate legal decision from public/own data.
No hidden state is exported; the snapshot equality is internal only.
"""
from battle_audit import AuditedBattle
from pilot_ablation import _state
from strategic_agent import StrategicAgentV097
from training_agent import TrainingPilot,public_state


def replay_preference(left,right,energy_left,energy_right,line,seed,offset,profile):
    side=(offset//2)%2; first=side if offset%2==0 else 1-side
    decks=(right,left) if side else (left,right)
    zones=(energy_right,energy_left) if side else (energy_left,energy_right)
    record={}; attempts=0
    def simulate(branch):
        nonlocal attempts
        attempts+=1
        class Probe(TrainingPilot):
            def __init__(self):
                super().__init__(line,profile,record=False);self.ordinal=0
            def probe(self,kind,b,p,chosen):
                if b is None or not getattr(profile,'mobility' if kind=='retreat' else 'energy'):return chosen
                self.ordinal+=1;board=p.all_in_play()
                if branch:
                    if self.ordinal!=record['ordinal']:return chosen
                    if kind!=record['decision'] or _state(b)!=record['_snapshot']:
                        raise ValueError('Estado/RNG anterior à intervenção não reproduzido')
                    record['verified']=True
                    ix=record['alternative_index']
                    return board[ix] if ix is not None else None
                if 'ordinal' in record:return chosen
                old=StrategicAgentV097(line);old._context_battle=b
                # Configure known own roster as in the batch runner, if applicable.
                if hasattr(old,'configure_own_deck'):old.configure_own_deck(decks[side])
                prior=old.select_energy_target(p) if kind=='energy' else old._retreat_option(b)
                if prior is chosen:return chosen
                idx=lambda m:next((i for i,x in enumerate(board) if x is m),None)
                record.update(ordinal=self.ordinal,decision=kind,_snapshot=_state(b),state=public_state(b),turn=b.turn,
                              chosen_index=idx(chosen),alternative_index=idx(prior),chosen=chosen.card.name if chosen else None,
                              alternative=prior.card.name if prior else None)
                return chosen
            def select_energy_target(self,p):return self.probe('energy',self._context_battle,p,super().select_energy_target(p))
            def _retreat_option(self,b):return self.probe('retreat',b,b.players[b.current],super()._retreat_option(b))
        agents=[StrategicAgentV097(line),StrategicAgentV097(line)];agents[side]=Probe()
        for agent,roster in zip(agents,decks):
            if hasattr(agent,'configure_own_deck'):agent.configure_own_deck(roster)
        b=AuditedBattle(*decks,*zones,seed=seed+offset,force_first=first,collect_trace=False)
        while not b.finished:agents[b.current].play_turn(b)
        return 'draw' if b.winner is None else 'left' if b.winner==side else 'right'
    try:
        actual=simulate(False)
        if 'ordinal' not in record:return dict(status='no_divergent_choice',actual=actual,runs_attempted=attempts)
        altered=simulate(True)
        if not record.get('verified'):return dict(status='prefix_not_reached',actual=actual,runs_attempted=attempts)
        return {**{k:v for k,v in record.items() if k!='_snapshot'},'status':'verified','actual':actual,'counterfactual':altered,'runs_attempted':attempts,
                'note':'Preferência local de uma trajetória; estado e RNG conferidos. Não demonstra ação ótima em geral.'}
    except Exception as exc:return dict(status='error',error=f'{type(exc).__name__}: {exc}',runs_attempted=attempts)

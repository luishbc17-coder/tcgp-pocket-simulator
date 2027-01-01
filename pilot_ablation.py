"""Fixed-roster factorial study with independent confirmation and bounded replays."""
from itertools import combinations
from math import prod
from copy import deepcopy
from batch_runner import run_technical_batch, MODE_AGENTS
from battle_audit import AuditedBattle
from matchup_compatibility import load_compiled_deck
from gameplay_catalog import evolution_line_map
from evolution_statistics import compare
from strategic_agent import StrategicAgentV097

# ME is the exact v0.9.21 policy; attack selection was NOT changed there.
MODES = {'000':'strategic','100':'ablation_m','010':'ablation_e','110':'decision_v0921',
         '001':'ablation_a','101':'ablation_ma','011':'ablation_ea','111':'ablation_mea'}
LABELS = {'000':'Controle','100':'Mobilidade','010':'Energia','110':'Mobilidade + energia (v0.9.21)',
          '001':'Ataque experimental','101':'Mobilidade + ataque','011':'Energia + ataque','111':'Completo experimental'}


def _complete(screen, n, k):
    return len(screen['rivals'])==k and all(x['played']==n and not x['failed'] and not x['not_attempted'] for x in screen['rivals'])


def _screen(rows):
    return dict(rivals=rows,games=sum(r['played'] for r in rows),wins=sum(r['wins'] for r in rows))


def _row(label, seed, r):
    return dict(name=label,round_seed=seed,played=r['completed'],wins=r['outcomes']['left'],
        losses=r['outcomes']['right'],draws=r['outcomes']['draw'],round_outcomes=r['round_outcomes'],
        first_player_splits=r['first_player_splits'],seating_splits=r['seating_splits'],
        match_diagnostics=r['match_diagnostics'],pilot_counts=r['pilot_counts'],pilot_examples=r['pilot_examples'],
        errors=r['errors'],failed=r['failed'],not_attempted=r['not_attempted'],elapsed_seconds=r['elapsed_seconds'])


def factorial_effects(screens):
    """Descriptive factorial contrasts (equal weight per cell). No p-values."""
    rates={c:s['wins']/s['games'] for c,s in screens.items()}
    factors='MEA' if len(rates)==8 else 'ME'
    ans={}
    for order in range(1,len(factors)+1):
        for ix in combinations(range(len(factors)),order):
            # Standard factorial effect: difference of means for +/- product coding.
            val=sum(v*prod(1 if c[i]=='1' else -1 for i in ix) for c,v in rates.items())/(len(rates)/2)
            ans[''.join(factors[i] for i in ix)]=val
    return ans


def _state(b,*,copier=deepcopy):
    # Internal equality check ONLY. Hidden state is never exported or used to
    # select an alternative. Compare the full engine prefix including RNG.
    return copier({k:v for k,v in vars(b).items() if k not in ('rng','trace','match_observer','pilot_notes') }), b.rng.getstate()


def decision_counterfactual(left,right,energy_left,energy_right,line,seed,offset,mode,*,hooks=('energy','retreat')):
    """Replay and replace ONE manual attach or ordinary retreat target decision.
    Compare the exact pre-decision engine state and RNG; the alternative is
    selected by the historical policy using the same public/own information.
    The direct discount-and-retreat routine is not intercepted here.
    """
    if mode not in ('ablation_m','ablation_e','decision_v0921','ablation_ma','ablation_ea','ablation_mea'):
        return {'status':'not_supported_policy','runs_attempted':0}
    enabled=set(hooks)
    if mode in ('ablation_m','ablation_ma'): enabled.discard('energy')
    if mode in ('ablation_e','ablation_ea'): enabled.discard('retreat')
    base=MODE_AGENTS[mode]; record={}; reverse=(offset//2)%2==1
    side=int(reverse); first=side if offset%2==0 else 1-side
    decks=(right,left) if reverse else (left,right)
    zones=(energy_right,energy_left) if reverse else (energy_left,energy_right)
    attempts=0
    def simulate(branch):
        nonlocal attempts
        attempts+=1
        class Probe(base):
            ordinal=0
            def _probe(self,kind,b,p,chosen):
                if kind not in enabled or b is None: return chosen
                self.ordinal+=1
                board=p.all_in_play()
                if branch:
                    if self.ordinal != record['ordinal']: return chosen
                    if kind!=record['decision'] or _state(b)!=record['state']:
                        raise ValueError('Prefixo contrafactual não reproduzido')
                    record['verified']=True
                    target=record['legacy_index']
                    return board[target] if target is not None else None
                if 'ordinal' in record: return chosen
                old=StrategicAgentV097(line); old._context_battle=b
                legacy=old.select_energy_target(p) if kind=='energy' else old._retreat_option(b)
                if legacy is chosen: return chosen
                idx=lambda m:next((i for i,x in enumerate(board) if x is m),None)
                record.update(ordinal=self.ordinal,decision=kind,state=_state(b),turn=b.turn,
                    chosen_index=idx(chosen),legacy_index=idx(legacy),
                    chosen=chosen.card.name if chosen else None,legacy=legacy.card.name if legacy else None)
                return chosen
            def select_energy_target(self,p):
                return self._probe('energy',self._context_battle,p,super().select_energy_target(p))
            def _retreat_option(self,battle):
                return self._probe('retreat',battle,battle.players[battle.current],super()._retreat_option(battle))
        agents=[StrategicAgentV097(line),StrategicAgentV097(line)]; agents[side]=Probe(line)
        for a,d in zip(agents,decks):
            if hasattr(a,'configure_own_deck'): a.configure_own_deck(d)
        b=AuditedBattle(*decks,*zones,seed=seed+offset,force_first=first,collect_trace=False)
        while not b.finished: agents[b.current].play_turn(b)
        return ('draw' if b.winner is None else 'left' if b.winner==side else 'right'),list(b.log)
    try:
        actual,events=simulate(False)
        if 'ordinal' not in record: return dict(status='no_divergent_choice',actual=actual,runs_attempted=attempts)
        altered,other=simulate(True)
        if not record.get('verified'): return {'status':'prefix_not_reached','actual':actual,'runs_attempted':attempts}
        return {**{k:v for k,v in record.items() if k!='state'},'status':'verified','runs_attempted':attempts,
            'actual':actual,'counterfactual':altered,'actual_events':events,'counterfactual_events':other,
            'note':'Uma escolha alterada no mesmo estado e RNG; políticas seguintes iguais. Resultado de uma trajetória, não causalidade geral.'}
    except Exception as exc:
        return dict(status='error',error=f'{type(exc).__name__}: {exc}',runs_attempted=attempts)


def energy_counterfactual(*args,**kwargs):
    return decision_counterfactual(*args,**kwargs,hooks=('energy',))


def benchmark_ablation(deck, opponents, gameplay, *, games=128, seed=77531041, focus_ids=(),
                       include_attack=True, confirm=True, replay_limit=1, progress=None):
    if type(games) is not int or games%4 or not 4<=games<=1000: raise ValueError('Use 4–1000 partidas, múltiplo de 4.')
    if not 1<=len(opponents)<=5: raise ValueError('Selecione 1–5 rivais.')
    if type(seed) is not int or seed<0: raise ValueError('Semente inválida.')
    if type(replay_limit) is not int or not 0<=replay_limit<=2: raise ValueError('Limite de 0–2 replays por rival.')
    modes={c:m for c,m in MODES.items() if include_attack or c[-1]=='0'}
    def compile_(payload): return load_compiled_deck({**payload,'cards':dict(sorted(payload['cards'].items()))},gameplay)
    left=compile_(deck); rights={k:compile_(v) for k,v in opponents.items()}; line=evolution_line_map(gameplay)
    total=games*len(opponents)*(len(modes)+(2 if confirm else 0)); charged=0
    def run(c,label,rs,n=games,offset=0,replay=False):
        return run_technical_batch(left,rights[label],tuple(deck['energy_types']),tuple(opponents[label]['energy_types']),
            line_map=line,games=n,seed=rs,round_offset=offset,keep_replay=replay,collect_details=replay,
            agent_modes=(MODES[c],'strategic'),diagnose=True,focus_ids=focus_ids,collect_outcomes=True,
            progress=(lambda x,t:progress(charged+x,total)) if progress and not replay else None)
    def phase(codes,phase_seed):
        nonlocal charged
        rows={c:[] for c in codes}
        for i,label in enumerate(opponents):
            rs=phase_seed+i*10000
            for c in codes:
                r=run(c,label,rs); rows[c].append(_row(label,rs,r)); charged+=games
                if progress: progress(charged,total)
        return {c:_screen(r) for c,r in rows.items()}
    screens=phase(modes,seed)
    valid={c:_complete(s,games,len(opponents)) for c,s in screens.items()}
    multiplicity=(len(modes)-1)*(1+len(opponents))
    contrasts={c:({'overall':compare(s,screens['000'],comparisons=multiplicity),
                   'by_rival':{label:compare(s,screens['000'],rival=label,comparisons=multiplicity) for label in opponents}}
                  if valid[c] and valid['000'] else None) for c,s in screens.items() if c!='000'}
    effects=factorial_effects(screens) if all(valid.values()) else None
    # Select BEFORE independent confirmation, based on discovery only. No auto adoption.
    candidates=[c for c in modes if c!='000' and valid[c] and valid['000']]
    def ranking(c):
        s=screens[c]; rates=[r['wins']/r['played'] for r in s['rivals']]
        return (s['wins']/s['games'],min(rates),-c.count('1'),c)
    chosen=max(candidates,key=ranking,default=None)
    holdout=None; confirmation_seed=seed+10_000_000
    if confirm and chosen:
        h=phase(['000',chosen],confirmation_seed)
        ok=all(_complete(s,games,len(opponents)) for s in h.values())
        comparison=compare(h[chosen],h['000'],comparisons=1+len(opponents)) if ok else None
        by_rival={label:compare(h[chosen],h['000'],rival=label,comparisons=1+len(opponents)) for label in opponents} if ok else None
        holdout=dict(seed=confirmation_seed,candidate=chosen,screens=h,overall=comparison,by_rival=by_rival,
            status=('positive_signal' if comparison and comparison['lower']>0 else 'negative_signal' if comparison and comparison['upper']<0 else 'inconclusive' if ok else 'incomplete'))
    # Replay exact historical policy (ME), not the new attack extension. Extra
    # audit runs are explicitly outside the configured factorial sample.
    replay_cases=[]; replay_attempts=0; branch_attempts=0; branch_games=0
    if replay_limit and valid['000'] and valid['110']:
        for x,y in zip(screens['000']['rivals'],screens['110']['rivals']):
            label=x['name']; rs=x['round_seed']
            offsets=[i for i,(a,b) in enumerate(zip(x['round_outcomes'],y['round_outcomes'])) if a=='left' and b=='right']
            for offset in offsets[:replay_limit]:
                a=run('000',label,rs,1,offset,True); b=run('110',label,rs,1,offset,True); replay_attempts+=2
                ok=a['round_outcomes']==['left'] and b['round_outcomes']==['right']
                ra,rb=a['sample_replay'],b['sample_replay']; divergence=None
                if ok:
                    aa,bb=ra['events'],rb['events']; index=next((i for i,(e,f) in enumerate(zip(aa,bb)) if e!=f),min(len(aa),len(bb)))
                    divergence=dict(index=index,old=aa[max(0,index-2):index+5],new=bb[max(0,index-2):index+5])
                cf=None
                if ok:
                    cf=decision_counterfactual(left,rights[label],tuple(deck['energy_types']),tuple(opponents[label]['energy_types']),line,rs,offset,MODES['110']); branch_attempts+=1
                    branch_games+=cf['runs_attempted']
                    if cf.get('actual') not in (None,'right'): cf={'status':'reference_outcome_mismatch','runs_attempted':cf['runs_attempted']}
                replay_cases.append(dict(rival=label,round_seed=rs,round_offset=offset,seed=rs+offset,verified=ok,
                    first_divergence=divergence,old=ra,new=rb,errors=a['errors']+b['errors'],decision_counterfactual=cf))
    return dict(version='0.9.21.1',kind='pilot_factorial_ablation',deck=deck,opponents=opponents,focus=list(focus_ids),
        seed=seed,games_per_condition_per_rival=games,conditions=modes,configured=total,charged=charged,
        completed=sum(s['games'] for s in screens.values())+sum(s['games'] for s in holdout['screens'].values()) if holdout else sum(s['games'] for s in screens.values()),
        screens=screens,complete=valid,contrasts=contrasts,factorial_effects=effects,selected=chosen,holdout=holdout,
        replay_cases=replay_cases,replay_attempted_games=replay_attempts,counterfactual_cases_attempted=branch_attempts,counterfactual_games_attempted=branch_games,
        note='Todos os rivais usam Estratégica. M/E são os componentes da v0.9.21; A é experimental e só compara ataques simples. Efeitos fatoriais descritivos. Confirmação com novas sementes, escolha antes de confirmar. Replays selecionados de derrotas não são amostra representativa. Sem troca automática do agente padrão.')

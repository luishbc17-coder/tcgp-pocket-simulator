"""Experimental paired public-information scenario gate for energy proposals.

Keep the frozen contextual proposal generator. Compare the incumbent allocation
and the proposed alternative in identical sampled future worlds without using
the live opponent hand, deck order or RNG. The horizon evaluator is approximate:
the existing Monte Carlo continuation skips intervening current-turn trainers
and uses strategic agents for future turns. No production policy is changed.
"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
import gzip
from hashlib import sha256
import json
from math import isfinite
import multiprocessing as mp
from pathlib import Path
from time import process_time

from action_learning import legal,index_of
from battle_engine import RuleError,validate_deck
from batch_runner import run_technical_batch
from champion_decisions import _context
import champion_runtime as champion
import champion_energy as earlier
import champion_energy_targeted as targeted
import champion_energy_confidence as confidence
import monte_carlo as mc
from pilot_ablation import _state
from energy_search8 import TRIGGERS

SAMPLES=8
HORIZON=4
MARGIN=.05
MIN_POSITIVE=5
MAX_NEGATIVE=2
MAX_LOSS=.25
HISTORICAL=((0,7,15,24,26,41),(1,16,29),7410000000)
C2_BASE=7420000000
PROPOSAL=GATE=RULE=None
PANELS={}


def approve(deltas):
    """Fixed, exploratory heuristic; not a calibrated probability or CI."""
    if len(deltas)!=SAMPLES or any(not isfinite(v) or abs(v)>1 for v in deltas):
        return False
    return (sum(deltas)/SAMPLES>=MARGIN and
            sum(v>.02 for v in deltas)>=MIN_POSITIVE and
            sum(v<-.02 for v in deltas)<=MAX_NEGATIVE and min(deltas)>=-MAX_LOSS)


def paired_worlds(b,side,prior,alternative,line,pool,weights):
    """Return public-only decision evidence; never export sampled private cards."""
    start=process_time()
    state=_state(b)
    evidence=dict(reason='no_hypothesis',hypotheses=0,deltas=[],attempted=0,completed=0,accepted=False)
    try:
        p=b.players[side]
        if side!=b.current or not legal(b,p,'energy',prior) or not legal(b,p,'energy',alternative) or prior is alternative:
            raise ValueError('Invalid alternative')
        if any(m.ability in TRIGGERS for m in p.all_in_play()):
            evidence['reason']='attachment_trigger'
            return evidence
        context,belief=mc._hypotheses(b,side,pool)
        if not belief:
            return evidence
        evidence['hypotheses']=len(belief)
        a,z=index_of(p,prior),index_of(p,alternative)
        root=mc._seed(b,side)^0xA41E2026
        for n in range(SAMPLES):
            # One sampled public-compatible world with a common random path for
            # both allocations. Deep-copy before either consumes future RNG.
            scenario=mc.sampled_battle(b,side,context,belief,root+n*104729)
            values=[]
            for target in (a,z):
                sim=deepcopy(scenario)
                evidence['attempted']+=1
                v=mc.continuation(sim,side,'energy',target,line,weights,HORIZON)
                # Align terminal draws to non-wins, as in the full-game metric.
                if sim.finished:
                    v=float(sim.winner==side)
                if not isfinite(v) or not 0<=v<=1:
                    raise ValueError('Invalid position value')
                values.append(v)
                evidence['completed']+=1
            evidence['deltas'].append(values[1]-values[0])
        evidence['accepted']=approve(evidence['deltas'])
        evidence['reason']='approved' if evidence['accepted'] else 'insufficient_scenario_support'
        return evidence
    except (RuleError, ValueError, TypeError, AttributeError, IndexError, KeyError) as exc:
        evidence.update(reason='scenario_error',error=type(exc).__name__,accepted=False)
        return evidence
    finally:
        # Hidden state is used for equality only, never for choice or reporting.
        if _state(b)!=state:
            raise ValueError('Scenario evaluation mutated live state or RNG')
        evidence['cpu_seconds']=process_time()-start


def factory(proposal,events):
    import reply_search as rs
    targeted.validate(proposal)
    def create(line):
        base=type(champion.factory(line))
        class Candidate(base):
            considered=False
            def _coordinate_action(self,b,kind,proposed):
                prior=super()._coordinate_action(b,kind,proposed)
                if kind!='energy' or prior is None or self.considered or b.finished:
                    return prior
                p=b.players[b.current]
                options=[m for m in p.all_in_play() if legal(b,p,'energy',m)]
                if not any(m is prior for m in options) or len(options)<2 or not b.players[1-b.current].active:
                    return prior
                alternatives=[m for m in options if m is not prior]
                v=earlier.features(self,b,p,[prior,*alternatives])
                ctx=_context(b)
                j=targeted.select(v[0],v[1:],ctx,proposal)
                if j is None:
                    return prior
                self.considered=True
                event=dict(context=ctx,prior=v[0],alternative=v[j+1])
                evidence=paired_worlds(b,b.current,prior,alternatives[j],line,rs.pool,rs.weights)
                events.append(dict(proposal=event,**evidence))
                return alternatives[j] if evidence['accepted'] else prior
        return Candidate(line)
    return create


def evaluate(task):
    panel,i,j,seed,offset=task
    decks,zones,line=PANELS[panel]
    proposal_events,gate_events,scenario_events=[],[],[]
    def run(f,pid):
        r=run_technical_batch(decks[i],decks[j],zones[i],zones[j],line_map=line,
                              games=1,seed=seed,round_offset=offset,keep_replay=False,
                              collect_details=False,collect_outcomes=True,
                              agent_modes=('strategic','strategic'),agent_factories=(f,None),policy_ids=(pid,'strategic'))
        if r['completed']!=1 or r['failed'] or r['not_attempted']:
            raise ValueError('Incomplete lookahead validation')
        return (r['round_outcomes'][0],r['checked_actions'],r['total_half_turns'])
    ref=run(champion.factory,champion.ID)
    ungated=run(targeted.factory(PROPOSAL,proposal_events),'energy-contextual:'+champion.ID)
    gate=run(confidence.factory(PROPOSAL,GATE,RULE,gate_events),'energy-confidence:'+champion.ID)
    candidate=run(factory(PROPOSAL,scenario_events),'energy-scenarios:'+champion.ID)
    if len(proposal_events)>1 or len(gate_events)!=len(proposal_events) or len(scenario_events)!=len(proposal_events):
        raise ValueError('Proposal count changed')
    for outcome,events in ((gate,gate_events),(candidate,scenario_events)):
        accept=bool(events and events[0]['accepted'])
        if (events and events[0]['proposal']!=proposal_events[0]) or outcome!=(ungated if accept else ref):
            raise ValueError('Decision gate modified unrelated actions')
    return dict(panel=panel,player=i,rival=j,seed=seed,offset=offset,reference=ref[0],
                ungated=ungated[0],statistical=gate[0],candidate=candidate[0],
                statistical_accepted=bool(gate_events and gate_events[0]['accepted']),scenarios=scenario_events)


def summarize(rows):
    evidence=[r['scenarios'][0] for r in rows if r['scenarios']]
    return dict(scenario_vs_champion=targeted.comparison(rows,'candidate','reference',comparisons=3),
                scenario_vs_statistical=targeted.comparison(rows,'candidate','statistical',comparisons=3),
                scenario_vs_ungated=targeted.comparison(rows,'candidate','ungated',comparisons=3),
                statistical_vs_champion=targeted.comparison(rows,'statistical','reference',comparisons=1),
                ungated_vs_champion=targeted.comparison(rows,'ungated','reference',comparisons=1),
                proposed=len(evidence),accepted=sum(e['accepted'] for e in evidence),
                statistical_accepted=sum(r['statistical_accepted'] for r in rows),
                reasons=dict(Counter(e['reason'] for e in evidence)),
                scenarios_attempted=sum(e['attempted'] for e in evidence),
                scenarios_completed=sum(e['completed'] for e in evidence),
                scenario_cpu_seconds=sum(e['cpu_seconds'] for e in evidence))


def main():
    global PROPOSAL,GATE,RULE,PANELS
    import reply_search as rs
    from c2_training import CHECK,TRAIN
    from meta_decks import get_preset
    from matchup_compatibility import load_compiled_deck
    from gameplay_catalog import evolution_line_map
    cli=argparse.ArgumentParser(description=__doc__)
    for name in ('bundle','targeted','confidence','catalog','output'):
        cli.add_argument('--'+name,required=True)
    cli.add_argument('--history-rounds',type=int,default=96)
    cli.add_argument('--c2-rounds',type=int,default=48)
    cli.add_argument('--workers',type=int,default=8)
    args=cli.parse_args()
    prior_raw=Path(args.targeted).read_bytes()
    gate_raw=Path(args.confidence).read_bytes()
    prior,gate=(json.loads(gzip.decompress(x)) for x in (prior_raw,gate_raw))
    if (prior['reference']!=champion.ID or gate['reference']!=champion.ID or
        gate['targeted_sha256']!=sha256(prior_raw).hexdigest() or
        prior['sources']['champion_energy_targeted.py']!=sha256(Path(targeted.__file__).read_bytes()).hexdigest() or
        gate['sources']['champion_energy_confidence.py']!=sha256(Path(confidence.__file__).read_bytes()).hexdigest()):
        raise ValueError('Incompatible frozen experimental inputs')
    PROPOSAL,GATE,RULE=prior['model'],gate['model'],gate['selected_rule']
    targeted.validate(PROPOSAL)
    confidence.validate(GATE)
    if (targeted.digest(PROPOSAL)!=prior['model_sha256'] or
        targeted.digest(PROPOSAL)!=gate['proposal_sha256'] or
        targeted.digest(dict(proposal=PROPOSAL,gate=GATE,rule=RULE))!=gate['frozen_sha256']):
        raise ValueError('Experimental model changed')
    champion.activate(Path(args.bundle).read_bytes())
    PANELS['historical']=(rs.common.decks,rs.common.zones,rs.common.line)
    catalog_raw=Path(args.catalog).read_bytes()
    catalog=json.loads(catalog_raw)
    c2_keys=CHECK+TRAIN[:3]
    decks=[get_preset(k) for k in c2_keys]
    compiled=[load_compiled_deck(d,catalog) for d in decks]
    zones=[tuple(d['energy_types']) for d in decks]
    for d,z in zip(compiled,zones):
        validate_deck(d,z)
    PANELS['c2']=(compiled,zones,evolution_line_map(catalog))
    # Historical lists have been used before; these are new seeds, not new decks.
    # The C2 panel was used for champion selection but not for energy training.
    c2_panel=(tuple(range(4)),tuple(range(4,7)),C2_BASE)
    tasks=[('historical',*t) for t in earlier.tasks(HISTORICAL,args.history_rounds)]
    tasks += [('c2',*t) for t in earlier.tasks(c2_panel,args.c2_rounds)]
    if len({s+o for _,_,_,s,o in tasks})!=len(tasks):
        raise ValueError('Overlapping validation seeds')
    print('Frozen protocol:',len(tasks),'paired matchups, four arms,',SAMPLES,'worlds per evaluated decision',flush=True)
    ctx=mp.get_context('fork')
    rows=[]
    with ProcessPoolExecutor(max_workers=args.workers,mp_context=ctx) as pool:
        for r in pool.map(evaluate,tasks,chunksize=8):
            rows.append(r)
            if len(rows)%384==0:
                print('Completed',len(rows),'/',len(tasks),flush=True)
    summaries=dict(overall=summarize(rows),**{k:summarize([r for r in rows if r['panel']==k]) for k in PANELS})
    report=dict(schema=1,purpose='experimental_only',reference=champion.ID,
                targeted_sha256=sha256(prior_raw).hexdigest(),confidence_sha256=sha256(gate_raw).hexdigest(),
                catalog_sha256=sha256(catalog_raw).hexdigest(),c2_keys=c2_keys,historical=HISTORICAL,
                history_rounds=args.history_rounds,c2_rounds=args.c2_rounds,
                parameters=dict(samples=SAMPLES,horizon=HORIZON,margin=MARGIN,min_positive=MIN_POSITIVE,
                                max_negative=MAX_NEGATIVE,max_loss=MAX_LOSS),
                validation_executions=4*len(rows),summary=summaries,rows=rows,
                sources={p.name:sha256(p.read_bytes()).hexdigest() for p in
                         (Path(__file__),Path(mc.__file__),Path(targeted.__file__),Path(confidence.__file__))})
    Path(args.output).write_bytes(gzip.compress(json.dumps(report,allow_nan=False).encode(),mtime=0))
    print(json.dumps(summaries,indent=2),flush=True)


if __name__=='__main__':
    main()

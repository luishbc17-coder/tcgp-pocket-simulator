"""Offline paired intervention logs. Never installed as a production policy."""
import argparse
import gzip
import json
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import regression_experiment as common
from action_learning import index_of, legal
from development_model import IntegratedPilot
from pilot_ablation import _state
from training_agent import Profile

def init(memory, catalog, artifact):
    common.init(memory, catalog, artifact)
    if common.policy_id(common.base) != 'a89c42491355416c':
        raise ValueError('Unexpected integrated reference')

def collect(task, selector=None):
    i, j, seed, offset = task
    events = []
    changes = []
    def play(target=None):
        cursor = 0
        reached = False
        class Probe(IntegratedPilot):
            def __init__(self, line):
                b = common.base
                super().__init__(line, Profile(**b['profile']), b['model'], b['opening'], b.get('development'))

            def switch(self, b, kind, before, after):
                nonlocal cursor, reached
                if reached:
                    return False
                p, foe = b.players[b.current], b.players[1-b.current]
                def snapshot(m):
                    return [m.max_hp-m.damage, len(m.energy), m.card.stage] if m else None
                event = dict(turn=b.turn, kind=kind, before=before, after=after,
                             own=[snapshot(m) for m in p.all_in_play()],
                             opponent=[snapshot(m) for m in foe.all_in_play()],
                             points=[p.points, foe.points])
                if selector is not None:
                    if selector(event):
                        changes.append(event)
                        reached = True
                    return reached
                k = cursor
                cursor += 1
                if target is None:
                    events.append((event, _state(b)))
                elif k == target:
                    if event != events[k][0] or _state(b) != events[k][1]:
                        raise ValueError('Replay state or RNG mismatch')
                    reached = True
                    return True
                return False

            def _coordinate_action(self, b, kind, proposed):
                prior = super()._coordinate_action(b, kind, proposed)
                if kind != 'retreat':
                    return prior
                p = b.players[b.current]
                if prior is None:
                    return prior
                if not legal(b,p,kind,prior):
                    raise ValueError('Invalid reference retreat')
                if self.switch(b,kind,index_of(p,prior),0):
                    return None
                return prior

            def _execute_selected(self, b, selected):
                p, foe = b.players[b.current], b.players[1-b.current]
                options = [a for a in b.available_attacks(p.active,p.all_in_play())
                           if b.can_pay_energy(p.active,a,foe.active,attack_supporter=p.active_damage_supporter)
                           and b.has_attack_resources(p,a)
                           and (a.effect != 'hexing_flight' or p.active.entered_active_at == b.turn)]
                other = next((a for a in options if a != selected), None)
                if other is not None and selected in options:
                    if self.switch(b,'attack',options.index(selected),options.index(other)):
                        selected = other
                return super()._execute_selected(b,selected)

            def _execute_planned_evolutions(self, battle):
                # Match the default TacticalAgent iteration. Defer one application,
                # then let subsequent choices run on the resulting state.
                p = battle.players[battle.current]
                for candy in [c for c in list(p.playable_hand()) if c.effect == 'rare_candy' and not p.item_locked]:
                    made = False
                    for mon in p.all_in_play():
                        for evo in list(p.playable_hand()):
                            if (evo.stage == 2 and p.turns_taken > 1
                                and self.line_map.get(evo.evolves_from.casefold(), '').casefold() == mon.card.name.casefold()
                                and mon.entered_at != battle.turn and mon.evolved_at != battle.turn):
                                if not self.switch(battle,'candy',index_of(p,mon),None):
                                    battle.rare_candy(candy, mon, evo, self.line_map)
                                made = True
                                break
                        if made:
                            break
                for evo in sorted(list(p.playable_hand()), key=lambda c: c.stage, reverse=True):
                    for mon in p.all_in_play():
                        if (evo.stage in (1, 2) and evo.stage == mon.card.stage + 1
                            and evo.evolves_from.casefold() == mon.card.name.casefold()
                            and p.turns_taken > 1 and mon.entered_at != battle.turn and mon.evolved_at != battle.turn):
                            if not self.switch(battle,'evolution',index_of(p,mon),None):
                                battle.evolve(mon, evo)
                            break
        result = common.run(i,j,seed,offset,1,Probe)[0][0]
        if target is not None and not reached:
            raise ValueError('Unreached decision')
        return result
    class Reference(IntegratedPilot):
        def __init__(self,line):
            b=common.base
            super().__init__(line, Profile(**b['profile']), b['model'], b['opening'], b.get('development'))
    start=time.process_time()
    ref=common.run(i,j,seed,offset,1,Reference)[0][0]
    baseline_cpu=time.process_time()-start
    if selector is not None:
        candidate_start = time.process_time()
        candidate = play()
        return dict(deck=i, rival=j, seed=seed, offset=offset, reference=ref,
                    candidate=candidate, changes=changes, baseline_cpu=baseline_cpu,
                    candidate_cpu=time.process_time()-candidate_start)
    if play()!=ref:
        raise ValueError('Instrumentation altered the original outcome')
    # One replay per family, alternating earliest/latest by paired round.
    chosen={}
    for k,(event,_) in enumerate(events):
        if offset//2%2 or event['kind'] not in chosen:
            chosen[event['kind']]=k
    branches=[]
    for k in chosen.values():
        outcome=play(k)
        branches.append(dict(events[k][0], index=k, outcome=outcome,
                             delta=int(outcome=='left')-int(ref=='left'),verified=True))
    return dict(deck=i,rival=j,seed=seed,offset=offset,reference=ref,
                events=len(events),branches=branches,baseline_cpu=baseline_cpu,
                total_cpu=time.process_time()-start)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('memory','catalog','artifact','output'):
        p.add_argument('--'+key,required=True)
    p.add_argument('--seed',type=int,default=3200000000)
    p.add_argument('--rounds',type=int,default=4)
    p.add_argument('--workers',type=int,default=4)
    args=p.parse_args()
    if not 0<args.rounds<=1000 or args.rounds%4:
        p.error('Use multiples of four up to 1000')
    tasks=[(i,j,args.seed+10000*i+1000*j,r) for i in range(42)
           for j in range(5) if i!=j for r in range(args.rounds)]
    with ProcessPoolExecutor(args.workers,initializer=init,
                             initargs=(args.memory,args.catalog,args.artifact)) as pool:
        rows=list(pool.map(collect,tasks,chunksize=4))
    data=dict(schema=1, reference_id='a89c42491355416c',
              seed=args.seed, rounds=args.rounds, cases=len(rows),
              executions=sum(2+len(r['branches']) for r in rows),rows=rows)
    Path(args.output).write_bytes(gzip.compress(json.dumps(data,allow_nan=False).encode(),mtime=0))

if __name__=='__main__':
    main()

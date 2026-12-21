"""Offline, deck-independent diagnostic of single decisions in the pinned pilot.

An opportunity and alternative are randomly selected BEFORE observing the
outcome (one per family per match). Only exact prefix/RNG replays are accepted.
No model, hidden state, card identities or learned weights enter the rows.
This is discovery data, never a validation holdout or a promotion criterion.
"""
from collections import Counter
from math import isfinite
from random import Random

import champion_runtime as champion
from action_learning import legal
from batch_runner import run_technical_batch
from pilot_ablation import _state

FAMILIES = ('energy', 'retreat', 'attack')


def _unit(mon):
    if mon is None:
        return None
    return dict(hp_fraction=max(0, mon.max_hp-mon.damage)/max(1, mon.max_hp),
                energy=len(mon.energy), stage=mon.card.stage,
                points=mon.card.points, status=bool(mon.status))


def _context(b):
    p, foe = b.players[b.current], b.players[1-b.current]
    return dict(turn=b.turn, own_points=p.points, rival_points=foe.points,
                own_hand=len(p.hand), own_bench=len(p.bench),
                rival_bench=len(foe.bench), own_active=_unit(p.active),
                rival_active=_unit(foe.active))


def _target(p, mon):
    return dict(stay=mon is None, active=mon is p.active, unit=_unit(mon or p.active))


def _attack(a):
    return dict(base_damage=a.damage, energy_cost=len(a.cost))


def audit_match(left, right, zl, zr, line, seed, offset, *,
                factory=None, policy_id=None, families=FAMILIES, energy_features=None, selector=None):
    """Audit actual ordinary attachments, retreats and final attack selections.

    Special actions outside these hooks are not covered. The RNG used to
    sample interventions is independent of the simulation RNG.
    """
    if factory is None:
        factory, policy_id = champion.factory, champion.ID
    elif not policy_id:
        raise ValueError('Explicit test/reference policy identity required')
    if not families or len(set(families)) != len(families) or any(k not in FAMILIES for k in families):
        raise ValueError('Invalid decision families')
    base = type(factory(line))
    selected = {}
    counts = Counter()
    sampling_mass = Counter()
    rngs = {kind: Random((seed+offset)*7+i) for i, kind in enumerate(FAMILIES)}

    def play(branch=None, instrument=False):
        cursors = Counter()
        reached = False

        class Probe(base):
            def _observe(self, b, kind, chosen, choices, features):
                nonlocal reached
                if kind not in families or reached or (branch is not None and kind != branch):
                    return chosen
                # All candidates are distinct by identity and stable board order.
                index = next((i for i, x in enumerate(choices) if x is chosen), None)
                if index is None or len(choices) < 2 or len(features) != len(choices):
                    return chosen
                ordinal = cursors[kind]
                cursors[kind] += 1
                if branch is None:
                    counts[kind] += 1
                    rng = rngs[kind]
                    if selector is None:
                        if rng.randrange(counts[kind]) != 0:
                            return chosen
                        alt = rng.choice([i for i in range(len(choices)) if i != index])
                        weight = None
                    else:
                        # Selector sees only exported features, never a game outcome,
                        # hidden engine state, deck ID or actual game randomness.
                        pick = selector(kind, index, features, rng)
                        if pick is None:
                            return chosen
                        alt, weight = pick
                        if (type(alt) is not int or alt == index or not 0 <= alt < len(choices)
                            or not isfinite(weight) or not 0 < weight <= 100):
                            raise ValueError('Invalid exploration proposal')
                        sampling_mass[kind] += weight
                        if rng.random()*sampling_mass[kind] >= weight:
                            return chosen
                    event = dict(kind=kind, ordinal=ordinal, context=_context(b),
                                 prior=features[index], alternative=features[alt],
                                 options=len(choices))
                    if weight is not None:
                        event['sampling_weight'] = weight
                    selected[kind] = (event, index, alt, features, _state(b))
                else:
                    event, prior, alt, old_features, state = selected[kind]
                    if ordinal == event['ordinal']:
                        if reached or index != prior or features != old_features or _state(b) != state:
                            raise ValueError('Decision replay state or RNG mismatch')
                        reached = True
                        return choices[alt]
                return chosen

            def _coordinate_action(self, b, kind, proposed):
                chosen = super()._coordinate_action(b, kind, proposed)
                p = b.players[b.current]
                if kind not in families or kind not in ('energy', 'retreat') or not p.active or b.finished:
                    return chosen
                if kind == 'energy':
                    if chosen is None:
                        return chosen
                    options = [m for m in p.all_in_play() if legal(b, p, kind, m)]
                else:
                    options = [m for m in p.bench if legal(b, p, kind, m)]
                    # When proposed is None, the downstream X Speed fallback
                    # can override a stay decision. Do not label that as stay.
                    if proposed is not None:
                        options.insert(0, None)
                features = (energy_features(self, b, p, options)
                            if kind == 'energy' and energy_features else [_target(p, m) for m in options])
                return self._observe(b, kind, chosen, options, features)

            def _execute_selected(self, b, chosen):
                p, foe = b.players[b.current], b.players[1-b.current]
                if 'attack' not in families or not p.active or not foe.active or b.finished:
                    return super()._execute_selected(b, chosen)
                options = [a for a in b.available_attacks(p.active, p.all_in_play())
                           if b.can_pay_energy(p.active, a, foe.active,
                                               attack_supporter=p.active_damage_supporter)
                           and b.has_attack_resources(p, a)
                           and (a.effect != 'hexing_flight' or p.active.entered_active_at == b.turn)]
                # Available attacks may be reconstructed as equal objects.
                option = next((a for a in options if a == chosen), None)
                if option is not None:
                    picked = self._observe(b, 'attack', option, options,
                                           [_attack(a) for a in options])
                    if picked is not option:
                        chosen = picked
                return super()._execute_selected(b, chosen)

        report = run_technical_batch(
            left, right, zl, zr, line_map=line, games=1, seed=seed,
            round_offset=offset, agent_modes=('strategic', 'strategic'),
            agent_factories=(Probe if instrument else factory, None),
            policy_ids=(policy_id, 'strategic'), keep_replay=True,
            collect_details=True, collect_outcomes=True)
        if report['completed'] != 1 or report['failed'] or report['not_attempted']:
            err = report['errors'][0]['type'] if report['errors'] else 'Incomplete'
            raise ValueError('Unverified match: ' + err)
        if branch is not None and not reached:
            raise ValueError('Selected intervention not reached')
        return report

    ref = play()
    observed = play(instrument=True)
    # Compare the complete logged play, including turn snapshots, not only
    # the winner. Exact internal state/RNG is separately checked at replay.
    for field in ('round_outcomes', 'checked_actions', 'total_half_turns'):
        if observed[field] != ref[field]:
            raise ValueError('Instrumentation changed original match')
    for field in ('events', 'snapshots'):
        if observed['sample_replay'][field] != ref['sample_replay'][field]:
            raise ValueError('Instrumentation changed original match trace')
    outcome = ref['round_outcomes'][0]
    branches = []
    for kind in families:
        if kind not in selected:
            continue
        candidate = play(kind, instrument=True)['round_outcomes'][0]
        branches.append(dict(selected[kind][0], outcome=candidate,
                             delta=int(candidate == 'left')-int(outcome == 'left'),
                             verified=True))
    return dict(seed=seed, offset=offset, reference=outcome,
                opportunities=dict(counts), branches=branches,
                executions=2+len(branches),
                deck_signatures={k:v['signature'] for k,v in ref['decks'].items()},
                policy_id=policy_id)


def summarize(rows):
    result = {}
    for kind in FAMILIES:
        branches = [b for row in rows for b in row['branches'] if b['kind'] == kind]
        if any(not b['verified'] for b in branches):
            raise ValueError('Unverified decision')
        result[kind] = dict(opportunities=sum(r['opportunities'].get(kind, 0) for r in rows),
                            verified=len(branches), improved=sum(b['delta']==1 for b in branches),
                            worsened=sum(b['delta']==-1 for b in branches),
                            unchanged=sum(b['delta']==0 for b in branches))
    return result


def _task(task):
    import reply_search as rs
    i, j, seed, offset = task
    result = audit_match(rs.common.decks[i], rs.common.decks[j],
                         rs.common.zones[i], rs.common.zones[j], rs.common.line,
                         seed, offset)
    return dict(result, player=i, rival=j)


def main():
    """Reproduce a discovery sample using the private, pinned bundle."""
    import argparse
    import gzip
    import hashlib
    import json
    import multiprocessing as mp
    from concurrent.futures import ProcessPoolExecutor
    from pathlib import Path

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--bundle', required=True)
    cli.add_argument('--output', required=True)
    cli.add_argument('--seed', type=int, default=7350000000)
    cli.add_argument('--rounds', type=int, default=12)
    cli.add_argument('--workers', type=int, default=4)
    args = cli.parse_args()
    if not 4 <= args.rounds <= 1000 or args.rounds % 4 or not 1 <= args.workers <= 16:
        cli.error('Rounds must be a multiple of four, 4..1000; workers 1..16')
    if args.seed < 0:
        cli.error('Seed must be nonnegative')
    # Historical panel; independent discovery seeds. Never reuse this panel's
    # seed range for validation of a model trained on these observations.
    players, rivals = (0, 3, 5, 7, 22, 28), (1, 2, 16)
    tasks = [(i, j, args.seed+10000*(pi*len(rivals)+ri), offset)
             for pi, i in enumerate(players) for ri, j in enumerate(rivals)
             for offset in range(args.rounds)]
    champion.activate(Path(args.bundle).read_bytes())
    with ProcessPoolExecutor(max_workers=args.workers,
                             mp_context=mp.get_context('fork')) as pool:
        rows = list(pool.map(_task, tasks, chunksize=4))
    report = dict(schema=1, purpose='discovery_only', policy_id=champion.ID,
                  seed=args.seed, rounds=args.rounds, players=players, rivals=rivals,
                  source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  reference_games=len(rows), executions=sum(r['executions'] for r in rows),
                  summary=summarize(rows), baseline=dict(Counter(r['reference'] for r in rows)),
                  rows=rows)
    Path(args.output).write_bytes(gzip.compress(json.dumps(report, allow_nan=False).encode(),
                                                mtime=0))
    print(json.dumps({k:v for k,v in report.items() if k != 'rows'}, indent=2))


if __name__ == '__main__':
    main()

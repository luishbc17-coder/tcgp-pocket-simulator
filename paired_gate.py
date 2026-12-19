"""Paired benchmark gate for experimental pilots.

Each row is a *matched* game: identical matchup, seed, player side and
opponent policy for baseline and candidate. This module never trains on test
outcomes. A positive delta means the candidate wins more paired games.
"""
from collections import defaultdict
from evolution_statistics import paired_interval


def _result(value):
    if type(value) not in (int, float) or value not in (0, 0.5, 1):
        raise ValueError("Outcome must be 0, 0.5 or 1")
    return int(value == 1)


def paired_report(rows, *, min_pairs=100, max_regression=0.03, min_gain=0.03, comparison_families=1):
    """Return a conservative gate, with per-matchup and global uncertainty.

    Required row keys: matchup, seed, side, baseline, candidate.
    A binary first flag (1 = left plays first) is required for acceptance.
    Rows must represent independent paired seeds; duplicated keys are rejected.
    Draws count as non-wins. Wilson discordance intervals are simultaneous
    across global and matchup comparisons and are descriptive, not a substitute for a preregistered holdout.
    """
    if type(min_pairs) is not int or min_pairs < 2:
        raise ValueError("min_pairs must be an integer >= 2")
    if (type(max_regression) not in (float, int) or type(min_gain) not in (float, int)
            or not 0 <= max_regression <= 1 or not 0 <= min_gain <= 1):
        raise ValueError("Invalid thresholds")
    groups = defaultdict(list)
    sides = defaultdict(lambda: [0, 0])
    seen = set()
    orders = defaultdict(lambda: [0,0,0,0])
    complete_order = True
    for row in rows:
        if (type(row["matchup"]) is not str or not row["matchup"]
                or type(row["seed"]) is not int or type(row["side"]) is not int
                or row["side"] not in (0, 1)):
            raise ValueError("Invalid matchup, seed or player side")
        key = (row["matchup"], row["seed"])
        if key in seen:
            raise ValueError("Duplicate paired game")
        seen.add(key)
        if row["side"] not in (0, 1):
            raise ValueError("Invalid player side")
        sides[row["matchup"]][row["side"]] += 1
        first=row.get("first")
        if first is None:complete_order=False
        elif type(first) is not int or first not in (0,1):raise ValueError("Invalid first-player flag")
        else:orders[row["matchup"]][row["side"]*2+first]+=1
        groups[str(row["matchup"])].append(
            _result(row["candidate"]) - _result(row["baseline"])
        )
    if not groups:
        raise ValueError("No paired games")

    if type(comparison_families) is not int or comparison_families<1:raise ValueError("Invalid comparison families")
    comparisons = (len(groups) + 1)*comparison_families
    def stats(values):
        n = len(values)
        up=sum(v > 0 for v in values)
        down=sum(v < 0 for v in values)
        lo,hi=paired_interval(up,down,n,comparisons)
        return dict(pairs=n,delta=(up-down)/n,ci_low=lo,ci_high=hi,
                    improved=up,regressed=down,tied=n-up-down)

    by_matchup = {k: stats(v) for k, v in sorted(groups.items())}
    global_stats = stats([v for group in groups.values() for v in group])
    balanced = all(len(v) >= min_pairs for v in groups.values())
    side_balanced = all(min(counts) >= min_pairs // 2 and
                        abs(counts[0] - counts[1]) <= 1
                        for counts in sides.values())
    balanced_order=complete_order and all(max(v)-min(v)<=1 for v in orders.values())
    # Conservative promotion: reject if a plausible regression exceeds tolerance.
    regressions = [k for k, s in by_matchup.items()
                   if s["ci_low"] < -max_regression]
    # Strict lower confidence bound: do not promote merely on point estimates.
    accepted = (balanced and side_balanced and balanced_order and global_stats["ci_low"] >= min_gain
                and not regressions)
    return dict(accepted=accepted, sufficient_samples=balanced,
                balanced_sides=side_balanced, balanced_order=balanced_order,
                metric="win_rate_draws_nonwins", comparisons=comparisons,
                overall=global_stats, matchups=by_matchup,
                regression_risks=regressions,
                thresholds=dict(min_pairs=min_pairs,
                                min_gain=min_gain,
                                max_regression=max_regression))

def screen_review(candidate, baseline, **kwargs):
    """Review actual fixed-deck benchmark screens; legacy evidence is insufficient."""
    from batch_gate_adapter import batch_to_rows
    try:
        if len(candidate['rivals'])!=len(baseline['rivals']):raise ValueError('Rival count mismatch')
        rows=[]
        for a,b in zip(baseline['rivals'],candidate['rivals']):
            if a['name']!=b['name']:raise ValueError('Rival mismatch')
            def batch(r):
                outcomes=r['round_outcomes']
                if outcomes.count('left')!=r['wins']:raise ValueError('Outcome/win count mismatch')
                return dict(seed=r['round_seed'],round_offset=r['round_offset'],
                            policy_ids=r['policy_ids'],completed=r['played'],
                            round_outcomes=r['round_outcomes'],
                            decks={k:{'signature':v} for k,v in r['deck_signatures'].items()})
            rows.extend(batch_to_rows(batch(a),batch(b),a['name'],seed=a['round_seed'],round_offset=a['round_offset']))
        report=paired_report(rows,**kwargs)
    except (KeyError,ValueError,TypeError) as exc:
        return dict(accepted=False,production_ready=False,reason=str(exc))
    return dict(report,production_ready=False,evidence_level='simulation_screening_not_causal')

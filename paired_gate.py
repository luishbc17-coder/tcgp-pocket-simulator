"""Paired benchmark gate for experimental pilots.

Each row is a *matched* game: identical matchup, seed, player side and
opponent policy for baseline and candidate. This module never trains on test
outcomes. A positive delta means the candidate wins more paired games.
"""
from collections import defaultdict
from math import sqrt
from statistics import NormalDist


def _result(value):
    if type(value) not in (int, float) or value not in (0, 0.5, 1):
        raise ValueError("Outcome must be 0, 0.5 or 1")
    return float(value)


def paired_report(rows, *, min_pairs=100, max_regression=0.03, min_gain=0.03):
    """Return a conservative gate, with per-matchup and global uncertainty.

    Required row keys: matchup, seed, side, baseline, candidate.
    Rows must represent independent paired seeds; duplicated keys are rejected.
    Confidence intervals use a normal approximation on paired differences
    and are descriptive, not a substitute for a preregistered holdout.
    """
    if type(min_pairs) is not int or min_pairs < 2:
        raise ValueError("min_pairs must be an integer >= 2")
    if (type(max_regression) not in (float, int) or type(min_gain) not in (float, int)
            or not 0 <= max_regression <= 1 or not 0 <= min_gain <= 1):
        raise ValueError("Invalid thresholds")
    groups = defaultdict(list)
    sides = defaultdict(lambda: [0, 0])
    seen = set()
    for row in rows:
        if (type(row["matchup"]) is not str or not row["matchup"]
                or type(row["seed"]) is not int or type(row["side"]) is not int
                or row["side"] not in (0, 1)):
            raise ValueError("Invalid matchup, seed or player side")
        key = (row["matchup"], row["seed"], row["side"])
        if key in seen:
            raise ValueError("Duplicate paired game")
        seen.add(key)
        if row["side"] not in (0, 1):
            raise ValueError("Invalid player side")
        sides[row["matchup"]][row["side"]] += 1
        groups[str(row["matchup"])].append(
            _result(row["candidate"]) - _result(row["baseline"])
        )
    if not groups:
        raise ValueError("No paired games")

    # Bonferroni-adjusted simultaneous 95% intervals across matchups.
    z_matchup = NormalDist().inv_cdf(1 - 0.05 / (2 * len(groups)))

    def stats(values, z=1.96):
        n = len(values)
        mean = sum(values) / n
        variance = sum((v - mean) ** 2 for v in values) / (n - 1) if n > 1 else 0
        margin = z * sqrt(variance / n)
        return dict(pairs=n, delta=round(mean, 6),
                    ci_low=round(mean - margin, 6),
                    ci_high=round(mean + margin, 6),
                    improved=sum(v > 0 for v in values),
                    regressed=sum(v < 0 for v in values),
                    tied=sum(v == 0 for v in values))

    by_matchup = {k: stats(v, z_matchup) for k, v in sorted(groups.items())}
    global_stats = stats([v for group in groups.values() for v in group])
    balanced = all(len(v) >= min_pairs for v in groups.values())
    side_balanced = all(min(counts) >= min_pairs // 2 and
                        abs(counts[0] - counts[1]) <= 1
                        for counts in sides.values())
    # Conservative promotion: reject if a plausible regression exceeds tolerance.
    regressions = [k for k, s in by_matchup.items()
                   if s["ci_low"] < -max_regression]
    # Strict lower confidence bound: do not promote merely on point estimates.
    accepted = (balanced and side_balanced and global_stats["ci_low"] >= min_gain
                and not regressions)
    return dict(accepted=accepted, sufficient_samples=balanced,
                balanced_sides=side_balanced,
                overall=global_stats, matchups=by_matchup,
                regression_risks=regressions,
                thresholds=dict(min_pairs=min_pairs,
                                min_gain=min_gain,
                                max_regression=max_regression))

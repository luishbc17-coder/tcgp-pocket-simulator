"""Independent replication harness for frozen experiment 148.

Reuse both exact policy implementations; change only evaluation panel and seed
range. Never promote either policy in this script.
"""
from itertools import combinations
from pathlib import Path
from time import perf_counter
from math import comb
import hashlib
import json
import sys
from tools.point_mobility148 import policy, outcome_delta

SEED_BASE = 149000000
PREVIOUS_COHORT = [
    "c8ea1bcff4eda63b70906c350e1a936e01b1f81bd765ed9bc6e4343c2aed880d",
    "a086e4d7301cd736e10d052444dcfdb852caee4b3861371879e4a2ebcd8c3929",
    "8b6429c2bf03db5132ab1e1a7b3c026a81e22cc76a1820545862a6b59852d95f",
    "1f359b33ba8d8edbb7c4638b881a8f76034b4827262363173bdf7f46b42efaa5",
    "dbf3ad9fb817aca6d2f598a36f9d4dd9bca3b502d8ab88dbda8bf777ec7da280",
    "cbe297ded0e5d3b0933ba73b4efd9f2c3e215f018c5ca8b79f793505b56a47f4",
    "9005775c4d2c43985f6caec65ecdc2110da6374daa03b66f41772d974becde48",
    "ee10bfbb885eda36cce5cb6882c869c2f97aedd79aa2afc00b96f74cbd44d707"
]


def replication_panel(keys, expected_previous=None):
    """Reserve ranked signatures 72:80; never use training signatures 0:64.

    If fewer than eight new signatures exist, require at least one new deck
    in each matchup, supplementing from the prior holdout. If none exist,
    use a separate-seed replication only and label it explicitly.
    """
    ordered = sorted(set(keys), key=lambda s: hashlib.sha256(s.encode()).digest())
    if len(ordered) < 72:
        raise ValueError("Prior holdout cannot be reconstructed")
    previous = ordered[64:72]
    if expected_previous is not None and previous != list(expected_previous):
        raise ValueError("Previous cohort changed; replication invalid")
    fresh = ordered[72:80]
    cohort = fresh + previous[:8-len(fresh)]
    new_set = set(fresh)
    pairings = [(a, b) for a, b in combinations(cohort, 2)
                if not fresh or a in new_set or b in new_set]
    return cohort, fresh, pairings


def exact_p(gains, losses):
    """Two-sided exact conditional sign/McNemar test over discordant pairs."""
    if min(gains, losses) < 0:
        raise ValueError("Negative counts")
    n = gains + losses
    if not n:
        return 1.0
    return min(1.0, 2 * sum(comb(n, k) for k in range(min(gains, losses)+1)) / (2**n))


def run(path, mode, games=100):
    if type(games) is not int or not 1 <= games <= 200:
        raise ValueError("games must be 1..200 to keep seeds disjoint")
    from batch_runner import MODE_AGENTS, run_technical_batch
    from gameplay_catalog import compile_deck, evolution_line_map
    from tools.prospective68 import eligible_decks, audit_registered_decks
    from tools.preference143 import paired_metrics

    raw = Path(path).read_bytes()
    catalog = json.loads(raw)
    registered = eligible_decks()
    pool = {}
    for name, info in audit_registered_decks(catalog, 12, diverse=True)["decks"].items():
        if info["eligible"]:
            pool.setdefault(info["signature"], registered[name])
    cohort, fresh, pairings = replication_panel(pool, expected_previous=PREVIOUS_COHORT)
    print("PANEL149", json.dumps({"eligible": len(pool), "new_signatures": len(fresh),
        "matchups": len(pairings), "fully_new": len(fresh) == len(cohort)}), flush=True)
    reference = MODE_AGENTS[mode]
    arms = [policy(reference, False), policy(reference, True)]
    lines = evolution_line_map(catalog)

    def play(a, b, seed, agent):
        left, ea = compile_deck(a["cards"], catalog)
        right, eb = compile_deck(b["cards"], catalog)
        if ea or eb:
            raise ValueError("Invalid lists")
        data = {}
        start = perf_counter()
        result = run_technical_batch(left, right, energy_left=tuple(a["energy_types"]),
            energy_right=tuple(b["energy_types"]), left_payload=a, right_payload=b,
            games=games, seed=seed, line_map=lines, keep_replay=False, collect_details=False,
            agent_modes=(mode, mode), agent_factories=(agent, reference),
            policy_ids=(agent.__name__, mode),
            experience_sink=lambda s, i, o, r: data.update({s:(o,r)}))
        if result["failed"] or result["completed"] != games or set(data) != set(range(seed, seed+games)):
            raise RuntimeError(result["errors"][:2])
        return data, perf_counter()-start

    rows = []
    for i, (x, y) in enumerate(pairings):
        for side in range(2):
            a,b = (pool[x],pool[y]) if side == 0 else (pool[y],pool[x])
            seed = SEED_BASE + i*1000 + side*200
            order = arms if (i+side)%2 == 0 else arms[::-1]
            data = {agent:play(a,b,seed,agent) for agent in order}
            base,t0 = data[arms[0]]
            trial,t1 = data[arms[1]]
            stats = outcome_delta(base,trial)
            rows.append(dict(left=a["slug"],right=b["slug"], seed=seed,
                baseline_wins=sum(o=="left" for o,_ in base.values()),
                trial_wins=sum(o=="left" for o,_ in trial.values()),
                seconds=[t0,t1], **stats,
                changed=[dict(seed=s,outcome=o,record=r,baseline=base[s])
                         for s,(o,r) in trial.items() if r["events"]]))
        print("MATCH149", i, [row["delta"] for row in rows[-2:]], flush=True)
        Path("point_mobility149.partial.json").write_text(json.dumps(
            dict(complete=False, completed_matchups=i+1, planned_matchups=len(pairings), rows=rows)))
    n = len(rows)*games
    summary = dict(mode=mode, games_per_arm=n, cohort=cohort,
        catalog_sha256=hashlib.sha256(raw).hexdigest(), promoted=False,
        source_run_148=52306861158, seed_base=SEED_BASE, new_signatures=len(fresh),
        fully_new_decks=len(fresh)==len(cohort), new_matchups=bool(fresh),
        matchups=len(pairings), previous_cohort=PREVIOUS_COHORT,
        gains=sum(len(r["gains"]) for r in rows), losses=sum(len(r["losses"]) for r in rows),
        baseline_wins=sum(r["baseline_wins"] for r in rows),
        trial_wins=sum(r["trial_wins"] for r in rows),
        point_margin_delta=sum(r["point_delta"] for r in rows)/n,
        half_turn_delta=sum(r["turn_delta"] for r in rows)/n,
        changed_games=sum(r["changed_games"] for r in rows),
        interventions=sum(r["interventions"] for r in rows),
        attack_reproved=sum(r["attack_reproved"] for r in rows),
        regressions=sum(rows[i]["delta"]+rows[i+1]["delta"]<0 for i in range(0,len(rows),2)),
        timing_ratio=sum(r["seconds"][1] for r in rows)/sum(r["seconds"][0] for r in rows))
    summary.update(paired_metrics(summary["gains"],summary["losses"],n))
    summary["exact_p_two_sided"] = exact_p(summary["gains"], summary["losses"])
    summary["replication_positive"] = summary["delta_pp"] > 0
    print("RESULT149",json.dumps(summary),flush=True)
    Path("point_mobility149.json").write_text(json.dumps(dict(complete=True, summary=summary, rows=rows)))


if __name__ == "__main__":
    run(*sys.argv[1:])

"""Paired full-game baseline versus opt-in mobility agent on registered decks.

Same deck, opponent, seed and seating in both arms; held-out seeds remain
separate. Technical engine results only, not certified metagame win rates.
"""
import json
from pathlib import Path
from batch_runner import run_technical_batch
from gameplay_catalog import compile_deck
from battle_engine import RuleAgent
from experimental_mobility_agent import ExperimentalMobilityAgent
from tools.registered_deck_compilation import audit_registered_decks
from tools.registered_deck_cohorts import eligible_decks


from time import perf_counter
from functools import partial
from statistics import stdev
from experimental_mobility_policy import mobility_candidates
from legal_mobility_actions import apply_direct_mobility, enumerate_direct_mobility
from tactical_mobility_experiment import score_candidate


def select_action(options, risk, energy):
    def value(c):
        return (score_candidate(c) - risk * c.knockout_risk
                - energy * c.energy_cost)
    return max(options, key=lambda c: (value(c), c.action_id == "stay"))


def guard_choice(options, choice, mode, projected):
    stay = next(c for c in options if c.action_id == "stay")
    if choice == stay:
        return stay
    if mode in ("preserve", "combined") and stay.offensive_readiness > 0:
        return stay
    if mode in ("project", "combined") and projected["stay"] >= projected[choice.action_id]:
        return stay
    return choice


def preview_attachment(battle, actions, options):
    """Estimate attack utility after one available attachment, without playing it."""
    from copy import copy
    from experimental_mobility_policy import _attack_readiness
    p = battle.players[battle.current]
    values = {c.action_id: c.offensive_readiness for c in options}
    if p.energy_used or p.selected_energy is None or (battle.turn == 0 and battle.current == battle.first):
        return values
    enemy = battle.players[1 - battle.current].active
    for a in actions:
        original = p.active if a.kind == "stay" else p.bench[a.bench_index]
        mon = copy(original)
        mon.energy = [*original.energy, p.selected_energy]
        board = [mon] + [other for other in p.all_in_play() if other is not original]
        values[a.action_id] = max(values[a.action_id], _attack_readiness(battle, mon, enemy, board))
    return values


class Probe(RuleAgent):
    def __init__(self, lines, *, risk, energy, mode=None):
        super().__init__(lines)
        self.mode = mode
        self.weights = risk, energy
        self.training_records = []

    def play_turn(self, battle, *, already_started=False):
        if not already_started:
            battle.begin_turn()
        if battle.finished:
            return
        actions = enumerate_direct_mobility(battle)
        if len(actions) > 1:
            options = mobility_candidates(battle)
            choice = select_action(options, *self.weights)
            proposed = choice.action_id
            projected = {}
            if self.mode and proposed != "stay":
                if self.mode in ("project", "combined"):
                    projected = preview_attachment(battle, actions, options)
                choice = guard_choice(options, choice, self.mode, projected)
            action = next(a for a in actions if a.action_id == choice.action_id)
            self.training_records.append(dict(proposed=proposed, projected=projected, choice=choice.action_id, cost=action.energy_cost,
                                              options=[vars(c) for c in options]))
            apply_direct_mobility(battle, action)
        return super().play_turn(battle, already_started=True)


def paired(base, trial, games, seed):
    expected = set(range(seed, seed + games))
    if set(base) != expected or set(trial) != expected:
        raise ValueError("Missing paired results")
    gains, losses = [], []
    for s in sorted(expected):
        before, after = base[s][0], trial[s][0]
        if (before == "left") != (after == "left"):
            (gains if after == "left" else losses).append(s)
    delta = (len(gains) - len(losses)) / games
    values = [1] * len(gains) + [-1] * len(losses)
    values += [0] * (games - len(values))
    ci = None
    if len(gains) + len(losses) >= 10 and len(set(values)) > 1:
        width = 1.96 * stdev(values) / games**0.5
        ci = [max(-1, delta-width), min(1, delta+width)]
    return dict(guarded_games=sum(any(d.get("proposed") != d.get("choice") for d in notes if isinstance(d, dict)) for _, notes in trial.values()),
                gains=gains, losses=losses, delta=delta, approximate_ci95=ci,
                lost_examples=[dict(seed=s, outcome=trial[s][0], decisions=trial[s][1])
                               for s in losses[:3]])


def benchmark(left, right, common):
    records, times, results = {}, {}, {}
    games = common["games"]
    variants = {"baseline": RuleAgent, "experimental": ExperimentalMobilityAgent}
    variants["energy"] = partial(Probe, risk=0, energy=.15)
    for mode in ("preserve", "project", "combined"):
        variants[mode] = partial(Probe, risk=0, energy=.15, mode=mode)
    for name, factory in variants.items():
        samples = records[name] = {}
        start = perf_counter()
        results[name] = run_technical_batch(
            left, right, **common, agent_factories=(factory, RuleAgent),
            policy_ids=(name, "baseline"),
            experience_sink=lambda s, i, outcome, notes: samples.update({s: (outcome, notes)}))
        times[name] = (perf_counter() - start) * 1000 / games
    comparisons = {}
    for name, result in results.items():
        if result["failed"] or result["completed"] != games:
            raise RuntimeError((name, result["errors"][:2]))
        stats = paired(records["baseline"], records[name], games, common["seed"])
        stats.update(ms_per_game=times[name], win_rate=result["outcomes"]["left"]/games)
        comparisons[name] = stats
    return results["baseline"], results["experimental"], comparisons


def summarize(rows):
    valid = [r for r in rows if r["status"] == "completed_policy_comparison"]
    summary = {}
    if not valid:
        return summary
    for name in valid[0]["reserved"]["variants"]:
        for cohort in ("development", "reserved"):
            data = [r[cohort]["variants"][name] for r in valid]
            summary.setdefault(name, {})[cohort] = dict(
                matchups=len(data), regressions=sum(x["delta"] < 0 for x in data),
                guarded=sum(x["guarded_games"] for x in data),
                gained=sum(len(x["gains"]) for x in data),
                lost=sum(len(x["losses"]) for x in data),
                **{k: round(sum(x[k] for x in data)/len(data), 6)
                   for k in ("win_rate", "delta", "ms_per_game")})
    return summary


def run_policy_comparison(gameplay, limit=3, games=16, diverse=False):
    if type(games) is not int or not 1 <= games <= 1000:
        raise ValueError("games must be 1..1000")
    audit = audit_registered_decks(gameplay, limit, diverse=diverse)
    decks = eligible_decks()
    rows = []
    for matchup in audit["matchups"]:
        row = {"left": matchup["left"], "right": matchup["right"],
               "status": matchup["status"]}
        if row["status"] != "eligible_for_technical_simulation":
            rows.append(row)
            continue
        a = decks[row["left"]]
        b = decks[row["right"]]
        left, err_a = compile_deck(a["cards"], gameplay)
        right, err_b = compile_deck(b["cards"], gameplay)
        if err_a or err_b:
            raise AssertionError("Compilation changed after audit")
        for cohort, seed_key in (("development", "seed_development"),
                                 ("reserved", "seed_reserved")):
            common = dict(energy_left=tuple(a["energy_types"]),
                          energy_right=tuple(b["energy_types"]),
                          left_payload=a, right_payload=b,
                          games=games, seed=matchup[seed_key] + (5900000 if cohort == 'reserved' else 0),
                          keep_replay=False, collect_details=False)
            baseline, experimental, variants = benchmark(left, right, common)
            valid = all(x["completed"] == games and x["failed"] == 0
                        for x in (baseline, experimental))
            row[cohort] = {"variants": variants, "seed": common["seed"],
                "baseline": baseline["outcomes"],
                "experimental": experimental["outcomes"],
                "completed_per_arm": [baseline["completed"], experimental["completed"]],
                "win_rate_delta_left": (
                    (experimental["outcomes"]["left"] - baseline["outcomes"]["left"]) / games
                    if valid else None),
                "valid": valid,
                "mobility_counts": experimental.get("pilot_counts", {}).get("left", {}),
                "mobility_examples": experimental.get("pilot_examples", {}).get("left", []),
            }
        row["status"] = ("completed_policy_comparison"
                         if row["development"]["valid"] and row["reserved"]["valid"]
                         else "incomplete_policy_comparison")
        rows.append(row)
    return {"kind": "registered_deck_full_game_policy_comparison",
            "matchups": rows, "lot_summary": summarize(rows), "games_per_arm_per_cohort": games,
            "experimental_ai_evaluated": True,
            "competitive_gain_proven": False, "promote_to_default_ai": False,
            "limitations": ["technical partial engine",
                            "policy intervention only at start of turn",
                            "same decks on reserved seeds, exploratory comparisons only",
                            "no promotion without repeatable held-out gains"]}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("gameplay_snapshot")
    parser.add_argument("--limit", type=int, default=3)
    parser.add_argument("--games", type=int, default=16)
    parser.add_argument("--diverse", action="store_true")
    args = parser.parse_args()
    gameplay = json.loads(Path(args.gameplay_snapshot).read_text(encoding="utf-8"))
    result = run_policy_comparison(gameplay, args.limit, args.games, diverse=args.diverse)
    out = Path("reports/registered_deck_policy_comparison.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("LOT59", json.dumps(result["lot_summary"]))
    for m in result["matchups"]:
        if "reserved" in m:
            print("PAIR59", m["left"], m["right"], {k: len(v["gains"])-len(v["losses"])
                  for k,v in m["reserved"]["variants"].items()})
    print(json.dumps({"completed": sum(m["status"] == "completed_policy_comparison"
                                       for m in result["matchups"]),
                      "planned": len(result["matchups"]),
                      "matchup_deltas": [{
                          "left": m["left"], "right": m["right"],
                          "development": m.get("development", {}).get("win_rate_delta_left"),
                          "reserved": m.get("reserved", {}).get("win_rate_delta_left"),
                          "status": m["status"],
                          "development_mobility": m.get("development", {}).get("mobility_counts"),
                          "reserved_mobility": m.get("reserved", {}).get("mobility_counts")}
                          for m in result["matchups"]],
                      "promote_to_default_ai": False}))

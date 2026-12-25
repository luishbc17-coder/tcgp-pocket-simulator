"""Summarize failure cases without selecting weights from reserved outcomes."""
from collections import Counter


def diagnose_sweep(sweep):
    output = []
    for group in sweep:
        rows = group["rows"]
        losses = [r for r in rows if r["baseline_winner"] == r["actor"]
                  and r["candidate_winner"] != r["actor"]]
        gains = [r for r in rows if r["baseline_winner"] != r["actor"]
                 and r["candidate_winner"] == r["actor"]]
        scenarios = sorted({r["scenario"] for r in losses + gains})
        scenario_net = {name: sum(r["scenario"] == name for r in gains)
                        - sum(r["scenario"] == name for r in losses)
                        for name in scenarios}
        output.append({
            "retreat_margin": group["retreat_margin"],
            "paired_games": len(rows),
            "losses": len(losses), "gains": len(gains),
            "loss_seeds": [r["seed"] for r in losses],
            "gain_seeds": [r["seed"] for r in gains],
            "loss_scenarios": dict(Counter(r["scenario"] for r in losses)),
            "loss_retreat_counts": [r["mobility_retreats"] for r in losses],
            "losses_with_retreat": sum(bool(r["mobility_retreats"]) for r in losses),
            "losses_without_retreat": sum(not bool(r["mobility_retreats"]) for r in losses),
            "gain_scenarios": dict(Counter(r["scenario"] for r in gains)),
            "net_wins_delta": len(gains) - len(losses),
            "scenario_net_wins_delta": scenario_net,
            "retreat_association_only": True,
            "loss_decision_traces": [
                {"seed": r["seed"], "decisions": r["mobility_trace"]}
                for r in losses],
        })
    return {"cohort": "synthetic_diagnostic", "diagnostic_only": True,
            "no_holdout_selection": True, "groups": output}

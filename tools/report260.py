"""Report paired left-side outcomes. Run in the directory of the 20 eval files."""
import json
from pathlib import Path

import numpy as np


MODES = ("strategic", "prior215", "intermediate1", "intermediate2", "final")
POINTS = {"L": 1.0, "R": 0.0, "D": 0.5}
FIRST = 400_000_000
REPLICATES = 10_000


def read_worker(path, worker, signature):
    data = json.loads(path.read_text())
    if (not isinstance(data, dict) or type(data.get("worker")) is not int
            or data["worker"] != worker or not isinstance(data.get("signature"), str)
            or not data["signature"].strip()
            or (signature is not None and data["signature"] != signature)):
        raise ValueError(f"{path}: worker or signature mismatch")
    rows = data.get("rows")
    if not isinstance(rows, list) or len(rows) != 5000:
        raise ValueError(f"{path}: expected 5000 rows")
    seen = set()
    scores = np.empty((5000, len(MODES)))
    for row in rows:
        if not isinstance(row, list) or len(row) != 3:
            raise ValueError(f"{path}: invalid row")
        group, seed, outcomes = row
        if (type(group) is not int or type(seed) is not int
                or not 0 <= group - worker * 25 < 25
                or (seed - FIRST) // 200 != group or seed in seen):
            raise ValueError(f"{path}: duplicate or misplaced seed {seed}")
        if (not isinstance(outcomes, str) or len(outcomes) != len(MODES)
                or any(x not in POINTS for x in outcomes)):
            raise ValueError(f"{path}: invalid outcomes at seed {seed}")
        seen.add(seed)
        scores[seed - FIRST - worker * 5000] = [POINTS[x] for x in outcomes]
    return data["signature"], scores.reshape(25, 200, len(MODES))


def bootstrap(groups, rng):
    """Resample whole groups within a panel, keeping all paired comparisons together."""
    samples = np.empty((REPLICATES, groups.shape[1]))
    for start in range(0, REPLICATES, 500):
        batch = samples[start:start + 500]
        indices = rng.integers(len(groups), size=(len(batch), len(groups)))
        batch[:] = groups[indices].mean(axis=1)
    return samples


def summarize(scores, samples):
    wins = (scores == 1).sum(axis=(0, 1)).tolist()
    draws = (scores == .5).sum(axis=(0, 1)).tolist()
    comparisons = {}
    for col, name in enumerate(MODES[:-1]):
        delta = scores[:, :, -1] - scores[:, :, col]
        margins = delta.mean(axis=1) * 100
        worst = int(margins.argmin())
        comparisons[name] = dict(
            win_delta=wins[-1] - wins[col], draw_delta=draws[-1] - draws[col],
            score_delta_pp=float(margins.mean()),
            cluster_interval_pp=np.percentile(samples[:, col], [2.5, 97.5]).tolist(),
            improved=int((delta > 0).sum()), regressed=int((delta < 0).sum()),
            groups_improved=int((margins > 0).sum()), groups_regressed=int((margins < 0).sum()),
            worst_delta_pp=float(margins[worst]), worst_group_offset=worst)
    return dict(n=len(scores) * 200, wins=wins, draws=draws,
                score_pct=(100 * scores.mean(axis=(0, 1))).tolist(), final_vs=comparisons)


def report(directory="."):
    root = Path(directory)
    signature = None
    workers = []
    for worker in range(20):
        signature, scores = read_worker(root / f"eval-{worker}.json", worker, signature)
        workers.append(scores)
    panels = np.concatenate(workers).reshape(5, 100, 200, len(MODES))
    rng = np.random.default_rng(260)
    results = {}
    pooled = np.zeros((REPLICATES, len(MODES) - 1))
    for index, scores in enumerate(panels):
        margins = (scores[:, :, -1:] - scores[:, :, :-1]).mean(axis=1) * 100
        samples = bootstrap(margins, rng)
        pooled += samples / len(panels)
        results[f"panel{index}"] = summarize(scores, samples)
    metrics = dict(signature=signature, modes=list(MODES), results=results,
                   bootstrap=dict(unit="group", stratified_by="panel", replicates=REPLICATES,
                                  seed=260, confidence=.95, method="percentile"),
                   overall=summarize(panels.reshape(500, 200, len(MODES)), pooled))
    # Two rotating slots per group. Compare each checkpoint on its own paired seeds.
    curve={}
    blocks=panels.reshape(500,200,len(MODES))
    for k,games in enumerate((500000,1000000,2000000,3000000,3800000)):
        sample=np.concatenate([blocks[k::5,:,[0,1,2,4]],blocks[(k-2)%5::5,:,[0,1,3,4]]])
        curve[str(games)]=dict(n=sample.shape[0]*200,
            vs_prior_pp=float(100*(sample[:,:,2]-sample[:,:,1]).mean()),
            final_vs_prior_pp=float(100*(sample[:,:,3]-sample[:,:,1]).mean()))
    metrics["paired_curve"]=curve
    (root / "metrics260.json").write_text(json.dumps(metrics, indent=2, allow_nan=False) + "\n")
    return metrics


if __name__ == "__main__":
    print("RESULT260", json.dumps(report()["overall"]))

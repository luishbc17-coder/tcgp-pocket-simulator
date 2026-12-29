"""Partially pooled ridge regression for one selector decision kind at a time."""
import numpy as np

STYLES = ("attack", "setup", "defense", "control", "finish")
WIDTH = 36
RIDGE = 40.0  # Same feature scales and pooled penalty as selector245.
MIN_ROWS = 5


def fit(rows):
    """Map each strategy to JSON-ready dot-product weights for outcome deltas."""
    if not rows:
        return {style: [0.0] * WIDTH for style in STYLES}
    features, outcomes, labels = zip(*rows, strict=True)
    x = np.asarray(features, dtype=float)
    y = np.asarray(outcomes, dtype=float)
    if (x.shape != (len(rows), WIDTH) or not np.isfinite(x).all()
            or y.shape != (len(rows),) or not np.isin(y, (-1, -.5, 0, .5, 1)).all()
            or any(label not in STYLES for label in labels)):
        raise ValueError("Invalid selector training samples")

    penalty = RIDGE * np.eye(WIDTH)
    pooled = np.linalg.solve(x.T @ x + penalty, x.T @ y)
    residual = y - x @ pooled
    labels = np.asarray(labels)
    weights = {}
    for style in STYLES:
        mask = labels == style
        w = pooled
        if mask.sum() >= MIN_ROWS:
            # Penalize deviation from the pooled fit, leaving unseen directions intact.
            local = x[mask]
            w = pooled + np.linalg.solve(local.T @ local + penalty, local.T @ residual[mask])
        weights[style] = w.tolist()
    return weights

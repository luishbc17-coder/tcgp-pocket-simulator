"""Ridge corrections fitted on training outcomes only, leaving 250 unchanged."""
import numpy as np
from tools.learn250 import fit as grouped, WIDTH, RIDGE

def features(deck, reply, x):
    # Compare targeting the active and immediate damage of both plans.
    return deck + [d*(x[22]-x[8]) for d in deck] + [d*(x[29]-x[15]) for d in deck] + reply

def fit(rows):
    base = grouped([(x[:WIDTH], y, label) for x,y,label in rows])
    z = np.asarray([x[WIDTH:] for x,_,_ in rows],float)
    if z.shape != (len(rows),29) or not np.isfinite(z).all():
        raise ValueError("Invalid context")
    residual = np.array([y-np.dot(x[:WIDTH],base[label]) for x,y,label in rows])
    for mode,cols in (("profile",slice(0,24)), ("risk",slice(24,None)), ("all",slice(None))):
        m = z[:,cols]
        w = np.zeros(29)
        w[cols] = np.linalg.solve(m.T@m+RIDGE*np.eye(m.shape[1]),m.T@residual)
        base[mode] = w.tolist()
    return base

def choose(weights, mode, kind, label, x, z):
    score = float(np.dot(x, weights[label]))
    if mode in ("attach","retreat"):
        mode = "all" if kind == mode else "prior"
    if mode != "prior":
        score += float(np.dot(z,weights[mode]))
    return score > .025

"""Generic paired candidate ranking with an untouched confirmation panel."""
from math import sqrt
from statistics import mean, stdev

MODES = ("strategic", "neural_195_direct")
SCORE = {"left": 1., "draw": .5, "right": 0.}
OPENING = ("opening_only_one_basic", "bench_by_turn_2",
           "attack_by_turn_2", "damage_by_turn_2", "attack_by_turn_3")
WORKERS = 20
SCREEN_GAMES = 16
CONFIRM_GAMES = 32
OPENING_TRIALS = 64
START = 585_000_000
MAX_CANDIDATES = 4
RUNNER_BLOB = "8b08b89acd81519f2f7ab600fb12bb685b91c873"

def git_blob(data):
    from hashlib import sha1
    return sha1(f"blob {len(data)}\0".encode()+data).hexdigest()

def interval(values):
    """Descriptive normal CI, not corrected for candidate selection."""
    values = list(values)
    if not values:
        raise ValueError("Empty sample")
    m = mean(values)
    radius = 1.96 * stdev(values) / sqrt(len(values)) if len(values) > 1 else 0.
    return dict(n=len(values), mean=m, ci95=[m-radius, m+radius])

def schedule(worker, stage):
    if not 0 <= worker < WORKERS or stage not in ("screen", "confirm"):
        raise ValueError("Invalid schedule")
    # Globally disjoint opponent partitions, not merely new seed ranges.
    base, count, games, off = (0, 3, SCREEN_GAMES, 0) if stage == "screen" else (10, 4, CONFIRM_GAMES, 100_000)
    return [(mode, base + (worker + i*3) % 10,
             START + worker*1_000_000 + off + j*20_000 + i*1000, games)
            for j, mode in enumerate(MODES) for i in range(count)]

def key(mode, rival, seed, games):
    return f"{mode}:{rival}:{seed}:{games}"

def compare(base, variant):
    if not base or set(base) != set(variant):
        raise ValueError("Unequal paired cells")
    groups, by_mode = {}, {m: [] for m in MODES}
    for cell, old in base.items():
        new = variant[cell]
        mode, _, _, n = cell.split(":")
        if len(old) != int(n) or len(new) != len(old) or any(x not in SCORE for x in old+new):
            raise ValueError("Incomplete outcomes")
        delta = [SCORE[b]-SCORE[a] for a,b in zip(old,new)]
        groups[cell] = dict(base_score=mean(SCORE[x] for x in old),
                            candidate_score=mean(SCORE[x] for x in new),
                            base_win=old.count("left")/len(old),
                            candidate_win=new.count("left")/len(new),
                            delta=mean(delta))
        by_mode[mode].extend(delta)
    out = interval([x for vals in by_mode.values() for x in vals])
    out.update(by_mode={m: interval(v) for m,v in by_mode.items()},
               groups=groups,
               base_win=mean(v["base_win"] for v in groups.values()),
               candidate_win=mean(v["candidate_win"] for v in groups.values()),
               base_score=mean(v["base_score"] for v in groups.values()),
               candidate_score=mean(v["candidate_score"] for v in groups.values()),
               worst_delta=min(v["delta"] for v in groups.values()),
               minimum_candidate_score=min(v["candidate_score"] for v in groups.values()))
    return out

def select(screen, margin=3):
    if not 1 <= len(screen) <= MAX_CANDIDATES:
        raise ValueError("Invalid candidate count")
    base = screen[0]
    summary = [compare(base, v) for v in screen]
    wins = [sum(v.count("left") for k,v in x.items() if k.startswith("strategic:")) for x in screen]
    old = max(range(len(wins)), key=lambda i: (wins[i], -i))
    if wins[old] < wins[0] + margin:
        old = 0
    # A conservative challenger, chosen without reading the confirmation panel.
    candidates = [i for i,q in enumerate(summary) if i and q["ci95"][0] > 0
                  and all(v["mean"] > 0 for v in q["by_mode"].values())
                  and q["worst_delta"] >= -.25]
    robust = max(candidates, key=lambda i: (summary[i]["ci95"][0], summary[i]["worst_delta"], -i), default=0)
    return dict(old=old, robust=robust, wins=wins, screen=summary)

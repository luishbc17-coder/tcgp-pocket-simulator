"""Deterministic 200-game blocks for training and held-out evaluation."""

from random import Random


def _order(size, seed):
    order = list(range(size))
    Random(seed).shuffle(order)
    return order


def schedule(worker):
    """Yield (deck, opponent, first_seed) for one training worker.

    Workers 0–149, 150–189 and 190–224 use independent rotations for
    self-play, exploration and hard matchups. The caller maps deck indices
    to the desired roster and selects the play policy for each cohort.
    """
    if not 0 <= worker < 225:
        raise ValueError("training worker must be in 0..224")
    start = 0 if worker < 150 else 150 if worker < 190 else 190
    local = worker - start
    decks = _order(96, 260 + start)
    offsets = _order(95, 1260 + start)
    for k in range(100):
        # One mirror per ten blocks, rotating through all decks.
        chunk, slot = divmod(local * 100 + k, 10)
        if slot == 0:
            i = j = decks[chunk % 96]
        else:
            # Each nonzero offset pairs every deck with a different
            # opponent once. All 96*95 directed pairs precede any repeat.
            round_id, pos = divmod(chunk * 9 + slot - 1, 96)
            i = decks[pos]
            j = decks[(pos + 1 + offsets[round_id % 95]) % 96]
        yield i, j, 350_000_000 + (worker * 100 + k) * 200


def eval_schedule(worker):
    """Yield (group, deck, opponent, first_seed) within a six-deck panel.

    Matchups repeat with fresh seeds. Group intervals are exploratory.
    """
    if not 0 <= worker < 20:
        raise ValueError("evaluation worker must be in 0..19")
    panel, part = divmod(worker, 4)
    decks = range(panel * 6, panel * 6 + 6)
    pairs = [(i, j) for i in decks for j in decks if i != j] * 3
    pairs.extend((i, i) for i in decks)
    rng = Random(2260 + panel)
    pairs.extend((i, i) for i in rng.sample(decks, 4))
    rng.shuffle(pairs)
    for k in range(25):
        group = worker * 25 + k
        i, j = pairs[part * 25 + k]
        yield group, i, j, 400_000_000 + group * 200

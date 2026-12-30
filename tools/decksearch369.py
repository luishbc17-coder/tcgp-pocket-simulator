"""Experimental bounded recombination from registered deck lists."""
from collections import Counter
from itertools import combinations

def candidates(parent, donors, legal, limit=64):
    """Use donor differences only; validate complete decks, not intermediate states."""
    base=Counter(parent)
    seen={tuple(sorted(base.items()))}
    result=[]
    for donor in donors:
        target=Counter(donor)
        remove=sorted((base-target).elements())
        add=sorted((target-base).elements())
        for k in range(1,min(3,len(remove),len(add))+1):
            for outgoing in sorted(set(combinations(remove,k))):
                for incoming in sorted(set(combinations(add,k))):
                    trial=base-Counter(outgoing)+Counter(incoming)
                    key=tuple(sorted(trial.items()))
                    if key in seen:
                        continue
                    seen.add(key)
                    if not legal(dict(trial)):
                        continue
                    result.append(dict(changes=list(zip(outgoing,incoming)),counts=dict(trial),order=sorted(trial.elements())))
                    if len(result)>=limit:
                        return result
    return result

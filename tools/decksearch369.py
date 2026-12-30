"""Experimental bounded recombination from registered compositions."""
from collections import Counter
from itertools import combinations

def candidates(parent, donors, legal, limit=64, depths=(1,2,3), max_examined=12000):
    """Use donor differences only; validate complete candidates atomically."""
    if not 1<=limit or not 1<=max_examined or any(k not in (1,2,3) for k in depths):
        raise ValueError("Invalid search budget")
    base=Counter(parent)
    seen={tuple(sorted(base.items()))}
    result=[];examined=0
    for donor in donors:
        target=Counter(donor)
        remove=sorted((base-target).elements())
        add=sorted((target-base).elements())
        for k in depths:
            if k>min(len(remove),len(add)):continue
            for outgoing in sorted(set(combinations(remove,k))):
                for incoming in sorted(set(combinations(add,k))):
                    examined+=1
                    if examined>max_examined:return result
                    trial=base-Counter(outgoing)+Counter(incoming)
                    key=tuple(sorted(trial.items()))
                    if key in seen:continue
                    seen.add(key)
                    if not legal(dict(trial)):continue
                    changes=list(zip(outgoing,incoming))
                    order=sorted(base.elements())
                    for a,b in changes:order[order.index(a)]=b
                    result.append(dict(changes=changes,counts=dict(trial),order=order))
                    if len(result)>=limit:return result
    return result

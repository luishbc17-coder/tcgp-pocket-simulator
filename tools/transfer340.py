"""Test the frozen, already validated decision overlay on a stronger reference."""
from tools.repeat320 import simulate


def paired(prior,opponent,decks,zones,lines,seed,offset,battle,snapshot):
    args=(prior,opponent,decks,zones,lines,seed,offset,battle,snapshot)
    old,ro,qo,eo,no=simulate(*args,"reference")
    new,rn,qn,en,nn=simulate(*args,"repeat")
    if ro!=rn[:1] or no!=0 or nn!=len(rn):raise ValueError("Exact first decision prefix mismatch")
    if not ro and (old!=new or eo!=en):raise ValueError("No-change policy diverged")
    row=dict(seed=seed,old=old,new=new,actions=[r["context"]["heuristic"] for r in rn],
        turns=[r["context"]["turn"] for r in rn],end=[eo,en],
        action=rn[0]["context"]["heuristic"] if rn else None,quality=[qo[0],qn[0]] if rn else None)
    if rn:row.update(ready=rn[0]["context"]["goal"]["ready"],candy=rn[0]["context"]["goal"]["candy"])
    return row,rn

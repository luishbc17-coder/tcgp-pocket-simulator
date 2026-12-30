"""Execute the frozen shadow selector in the real experimental trajectory.
No engine/rules changes. Same decisions supported by the frozen scheduler.
"""
from time import perf_counter
from tools.expanded414 import Expanded,ObservedFour,EXPANDED_CAP
from tools.rolling399 import Rolling,CONFIRM
from tools.rolling404 import ordinary,MATCHED
from tools.ismcts355 import ROOT,run_game
from tools.guarded379 import guard
from tools.analysis429 import switch
from ismcts_trial import ROLLOUTS_PER_ACTION

# Discovery is shared. The hybrid pays for both 144-world arms after discovery.
# The full-budget ordinary control uses 288 selection worlds plus discovery.
EXTRA_WORLDS=tuple(range(7000,7000+MATCHED))
HYBRID_PER_ACTION=ROLLOUTS_PER_ACTION+MATCHED

class RuntimeExpanded(Expanded):
    """Frozen expanded comparator, with read-only audit and shadow work off."""
    def __init__(self,args):
        super().__init__(args);self.audit=False
    def evaluate(self,rec):return Rolling.evaluate(self,rec)

class Hybrid(Expanded):
    def __init__(self,args):
        super().__init__(args);self.extra_rollouts=0
    def evaluate(self,rec):
        planned=super().evaluate(rec);a=self.anchors[-1];m=a['equal_control'];n=len(a['legal'])
        use_plain=switch(a);root=m['root'] if use_plain else a['root']
        # Frozen selector uses only paired selection outcomes, never confirmation.
        # A plain continuation deliberately has no searchable suffix, but keeps
        # the trace and root bookkeeping for exact replay and carry auditing.
        a.update(live_root=root,live_method='ordinary' if use_plain else 'planned')
        if use_plain:
            d=self.delegate;d.root_index=root;d.visited=[(ROOT,root)];d.expanded=True
        # Independent comparison with an ordinary search of the SAME total
        # per-root compute (no use by the live selector).
        prefix=list(self.prefix)
        vals=[v+[ordinary(self.args,prefix,rec,i,w)['outcome'] for w in EXTRA_WORLDS]
              for i,v in enumerate(m['selection'])]
        long,bounds=guard(vals,a['flat'])
        confirm=[ordinary(self.args,prefix,rec,long,10000+w) for w in range(CONFIRM)]
        self.extra_rollouts+=n*MATCHED+CONFIRM
        a['full_plain']=dict(root=long,bounds=bounds,selection=vals,confirmation=confirm,simulations=n*MATCHED+CONFIRM)
        return a['legal'][root]

def compare(args):
    t=perf_counter();ctl=Hybrid(args);out=run_game(args,ctl)
    f=RuntimeExpanded(args);frozen=run_game(args,f)
    ref=ObservedFour(args);four=run_game(args,ref)
    return dict(seed=args[5],expanded=out,four=four,frozen=frozen,anchors=ctl.anchors,four_anchors=ref.anchors,
        frozen_anchors=f.anchors,hooks=ctl.hooks,four_hooks=ref.hooks,frozen_hooks=f.hooks,
        simulations=ctl.rollouts,control_rollouts=ctl.control_rollouts,extra_rollouts=ctl.extra_rollouts,
        frozen_rollouts=f.rollouts,four_rollouts=ref.rollouts,seconds=perf_counter()-t)

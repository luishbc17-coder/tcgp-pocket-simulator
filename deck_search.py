"""Bounded progressive search. CPU workers run real audited games, not estimates.
Session cache belongs to one immutable search specification; no hidden training.
"""
from dataclasses import asdict
from concurrent.futures import ThreadPoolExecutor
from action_execution import Worker,resources,canonical
from hashlib import sha256
from time import monotonic

MODES={'Rápido':(16,8,2,24),'Equilibrado':(32,16,3,48),'Completo':(48,48,12,48)}

class SearchPaused(Exception):
    """A bounded search stage completed; retry with same session state."""

class SearchRunner:
    def __init__(self,energy,rivals,line,get,focus,pilot,*,workers=2,state=None,progress=None,seconds=None,paired=False,allow_mirror=False):
        self.allow_mirror=allow_mirror
        self.paired=paired;self.energy=energy;self.rivals=rivals;self.line=line;self.get=get;self.focus=focus;self.pilot=pilot
        self.workers=max(1,min(2,int(workers),resources()['worker_cap']))
        # The pinned private factory lives only in this verified process.
        # Never serialize private model bytes or spawn an uninitialized worker.
        from champion_runtime import uses_champion
        if uses_champion(pilot):
            self.workers=1
        self.state=state if state is not None else {};self.cache=self.state.setdefault('screens',{})
        self.progress=progress;self.pool=[];self.games=0;self.reused=0;self.errors=[];self.started=monotonic();self.seconds=seconds;self.work_done=0
        self.context=dict(rivals=[dict(name=n,deck=[asdict(get(cid)[0]) for cid,q in sorted(c.items()) for _ in range(q)],energy=z) for n,c,z in rivals],line=line,focus=focus,pilot=pilot,paired=paired)
        self.namespace=sha256(canonical([self.context,energy]).encode()).hexdigest()
    def check(self):
        if self.seconds is not None and self.work_done and monotonic()-self.started>=self.seconds:raise SearchPaused('Etapa concluída. Continue a busca com os mesmos parâmetros.')
    def __enter__(self):return self
    def __exit__(self,*exc):
        for w in self.pool:w.close()
    def many(self,cards_list,seed,n,phase):
        from deck_lab import _screen
        keys=[(self.namespace,tuple(sorted(c.items())),seed,n) for c in cards_list];out={}
        pending={}
        for key,c in zip(keys,cards_list):
            if key in self.cache:self.reused+=1;out[key]=self.cache[key]
            elif key not in pending:pending[key]=c
        items=list(pending.items())
        for start in range(0,len(items),self.workers):
            self.check();group=items[start:start+self.workers]
            def run(key,c,w=None):
                if not self.allow_mirror and any(c==r and set(self.energy)==set(z) for _,r,z in self.rivals):return None
                if not self.rivals:return None
                if w is None:return _screen(c,self.energy,self.rivals,self.line,self.get,seed,games_per_rival=n,focus_ids=self.focus,pilot_entry=self.pilot,paired=self.paired,allow_mirror=self.allow_mirror)
                task=dict(deck=[asdict(self.get(cid)[0]) for cid,q in sorted(c.items()) for _ in range(q)],energy=self.energy,seed=seed,games=n)
                return w.task('deck_screen',self.context,task)[0]
            if len(group)>1:
                for i,w in enumerate(self.pool):
                    if w.proc.poll() is not None:w.close();self.pool[i]=Worker()
                while len(self.pool)<len(group):self.pool.append(Worker())
                with ThreadPoolExecutor(max_workers=len(group)) as ex:
                    futures=[ex.submit(run,k,c,w) for (k,c),w in zip(group,self.pool)]
                    for (k,_),f in zip(group,futures):
                        try:out[k]=f.result()
                        except Exception as e:self.errors.append(str(e));out[k]=None
            else:
                k,c=group[0]
                try:out[k]=run(k,c)
                except Exception as e:self.errors.append(str(e));out[k]=None
            for k,_ in group:
                if out[k] is not None:self.cache[k]=out[k];self.games+=out[k]['games']
            self.work_done+=len(group)
            if self.progress:self.progress(phase,min(start+len(group),len(items)),len(items),self.games,self.reused)
        return [out[k] for k in keys]


def joint_packages(a,b,fixed,get,legal):
    """Propose paired trainer exchanges drawn from two candidate lists.
    This tests packages, not causal synergy; Pokémon and required copies stay fixed.
    """
    from collections import Counter
    from itertools import combinations
    left=Counter(a);right=Counter(b)
    drops=[cid for cid,n in sorted((left-right).items()) for _ in range(min(n,left[cid]-fixed.get(cid,0))) if get(cid)[0].kind!='pokemon']
    adds=[cid for cid,n in sorted((right-left).items()) for _ in range(n) if get(cid)[0].kind!='pokemon']
    seen=set();out=[]
    for rem in combinations(drops,2):
        for ins in combinations(adds,2):
            c=left.copy();c.subtract(rem);c.update(ins);c=dict(+c);sig=tuple(sorted(c.items()))
            if sig not in seen and c!=a and c!=b and legal(c):
                seen.add(sig);out.append(c)
                if len(out)==2:return out
    return out

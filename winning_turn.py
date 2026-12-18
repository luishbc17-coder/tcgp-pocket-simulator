"""Optional deterministic final-turn proof, before the normal policy spends a Supporter.

A bounded public-board search, never an expected-damage forecast. Unknown effects
and random branches are skipped. The historical pilot remains the fallback.
"""
from collections import deque
from battle_engine import RuleError, ALL_BENCH_HIT
from tactical_finish import _SAFE, _TARGETED, _NonDeterministic
from turn_combo import (_public_preview,_advance,_moves,_supports,_apply,FastDrawPilot,fast_draw_policy)

NAME='Vitória comprovada · experimental'
MAX_NODES=36
MAX_DEPTH=3
MULTI=set(ALL_BENCH_HIT)|{'bench_plus_30','both_benches_times_20','mega_burst'}

def proof_policy(planner):
    from self_play import policy_id
    return dict(planner,name=NAME,win_proof={'schema':1,'reference_id':policy_id(fast_draw_policy(planner))})

def _possible(b):
    p,f=b.players[b.current],b.players[1-b.current]
    if not p.active or not f.active or b.finished:return False
    if not f.bench or any(p.points+m.card.points>=3 for m in f.all_in_play()):return True
    return any(a.effect in MULTI for m in p.all_in_play() for a in m.available_attacks) or any(m.card.name=='Haxorus' for m in p.all_in_play())

def _attack(v):
    p,f=v.players[v.current],v.players[1-v.current]
    if not p.active or not f.active or not p.active.can_attack:return None
    for a in v.available_attacks(p.active,p.all_in_play()):
        if a.effect not in _SAFE or not v.can_pay_energy(p.active,a,f.active,attack_supporter=p.active_damage_supporter):continue
        targets=list(range(len(f.all_in_play()))) if a.effect in ('water_snipe_130_discard','ice_blade') else list(range(1,len(f.all_in_play()))) if a.effect in _TARGETED else [None]
        for t in targets:
            w=_public_preview(v)
            try:w.attack(a,target=w.players[1-w.current].all_in_play()[t] if t is not None else None)
            except (RuleError,_NonDeterministic,IndexError):continue
            if w.finished and w.winner==w.current:return a,t
    return None

def find_win(b):
    if not _possible(b):return None
    root=_public_preview(b)
    q=deque([(root,())]);nodes=0
    while q and nodes<MAX_NODES:
        v,path=q.popleft();nodes+=1
        if v.finished:
            if v.winner==v.current:return path,None,None
            continue
        hit=_attack(v)
        if hit:return path,*hit
        if len(path)>=MAX_DEPTH:continue
        # Only deterministic public effects. Healing can prevent recoil draws.
        for a in (*_supports(v),*_moves(v)):
            if a[0]=='trainer' and a[1]=='irida':continue
            # Explicit cap on queued states too.
            if len(q)+nodes>=MAX_NODES:break
            w=_advance(v,a)
            if w is not None:q.append((w,path+(a,)))
    return None

class WinProofPilot(FastDrawPilot):
    def _after_setup(self,b):
        # Do not alter early turns without a provable terminal outcome.
        proof=find_win(b)
        if proof is None:return super()._after_setup(b)
        actions,attack,slot=proof
        self.pilot_counts['win_proofs']+=1
        self.pilot_counts['win_proof_preparations']+=len(actions)
        _apply(b,actions)
        if not b.finished:
            b.attack(attack,target=b.players[1-b.current].all_in_play()[slot] if slot is not None else None)
        if not b.finished or b.winner!=b.current:
            raise RuleError('A prova de vitória divergiu da execução')
        if b._in_turn:b.end_turn()

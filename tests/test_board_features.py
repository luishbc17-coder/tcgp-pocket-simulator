"""Parity fixtures frozen at 400a6e0, independent of the shared implementation."""
import unittest
from types import SimpleNamespace as NS
from dataclasses import replace  # noqa: F401
from action_learning import vector, index_of, _clip
from decision_selector import features as event, KINDS
from position_value import features as position

def old_position(s):
    row=[1,s['turn']/10,s['own_points']/3,s['opponent_points']/3,len(s['hand'])/5,
         not s['energy_used'],not s['supporter_used'],not s['retreated']]
    for side in ('own','opponent'):
        active,*bench=s[side]
        row.extend([active['hp']/150,len(active['energy'])/3,bool(active['status']),
                    active['points']/3,len(bench)/3,sum(b['hp'] for b in bench)/400,
                    sum(len(b['energy']) for b in bench)/5])
    return row



def old_event(e):
    own, foe = e['own'], e['opponent']
    focus = own[e['before']] if e['kind'] != 'attack' else own[0]
    def stats(m):
        return [m[0]/100, m[1]/3, m[2]/2]
    return [int(e['kind']==k) for k in KINDS] + [
        e['turn']/10, *e['points'],len(own),len(foe),int(e['before']==0),
        *stats(own[0]), *stats(foe[0]), *stats(focus),
        sum(m[1] for m in own[1:])/4, sum(m[1] for m in foe[1:])/4]


def old_vector(pilot,b,p,kind,m):
    foe=b.players[1-b.current]; board=p.all_in_play()
    if not board or not foe.active:raise ValueError('Campo incompleto')
    ix=index_of(p,m); target=m if m is not None else p.active
    if kind=='retreat':
        rows=pilot._routes(b,p,foe,cards=False)
        row=next(r for r in rows if r['index']==(ix or 0))
    else:
        projected=list(board)
        if ix is not None:projected[ix]=replace(m,energy=[*m.energy,p.selected_energy])
        row=pilot._best_route(pilot._routes(b,p,foe,projected,cards=False))
    hp=max(0,target.max_hp-target.damage)/max(1,target.max_hp)
    damage=min(row['damage'],max(0,foe.active.max_hp-foe.active.damage))/150
    danger=float(row['danger']); active=float(target is p.active); ready=float(row['attack'] is not None)
    en=(len(target.energy)+(kind=='energy' and m is not None))/4
    future=row['next_turn']/105; behind=float(p.points<foe.points)
    return [_clip(x) for x in (active,hp,en,target.card.points/3,damage,float(row['ko']),float(row['finish']),row['threat']/150,danger,future,row['cost']/3,ready,float(kind=='energy' and m is None),(3-p.points)/3,foe.points/3,len(p.bench)/3,len(p.hand)/10,float(bool(target.status)),damage*behind,danger*float(foe.points+target.card.points>=3),en*ready,future*(1-min(1,damage)),active*damage,active*danger)]



class Parity(unittest.TestCase):
    def same(self, a, b):
        self.assertEqual(a,b)
        self.assertEqual(list(map(type,a)),list(map(type,b)))

    def test_contracts(self):
        route = dict(index=0,damage=105,danger=True,attack=1,next_turn=130,
                     ko=True,finish=False,threat=220,cost=2)
        pilot = NS(_routes=lambda *a,**k:[route],_best_route=lambda rows:rows[0])
        for i in range(64):
            m = NS(max_hp=250,damage=i*4,energy=['x']*(i%7),status=i%2,card=NS(points=2))
            p = NS(active=m,bench=[m]*(i%4),hand=[1]*(i%11),points=i%3,all_in_play=lambda:[m])
            b = NS(current=1,players=[NS(active=m,points=2),p])
            for k in ('retreat','energy'):
                args=pilot,b,p,k,None
                self.same(vector(*args),old_vector(*args))
            x=dict(hp=250-i,energy=m.energy,status=m.status,points=2)
            y=dict(hp=20,energy=[],status=None,points=1)
            s=dict(turn=i,own=[x]+[y]*(i%4),opponent=[y,x],hand=p.hand,
                   own_points=p.points,opponent_points=2,energy_used=i%2,
                   supporter_used=False,retreated=True)
            self.same(position(s),old_position(s))
            e=dict(kind=KINDS[i%4],before=i%2,turn=i,points=[1,2],
                   own=[[250,i%6,2],[20,0,0]],opponent=[[10,1,0]])
            self.same(event(e),old_event(e))

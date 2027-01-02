"""Isolated state-projection pilot: Python owns legality, effects and scoring.

Only ordered energy, damage and active-entry timestamp cross the compact ABI.
Card/tool/other status metadata remain exact Python references. No hidden data.
"""
import ctypes
import inspect
import struct
import textwrap
from collections import OrderedDict

KINDS=('grass','fire','water','lightning','psychic','fighting','darkness','metal','colorless')
IDS={v:i for i,v in enumerate(KINDS)}
ROW=struct.Struct('<BB32sii')
HEADER=struct.Struct('<7Bi')
NONE=255

def valid(board,zone):
    from battle_engine import InPlay
    return (type(zone) is str and zone in IDS and 0<len(board)<=8 and
        all(type(m) is InPlay and type(m.energy) is list and len(m.energy)<32
            and all(type(e) is str and e in IDS for e in m.energy)
            and all(type(v) is int and -2**31<=v<2**31 for v in (m.damage,m.entered_active_at))
            for m in board))

def compact(board):
    return [(i,tuple(IDS[e] for e in m.energy),m.damage,m.entered_active_at) for i,m in enumerate(board)]

def add(row,zone):
    i,energy,damage,entered=row
    return i,energy+(zone,),damage,entered

def python_projection(rows,zone,attach,retreat,limit,cost,turn,mode):
    if mode==1:
        return [(r,add(r,zone)) for r in rows]
    result=[]
    for a in ([None]+list(range(min(len(rows),limit))) if attach else [None]):
        board=list(rows)
        if a is not None:board[a]=add(board[a],zone)
        choices=[None]
        if retreat and len(board[0][1])>=cost:choices+=list(range(1,min(len(board),limit)))
        for r in choices:
            current=list(board)
            if r is not None:
                i,e,d,t=current[0];current[0]=(i,e[cost:],d,t)
                i,e,d,t=current.pop(r);current.insert(0,(i,e,d,turn))
            result.append((a,r,0 if r is None else cost,current))
    return result

def pack_row(row):
    i,e,d,t=row
    return ROW.pack(i,len(e),bytes(e),d,t)

def read_row(buf,idx):
    i,n,e,d,t=ROW.unpack_from(buf,idx)
    if n>32 or any(x>=len(KINDS) for x in e[:n]) or any(e[n:]):
        raise ValueError('Invalid native row')
    return i,tuple(e[:n]),d,t

class NativeProjection:
    def __init__(self,path):
        self.lib=ctypes.CDLL(str(path));self.fn=self.lib.project_525
        self.fn.argtypes=(ctypes.c_char_p,ctypes.c_size_t,ctypes.c_void_p,ctypes.c_size_t)
        self.fn.restype=ctypes.c_ssize_t
        self.buf=ctypes.create_string_buffer(65536)
    def __call__(self,rows,zone,attach,retreat,limit,cost,turn,mode):
        data=HEADER.pack(mode,len(rows),zone,int(attach),int(retreat),limit,cost,turn)+b''.join(map(pack_row,rows))
        n=self.fn(data,len(data),self.buf,len(self.buf))
        if not 0<n<=len(self.buf):raise ValueError('Native projection failed')
        out=memoryview(self.buf).cast('B')[:n]
        if mode==1:
            if n!=2*len(rows)*ROW.size:raise ValueError('Future output size')
            pairs=[(read_row(out,i),read_row(out,i+ROW.size)) for i in range(0,n,2*ROW.size)]
            if any(a[0]!=i or b[0]!=i for i,(a,b) in enumerate(pairs)):raise ValueError('Invalid future identity')
            return pairs
        width=4+len(rows)*ROW.size
        if n%width:raise ValueError('Board output size')
        result=[]
        for offset in range(0,n,width):
            a,r,c,count=out[offset:offset+4]
            if count!=len(rows) or (a!=NONE and a>=count) or (r!=NONE and not 0<r<count):
                raise ValueError('Invalid native board header')
            board=[read_row(out,offset+4+i*ROW.size) for i in range(count)]
            if sorted(x[0] for x in board)!=list(range(count)):raise ValueError('Native board identity')
            result.append((None if a==NONE else a,None if r==NONE else r,c,board))
        return result

class CachedProjection:
    """Per-agent, per-match, immutable numeric projection cache.

    Stores only compact rows, not cards, battle state, RNG or policy decisions.
    Both entry count and projected row count are bounded.
    """
    def __init__(self,backend,capacity=128,row_capacity=2048):
        if capacity<1 or row_capacity<1:raise ValueError('Invalid cache limits')
        self.backend=backend;self.capacity=capacity;self.row_capacity=row_capacity
        self.cache=OrderedDict();self.rows=0
        self.stats=dict(calls=0,backend_calls=0,hits=0,evictions=0,oversize=0,max_entries=0,max_rows=0)

    def __call__(self,rows,zone,attach,retreat,limit,cost,turn,mode):
        key=(tuple((i,tuple(e),d,t) for i,e,d,t in rows),zone,attach,retreat,limit,cost,turn,mode)
        s=self.stats;s['calls']+=1
        if key in self.cache:
            s['hits']+=1;self.cache.move_to_end(key)
            return self.cache[key][0]
        s['backend_calls']+=1
        value=self.backend(rows,zone,attach,retreat,limit,cost,turn,mode)
        # Freeze every nested container; the projection consumer materializes
        # fresh mutable objects from these numeric rows on every request.
        freeze=lambda r:(r[0],tuple(r[1]),r[2],r[3])
        if mode==1:
            result=tuple((freeze(a),freeze(b)) for a,b in value);weight=2*len(result)
        else:
            result=tuple((a,r,c,tuple(map(freeze,b))) for a,r,c,b in value);weight=sum(len(b) for _,_,_,b in result)
        if weight>self.row_capacity:
            s['oversize']+=1;return result
        while self.cache and (len(self.cache)>=self.capacity or self.rows+weight>self.row_capacity):
            _,(_,old)=self.cache.popitem(last=False);self.rows-=old;s['evictions']+=1
        self.cache[key]=(result,weight);self.rows+=weight
        s['max_entries']=max(s['max_entries'],len(self.cache));s['max_rows']=max(s['max_rows'],self.rows)
        return result

def materialize(board,row,evolution=None):
    from battle_engine import InPlay
    i,e,d,t=row
    original=board[i]
    mon=object.__new__(InPlay)
    mon.__dict__.update(vars(original))
    mon.energy=[KINDS[x] for x in e];mon.damage=d;mon.entered_active_at=t
    if evolution is not None:mon.card=evolution
    return mon

def extract():
    """Extract two exact pinned scorer functions, replacing only projection loops.

    Compile into private functions; no global mutation or edits to the rules/
    planning module. All scores, tie-breaks and neural subclasses remain intact.
    """
    from planning_agent import PlanningAgentV0912,PlanningAgentV0910
    seq=PlanningAgentV0912._sequence_options
    fut=PlanningAgentV0910._future_best
    s=textwrap.dedent(inspect.getsource(seq))
    start=s.index('    for attach in ([None]+list(range(min(len(own_original),self.MAX_OWN_BRANCHES)))')
    inner=s.index('            active=current[0]',start)
    stop=s.index('    shortlisted=sorted(options',inner)
    removed=s[start:inner]
    for required in ('Battle.retreat_cost','current[0].energy=current[0].energy[retreat_payment:]','current.insert(0,active)'):
        if required not in removed:raise ValueError('Frozen projection source drift')
    s=s[:start]+'    for attach,retreat,retreat_payment,current in self._projection_sequences(p,own_original,zone,can_attach,allow_retreat):\n'+textwrap.indent(textwrap.dedent(s[inner:stop]),'        ')+s[stop:]
    f=textwrap.dedent(inspect.getsource(fut))
    marker='    candidates=[]\n'
    original='                mon=self._clone(original)\n                mon.card=evo\n                if mon.max_hp <= mon.damage:\n                    continue\n                if attach:\n                    mon.energy.append(zone)\n'
    replacement='                mon=self._projection_future(own,future_rows,idx,evo,attach)\n                if mon.max_hp <= mon.damage:\n                    continue\n'
    if f.count(marker)!=1 or f.count(original)!=1:raise ValueError('Frozen future source drift')
    f=f.replace(marker,marker+'    future_rows=self._projection_future_rows(own,zone)\n').replace(original,replacement)
    def compile_method(code,method):
        scope=dict(method.__globals__)
        exec(compile(code,'<frozen-projection525>','exec'),scope)
        return scope[method.__name__]
    return seq,fut,compile_method(s,seq),compile_method(f,fut)

class ProjectionAdapter:
    def __init__(self,native=None,*,hooks=None):
        self.backend=native or python_projection
        self.hooks=hooks
        self.stats=dict(sequence_batches=0,future_batches=0,projected_boards=0,projected_mons=0,
                        native_batches=0,fallbacks=0)
        self.native=native is not None

    def call(self,rows,zone,attach,retreat,limit,cost,turn,mode):
        self.stats['native_batches']+=int(self.native)
        return self.backend(rows,IDS[zone],attach,retreat,limit,cost,turn,mode)

    def agent_class(self,base):
        from battle_engine import Battle
        from planning_agent import PlanningAgentV0914
        if base is not PlanningAgentV0914:
            from neural195 import Neural195Direct
            if base is not Neural195Direct:return base
        original_seq,original_fut,seq,fut=self.hooks if self.hooks is not None else extract()
        adapter=self
        class Hooks(PlanningAgentV0914):
            def _sequence_options(self,p,foe,allow_energy=True,allow_retreat=True):
                board=p.all_in_play()
                if not p.active or not foe.active or not p.energy_types:
                    return original_seq(self,p,foe,allow_energy,allow_retreat)
                zone=p.energy_types[0]
                turn=getattr(self._context_battle,'turn',-1)
                if not valid(board,zone) or type(turn) is not int or not -2**31<=turn<2**31 or not 1<=self.MAX_OWN_BRANCHES<=8:
                    adapter.stats['fallbacks']+=1
                    return original_seq(self,p,foe,allow_energy,allow_retreat)
                return seq(self,p,foe,allow_energy,allow_retreat)

            def _projection_sequences(self,p,board,zone,can_attach,allow_retreat):
                permitted=bool(allow_retreat and not p.retreated and p.active.can_retreat and p.bench)
                cost=Battle.retreat_cost(board[0],board[1:],p.retreat_discount,getattr(self._context_battle,'stadium',None)) if permitted else 0
                # Retreat cost is independent of attachment in the pinned rule.
                # For larger cost, no bounded board can pay it, so no retreat.
                if cost>255:permitted,cost=False,0
                rows=adapter.call(compact(board),zone,can_attach,permitted,self.MAX_OWN_BRANCHES,cost,getattr(self._context_battle,'turn',-1),0)
                adapter.stats['sequence_batches']+=1
                adapter.stats['projected_boards']+=len(rows)
                for a,r,c,b in rows:
                    adapter.stats['projected_mons']+=len(b)
                    yield a,r,c,[materialize(board,row) for row in b]

            def _future_best(self,own,active_idx,enemy,player,zone,enemy_reply_damage,enemy_ko):
                if not valid(own,zone):
                    adapter.stats['fallbacks']+=1
                    return original_fut(self,own,active_idx,enemy,player,zone,enemy_reply_damage,enemy_ko)
                return fut(self,own,active_idx,enemy,player,zone,enemy_reply_damage,enemy_ko)

            def _projection_future_rows(self,own,zone):
                rows=adapter.call(compact(own),zone,False,False,len(own),0,0,1)
                adapter.stats['future_batches']+=1
                return rows

            def _projection_future(self,own,rows,idx,evo,attach):
                adapter.stats['projected_mons']+=1
                return materialize(own,rows[idx][int(attach)],evo)

        if base is PlanningAgentV0914:
            return Hooks
        class NeuralProjected(base,Hooks):
            pass
        # C3 inserts the new hooks below the existing neural override.
        if NeuralProjected.__mro__.index(Hooks)>NeuralProjected.__mro__.index(PlanningAgentV0914):
            raise ValueError('Unexpected neural MRO')
        return NeuralProjected

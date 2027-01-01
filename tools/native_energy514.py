"""Research-only batch/caching adapter. No app or engine imports this module."""
from ctypes import CDLL,c_char_p,c_size_t,c_ssize_t,create_string_buffer
import struct
from battle_engine import Attack,Battle,InPlay
from planning_agent import PlanningAgentV098
from tools.rust_energy509 import IDS

class NativeBatch:
    def __init__(self,path):
        self.lib=CDLL(str(path))
        self.fn=self.lib.energy_batch_514
        self.fn.argtypes=(c_char_p,c_size_t,c_char_p,c_size_t)
        self.fn.restype=c_ssize_t

    def evaluate(self,energy,jam,costs):
        payload=bytearray()
        owned=bytes(IDS[e] for e in energy)
        for cost in costs:
            payload.extend(struct.pack('<BBh',len(energy),len(cost),len(cost)+int(jam)))
            payload.extend(owned)
            payload.extend(IDS[e] for e in cost)
        data=bytes(payload);out=create_string_buffer(len(costs))
        n=self.fn(data,len(data),out,len(costs))
        if n!=len(costs) or any(v not in (0,1) for v in out.raw):
            raise ValueError('Native batch failed')
        return list(map(bool,out.raw))

class PayableBatch:
    """Bounded match-local memo. All keys include current energy and surcharge.

    Only the existing planning helper with no defender/supporter is intercepted.
    Unsupported state/types always use the original Python helper.
    """
    def __init__(self,native=None,capacity=4096):
        if capacity<16:raise ValueError('Cache capacity')
        self.native=native;self.capacity=capacity;self.cache={}
        self.stats=dict(payable_calls=0,cache_hits=0,batch_calls=0,batch_items=0,
                        native_calls=0,fallback_calls=0,max_cache_entries=0)

    @staticmethod
    def valid(seq):
        return len(seq)<=255 and all(type(x) is str and x in IDS for x in seq)

    def payable(self,mon,attack):
        s=self.stats;s['payable_calls']+=1
        if (type(mon) is not InPlay or type(attack) is not Attack or type(mon.energy) is not list
            or type(mon.stompy_jammed) is not bool or type(attack.cost) is not tuple):
            s['fallback_calls']+=1;return Battle.can_pay_energy(mon,attack)
        energy=tuple(mon.energy);jam=mon.stompy_jammed;cost=attack.cost
        if not self.valid(energy) or not self.valid(cost):
            s['fallback_calls']+=1;return Battle.can_pay_energy(mon,attack)
        key=(energy,jam,cost)
        if key in self.cache:
            s['cache_hits']+=1;return self.cache[key]
        # Batch all currently known attacks plus the actually requested attack.
        # Cost is the only attack field read by the no-defender/no-supporter helper.
        missing={cost:attack}
        for a in mon.available_attacks:
            if type(a) is Attack and type(a.cost) is tuple and self.valid(a.cost) and (energy,jam,a.cost) not in self.cache:
                missing.setdefault(a.cost,a)
        if len(missing)>self.capacity:
            s['fallback_calls']+=1;return Battle.can_pay_energy(mon,attack)
        costs=list(missing)
        if len(self.cache)+len(costs)>self.capacity:self.cache.clear()
        s['batch_calls']+=1;s['batch_items']+=len(costs)
        if self.native is None:
            values=[Battle.can_pay_energy(mon,missing[c]) for c in costs]
        else:
            s['native_calls']+=1;values=self.native.evaluate(energy,jam,costs)
        self.cache.update(((energy,jam,c),v) for c,v in zip(costs,values))
        s['max_cache_entries']=max(s['max_cache_entries'],len(self.cache))
        return self.cache[key]

    def agent_class(self,base):
        if getattr(base,'_payable',None) is not PlanningAgentV098._payable:
            return base
        batch=self
        class Batched(base):
            __slots__=()
            @staticmethod
            def _payable(mon,attack):return batch.payable(mon,attack)
        return Batched

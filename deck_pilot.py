"""Frozen, explicit policy for candidate screening. Same pilot both sides.
The memory is fitted once, outside simulations; no candidate feedback updates it.
"""
from self_play import entry,make_agent,policy_id
from action_adaptive import fit_adaptive
from action_learning import validate_model
from training_agent import Profile

def from_memory(memory):
    model=fit_adaptive(memory.get('action_labels',[]),directed=True)
    return entry('Adaptativa · memória importada',Profile(**memory['profile']).export(),model)

def factories(pilot_entry):
    if pilot_entry is None:return None
    def factory(line):return make_agent(line,pilot_entry)
    return factory,factory

def describe(pilot_entry):
    if pilot_entry is None:return dict(name='Estratégica original',id='strategic')
    return dict(name=pilot_entry['name'],id=policy_id(pilot_entry),heads={k:dict(variant=h.get('adaptive',{}).get('variant','legacy'),cutoff=h.get('adaptive',{}).get('cutoff'),n=h['n']) for k,h in (pilot_entry.get('model') or {}).get('heads',{}).items()})

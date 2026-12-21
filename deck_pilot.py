"""Frozen, explicit policy for candidate screening. Optional separate frozen pilots for each side.
The memory is fitted once, outside simulations; no candidate feedback updates it.
"""
from self_play import entry,make_agent,policy_id
from action_adaptive import fit_adaptive
from action_learning import validate_model
from training_agent import Profile

def from_memory(memory):
    model=fit_adaptive(memory.get('action_labels',[]),directed=True)
    return entry('Adaptativa · memória importada',Profile(**memory['profile']).export(),model)

def planner_from_adaptive(e):
    from sequence_pilot import PLANNER_SCHEMA
    return dict(e,name="Planejadora · memória importada",planner=PLANNER_SCHEMA)

def versus(left,right):
    return {'versus':True,'left':left,'right':right}

def factories(pilot_entry):
    from champion_runtime import is_champion, factory
    def one(e):
        if is_champion(e):
            return factory
        return (lambda line:make_agent(line,e)) if e is not None else None
    if pilot_entry and pilot_entry.get('versus'):
        return one(pilot_entry['left']),one(pilot_entry['right'])
    if pilot_entry is None:return None
    f=one(pilot_entry)
    return f,f

def describe(pilot_entry):
    if pilot_entry and pilot_entry.get('versus'):
        from deck_memory import digest
        a,b=describe(pilot_entry['left']),describe(pilot_entry['right'])
        return dict(name=a['name']+' × '+b['name'],id=digest([a['id'],b['id']])[:24],left=a,right=b)
    if pilot_entry is None:return dict(name='Estratégica original',id='strategic')
    from champion_runtime import is_champion, NAME, ID
    if is_champion(pilot_entry):
        return dict(name=NAME,id=ID,private=True)
    gate_ref={}
    if pilot_entry.get('win_proof'):gate_ref={'win_proof_reference':pilot_entry['win_proof']['reference_id']}
    if pilot_entry.get('opening'):gate_ref={'opening_reference':pilot_entry['opening']['reference_id']}
    if pilot_entry.get('development'):gate_ref={'development_reference':pilot_entry['development']['reference_id']}
    if pilot_entry.get('integrated'):gate_ref={'integrated_reference':pilot_entry['integrated']['reference_id']}
    if pilot_entry.get('coordinated'):gate_ref={'coordinated_reference':pilot_entry['coordinated']['reference_id']}
    if pilot_entry.get('strategic_sequence'):gate_ref={'strategic_sequence_reference':pilot_entry['strategic_sequence']['gate']['reference_id']}
    if pilot_entry.get('regression_guard'):gate_ref={'regression_guard_reference':pilot_entry['regression_guard']['reference_id']}
    if pilot_entry.get('strategic_recovery'):gate_ref={'strategic_recovery_reference':pilot_entry['strategic_recovery']['reference_id']}
    if pilot_entry.get('archetype_strategy'):gate_ref={'archetype_strategy_reference':policy_id({k:v for k,v in pilot_entry.items() if k!='archetype_strategy'})}
    if pilot_entry.get('selective') or pilot_entry.get('direct'):
        from turn_combo import fast_draw_policy
        general={k:v for k,v in pilot_entry.items() if k not in ('selective','direct')}
        gate_ref={'selective_reference':policy_id(fast_draw_policy(general))}
    return dict(name=pilot_entry['name'],id=policy_id(pilot_entry),**gate_ref,**({'fast_reference':pilot_entry['fast_draw']['reference_id']} if pilot_entry.get('fast_draw') else {}),**({'combo_reference':pilot_entry['combo']['reference_id']} if pilot_entry.get('combo') else {}),**({'rollout_reference':pilot_entry['rollout']['reference_id']} if pilot_entry.get('rollout') and 'reference_id' in pilot_entry['rollout'] else {}),**({'planner':pilot_entry['planner']} if pilot_entry.get('planner') else {}),heads={k:dict(variant=h.get('adaptive',{}).get('variant','legacy'),cutoff=h.get('adaptive',{}).get('cutoff'),n=h['n']) for k,h in (pilot_entry.get('model') or {}).get('heads',{}).items()})

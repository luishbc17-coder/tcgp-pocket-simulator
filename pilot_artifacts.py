"""Import frozen cycle artifacts into the actual deck search policy picker.

The embedded planner is the exact reference used for training; do not refit
from the session memory. Constructors validate model and reference identity.
No automatic promotion; experimental modes require explicit opt-in in the UI.
"""
import json
from deck_pilot import describe
from self_play import make_agent
from action_learning import validate_model
from sequence_pilot import PLANNER_SCHEMA
from development_model import integrated_policy

MAX_BYTES=20_000_000


def load_pilot_artifact(payload):
    if len(payload)>MAX_BYTES:raise ValueError('Arquivo de aprendizado acima de 20 MB')
    data=json.loads(payload)
    if not isinstance(data,dict) or data.get('schema')!=1:raise ValueError('Esquema de aprendizado incompatível')
    planner=data['planner_reference']
    if not isinstance(planner,dict) or set(planner)!= {'name','profile','model','planner'} or planner['planner']!=PLANNER_SCHEMA or not isinstance(planner['profile'],dict):
        raise ValueError('Referência congelada da Planejadora incompatível')
    model=validate_model(planner['model'])
    if not model.get('active_exploration'):raise ValueError('Referência sem exploração ativa')
    make_agent({},planner)
    development=data.get('development')
    if development is not None and not isinstance(development,dict):raise ValueError('Desenvolvimento inválido')
    integrated=integrated_policy(planner,data['opening'],development if development and development.get('cutoff') is not None else None)
    standard=[planner,integrated]; experimental=[]
    if 'archetype_selection' in data:
        from archetype_strategy import strategy_policy
        selection=data['archetype_selection']
        standard.append(strategy_policy(integrated,'strict',selection))
        experimental.append(strategy_policy(integrated,'screen',selection))
    if 'strategic_recovery' in data:
        from strategic_recovery import recovery_policy
        candidate=recovery_policy(integrated,data['strategic_recovery'])
        if candidate['strategic_recovery']['cutoff'] is not None:
            experimental.append(candidate)
    if 'regression_guard' in data:
        from regression_guard import guard_policy
        candidate=guard_policy(integrated,data['regression_guard'])
        if any(h['cutoff'] is not None for h in candidate['regression_guard']['heads'].values()):
            experimental.append(candidate)
    if 'coordinated' in data:
        from coordinated_pilot import coordinated_policy
        experimental.append(coordinated_policy(integrated,data['coordinated']))
    if 'sequence_gate' in data:
        from strategic_sequence import strategic_policy
        gate=data['sequence_gate'];belief=data['belief']
        if gate.get('cutoff') is not None:
            experimental.append(strategic_policy(integrated,gate,belief,'learned'))
        # Search-based pilots are deliberately not exposed in the high-volume
        # picker. They remain available in the fixed-deck comparison.
    for p in standard+experimental:
        make_agent({},p)
    def named(group):
        return {f"{p['name']} · artefato {describe(p)['id'][:8]}":p for p in group}
    return dict(standard=named(standard),experimental=named(experimental),development_enabled=bool(integrated.get('development')))

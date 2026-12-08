"""Pure simulation worker. No Streamlit, no memory file, no network."""
import json,sys
from battle_engine import Card,Attack
from training_agent import Profile,TrainingPilot
from action_learning import ActionPilot
from action_explore import ExplorationPilot,collect_active
from action_replay import collect_pair
from batch_runner import run_technical_batch

def _cards(rows):
    return [Card(**dict(c,attacks=tuple(Attack(**dict(a,cost=tuple(a['cost']))) for a in c['attacks']),tags=tuple(c['tags']))) for c in rows]

def execute(stage,context,task):
    if stage=='deck_screen':
        from deck_lab import _screen_compiled
        return _screen_compiled(_cards(task['deck']),task['energy'],[(r['name'],_cards(r['deck']),r['energy']) for r in context['rivals']],context['line'],task['seed'],games_per_rival=task['games'],focus_ids=context['focus'],pilot_entry=context['pilot'],paired=context.get('paired',False))
    compiled={k:_cards(v) for k,v in context['compiled'].items()};line=context['line'];zones=context['zones']
    if stage=='collect':
        out=[]
        for a,b,rs,offset,prof,kind,active,*entries in task['cases']:
            pe,re=entries[:2] if entries else (None,None)
            focus=entries[2] if len(entries)>2 else False
            args=(compiled[a],compiled[b],tuple(zones[a]),tuple(zones[b]),line,rs,offset,Profile(**prof))
            out.append(collect_active(*args,kind_filter=kind,max_alternatives=task['max_alternatives'],repetitions=task['repetitions'],pilot_entry=pe,rival_entry=re,review=focus,resample=task.get('resample_hidden',False)) if active else collect_pair(*args,kind_filter=kind))
        return out
    if stage not in ('holdout','champion','selection'):raise ValueError('Etapa desconhecida')
    name=task['policy'];model=task['model'];p=Profile(**task['profile']);rp=Profile(**task['rival_profile']) if task['rival_profile'] else None
    local=dict(model,enabled_heads=[name.removesuffix('_only')]) if name.endswith('_only') else model
    pilot=ExplorationPilot if model.get('active_exploration') else ActionPilot
    left=None if name=='strategic' else (lambda l:TrainingPilot(l,p,record=False)) if name=='champion' else (lambda l:pilot(l,p,local))
    right=(lambda l:TrainingPilot(l,rp,record=False)) if rp else None
    a,b=task['a'],task['b']
    r=run_technical_batch(compiled[a],compiled[b],tuple(zones[a]),tuple(zones[b]),line_map=line,games=task['games'],seed=task['seed'],round_offset=task['offset'],keep_replay=False,collect_details=False,collect_outcomes=True,agent_modes=('strategic','strategic'),agent_factories=(left,right))
    # Return only fields consumed by the action lab.
    return {k:r[k] for k in ('completed','attempted','outcomes','round_outcomes','failed','not_attempted','elapsed_seconds','errors','pilot_counts')}

if __name__=='__main__':
    for raw in sys.stdin:
        try:
            request=json.loads(raw);result=execute(request['stage'],request['context'],request['task'])
            print(json.dumps({'result':result},ensure_ascii=False,separators=(',',':'),allow_nan=False),flush=True)
        except Exception as e:print(json.dumps({'error':f'{type(e).__name__}: {e}'}),flush=True)

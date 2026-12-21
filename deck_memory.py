"""Portable archive of measured deck candidates. Imported results are evidence for
candidate generation only, never cached as new simulations or causal effects."""
import json
from hashlib import sha256
from collections import defaultdict

KIND='deck_builder_memory'
MAX_RECORDS=10000
PLANS={'consistency','tempo','energy','comparison'}

def digest(obj):
    return sha256(json.dumps(obj,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()).hexdigest()

def empty():return {'kind':KIND,'schema':1,'records':[]}

def clean(r):
    cards=r.get('cards');energy=r.get('energy_types');focus=r.get('focus_ids');role=r.get('role',[])
    if not isinstance(cards,dict) or not all(isinstance(k,str) and 0<len(k)<=100 and type(v)is int and 1<=v<=2 for k,v in cards.items()) or sum(cards.values())!=20:raise ValueError('Lista histórica inválida')
    if not isinstance(energy,list) or not 1<=len(energy)<=3 or any(e not in ('water','fire','grass','lightning','psychic','fighting','darkness','metal') for e in energy) or len(set(energy))!=len(energy):raise ValueError('Zona inválida')
    if not isinstance(focus,list) or not isinstance(role,list) or any(not isinstance(x,str) or x not in cards for x in focus+role):raise ValueError('Foco/papel inválido')
    wins,games,seed=r.get('wins'),r.get('games'),r.get('seed')
    if type(wins)is not int or type(games)is not int or not 0<=wins<=games<=100000 or not games:raise ValueError('Resultado inválido')
    if seed is not None and (type(seed)is not int or not 0<=seed<=2**63-1):raise ValueError('Semente inválida')
    rivals=r.get('rivals',[])
    if not isinstance(rivals,list) or not 1<=len(rivals)<=20:raise ValueError('Rivais inválidos')
    rr=[]
    for x in rivals:
        n,w=x.get('played'),x.get('wins')
        if type(n)is not int or type(w)is not int or not 0<=w<=n or n<=0:raise ValueError('Resultado por rival inválido')
        rr.append({'name':str(x['name'])[:160],'wins':w,'played':n})
    if sum(x['played'] for x in rr)!=games or sum(x['wins'] for x in rr)!=wins:raise ValueError('Totais inconsistentes')
    plan=r.get('plan')
    if plan not in PLANS:raise ValueError('Plano inválido')
    return dict(cards=dict(sorted(cards.items())),energy_types=sorted(energy),focus_ids=sorted(set(focus)),role=sorted(set(role)),plan=plan,stage=str(r.get('stage','legacy'))[:40],seed=seed,policy=str(r.get('policy','unknown'))[:100],context=str(r.get('context','legacy_unknown'))[:100],wins=wins,games=games,rivals=rr,selected=bool(r.get('selected',False)))

def record_key(r):
    # Same exact observed result is idempotent; never pool or infer independence.
    return digest({k:v for k,v in r.items() if k not in ('selected','role','plan')})

def merge(memory,rows):
    existing={record_key(r):r for r in memory['records']}
    for raw in rows:
        r=clean(raw);k=record_key(r)
        if k in existing:
            # retain role and selected annotations when later supplied
            old=existing[k];r['selected']|=old['selected'];r['role']=r['role'] or old['role']
            if old['plan']!='comparison':r['plan']=old['plan']
        existing[k]=r
    if len(existing)>MAX_RECORDS:raise ValueError('Memória excede 10 mil registros; exporte e separe os arquivos.')
    return {'kind':KIND,'schema':1,'records':list(existing.values())}

def from_diagnostic(option):
    if option.get('plan_key') not in PLANS:raise ValueError('Diagnóstico sem plano reconhecido')
    focus=option.get('diagnosis',{}).get('focus_ids',[]);screen=option.get('screen') or {}
    base=dict(energy_types=option['energy_types'],focus_ids=focus,plan=option['plan_key'],policy=(screen.get('pilot_policy') or {}).get('id','unknown'),context=option.get('search',{}).get('context','legacy_unknown'))
    trace=option.get('search',{}).get('trace',[]);out=[]
    for t in trace:
        if not t.get('games'):continue
        selected=t['cards']==option['cards'] and (t['stage']=='finalistas' or not any(x['stage']=='finalistas' for x in trace))
        role=t.get('role',option.get('plan_cards',[]) if t['cards']==option['cards'] else [])
        out.append(clean(dict(base,**{k:t[k] for k in ('cards','stage','seed','wins','games','rivals')},role=role,selected=selected)))
    if not out and screen.get('games'):
        out.append(clean(dict(base,cards=option['cards'],role=option.get('plan_cards',[]),stage='legacy',seed=None,wins=screen['wins'],games=screen['games'],rivals=screen['rivals'],selected=True)))
    return out

def read(payload):
    if len(payload)>25_000_000:raise ValueError('Arquivo maior que 25 MB')
    d=json.loads(payload)
    if not isinstance(d,dict):raise ValueError('JSON inválido')
    if d.get('kind')==KIND:
        if d.get('schema')!=1 or not isinstance(d.get('records'),list) or len(d['records'])>MAX_RECORDS:raise ValueError('Memória incompatível')
        return merge(empty(),d['records'])
    if d.get('kind') in ('deck_common_confirmation','deck_swap_experiment','deck_pilot_comparison'):
        if d.get('schema')!=1 or not isinstance(d.get('records'),list):raise ValueError('Relatório incompatível')
        return merge(empty(),d['records'])
    return merge(empty(),from_diagnostic(d))

def compatible(memory,fixed,energy,focus,plan=None):
    return [r for r in memory.get('records',[]) if (plan is None or r['plan']==plan) and sorted(energy)==r['energy_types'] and sorted(focus)==r['focus_ids'] and all(r['cards'].get(k,0)>=v for k,v in fixed.items())]

def proposals(memory,fixed,energy,focus,plan,priority=None,limit=3,policy=None):
    rows=compatible(memory,fixed,energy,focus,plan)
    # Later common-confirmation evidence can guide future proposals for lists
    # already associated with a plan. Never average different pilot/seed blocks.
    comparisons=compatible(memory,fixed,energy,focus,'comparison')
    seeds=list(rows)
    for r in comparisons:
        if r['stage']!='swap_experiment':continue
        near=[q for q in seeds if all(r['cards'].get(cid,0)>0 for cid in q['role']) and sum(abs(r['cards'].get(k,0)-q['cards'].get(k,0)) for k in set(r['cards'])|set(q['cards']))<=4]
        if near:
            q=min(near,key=lambda q:sum(abs(r['cards'].get(k,0)-q['cards'].get(k,0)) for k in set(r['cards'])|set(q['cards'])))
            rows.append(dict(r,plan=plan,role=q['role']))
    latest={}
    for r in comparisons:
        k=digest(r['cards']);old=latest.get(k)
        if old is None or (r['policy']==policy,r['games'])>=(old['policy']==policy,old['games']):latest[k]=r
    def measured(r):return latest.get(digest(r['cards']),r)
    def rate(r):
        q=measured(r);return q['wins']/q['games']
    def target(r):return next((x['wins']/x['played'] for x in measured(r)['rivals'] if x['name']==priority),rate(r))
    # Deliberately preserve an old selected list and a good priority triage,
    # regardless of whether its historic pilot matches the current one.
    order=[]
    for pool,key in [( [r for r in rows if r['selected']],lambda r:(rate(r),r['games'])),(rows,lambda r:(target(r),r['games'])),(rows,lambda r:(rate(r),r['games']))]:
        order.extend(sorted(pool,key=key,reverse=True)[:1])
    order.extend(sorted(rows,key=lambda r:(rate(r),r['games']),reverse=True))
    unique={}
    for r in order:
        unique.setdefault(digest(r['cards']),r)
        if len(unique)>=limit:break
    return list(unique.values())

def finalists(memory,fixed,energy,focus):
    rows=compatible(memory,fixed,energy,focus)
    by={}
    for r in sorted(rows,key=lambda r:(r['selected'],r['stage']=='finalistas',r['games'],r['wins']/r['games']),reverse=True):
        by.setdefault(digest(r['cards']),r)
    return list(by.values())


def available_zones(memory,fixed,focus):
    """Zones with lists matching the draft and focus; do not change user selection."""
    zones={tuple(r['energy_types']) for r in memory.get('records',[])}
    return [(list(zone),len(pool)) for zone in sorted(zones)
            if (pool:=finalists(memory,fixed,zone,focus))]

def contextual_seeds(memory,fixed,energy,focus,*,rivals,priority,policy,seeds,exclude=(),valid=None,limit=4):
    """Historical proposals only. No rates are pooled or treated as fresh wins.

    Rival names are weak context hints, not proof of identical deck compositions.
    Filter seeds BEFORE selecting representatives so a repeated validation does
    not hide an older usable record. Keep one evidence-ranked champion; use the remaining
    slots for context relevance and diversity.
    """
    if limit<=0:return []
    targets=set(rivals)
    excluded=set(exclude)
    def key(cards):return tuple(sorted(cards.items()))
    def eligible(r):
        seed=r.get('seed')
        return seed is not None and all(abs(seed-s)>=110_000 for s in seeds)
    from evolution_statistics import wilson

    def matched(r):
        return [x for x in r['rivals'] if x['name'] in targets]

    def relevance(r):
        names = {x['name'] for x in matched(r)}
        # Rate estimates from unrelated opponents are exploration only.
        return (priority in names if priority else bool(names), len(names),
                r['policy'] == policy)

    def evidence_rank(r):
        """Choose evidence by relevance and reliability, never by its win rate."""
        names = {x['name'] for x in matched(r)}
        stage = r['stage']
        strength = (3 if stage == 'evolution_confirmation' or stage.startswith('confirmation_')
                    else 2 if stage in ('evolution_validation', 'finalistas')
                    else 1 if stage == 'swap_experiment' else 0)
        return (r['policy'] == policy, priority in names if priority else True,
                len(names), strength, r['games'], r['seed'], record_key(r))

    def context_score(r):
        # Conservative evidence for ranking proposals, not a current win estimate.
        rows = matched(r)
        target = next((x for x in rows if x['name'] == priority), None)
        def lower(w, n):
            return wilson(w, n, z=2.576)[0]
        general = lower(r['wins'], r['games'])
        match = sum(lower(x['wins'], x['played']) for x in rows)/len(rows) if rows else general
        priority_rate = lower(target['wins'], target['played']) if target else match
        overlap = len({x['name'] for x in rows})/max(1, len(targets))
        return (.55*match+.25*priority_rate+.20*general
                +.08*overlap+.04*(r['policy']==policy)+.02*r['selected'])

    choices=[r for r in compatible(memory,fixed,energy,focus) if eligible(r)]
    representatives={}
    for r in choices:
        k = key(r['cards'])
        if k not in representatives or evidence_rank(r) > evidence_rank(representatives[k]):
            representatives[k] = r
    legal={k:r for k,r in representatives.items() if k not in excluded and (valid is None or valid(r['cards']))}
    if not legal:return []
    # Only a selected representative is eligible for the historical champion slot.
    # A later unfavorable confirmation supersedes earlier lucky triage.
    best_context = max(relevance(r) for r in legal.values())
    relevant = [r for r in legal.values() if relevance(r) == best_context]
    champions = [r for r in relevant if r['selected']] or relevant
    champion=max(champions,key=lambda r:(context_score(r),r['games'],key(r['cards'])))
    chosen=[champion];legal.pop(key(champion['cards']))
    anchors=[dict(k) for k in excluded]+[champion['cards']]
    def dist(a,b):
        return sum(abs(a.get(k,0)-b.get(k,0)) for k in a.keys()|b.keys())/2
    while legal and len(chosen)<limit:
        # Up to 0.06 score for a genuinely different four-copy alternative.
        # Soft diversity: never disqualify a strong near neighbor.
        def rank(item):
            k,r=item
            diversity=min(dist(r['cards'],a) for a in anchors)
            return (relevance(r),context_score(r)+.015*min(4,diversity),r['games'],k)
        k,r=max(legal.items(),key=rank)
        chosen.append(r);anchors.append(r['cards']);legal.pop(k)
    return chosen


def next_evolution_seed(memory, seed):
    """Keep all three quick-evolution phases clear of recorded simulation blocks."""
    offsets = (40_000_000, 60_000_000, 80_000_000)
    used = set()
    for row in memory['records']:
        stamp = row.get('seed')
        if stamp is None:
            continue
        used.add(stamp)
        if row.get('stage') == 'evolution_validation':
            used.update(stamp - offsets[-1] + phase for phase in offsets)
    # Convert forbidden intervals to starting seeds, then jump over conflicts.
    for center in sorted(stamp - phase for stamp in used for phase in offsets):
        if abs(seed - center) < 110_000:
            seed = center + 110_000
    return seed

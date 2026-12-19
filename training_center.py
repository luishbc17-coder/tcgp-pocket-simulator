"""Policy-search training, with independent deck pools and seed blocks.
No uploaded code is executed. Observations are not counterfactual labels.
"""
from collections import Counter
from dataclasses import replace
from hashlib import sha256
import json
import random
from batch_runner import run_technical_batch
from battle_engine import validate_deck
from deck_identity import describe_selection
from gameplay_catalog import evolution_line_map
from matchup_compatibility import load_compiled_deck
from evolution_statistics import compare
from training_agent import Profile,CONTROL,TrainingPilot,active_profile,effective_key
from training_memory import BalancedMemory, valid_record, MAX_SITUATIONS
from bisect import bisect_right

from memory_versions import PROFILE_MEMORY_VERSION as VERSION, SUPPORTED_TRAINING_MEMORY_VERSIONS
MAX_GAMES=100_000

def signature(d): return describe_selection(d)['signature']
def identity(d):
    x=describe_selection(d); return {k:x[k] for k in ('name','cards','energy_types')}
def profile_key(p): return json.dumps(p.export(),sort_keys=True,separators=(',',':'))
def parse_imports(reports):
    """Historical reports are evidence/warm starts, not training or holdout wins."""
    decks={}; evidence=[]; starts=[]; resumed=[]; blocks=[]; situations=BalancedMemory(MAX_SITUATIONS); seen=set(); archive={}; labels={}; action_labels={}; action_package={}
    def add(d):
        if not isinstance(d,dict): return
        try:
            d=identity(d)
            if sum(d['cards'].values())==20: decks[signature(d)]=d
        except (ValueError,TypeError,KeyError): pass
    def block(lo,hi):
        if type(lo) is int and type(hi) is int and 0<=lo<=hi: blocks.append([lo,hi])
    for r in reports:
        if not isinstance(r,dict): continue
        kind=r.get('kind')
        if kind=='pilot_training_memory' and r.get('version') in SUPPORTED_TRAINING_MEMORY_VERSIONS:
            for d in r.get('decks',[]):add(d)
            own_blocks=[]
            for b in r.get('used_seed_blocks',[]):
                if isinstance(b,list) and len(b)==2:
                    block(*b)
                    if all(type(x) is int for x in b) and 0<=b[0]<=b[1]:own_blocks.append(b)
            own_blocks.sort(); lows=[b[0] for b in own_blocks]
            session='legacy-'+sha256(json.dumps(own_blocks).encode()).hexdigest()[:12]
            def preserve(data,status='inconclusive',source='importado'):
                try:
                    p=Profile(**data)
                    if active_profile(p):
                        resumed.append(p);archive.setdefault(effective_key(p),dict(profile=p.export(),validation_status=status,source=source))
                except (TypeError,ValueError):pass
            preserve(r.get('profile'),r.get('validation_status','inconclusive'),session)
            for entry in r.get('champions',[])[:32]:
                if isinstance(entry,dict):preserve(entry.get('profile'),entry.get('validation_status','inconclusive'),entry.get('source','importado'))
            for data in r.get('initial_profiles',[])[:12]:
                try: starts.append(Profile(**data))
                except (TypeError,ValueError):pass
            for s in r.get('situations',[]):
                if not valid_record(s):continue
                if 'session' not in s:
                    ix=bisect_right(lows,s.get('seed',-1) if type(s.get('seed')) is int else -1)-1
                    marker=own_blocks[ix][0] if ix>=0 and s.get('seed',-1)<=own_blocks[ix][1] else '?'
                    s=dict(s,session=session,generation=f'bloco {marker}')
                situations.add(s)
            for e in r.get('evidence',[]):
                if isinstance(e,dict) and e not in evidence and len(evidence)<1000:evidence.append(e)
            for c in r.get('counterfactual_labels',[])[:1000]:
                if isinstance(c,dict) and c.get('id') and c.get('status')=='verified':labels.setdefault(c['id'],c)
            for c in r.get('action_labels',[])[-50000:]:
                if isinstance(c,dict) and c.get('id') and c.get('status')=='verified' and c.get('verified'):action_labels.setdefault(c['id'],c)
            if not action_package and r.get('action_model'):
                try:
                    from action_learning import validate_model
                    validate_model(r['action_model']); p=Profile(**r.get('action_model_profile',r['profile']))
                    action_package=dict(action_model=r['action_model'],action_model_profile=p.export(),action_model_status=r.get('action_model_status','inconclusive'),action_model_archive=r.get('action_model_archive',[]))
                except (ValueError,TypeError,KeyError):pass
            continue
        digest=sha256(json.dumps(r,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
        if digest in seen:continue
        seen.add(digest)
        if kind=='pilot_training_report':
            for d in r.get('training_decks',[])+r.get('validation_decks',[]):add(d)
            for b in r.get('used_seed_blocks',[]):
                if isinstance(b,list) and len(b)==2:block(*b)
            try:
                p=Profile(**r.get('selected'))
                if active_profile(p):
                    resumed.append(p);archive.setdefault(effective_key(p),dict(profile=p.export(),validation_status=(r.get('holdout') or {}).get('status','inconclusive'),source=digest))
            except (TypeError,ValueError):pass
            continue
        if kind in ('pilot_fixed_decks','pilot_factorial_ablation'):
            add(r.get('deck')); [add(d) for d in r.get('opponents',{}).values()]
            screens=r.get('screens',{})
            for s in list(screens.values())+list((r.get('holdout') or {}).get('screens',{}).values()):
                for row in s.get('rivals',[]):
                    rs=row.get('round_seed'); n=row.get('played')
                    if type(rs) is int and type(n) is int and n>0:block(rs,rs+n-1)
            if kind=='pilot_factorial_ablation':
                cases=[x.get('decision_counterfactual') or {} for x in r.get('replay_cases',[]) if x.get('verified')]
                reversals=Counter(x.get('decision') for x in cases if x.get('status')=='verified' and x.get('actual')=='right' and x.get('counterfactual')=='left')
                fx=r.get('factorial_effects') or {}
                # Use historical evidence to bias initialization, never as verified training labels.
                if reversals.get('retreat') or fx.get('M',0)<0: starts.append(Profile(margin=48,damage_guard=1.,damage_weight=1.5,future_weight=.5,cost_weight=1.5))
                if fx.get('E',0)<0: starts.append(Profile(mobility=False,energy=True,energy_margin=48))
                verified_cases=[]
                for x in r.get('replay_cases',[]):
                    c=x.get('decision_counterfactual') or {}
                    if x.get('verified') and c.get('status')=='verified':
                        verified_cases.append(dict(rival=x.get('rival'),seed=x.get('seed'),**{k:c.get(k) for k in ('decision','turn','chosen','legacy','chosen_index','legacy_index','actual','counterfactual')}))
                evidence.append(dict(source=digest,kind=kind,deck=(r.get('deck') or {}).get('name'),factorial=fx,reversed_cases=dict(reversals),verified_cases=verified_cases))
            else:evidence.append(dict(source=digest,kind=kind,deck=(r.get('deck') or {}).get('name')))
        elif isinstance(r.get('cards'),dict):add(r)
        elif 'finalists' in r:
            for i,f in enumerate(r['finalists']):add(dict(name=f'Finalista {i} · {r.get("objective", "")}',cards=f.get('cards'),energy_types=r.get('energy_types')))
            for field,nfield in [('search_seed','search_games_per_rival'),('intermediate_seed','intermediate_games_per_rival'),('validation_seed','validation_games_per_rival')]:
                rs,n=r.get(field),r.get(nfield)
                if type(rs) is int and type(n) is int and n>0:block(rs,rs+100000+5000+n)
    # Observations may suggest an exploratory starting point, never a proven action label.
    if any(s.get('outcome')=='right' and s.get('decision') in ('mobility','retreat') and
           type(s.get('chosen_index')) is int and s['chosen_index']>0 for s in situations.records.values()):
        starts.append(Profile(margin=56,damage_guard=1.,damage_weight=1.5,cost_weight=1.5))
    return dict(decks=list(decks.values()),profiles=list(dict.fromkeys(resumed+starts)),seed_blocks=sorted({tuple(b) for b in blocks}),situations=situations.values(),evidence=evidence[:1000],champions=list(archive.values())[:32],counterfactual_labels=list(labels.values())[:1000],action_labels=list(action_labels.values())[-50000:],action_package=action_package)

def _pairs(pool,rotation=0):
    # Rotate directed opponents across generations, but never inside comparisons.
    shift=1+rotation%(len(pool)-1)
    return [(a,pool[(i+shift)%len(pool)]) for i,a in enumerate(pool)]

def _mutate(p,rng):
    d=p.export(); keys=['mobility','energy','trainer']
    if p.mobility:keys+=['margin','damage_guard']
    if p.energy:keys+=['energy_margin']
    if p.energy or p.mobility:keys+=['damage_weight','threat_weight','future_weight','cost_weight']
    if p.trainer:keys+=['copycat_margin','heal_priority']
    key=rng.choice(keys)
    if key in ('mobility','energy','trainer','heal_priority'):d[key]=not d[key]
    elif key in ('margin','energy_margin'): d[key]=max(16 if key=='margin' else 0,min(100,d[key]+rng.choice([-32,-16,16,32])))
    elif key=='copycat_margin':d[key]=max(1,min(5,d[key]+rng.choice([-2,-1,1,2])))
    else:
        lo,hi={'damage_guard':(0,1),'damage_weight':(.5,2),'threat_weight':(.4,1.5),'future_weight':(.2,1.5),'cost_weight':(.5,2)}[key]
        d[key]=round(max(lo,min(hi,d[key]+rng.choice([-.5,-.25,.25,.5]))),2)
    if not any(d[k] for k in ('mobility','energy','trainer')):d['trainer']=True
    return Profile(**d)

def _outcome_key(s):
    return tuple(tuple(r['round_outcomes']) for r in s['rivals'])

def _guided_profile(p,labels):
    # Counterfactual preference is only a search direction, not a causal rule.
    counts=Counter(c.get('decision') for c in labels if c.get('status')=='verified' and c.get('actual')!='left' and c.get('counterfactual')=='left' and (c.get('decision')=='energy' or (c.get('decision')=='retreat' and c.get('chosen_index') not in (None,0) and c.get('alternative_index') in (None,0))))
    if counts['retreat']>counts['energy'] and p.mobility:return replace(p,margin=min(100,p.margin+16),damage_guard=min(1.,p.damage_guard+.1))
    if counts['energy'] and p.energy:return replace(p,energy_margin=min(100,p.energy_margin+16))
    return p

def train(train_decks, validation_decks, gameplay, *, games=128,generations=3,seed=39571041,situation_limit=10000,imports=None,rival_mode='strategic',progress=None,audit_cases=0,rotate=True):
    if type(games) is not int or not 4<=games<=1000 or games%4:raise ValueError('Partidas: múltiplo de 4, entre 4 e 1000')
    if type(generations) is not int or not 1<=generations<=10:raise ValueError('Gerações: 1 a 10')
    if type(seed) is not int or not 0<=seed<=2_000_000_000:raise ValueError('Semente inválida')
    if type(situation_limit) is not int or not 0<=situation_limit<=MAX_SITUATIONS:raise ValueError('Limite de situações inválido')
    if rival_mode not in ('strategic','decision_v0921'):raise ValueError('Agente rival inválido')
    t=[identity(x) for x in train_decks]; v=[identity(x) for x in validation_decks]
    if not 2<=len(t)<=6 or not 2<=len(v)<=4:raise ValueError('Escolha 2–6 decks de treino e 2–4 de confirmação')
    ids=[signature(x) for x in t+v]
    if len(set(ids))!=len(ids):raise ValueError('Listas repetidas ou compartilhadas entre treino e validação')
    # Stronger than signature: reject same card list under a different energy zone.
    if {tuple(sorted(d['cards'].items())) for d in t}&{tuple(sorted(d['cards'].items())) for d in v}:raise ValueError('Mesmas cartas em treino e confirmação')
    if type(audit_cases) is not int or not 0<=audit_cases<=4:raise ValueError('Auditorias por geração: 0 a 4')
    if audit_cases and rival_mode!='strategic':raise ValueError('Auditoria contrafactual exige rival Estratégica')
    total=games*(4*len(t)*generations+2*len(v))
    if total+2*audit_cases*generations>MAX_GAMES:raise ValueError('Orçamento superior a 100.000 partidas')
    imp=imports or parse_imports([]); old_blocks=imp['seed_blocks']; new_blocks=[]
    for g,pool in [(g,t) for g in range(generations)]+[(100,v)]:
        for i in range(len(pool)):
            lo=seed+g*100000+i*2000;hi=lo+games-1
            if any(lo<=b and a<=hi for a,b in old_blocks):raise ValueError('Semente sobrepõe experimento importado; escolha outra semente')
            new_blocks.append((lo,hi))
    compiled={signature(d):load_compiled_deck(d,gameplay) for d in t+v}
    for d in t+v:validate_deck(compiled[signature(d)],tuple(d['energy_types']))
    line=evolution_line_map(gameplay); rng=random.Random(seed+92312)
    memory=BalancedMemory(situation_limit,imp['situations']); imported_ids=set(memory.records); imported_count=len(memory)
    memory.observed=memory.evicted=0
    labels=list(imp.get('counterfactual_labels',[])); audit_history=[]; audit_runs=0; redundant=0; repeated=set()
    attempted=completed=0; history=[]; champion=CONTROL; best_experimental=Profile(); starts=list(imp['profiles']); errors=[]; observed=0
    def evaluate(profile,pool,g,record):
        nonlocal attempted,completed,observed
        rows=[]
        for i,(a,b) in enumerate(_pairs(pool,g if rotate and g!=100 else 0)):
            sa,sb=signature(a),signature(b);rs=seed+g*100000+i*2000
            def sink(round_seed,round_index,outcome,records):
                nonlocal observed
                observed+=len(records)
                for j,s in enumerate(records):
                    ident=sha256(f'{sa}:{sb}:{rival_mode}:{round_seed}:{profile_key(profile)}:{j}'.encode()).hexdigest()
                    memory.add(dict(id=ident,deck=sa,rival=sb,seed=round_seed,session=str(seed),generation=g+1,profile=profile.export(),rival_mode=rival_mode,outcome=outcome,**s))
            enabled=active_profile(profile)
            factory=(lambda l:TrainingPilot(l,profile,record=record and situation_limit>0)) if enabled else None
            r=run_technical_batch(compiled[sa],compiled[sb],tuple(a['energy_types']),tuple(b['energy_types']),line_map=line,games=games,seed=rs,keep_replay=False,collect_details=False,collect_outcomes=True,
                agent_modes=('strategic',rival_mode),agent_factories=(factory,None),experience_sink=sink if record else None,
                progress=(lambda n,total_batch:progress(attempted+n,total)) if progress else None)
            attempted+=games;completed+=r['completed'];errors.extend(dict(generation=g,profile=profile.export(),deck=a['name'],rival=b['name'],**e) for e in r['errors'])
            rows.append(dict(name=f'{a["name"]} × {b["name"]} [{i}]',round_seed=rs,played=r['completed'],wins=r['outcomes']['left'],draws=r['outcomes']['draw'],losses=r['outcomes']['right'],round_outcomes=r['round_outcomes'],failed=r['failed'],not_attempted=r['not_attempted'],elapsed_seconds=r['elapsed_seconds']))
            if progress:progress(attempted,total)
        return dict(rivals=rows,games=sum(r['played'] for r in rows),wins=sum(r['wins'] for r in rows))
    def valid(s,pool):return s['games']==games*len(pool) and all(not r['failed'] and not r['not_attempted'] for r in s['rivals'])
    for g in range(generations):
        candidates=[CONTROL]; keys={effective_key(CONTROL)}
        def offer(p):
            k=effective_key(p)
            if len(candidates)<4 and active_profile(p) and k not in keys and (k not in repeated or p==best_experimental):
                candidates.append(p);keys.add(k)
        if g==0:
            for p in starts[:2]:offer(p)
            if len(starts)<2 and starts:offer(_guided_profile(starts[0],labels))
            offer(replace(starts[0] if starts else Profile(),trainer=True))
            offer(Profile(mobility=False,energy=True,energy_margin=48))
            offer(Profile(energy=True,margin=48))
        else:
            offer(best_experimental)
            # Always challenge the elite with an enabled-module change, not an
            # inactive parameter. Rotate archived profiles and trainer variants.
            offer(_guided_profile(best_experimental,labels))
            if g%2==1 or len(candidates)<3:offer(replace(best_experimental,trainer=not best_experimental.trainer))
            if starts:offer(starts[(g-1)%len(starts)])
        for _ in range(100):
            if len(candidates)==4:break
            offer(_mutate(best_experimental,rng))
        for p in (Profile(trainer=True,mobility=False),Profile(energy=True),Profile(mobility=False,energy=True),Profile(margin=80,trainer=True)):
            offer(p)
        if len(candidates)<4:
            repeated.clear()
            for _ in range(1000):
                if len(candidates)==4:break
                offer(_mutate(best_experimental,rng))
        assert len(candidates)==4
        rows=[]
        for p in candidates:
            s=evaluate(p,t,g,True);rows.append(dict(profile=p.export(),screen=s))
        control=rows[0]['screen']; comparable=[]; outcome_seen={}
        for i,r in enumerate(rows):
            s=r['screen']; k=_outcome_key(s); r['same_outcomes_as']=outcome_seen.get(k) if valid(s,t) else None
            if valid(s,t):outcome_seen.setdefault(k,i)
            if i and r['same_outcomes_as'] is not None:redundant+=1
            r['comparison']=compare(s,control,comparisons=3) if i and valid(s,t) and valid(control,t) else None
            if r['comparison'] is not None: comparable.append((i,r))
        if comparable:
            ix,best=max(comparable,key=lambda ir:(ir[1]['screen']['wins'],min(x['wins']/x['played'] for x in ir[1]['screen']['rivals']),-sum((candidates[ir[0]].mobility,candidates[ir[0]].energy,candidates[ir[0]].trainer)),-ir[0]))
            best_experimental=candidates[ix];champion=best_experimental if best['screen']['wins']>control['wins'] else CONTROL
        else:champion=CONTROL
        repeated={effective_key(candidates[i]) for i,r in enumerate(rows) if i and r['same_outcomes_as'] is not None and candidates[i]!=best_experimental}
        if audit_cases and comparable and rival_mode=='strategic':
            from training_counterfactual import replay_preference
            chosen_screen=rows[ix]['screen']; pairs=_pairs(t,g if rotate else 0)
            options=[]
            for j,(x,y) in enumerate(zip(chosen_screen['rivals'],control['rivals'])):
                if not valid(chosen_screen,t) or not valid(control,t):break
                for k,(u,w) in enumerate(zip(x['round_outcomes'],y['round_outcomes'])):
                    if (u=='left')!=(w=='left'):options.append((j,k,u,w))
            rng.shuffle(options)
            # Include both directions when available, not just selected losses.
            chosen_cases=[]
            for direction in ('right','left'):
                match=next((z for z in options if (z[2]=='left')==(direction=='left')),None)
                if match is not None and len(chosen_cases)<audit_cases:chosen_cases.append(match)
            for z in options:
                if len(chosen_cases)>=audit_cases:break
                if z not in chosen_cases:chosen_cases.append(z)
            for j,k,u,w in chosen_cases:
                a,b=pairs[j]; sa,sb=signature(a),signature(b); rs=chosen_screen['rivals'][j]['round_seed']
                c=replay_preference(compiled[sa],compiled[sb],tuple(a['energy_types']),tuple(b['energy_types']),line,rs,k,best_experimental)
                audit_runs+=c.get('runs_attempted',0)
                c.update(id=sha256(f'{sa}:{sb}:{rs}:{k}:{profile_key(best_experimental)}'.encode()).hexdigest(),generation=g+1,session=str(seed),deck=sa,rival=sb,seed=rs+k,profile=best_experimental.export(),expected=u)
                if c.get('status')=='verified' and c.get('actual')!=u:c['status']='outcome_mismatch'
                audit_history.append(c)
                if c.get('status')=='verified' and c.get('actual')!=c.get('counterfactual'):labels.append(c)
        history.append(dict(generation=g+1,candidates=rows,champion=champion.export(),best_experimental=best_experimental.export()))
    selected=best_experimental # even if no positive training signal, evaluate explicitly as experimental
    base=evaluate(CONTROL,v,100,False); final=evaluate(selected,v,100,False)
    comparison=compare(final,base,comparisons=1+len(v)) if valid(final,v) and valid(base,v) else None
    status='incomplete' if comparison is None else 'positive_signal' if comparison['lower']>0 else 'negative_signal' if comparison['upper']<0 else 'inconclusive'
    evidence=imp['evidence']; used=sorted(set(old_blocks+new_blocks))
    # Keep only an independently positive profile as preferred warm start; otherwise keep experimental candidate explicitly tagged.
    archived={effective_key(Profile(**x['profile'])):x for x in imp.get('champions',[]) if isinstance(x,dict)}
    archived[effective_key(selected)]=dict(profile=selected.export(),validation_status=status,source=str(seed))
    model=dict(kind='pilot_training_memory',version=VERSION,profile=selected.export(),validation_status=status,
        decks=list({signature(d):d for d in imp['decks']+t+v}.values()),used_seed_blocks=[list(x) for x in used],evidence=evidence,situations=memory.values(),champions=list(archived.values())[-32:],counterfactual_labels=labels[-1000:],action_labels=imp.get("action_labels",[]),**imp.get("action_package",{}))
    return dict(kind='pilot_training_report',version=VERSION,training_decks=t,validation_decks=v,validation_previously_seen=[d['name'] for d in v if tuple(sorted(d['cards'].items())) in {tuple(sorted(x['cards'].items())) for x in imp['decks']}],seed=seed,rival_mode=rival_mode,
        configured=total,charged=attempted,completed=completed,errors=errors,generations=history,selected=selected.export(),
        training_champion=champion.export(),holdout=dict(seed=seed+100*100000,control=base,candidate=final,comparison=comparison,status=status),
        situations_imported=imported_count,situations_saved=len(memory),situations_new=sum(k not in imported_ids for k in memory.records),recorded_decisions_observed=observed,memory_summary=memory.summary(),redundant_outcome_candidates=redundant,counterfactual_audits=audit_history,counterfactual_games_attempted=audit_runs,rotating_opponents=rotate,
        initial_profiles=[p.export() for p in starts],used_seed_blocks=[list(x) for x in used],imported_evidence=evidence,memory=model,note='Memória estratificada e preferências contrafactuais orientam propostas de mutação; não é treinamento supervisionado por estado. Treino por busca de parâmetros e vitórias em listas fixas; registros de decisão são observacionais, não rótulos ótimos. Confirmação não alimenta a busca. Decks distintos por composição não garantem arquétipos inéditos. Sem promoção automática.')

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
from training_agent import Profile,CONTROL,TrainingPilot

VERSION='0.9.21.2'; MAX_SITUATIONS=100_000; MAX_GAMES=100_000

def signature(d): return describe_selection(d)['signature']
def identity(d):
    x=describe_selection(d); return {k:x[k] for k in ('name','cards','energy_types')}
def profile_key(p): return json.dumps(p.export(),sort_keys=True,separators=(',',':'))
def parse_imports(reports):
    """Historical reports are evidence/warm starts, not training or holdout wins."""
    decks={}; evidence=[]; starts=[]; resumed=[]; blocks=[]; situations={}; seen=set()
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
        digest=sha256(json.dumps(r,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
        if digest in seen:continue
        seen.add(digest); kind=r.get('kind')
        if kind=='pilot_training_memory' and r.get('version')==VERSION:
            for d in r.get('decks',[]):add(d)
            for b in r.get('used_seed_blocks',[]):
                if isinstance(b,list) and len(b)==2:block(*b)
            try: resumed.append(Profile(**r.get('profile')))
            except (TypeError,ValueError):pass
            for data in r.get('initial_profiles',[])[:12]:
                try: starts.append(Profile(**data))
                except (TypeError,ValueError):pass
            for s in r.get('situations',[]):
                if len(situations)>=MAX_SITUATIONS:break
                if isinstance(s,dict) and isinstance(s.get('id'),str) and isinstance(s.get('state'),dict) and isinstance(s.get('alternatives'),list):situations.setdefault(s['id'],s)
            for e in r.get('evidence',[]):
                if isinstance(e,dict) and e not in evidence and len(evidence)<1000:evidence.append(e)
        elif kind in ('pilot_fixed_decks','pilot_factorial_ablation'):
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
           type(s.get('chosen_index')) is int and s['chosen_index']>0 for s in situations.values()):
        starts.append(Profile(margin=56,damage_guard=1.,damage_weight=1.5,cost_weight=1.5))
    return dict(decks=list(decks.values()),profiles=list(dict.fromkeys(resumed+starts)),seed_blocks=sorted({tuple(b) for b in blocks}),situations=list(situations.values()),evidence=evidence[:1000])

def _pairs(pool):
    # Cycle gives equal representation as both focal deck and opponent.
    return [(a,pool[(i+1)%len(pool)]) for i,a in enumerate(pool)]

def _mutate(p,rng):
    d=p.export(); key=rng.choice(list(d));
    if key in ('mobility','energy'):d[key]=not d[key]
    elif key in ('margin','energy_margin'): d[key]=max(16 if key=='margin' else 0,min(100,d[key]+rng.choice([-16,-8,8,16])))
    else:
        lo,hi={'damage_guard':(0,1),'damage_weight':(.5,2),'threat_weight':(.4,1.5),'future_weight':(.2,1.5),'cost_weight':(.5,2)}[key]
        d[key]=round(max(lo,min(hi,d[key]+rng.choice([-.25,-.15,.15,.25]))),2)
    if not d['mobility'] and not d['energy']:d['mobility']=True
    return Profile(**d)

def train(train_decks, validation_decks, gameplay, *, games=128,generations=3,seed=39571041,situation_limit=10000,imports=None,rival_mode='strategic',progress=None):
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
    total=games*(4*len(t)*generations+2*len(v))
    if total>MAX_GAMES:raise ValueError('Orçamento superior a 100.000 partidas')
    imp=imports or parse_imports([]); old_blocks=imp['seed_blocks']; new_blocks=[]
    for g,pool in [(g,t) for g in range(generations)]+[(100,v)]:
        for i in range(len(pool)):
            lo=seed+g*100000+i*2000;hi=lo+games-1
            if any(lo<=b and a<=hi for a,b in old_blocks):raise ValueError('Semente sobrepõe experimento importado; escolha outra semente')
            new_blocks.append((lo,hi))
    compiled={signature(d):load_compiled_deck(d,gameplay) for d in t+v}
    for d in t+v:validate_deck(compiled[signature(d)],tuple(d['energy_types']))
    line=evolution_line_map(gameplay); rng=random.Random(seed+92312)
    memory={s['id']:s for s in imp['situations'][:situation_limit]}; imported_count=len(memory)
    attempted=completed=0; history=[]; champion=CONTROL; best_experimental=Profile(); starts=list(imp['profiles']); errors=[]; observed=0
    def evaluate(profile,pool,g,record):
        nonlocal attempted,completed,observed
        rows=[]
        for i,(a,b) in enumerate(_pairs(pool)):
            sa,sb=signature(a),signature(b);rs=seed+g*100000+i*2000
            def sink(round_seed,round_index,outcome,records):
                nonlocal observed
                observed+=len(records)
                for j,s in enumerate(records):
                    if len(memory)>=situation_limit:break
                    ident=sha256(f'{sa}:{sb}:{rival_mode}:{round_seed}:{profile_key(profile)}:{j}'.encode()).hexdigest()
                    memory.setdefault(ident,dict(id=ident,deck=sa,rival=sb,seed=round_seed,profile=profile.export(),rival_mode=rival_mode,outcome=outcome,**s))
            enabled=profile.mobility or profile.energy
            factory=(lambda l:TrainingPilot(l,profile,record=record and len(memory)<situation_limit)) if enabled else None
            r=run_technical_batch(compiled[sa],compiled[sb],tuple(a['energy_types']),tuple(b['energy_types']),line_map=line,games=games,seed=rs,keep_replay=False,collect_details=False,collect_outcomes=True,
                agent_modes=('strategic',rival_mode),agent_factories=(factory,None),experience_sink=sink if record else None,
                progress=(lambda n,total_batch:progress(attempted+n,total)) if progress else None)
            attempted+=games;completed+=r['completed'];errors.extend(dict(generation=g,profile=profile.export(),deck=a['name'],rival=b['name'],**e) for e in r['errors'])
            rows.append(dict(name=f'{a["name"]} × {b["name"]} [{i}]',round_seed=rs,played=r['completed'],wins=r['outcomes']['left'],draws=r['outcomes']['draw'],losses=r['outcomes']['right'],round_outcomes=r['round_outcomes'],failed=r['failed'],not_attempted=r['not_attempted'],elapsed_seconds=r['elapsed_seconds']))
            if progress:progress(attempted,total)
        return dict(rivals=rows,games=sum(r['played'] for r in rows),wins=sum(r['wins'] for r in rows))
    def valid(s,pool):return s['games']==games*len(pool) and all(not r['failed'] and not r['not_attempted'] for r in s['rivals'])
    for g in range(generations):
        candidates=[CONTROL]
        # A previous export is a warm start, not a promoted policy.
        initial=[champion,best_experimental] if g else starts[:2]+[Profile(),Profile(mobility=False,energy=True),Profile(energy=True,margin=48)]
        for p in initial:
            if p not in candidates and (p.mobility or p.energy):candidates.append(p)
            if len(candidates)==4:break
        while len(candidates)<4:
            p=_mutate(best_experimental,rng)
            if p not in candidates:candidates.append(p)
        rows=[]
        for p in candidates:
            s=evaluate(p,t,g,True);rows.append(dict(profile=p.export(),screen=s))
        control=rows[0]['screen']; comparable=[]
        for i,r in enumerate(rows):
            s=r['screen'];r['comparison']=compare(s,control,comparisons=3) if i and valid(s,t) and valid(control,t) else None
            if r['comparison'] is not None: comparable.append((i,r))
        if comparable:
            ix,best=max(comparable,key=lambda ir:(ir[1]['screen']['wins'],min(x['wins']/x['played'] for x in ir[1]['screen']['rivals']),-ir[0]))
            best_experimental=candidates[ix];champion=best_experimental if best['screen']['wins']>control['wins'] else CONTROL
        else:champion=CONTROL
        history.append(dict(generation=g+1,candidates=rows,champion=champion.export(),best_experimental=best_experimental.export()))
    selected=best_experimental # even if no positive training signal, evaluate explicitly as experimental
    base=evaluate(CONTROL,v,100,False); final=evaluate(selected,v,100,False)
    comparison=compare(final,base,comparisons=1+len(v)) if valid(final,v) and valid(base,v) else None
    status='incomplete' if comparison is None else 'positive_signal' if comparison['lower']>0 else 'negative_signal' if comparison['upper']<0 else 'inconclusive'
    evidence=imp['evidence']; used=sorted(set(old_blocks+new_blocks))
    # Keep only an independently positive profile as preferred warm start; otherwise keep experimental candidate explicitly tagged.
    model=dict(kind='pilot_training_memory',version=VERSION,profile=selected.export(),validation_status=status,
        decks=list({signature(d):d for d in imp['decks']+t+v}.values()),used_seed_blocks=[list(x) for x in used],evidence=evidence,situations=list(memory.values()))
    return dict(kind='pilot_training_report',version=VERSION,training_decks=t,validation_decks=v,validation_previously_seen=[d['name'] for d in v if signature(d) in {signature(x) for x in imp['decks']}],seed=seed,rival_mode=rival_mode,
        configured=total,charged=attempted,completed=completed,errors=errors,generations=history,selected=selected.export(),
        training_champion=champion.export(),holdout=dict(seed=seed+100*100000,control=base,candidate=final,comparison=comparison,status=status),
        situations_imported=imported_count,situations_saved=len(memory),situations_new=len(memory)-imported_count,recorded_decisions_observed=observed,
        initial_profiles=[p.export() for p in starts],used_seed_blocks=[list(x) for x in used],imported_evidence=evidence,memory=model,note='Treino por busca de parâmetros e vitórias em listas fixas; registros de decisão são observacionais, não rótulos ótimos. Confirmação não alimenta a busca. Decks distintos por composição não garantem arquétipos inéditos. Sem promoção automática.')

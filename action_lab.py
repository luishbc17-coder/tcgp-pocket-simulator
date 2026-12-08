"""Train action preferences from verified interventions and hold out decks/seeds.
Separate from the historical evolutionary training pipeline. Portable JSON only.
"""
from collections import Counter,defaultdict
from hashlib import sha256
from random import Random
from bisect import bisect_right
import json
from training_agent import Profile,TrainingPilot
from training_center import identity,signature,profile_key,_pairs
from battle_engine import validate_deck
from gameplay_catalog import evolution_line_map
from matchup_compatibility import load_compiled_deck
from batch_runner import run_technical_batch
from evolution_statistics import compare
from action_learning import VERSION,ActionPilot,fit,validate_model,MIN_LABELS
from action_replay import collect_pair

MAX_GAMES=100_000
MAX_LABELS=20_000

def read_memory(m):
    if not isinstance(m,dict) or m.get('kind')!='pilot_training_memory' or m.get('version') not in ('0.9.21.2','0.9.21.3',VERSION):raise ValueError('Importe uma memória de treinamento compatível')
    Profile(**m['profile'])
    for k in ('decks','situations','used_seed_blocks'):
        if not isinstance(m.get(k),list):raise ValueError('Memória inválida: '+k)
    if len(m['situations'])>100_000:raise ValueError('Memória acima de 100 mil registros')
    if any(not isinstance(b,list) or len(b)!=2 or any(type(i) is not int for i in b) or not 0<=b[0]<=b[1] for b in m['used_seed_blocks']):raise ValueError('Blocos de sementes inválidos')
    return m

def _fresh(blocks,lo,hi):
    if any(lo<=b and a<=hi for a,b in blocks):raise ValueError('Semente sobrepõe memória importada; escolha outra')

def _unique_decks(ds):
    d=[identity(x) for x in ds]
    if len({tuple(sorted(x['cards'].items())) for x in d})!=len(d):raise ValueError('Listas repetidas, mesmo com zonas diferentes')
    return d

def _historical(memory,allowed,limit,rng):
    # Stratified selection among real observed games, NOT labels inferred from outcomes.
    # A unique source block recovers original seating and first-player parity.
    if not limit:return []
    blocks=sorted(set(tuple(x) for x in memory['used_seed_blocks']))
    groups=defaultdict(dict); seen=set()
    for s in memory['situations']:
        if not isinstance(s,dict) or s.get('deck') not in allowed or s.get('rival') not in allowed or s.get('rival_mode')!='strategic':continue
        k={'retreat':'retreat','energy_projection':'energy'}.get(s.get('decision'))
        if not k or s.get('alternatives_total',0)<2 or type(s.get('seed')) is not int:continue
        try:p=Profile(**s['profile'])
        except (ValueError,TypeError,KeyError):continue
        if not getattr(p,'mobility' if k=='retreat' else 'energy'):continue
        hits=[(a,b) for a,b in blocks if a<=s['seed']<=b]
        if len(hits)!=1:continue
        start=hits[0][0];key=(s['deck'],s['rival'],s['seed'])
        if key in seen:continue
        seen.add(key);groups[(s['deck'],s['rival'],k)][key]=(s['deck'],s['rival'],start,s['seed']-start,p,k,s.get('outcome'))
    rows=[list(g.values()) for g in groups.values()];rng.shuffle(rows)
    for g in rows:rng.shuffle(g)
    out=[]
    while rows and len(out)<limit:
        remaining=[]
        for g in rows:
            if g and len(out)<limit:out.append(g.pop())
            if g:remaining.append(g)
        rows=remaining
    return out

def _compile(ds,gameplay):
    c={signature(d):load_compiled_deck(d,gameplay) for d in ds}
    for d in ds:validate_deck(c[signature(d)],tuple(d['energy_types']))
    return c

def _benchmark(pairs,compiled,line,profile,model,games,seed,rival_profile=None,progress=None):
    screens={};errors=[];counts=Counter();completed=0;attempted=0
    for name in ('strategic','champion','learned'):
        rows=[]
        for i,(a,b) in enumerate(pairs):
            sa,sb=signature(a),signature(b);rs=seed+i*2000
            left=(None if name=='strategic' else (lambda l:TrainingPilot(l,profile,record=False)) if name=='champion' else (lambda l:ActionPilot(l,profile,model)))
            right=(lambda l:TrainingPilot(l,rival_profile,record=False)) if rival_profile else None
            r=run_technical_batch(compiled[sa],compiled[sb],tuple(a['energy_types']),tuple(b['energy_types']),line_map=line,games=games,seed=rs,keep_replay=False,collect_details=False,collect_outcomes=True,agent_modes=('strategic','strategic'),agent_factories=(left,right))
            if name=='learned':counts.update({k:v for k,v in r['pilot_counts']['left'].items() if k.endswith(('_compared','_overrides'))})
            attempted+=games;completed+=r['completed'];errors.extend(dict(policy=name,deck=a['name'],rival=b['name'],**e) for e in r['errors'])
            rows.append(dict(name=f'{a["name"]} × {b["name"]} [{i}]',round_seed=rs,played=r['completed'],wins=r['outcomes']['left'],draws=r['outcomes']['draw'],losses=r['outcomes']['right'],round_outcomes=r['round_outcomes'],failed=r['failed'],not_attempted=r['not_attempted'],elapsed_seconds=r['elapsed_seconds']))
            if progress:progress(attempted)
        screens[name]=dict(rivals=rows,games=sum(r['played'] for r in rows),wins=sum(r['wins'] for r in rows))
    comparisons={}
    for a,b in [('champion','strategic'),('learned','champion'),('learned','strategic')]:
        if all(screens[x]['games']==games*len(pairs) for x in (a,b)):
            comparisons[f'{a}_vs_{b}']=compare(screens[a],screens[b],comparisons=3)
        else:comparisons[f'{a}_vs_{b}']=None
    return dict(screens=screens,comparisons=comparisons,completed=completed,attempted=attempted,errors=errors,action_counts=dict(counts),rival='champion' if rival_profile else 'strategic')

def learn(memory,train_decks,holdout_decks,gameplay,*,seed=180000041,historical_cases=128,fresh_per_deck=128,games=256,rotation=0,champion_rival=True,progress=None):
    m=read_memory(memory);t=_unique_decks(train_decks);v=_unique_decks(holdout_decks);_unique_decks(t+v)
    if not 2<=len(t)<=6 or not 2<=len(v)<=4:raise ValueError('Escolha 2–6 listas de treino e 2–4 de confirmação')
    if type(seed) is not int or not 0<=seed<=2_000_000_000:raise ValueError('Semente inválida')
    for n,lo,hi in [(historical_cases,0,4096),(fresh_per_deck,4,1000),(games,4,1000)]:
        if type(n) is not int or not lo<=n<=hi or n%4:raise ValueError('Orçamento inválido; use múltiplos de quatro')
    if type(rotation) is not int or rotation<0:raise ValueError('Rotação inválida')
    max_games=2*(historical_cases+len(t)*fresh_per_deck)+3*len(v)*games*(2 if champion_rival else 1)
    if max_games>MAX_GAMES:raise ValueError('Orçamento acima de 100 mil partidas')
    p=Profile(**m['profile']);old_blocks=[tuple(b) for b in m['used_seed_blocks']];new_blocks=[]
    for start,n,count in [(seed,fresh_per_deck,len(t)),(seed+100000,games,len(v))]+([(seed+200000,games,len(v))] if champion_rival else []):
        for i in range(count):
            a=start+i*2000;b=a+n-1;_fresh(old_blocks,a,b);new_blocks.append((a,b))
    compiled=_compile(t+v,gameplay);line=evolution_line_map(gameplay);pool={signature(d):d for d in t+v};allowed={signature(d) for d in t};rng=Random(seed)
    cases=_historical(m,allowed,historical_cases,rng);historic_count=len(cases)
    for i,(a,b) in enumerate(_pairs(t,rotation)):
        for j in range(fresh_per_deck):cases.append((signature(a),signature(b),seed+i*2000,j,p,'energy' if j%2==0 else 'retreat',None))
    # Freeze all prior eligible labels before fitting; no holdout deck used in either side.
    previous=m.get('action_labels',[]); prior=[x for x in previous if x.get('deck') in allowed and x.get('rival') in allowed]
    labels={x['id']:x for x in prior if isinstance(x,dict) and x.get('id')};all_labels={x['id']:x for x in previous if isinstance(x,dict) and x.get('id')};audits=[];runs=0
    for i,(a,b,rs,offset,prof,kind,expected) in enumerate(cases):
        c=collect_pair(compiled[a],compiled[b],tuple(pool[a]['energy_types']),tuple(pool[b]['energy_types']),line,rs,offset,prof,kind_filter=kind)
        runs+=c['runs_attempted'];c.update(deck=a,rival=b,seed=rs+offset,source='historical_replay' if i<historic_count else 'fresh',profile=prof.export(),expected=expected)
        c['id']=sha256(f'{a}:{b}:{rs+offset}:{profile_key(prof)}:{kind}'.encode()).hexdigest()
        if expected is not None and c.get('actual')!=expected and c['status']!='error':c['status']='outcome_mismatch'
        if c['status']=='verified' and (c.get('actual')=='left')!=(c.get('counterfactual')=='left'):
            labels[c['id']]=c;all_labels[c['id']]=c
        audits.append(c)
        if progress and (i%8==0 or i+1==len(cases)):progress(i+1,len(cases),'Coleta de contrafactuais')
    model=fit(list(labels.values()),seed=seed)
    pairs=_pairs(v,rotation)
    h=_benchmark(pairs,compiled,line,p,model,games,seed+100000,progress=(lambda n:progress(n,3*len(v)*games,'Confirmação contra Estratégica')) if progress else None)
    h2=_benchmark(pairs,compiled,line,p,model,games,seed+200000,rival_profile=p,progress=(lambda n:progress(n,3*len(v)*games,'Confirmação contra campeão')) if progress else None) if champion_rival else None
    c=h['comparisons']['learned_vs_champion'];status='incomplete' if c is None else 'no_learned_interventions' if not any(k.endswith('_overrides') and z for k,z in h['action_counts'].items()) else 'positive_signal' if c['lower']>0 else 'negative_signal' if c['upper']<0 else 'inconclusive'
    # Preserve all original observations/profile/evidence. Only the learned labels are new.
    out=dict(m,version=VERSION,decks=list({signature(d):d for d in m['decks']+t+v}.values()),used_seed_blocks=[list(b) for b in sorted(set(old_blocks+new_blocks))],action_labels=list(all_labels.values())[-MAX_LABELS:],action_model=model,action_model_status=status,action_model_profile=p.export())
    return dict(kind='action_learning_report',version=VERSION,seed=seed,training_decks=t,validation_decks=v,validation_previously_seen=[d['name'] for d in v if signature(d) in {signature(x) for x in m['decks']}],profile=p.export(),historical_cases_requested=historical_cases,historical_cases_used=historic_count,fresh_cases=len(cases)-historic_count,case_status=dict(Counter(c['status'] for c in audits)),counterfactual_games_attempted=runs,labels_eligible=len(labels),prior_labels_eligible=len(prior),observations_preserved=len(m['situations']),model=model,holdout=h,champion_holdout=h2,model_status=status,audits=audits,max_games=max_games,memory=out,note='Modelo linear pareado por tipo de decisão. Rótulos apenas de intervenções verificadas com alteração de vitória; amostras observacionais selecionam replays. Ações limitadas a propostas da política calibrada e da histórica; sem promoção automática. Confirmação fora do ajuste.')

def benchmark(memory,deck,rivals,gameplay,*,games=256,seed=190000041):
    m=read_memory(memory);p=Profile(**m.get('action_model_profile',m['profile']));model=validate_model(m.get('action_model'))
    ds=_unique_decks([deck,*rivals]);
    if not 2<=len(ds)<=7 or type(games) is not int or not 4<=games<=1000 or games%4 or type(seed) is not int or seed<0:raise ValueError('Configuração inválida')
    for i in range(len(rivals)):_fresh(m['used_seed_blocks'],seed+i*2000,seed+i*2000+games-1)
    c=_compile(ds,gameplay);return dict(kind='action_pilot_benchmark',version=VERSION,seed=seed,deck=ds[0],rivals=ds[1:],profile=p.export(),model=model,**_benchmark([(ds[0],d) for d in ds[1:]],c,evolution_line_map(gameplay),p,model,games,seed))

"""Train action preferences from verified interventions and hold out decks/seeds.
Separate from the historical evolutionary training pipeline. Portable JSON only.
"""
from collections import Counter,defaultdict
from functools import wraps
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
from action_adaptive import fit_adaptive
from action_explore import collect_active,fit_active,preference,ExplorationPilot,KINDS
from action_execution import worker_context,make_manifest,CASE_CHUNK,BENCH_CHUNK
from action_tactics import BUCKETS,effect_group,TACTIC_EFFECTS
from self_play import league,assign,policy_id,entry as policy_entry

from memory_versions import SUPPORTED_TRAINING_MEMORY_VERSIONS

MAX_GAMES=100_000
MAX_LABELS=50_000

def read_memory(m):
    if not isinstance(m,dict) or m.get('kind')!='pilot_training_memory' or m.get('version') not in SUPPORTED_TRAINING_MEMORY_VERSIONS:raise ValueError('Importe uma memória de treinamento compatível')
    try:Profile(**m['profile'])
    except (KeyError,TypeError,ValueError) as exc:raise ValueError('Perfil de memória inválido') from exc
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
    for g in rows:
        rng.shuffle(g)
        # pop() prioritizes losses within each matchup, retaining round-robin coverage.
        g.sort(key=lambda row:row[-1]=='right')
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

def historical_models(m,limit=3):
    entries=[];seen=set()
    candidates=list(m.get('action_model_archive',[]))
    if m.get('action_model'):candidates.append(dict(model=m['action_model'],profile=m.get('action_model_profile',m['profile']),status=m.get('action_model_status')))
    for entry in reversed(candidates):
        try:
            model=validate_model(entry['model']);profile=Profile(**entry.get('profile',m['profile'])).export()
            key=json.dumps([model,profile],sort_keys=True)
        except (KeyError,ValueError,TypeError):continue
        if key not in seen:entries.append(dict(model=model,profile=profile,status=entry.get('status')));seen.add(key)
        if len(entries)>=limit:break
    return entries

def compatible_buckets(cards):
    effects={c.effect for c in cards}
    possible={effect_group(e) for e in effects if e in TACTIC_EFFECTS}
    buckets=[k for k in BUCKETS if not k.startswith('tactic:') or k.split(':')[1] in possible]
    buckets=[k for k in buckets if k!='supporter' or effects.intersection({'research','copycat','irida'})]
    return buckets

def directed_bucket(cards,offset):
    buckets=compatible_buckets(cards)
    return buckets[offset%len(buckets)]

def _benchmark(pairs,compiled,line,profile,model,games,seed,rival_profile=None,progress=None,ablation=False,execution=None,context=None,archives=(),stage=None):
    screens={};errors=[];counts=Counter();completed=0;attempted=0
    modes=('strategic','champion','learned')+ (tuple(k+'_only' for k in KINDS if k in model['heads']) if ablation and model.get('active_exploration') else ())+tuple('historical_'+str(i+1) for i in range(len(archives)))
    counts_by_policy={};reused={}
    for name in modes:
        # Exact fallback: a single insufficient head cannot modify the calibrated policy.
        if ('tactic' in model['heads'] and name.endswith('_only') and (model['heads'][name.removesuffix('_only')]['n']<MIN_LABELS or ('adaptive' in model['heads'][name.removesuffix('_only')] and model['heads'][name.removesuffix('_only')]['adaptive']['cutoff'] is None))
                and screens['champion']['games']==games*len(pairs)):
            screens[name]=screens['champion'];counts_by_policy[name]={};reused[name]=games*len(pairs)
            attempted+=reused[name];completed+=reused[name]
            if progress:progress(attempted)
            continue
        policy_counts=Counter()
        entry=archives[int(name.split('_')[1])-1] if name.startswith('historical_') else None
        use_model=entry['model'] if entry else model
        use_profile=Profile(**entry['profile']) if entry else profile
        local_model=dict(use_model,enabled_heads=[name.removesuffix('_only')]) if name.endswith('_only') else use_model
        pilot=ExplorationPilot if use_model.get('active_exploration') else ActionPilot
        rows=[]
        for i,(a,b) in enumerate(pairs):
            sa,sb=signature(a),signature(b);rs=seed+i*2000
            left=(None if name=='strategic' else (lambda l:TrainingPilot(l,profile,record=False)) if name=='champion' else (lambda l:pilot(l,use_profile,local_model)))
            right=(lambda l:TrainingPilot(l,rival_profile,record=False)) if rival_profile else None
            if execution is None:
                r=run_technical_batch(compiled[sa],compiled[sb],tuple(a['energy_types']),tuple(b['energy_types']),line_map=line,games=games,seed=rs,keep_replay=False,collect_details=False,collect_outcomes=True,agent_modes=('strategic','strategic'),agent_factories=(left,right))
            else:
                tasks=[dict(a=sa,b=sb,policy=name,profile=use_profile.export(),rival_profile=rival_profile.export() if rival_profile else None,model=use_model,seed=rs,offset=offset,games=min(BENCH_CHUNK,games-offset)) for offset in range(0,games,BENCH_CHUNK)]
                r=dict(completed=0,failed=0,not_attempted=0,elapsed_seconds=0.,outcomes=Counter(),round_outcomes=[],errors=[],pilot_counts={'left':Counter(),'right':Counter()})
                covered=0
                for chunk in execution.run(stage or ('champion' if rival_profile else 'holdout'),context,tasks):
                    for k in ('completed','failed','not_attempted','elapsed_seconds'):r[k]+=chunk[k]
                    r['outcomes'].update(chunk['outcomes']);r['round_outcomes'].extend(chunk['round_outcomes']);r['errors'].extend(chunk['errors'])
                    for side in ('left','right'):r['pilot_counts'][side].update(chunk['pilot_counts'][side])
                    covered+=chunk['completed']+chunk['failed']+chunk['not_attempted']
                    if progress:progress(attempted+covered)
                r['elapsed_seconds']=round(r['elapsed_seconds'],3)
            policy_counts.update({k:v for k,v in r['pilot_counts']['left'].items() if k.endswith(('_compared','_overrides'))})
            if name=='learned':counts.update({k:v for k,v in r['pilot_counts']['left'].items() if k.endswith(('_compared','_overrides'))})
            attempted+=games;completed+=r['completed'];errors.extend(dict(policy=name,deck=a['name'],rival=b['name'],**e) for e in r['errors'])
            rows.append(dict(name=f'{a["name"]} × {b["name"]} [{i}]',round_seed=rs,played=r['completed'],wins=r['outcomes']['left'],draws=r['outcomes']['draw'],losses=r['outcomes']['right'],round_outcomes=r['round_outcomes'],failed=r['failed'],not_attempted=r['not_attempted'],elapsed_seconds=r['elapsed_seconds']))
            if progress:progress(attempted)
        counts_by_policy[name]=dict(policy_counts)
        screens[name]=dict(rivals=rows,games=sum(r['played'] for r in rows),wins=sum(r['wins'] for r in rows))
    comparisons={}
    tests=[('champion','strategic'),('learned','champion'),('learned','strategic')]+[(k,'champion') for k in modes if k.endswith('_only') or k.startswith('historical_')]+[('learned',k) for k in modes if k.startswith('historical_')]
    for a,b in tests:
        if all(screens[x]['games']==games*len(pairs) for x in (a,b)):
            comparisons[f'{a}_vs_{b}']=compare(screens[a],screens[b],comparisons=len(tests))
        else:comparisons[f'{a}_vs_{b}']=None
    return dict(screens=screens,comparisons=comparisons,completed=completed,attempted=attempted-sum(reused.values()),reused_policy_games=reused,logical_attempted=attempted,errors=errors,action_counts=dict(counts),action_counts_by_policy=counts_by_policy,rival='champion' if rival_profile else 'strategic')

def _close_execution(fn):
    @wraps(fn)
    def run(*args,**kwargs):
        try:return fn(*args,**kwargs)
        finally:
            if kwargs.get('execution') is not None:kwargs['execution'].close()
    return run

@_close_execution
def learn(memory,train_decks,holdout_decks,gameplay,*,seed=180000041,historical_cases=128,fresh_per_deck=128,games=256,rotation=0,champion_rival=True,progress=None,explore=False,max_alternatives=2,repetitions=1,ablation=False,execution=None,directed=False,compare_history=False,self_play_generations=0,review_mode=False,resample_hidden=False,selection_games=0):
    m=read_memory(memory);t=_unique_decks(train_decks);v=_unique_decks(holdout_decks);_unique_decks(t+v)
    if not 2<=len(t)<=10 or not 2<=len(v)<=4:raise ValueError('Escolha 2–10 listas de treino e 2–4 de confirmação')
    if type(seed) is not int or not 0<=seed<=2_000_000_000:raise ValueError('Semente inválida')
    for n,lo,hi in [(historical_cases,0,4096),(fresh_per_deck,4,1000),(games,4,1000)]:
        if type(n) is not int or not lo<=n<=hi or n%4:raise ValueError('Orçamento inválido; use múltiplos de quatro')
    if type(rotation) is not int or rotation<0:raise ValueError('Rotação inválida')
    if type(max_alternatives) is not int or not 1<=max_alternatives<=3 or type(repetitions) is not int or repetitions not in (1,2,4,6):raise ValueError('Configuração contrafactual inválida')
    if directed and not explore:raise ValueError('Exploração direcionada requer exploração ativa')
    if type(self_play_generations) is not int or not 0<=self_play_generations<=4:raise ValueError('Escolha 0–4 gerações')
    if self_play_generations and (not explore or fresh_per_deck<4*self_play_generations):raise ValueError('Self-play exige exploração ativa e pelo menos quatro casos por deck e geração')
    if type(review_mode) is not bool or type(resample_hidden) is not bool or type(selection_games) is not int or selection_games not in (0,16,32,64,128):raise ValueError('Configuração de revisão inválida')
    if review_mode and not self_play_generations or resample_hidden and not explore or selection_games and self_play_generations<2:raise ValueError('Revisão/seleção exige self-play; reamostragem exige exploração ativa')
    archives=historical_models(m,limit=4 if self_play_generations else 3) if compare_history else []
    league_archives=historical_models(m,limit=4) if self_play_generations else []
    policies=(7 if directed else 6) if explore and ablation else 3
    policies+=len(archives)+(max(0,self_play_generations-1) if compare_history else 0)
    max_games=2*historical_cases+(1+max_alternatives)*repetitions*len(t)*fresh_per_deck+policies*len(v)*games*(2 if champion_rival else 1) if explore else 2*(historical_cases+len(t)*fresh_per_deck)+policies*len(v)*games*(2 if champion_rival else 1)
    max_games+=4*len(t)*selection_games*max(0,self_play_generations-1)
    if max_games>MAX_GAMES:raise ValueError('Orçamento acima de 100 mil partidas')
    p=Profile(**m['profile']);old_blocks=[tuple(b) for b in m['used_seed_blocks']];new_blocks=[]
    for start,n,count in [(seed,fresh_per_deck,len(t)),(seed+100000,games,len(v))]+([(seed+200000,games,len(v))] if champion_rival else [])+[(seed+300000+30000*g,selection_games,len(t)) for g in range(self_play_generations-1) if selection_games]:
        for i in range(count):
            a=start+i*2000;b=a+n-1;_fresh(old_blocks,a,b);new_blocks.append((a,b))
    compiled=_compile(t+v,gameplay);line=evolution_line_map(gameplay);pool={signature(d):d for d in t+v};allowed={signature(d) for d in t};rng=Random(seed)
    context=None
    if execution is not None:
        context=worker_context(compiled,line,pool)
        config=dict(train_decks=t,holdout_decks=v,seed=seed,historical_cases=historical_cases,fresh_per_deck=fresh_per_deck,games=games,rotation=rotation,champion_rival=champion_rival,explore=explore,max_alternatives=max_alternatives,repetitions=repetitions,ablation=ablation,directed=directed,compare_history=compare_history,self_play_generations=self_play_generations,review_mode=review_mode,resample_hidden=resample_hidden,selection_games=selection_games)
        execution.store.bind(make_manifest(m,config,context))
    cases=_historical(m,allowed,historical_cases,rng);historic_count=len(cases)
    # Holdout excluded in BOTH roles; self-play can use previous examples from
    # additional decks, not only the current training roster.
    held={signature(d) for d in v}
    previous=m.get('action_labels',[])
    prior=[x for x in previous if x.get('deck') not in held and x.get('rival') not in held] if self_play_generations else [x for x in previous if x.get('deck') in allowed and x.get('rival') in allowed]
    from learning_cycle import coverage,schedule
    evidence=coverage(prior) if directed else {}
    fresh_pairs=[]
    # Split each deck's budget into up to two directed matchups. Offset parity
    # stays global, with a multiple-of-four boundary to preserve balanced seats.
    split=(fresh_per_deck//8)*4 if explore and len(t)>2 else 0
    for i,(a,b) in enumerate(_pairs(t,rotation)):
        second=_pairs(t,rotation+1)[i][1] if split else b
        fresh_pairs.append(dict(deck=a['name'],rival=b['name'],cases=split or fresh_per_deck))
        if split:fresh_pairs.append(dict(deck=a['name'],rival=second['name'],cases=fresh_per_deck-split))
        if directed:
            deck_id=signature(a)
            counts={k:sum(key[0]==deck_id for key in groups) for k,groups in evidence.items()}
            slots=list(schedule(compatible_buckets(compiled[deck_id]),counts,fresh_per_deck))
            # Avoid locking a decision family to the same seat or generation.
            Random(seed+i*2000).shuffle(slots)
            plan=iter(slots)
        for j in range(fresh_per_deck):
            rival=second if split and j>=split else b
            cases.append((signature(a),signature(rival),seed+i*2000,j,p,next(plan) if directed else KINDS[j%3] if explore else ('energy' if j%2==0 else 'retreat'),None))
    prior_ids={x['id'] for x in prior if x.get('id')}
    labels={x['id']:x for x in prior if isinstance(x,dict) and x.get('id')};all_labels={x['id']:x for x in previous if isinstance(x,dict) and x.get('id')};audits=[];runs=0
    generation_reports=[];generation_models=[];model=None;processed=0;audited_cases=[];selection_attempted=0;selection_reports=[]
    incumbent=policy_entry("âncora_inicial",league_archives[0]["profile"],league_archives[0]["model"]) if league_archives else policy_entry("campeã",p.export())
    preferred=None
    # Bootstrap immediately from imported verified experience, without spending games.
    bootstrap=None
    if self_play_generations and len(prior)>=100:
        def bootstrap_fit():return fit_adaptive(prior,directed=directed)
        bootstrap=execution.value('fit',dict(seed=seed,bootstrap=True,labels=sorted(labels)),bootstrap_fit) if execution else bootstrap_fit()
        model=bootstrap
    # Keep groups of four seeds together to preserve balanced starting seats.
    # The case budget is TOTAL per deck, not multiplied by generation count.
    phases=[(0,cases)] if not self_play_generations else [(0,cases[:historic_count])]+[(g,[row for row in cases[historic_count:] if (row[3]//4)%self_play_generations==g-1]) for g in range(1,self_play_generations+1)]
    def collect_one(row,active,pe,re,focus):
        a,b,rs,offset,prof,kind,expected=row
        args=(compiled[a],compiled[b],tuple(pool[a]['energy_types']),tuple(pool[b]['energy_types']),line,rs,offset,prof)
        return collect_active(*args,kind_filter=kind,max_alternatives=max_alternatives,repetitions=repetitions,pilot_entry=pe,rival_entry=re,review=focus,resample=resample_hidden) if active else collect_pair(*args,kind_filter=kind)
    for generation,rows in phases:
        if not rows:continue
        roster=league(p.export(),league_archives,model,generation,preferred=preferred) if generation else []
        planned=[];pair_stats=defaultdict(Counter);before=set(labels);start_runs=runs;counts=Counter();learned_review=Counter();review_stats=Counter();sampling_stats=Counter();sampling_blockers=Counter();direct_review=defaultdict(Counter)
        for i,row in enumerate(rows):
            a,b,rs,offset,prof,kind,expected=row
            active=explore and (generation>0 or (not self_play_generations and i>=historic_count))
            group=offset//(4*max(1,self_play_generations));deck_index=(rs-seed)//2000
            pe,re=assign(roster,deck_index,group,prefer_primary=preferred is not None) if generation else (None,None)
            focus=bool(review_mode and generation and (group+deck_index)%2==0)
            planned.append((row,active,pe,re,focus))
        def collected():
            if execution is not None:
                tasks=[]
                for i in range(0,len(planned),CASE_CHUNK):
                    tasks.append(dict(cases=[[a,b,rs,offset,prof.export(),kind,active,pe,re,focus] for (a,b,rs,offset,prof,kind,expected),active,pe,re,focus in planned[i:i+CASE_CHUNK]],max_alternatives=max_alternatives,repetitions=repetitions,resample_hidden=resample_hidden))
                for chunk in execution.run('collect',context,tasks):yield from chunk
            else:
                for row,active,pe,re,focus in planned:yield collect_one(row,active,pe,re,focus)
        for i,c in enumerate(collected()):
            row,active,pe,re,focus=planned[i];a,b,rs,offset,prof,kind,expected=row
            runs+=c['runs_attempted'];meta=dict(deck=a,rival=b,seed=rs+offset,source='self_play' if generation else 'active_exploration' if active else 'historical_replay' if processed<historic_count else 'fresh',profile=pe['profile'] if pe else prof.export(),expected=expected)
            if generation:
                meta.update(generation=generation,pilot_policy=pe['name'],rival_policy=re['name'],pilot_policy_id=policy_id(pe),rival_policy_id=policy_id(re))
                stats=pair_stats[(pe['name'],re['name'])];stats['cases']+=1;stats[c.get('actual','unknown')]+=1;stats[c['status']]+=1
                counts.update(c.get('baseline_action_counts',{}))
                if focus:
                    review_stats['requested']+=1
                    review_stats['with_overrides']+=int(c.get('overrides_seen',0)>0)
                    review_stats['selected_override']+=int(c.get('review_selected',False))
                    review_stats['fallback_verified']+=int(c['status']=='verified' and not c.get('review_selected',False))
                sampling_stats.update(c.get('resampling_modes',{}).values())
                sampling_blockers.update(c.get('resampling_blockers',[]))
            c.update(meta)
            if expected is not None and c.get('actual')!=expected and c['status']!='error':c['status']='outcome_mismatch'
            for branch in c['branches'] if active else [c]:
                branch.update(meta)
                key=f'{a}:{b}:{rs+offset}:{profile_key(prof)}:{kind}'
                if active:key+=f':{branch.get("ordinal")}:{branch.get("alternative_index")}:{repetitions}'
                if generation:key+=f':{policy_id(pe)}:{policy_id(re)}'
                if active and (review_mode or resample_hidden):key+=f':review={focus}:resample={resample_hidden}'
                branch['id']=sha256(key.encode()).hexdigest()
                if generation and active and branch.get('chosen_by_learned_override') and branch.get('alternative_index')==branch.get('calibrated_index') and branch.get('verified'):
                    diagnostic=direct_review[branch['decision']];diagnostic['comparisons']+=1
                    delta=branch.get('preference_delta',0);diagnostic['learned_ahead' if delta>0 else 'calibrated_ahead' if delta<0 else 'equal_win_rate']+=1
                    support=branch.get('paired_support',{})
                    diagnostic['paired_learned_wins']+=support.get('chosen',0);diagnostic['paired_calibrated_wins']+=support.get('alternative',0);diagnostic['paired_equal']+=support.get('equal',0)
                if preference(branch) is not None:
                    labels[branch['id']]=branch;all_labels[branch['id']]=branch
                    if generation:
                        stats['labels']+=1
                        if branch.get('chosen_by_learned_override'):
                            learned_review['learned_preferred' if branch.get('preference_delta',0)>0 else 'alternative_preferred']+=1
                            if branch.get('alternative_index')==branch.get('calibrated_index'):learned_review['direct_calibrated_comparison']+=1
            audits.append(c);audited_cases.append(row);processed+=1
            if progress and (i%8==0 or i+1==len(planned)):progress(processed,len(cases),f'Coleta self-play · geração {generation}' if generation else 'Coleta de contrafactuais')
        if self_play_generations and not generation:continue
        def train_model():
            if self_play_generations:return fit_adaptive(list(labels.values()),directed=directed)
            return fit_active(list(labels.values()),directed=directed,robust=review_mode or resample_hidden or repetitions>2) if explore else fit(list(labels.values()),seed=seed)
        if progress:progress(0,1,f'Ajuste e validação cruzada · geração {generation}')
        model=execution.value('fit',dict(seed=seed,generation=generation,explore=explore,directed=directed,robust=review_mode or resample_hidden or repetitions>2,labels=sorted(labels)),train_model) if execution else train_model()
        if progress:progress(1,1,'Ajuste do modelo concluído')
        if generation:
            generation_models.append(dict(model=model,profile=p.export(),status='experimental_generation'))
            generation_reports.append(dict(generation=generation,cases=len(rows),games=runs-start_runs,new_labels=len(set(labels)-before),total_fit_labels=len(labels),baseline_action_counts=dict(counts),learned_override_labels=dict(learned_review),targeted_review=dict(review_stats),direct_calibrated_review={k:dict(v) for k,v in direct_review.items()},future_sampling=dict(sampling_stats),sampling_blockers=dict(sampling_blockers),matchups=[dict(pilot=a,rival=b,**c) for (a,b),c in pair_stats.items()],policies=[dict(name=e['name'],id=policy_id(e)) for e in roster],heads={k:dict(n=h['n'],threshold=h.get('threshold',model['threshold']),calibration_supported=h.get('calibration_supported')) for k,h in model['heads'].items()}))
        if generation and generation<self_play_generations and selection_games:
            # The selection uses only training decks and a new seed block.
            # Final confirmation is never consulted or fed back into learning.
            ss=seed+300000+30000*(generation-1)
            inc_arch=[dict(model=incumbent['model'],profile=incumbent['profile'])] if incumbent['model'] is not None else []
            sel=_benchmark(_pairs(t,rotation+generation),compiled,line,p,model,selection_games,ss,progress=(lambda n:progress(n,(3+len(inc_arch))*len(t)*selection_games,f'Seleção intermediária · geração {generation}')) if progress else None,execution=execution,context=context,archives=inc_arch,stage='selection')
            selection_attempted+=sel['attempted']
            ci=sel['comparisons']['learned_vs_historical_1' if inc_arch else 'learned_vs_champion']
            # Conservative gate: no promotion on noisy point estimates or failures.
            accepted=bool(ci and ci['paired'] and ci['lower']>0 and not sel['errors'])
            old_id=policy_id(incumbent)
            if accepted:incumbent=policy_entry(f'geração_{generation}',p.export(),model)
            preferred=incumbent
            selection_reports.append(dict(generation=generation,seed=ss,games=sel['attempted'],incumbent_before=old_id,selected=policy_id(incumbent),selected_name=incumbent['name'],accepted=accepted,comparison=ci,screens={k:dict(wins=z['wins'],games=z['games'],rivals=[{q:w for q,w in r.items() if q!='elapsed_seconds'} for r in z['rivals']]) for k,z in sel['screens'].items()},errors=sel['errors']))
    if compare_history and self_play_generations:archives=archives+generation_models[:-1]
    pairs=_pairs(v,rotation)
    h=_benchmark(pairs,compiled,line,p,model,games,seed+100000,progress=(lambda n:progress(n,policies*len(v)*games,'Confirmação contra Estratégica')) if progress else None,ablation=ablation,execution=execution,context=context,archives=archives)
    h2=_benchmark(pairs,compiled,line,p,model,games,seed+200000,rival_profile=p,progress=(lambda n:progress(n,policies*len(v)*games,'Confirmação contra campeão')) if progress else None,ablation=ablation,execution=execution,context=context,archives=archives) if champion_rival else None
    c=h['comparisons']['learned_vs_champion'];status='incomplete' if c is None else 'no_learned_interventions' if not any(k.endswith('_overrides') and z for k,z in h['action_counts'].items()) else 'positive_signal' if c['lower']>0 else 'negative_signal' if c['upper']<0 else 'inconclusive'
    def holdout_status(result):
        if result is None:return None
        ci=result['comparisons']['learned_vs_champion']
        if ci is None:return 'incomplete'
        if not any(k.endswith('_overrides') and z for k,z in result['action_counts'].items()):return 'no_learned_interventions'
        return 'positive_signal' if ci['lower']>0 else 'negative_signal' if ci['upper']<0 else 'inconclusive'
    rival_statuses={'strategic':holdout_status(h),'champion':holdout_status(h2)}
    if h2:
        values=list(rival_statuses.values())
        if 'incomplete' in values:status='incomplete'
        elif explore:
            status='positive_signal' if all(v=='positive_signal' for v in values) else 'negative_signal' if 'negative_signal' in values else 'no_learned_interventions' if all(v=='no_learned_interventions' for v in values) else 'inconclusive'
    # Preserve all original observations/profile/evidence. Only the learned labels are new.
    archive=list(m.get('action_model_archive',[]))
    if m.get('action_model'):
        prior_entry=dict(model=m['action_model'],profile=m.get('action_model_profile',m['profile']),status=m.get('action_model_status','inconclusive'))
        if prior_entry not in archive:archive.append(prior_entry)
    for intermediate in generation_models[:-1]:
        if intermediate not in archive:archive.append(intermediate)
    entry=dict(model=model,profile=p.export(),status=status)
    if entry not in archive:archive.append(entry)
    out=dict(m,version=VERSION,action_model_archive=archive[-16:],decks=list({signature(d):d for d in m['decks']+t+v}.values()),used_seed_blocks=[list(b) for b in sorted(set(old_blocks+new_blocks))],action_labels=list(all_labels.values())[-MAX_LABELS:],action_model=model,action_model_status=status,action_model_profile=p.export())
    deck_names={signature(d):d['name'] for d in m['decks']+t+v}
    return dict(execution=execution.stats() if execution else None,kind='action_learning_report',version=VERSION,seed=seed,training_decks=t,validation_decks=v,validation_previously_seen=[d['name'] for d in v if signature(d) in ({signature(x) for x in m['decks']} | {x.get(k) for x in previous for k in ('deck','rival')})],profile=p.export(),historical_cases_requested=historical_cases,historical_cases_used=historic_count,fresh_cases=len(cases)-historic_count,case_status=dict(Counter(c['status'] for c in audits)),counterfactual_games_attempted=runs,selection_games_attempted=selection_attempted,total_games_attempted=runs+selection_attempted+h['attempted']+(h2['attempted'] if h2 else 0),historical_models=archives,self_play=dict(enabled=bool(self_play_generations),bootstrap_heads={k:dict(variant=h['adaptive']['variant'],cutoff=h['adaptive']['cutoff'],n=h['n']) for k,h in bootstrap['heads'].items()} if bootstrap else None,generations=generation_reports,selection=selection_reports,review_mode=review_mode,resample_hidden=resample_hidden,selection_games=selection_games,prior_labels_excluded=len(previous)-len(prior)),exploration=dict(enabled=explore,directed=directed,requested_buckets=dict(Counter(row[5] for row in cases[historic_count:])),bucket_status={k:dict(Counter(c['status'] for c,row in zip(audits,audited_cases) if row[5]==k)) for k in sorted({row[5] for row in cases})},max_alternatives=max_alternatives,repetitions=repetitions,ablation=ablation,verified_branches=sum(len(c.get('branches',[])) if 'branches' in c else int(c['status']=='verified') for c in audits),new_eligible_labels=len(set(labels)-prior_ids),fresh_matchups=fresh_pairs,labels_by_kind=dict(Counter(x['decision'] for x in labels.values())),new_labels_by_kind=dict(Counter(x['decision'] for k,x in labels.items() if k not in prior_ids)),labels_by_deck=dict(Counter(deck_names.get(x['deck'],x['deck']) for x in labels.values()))),labels_eligible=len(labels),prior_labels_eligible=len(prior),observations_preserved=len(m['situations']),labels_evicted=max(0,len(all_labels)-MAX_LABELS),model=model,holdout=h,champion_holdout=h2,model_status=status,model_status_by_rival=rival_statuses,audits=audits,max_games=max_games,memory=out,note='Modelo pareado por tipo de decisão; self-play compara variantes lineares e não lineares. Rótulos apenas de intervenções verificadas com alteração de vitória; amostras observacionais selecionam replays. Exploração opcional de ações adicionais; sem promoção automática. Confirmação fora do ajuste.')

def benchmark(memory,deck,rivals,gameplay,*,games=256,seed=190000041):
    m=read_memory(memory);p=Profile(**m.get('action_model_profile',m['profile']));model=validate_model(m.get('action_model'))
    ds=_unique_decks([deck,*rivals]);
    if not 2<=len(ds)<=7 or type(games) is not int or not 4<=games<=1000 or games%4 or type(seed) is not int or seed<0:raise ValueError('Configuração inválida')
    for i in range(len(rivals)):_fresh(m['used_seed_blocks'],seed+i*2000,seed+i*2000+games-1)
    c=_compile(ds,gameplay);return dict(kind='action_pilot_benchmark',version=VERSION,seed=seed,deck=ds[0],rivals=ds[1:],profile=p.export(),model=model,**_benchmark([(ds[0],d) for d in ds[1:]],c,evolution_line_map(gameplay),p,model,games,seed))

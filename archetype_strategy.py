"""Cycle 6: train a portfolio of intact integrated pilots with functional
archetypes and conservative family pooling. Frozen strategy selected from own
roster only; context changes route utility, not the engine rules.
"""
from dataclasses import replace
from collections import defaultdict
from archetype_policy import family_key
from development_model import IntegratedPilot,gap
from opening_model import ENERGY_SETUP,CARD_SETUP,PASSIVE_ACCEL
from training_agent import Profile
from evolution_statistics import paired_interval
from action_learning import legal

NAME='Especialização estratégica · experimental'
SCREEN_NAME='Especialização exploratória · experimental'
SCHEMA=1
ARMS=('base','pressure','control','develop')
GROUPS=('control','development','tempo')
CONTROL_ABILITIES={'snowy_terrain','dark_chase','fur_coat','soothing_wind','safeguard_ex','sticky_membrane'}
CONTROL_ATTACKS={'item_lock_next_turn','trainer_lock_next_turn','lock_retreat','poison_and_sleep','discard_opponent_supporter','confuse_active'}
HEAL={'potion','irida','center_lady','lillie','elegant_cape','eviolite','erika'}
AURAS={'nightmare_aura','flame_aura','soothing_wind','flower_shield'}

def archetype(cards):
    pokemon=[c for c in cards if c.kind=='pokemon']
    main=[c for c in pokemon if c.stage>0 or c.points>=2] or pokemon
    if not main:return 'tempo'
    control=sum(c.ability in CONTROL_ABILITIES or any(a.effect in CONTROL_ATTACKS for a in c.attacks) for c in main)
    sustain=sum(c.effect in HEAL for c in cards)
    stage2=sum(c.stage==2 for c in pokemon)
    cost=sum(min((len(a.cost) for a in c.attacks),default=4) for c in main)/len(main)
    accel=sum(c.ability in PASSIVE_ACCEL or any(a.effect in ENERGY_SETUP for a in c.attacks) for c in pokemon)
    if control>=2 or sustain>=3:return 'control'
    if stage2>=2 or cost>=2.5 or accel>=2:return 'development'
    return 'tempo'

def strategy_family(cards,zone):
    return family_key(cards,zone)+':'+archetype(cards)

def profile_overlay(base,arm):
    if arm=='pressure':
        return replace(base,damage_weight=1.65,threat_weight=.75,future_weight=.55,cost_weight=1.,margin=20,damage_guard=.9,energy_margin=12)
    if arm=='control':
        return replace(base,damage_weight=.85,threat_weight=1.5,future_weight=1.35,cost_weight=1.,margin=20,damage_guard=.65,energy_margin=16)
    if arm=='develop':
        return replace(base,damage_weight=.95,threat_weight=1.1,future_weight=1.5,cost_weight=1.6,margin=30,damage_guard=.7,energy_margin=10)
    return base

def assessment(model,cards,zone,strict):
    f=strategy_family(cards,zone);g=archetype(cards)
    key='approved' if strict else 'selected'
    family=model['families'].get(f,{});group=model['groups'].get(g,{})
    if key in family and family[key] not in (None,'base'):return family[key],g,'family'
    # A calibrated exact-family BASE decision explicitly vetoes group fallback.
    if family.get(key)=='base' and family.get('veto',False):return 'base',g,'family_veto'
    if group.get(key) not in (None,'base'):return group[key],g,'archetype'
    return 'base',g,'fallback'

class ArchetypeStrategyPilot(IntegratedPilot):
    def __init__(self,line,base,configuration):
        super().__init__(line,Profile(**base['profile']),base['model'],base['opening'],base.get('development'))
        self.reference_profile=self.profile;self.configuration=configuration
        self.arm='base';self.ready=False

    def play_turn(self,b):
        if not self.ready:
            p=b.players[b.current];mode=self.configuration['mode']
            if mode in ARMS:self.arm=mode;group=archetype(p.starting_roster);source='fixed'
            else:self.arm,group,source=assessment(self.configuration['selection'],p.starting_roster,p.energy_types,mode=='strict')
            self.ready=True
            self.pilot_counts['archetype_'+group+'_games']+=1
            self.pilot_counts['archetype_arm_'+self.arm+'_games']+=1
            self.pilot_counts['archetype_source_'+source+'_games']+=1
        # Opening/proof keep their calibrated reference. Only turn scoring is
        # perturbed; profile flags (learned modules enabled) stay identical.
        self.profile=profile_overlay(self.reference_profile,self.arm)
        try:return super().play_turn(b)
        finally:self.profile=self.reference_profile

    def _best_route(self,rows):
        stay=rows[0]
        if self.arm not in ('control','develop'):return super()._best_route(rows)
        if stay['finish'] or not self.profile.mobility:return stay
        best=super()._best_route(rows)
        # Do not trade a safe projected KO for a speculative retreat.
        if stay['ko'] and not stay['danger'] and not best['ko'] and not best['finish']:return stay
        if self.arm=='control' and stay['danger']:
            # Preserve stakes only when a payable replacement attack survives;
            # no blind retreat into another visible KO.
            viable=[r for r in rows[1:] if not r['danger'] and (r['attack'] is not None) and r['score']>=stay['score']+self.profile.margin]
            if viable:
                protected=max(viable,key=lambda r:r['score'])
                if not best['finish'] and protected['score']>best['score']:return protected
        return best

    def _coordinate_action(self,b,kind,prior):
        if kind!='energy' or self.arm!='develop' or prior is None:return prior
        p,f=b.players[b.current],b.players[1-b.current]
        if prior is not p.active or not p.bench or not f.active or not legal(b,p,'energy',prior):return prior
        if any(m.ability in AURAS for m in p.all_in_play()):return prior
        a=p.active;en=p.selected_energy
        hit=self._forecast(b,a,f.active,p.bench,owner=p)
        plus=self._forecast(b,replace(a,energy=[*a.energy,en]),f.active,p.bench,owner=p)
        if not hit['attack'] or plus['ko'] or plus['value']>hit['value']+5:return prior
        # Only a typed, real progress toward a payable current bench attack.
        # Avoid investing in hypothetical unknown evolutions here.
        options=[]
        for m in p.bench:
            for attack in m.card.attacks:
                before=gap(attack.cost,m.energy,p.energy_types);after=gap(attack.cost,[*m.energy,en],p.energy_types)
                if 0<=after<before<=3 and attack.damage>=40 and m.max_hp-m.damage>=40:
                    options.append((attack.damage-22*after+.10*(m.max_hp-m.damage),m))
        if not options:return prior
        target=max(options,key=lambda x:x[0])[1]
        if legal(b,p,'energy',target):
            self.pilot_counts['archetype_develop_energy']+=1;return target
        return prior

def validate(selection,reference_id):
    if not isinstance(selection,dict) or selection.get('schema')!=SCHEMA or selection.get('reference_id')!=reference_id:raise ValueError('Referência de portfólio incompatível')
    if set(selection.get('groups',{}))!=set(GROUPS) or not isinstance(selection.get('families'),dict):raise ValueError('Perfis incompatíveis')
    for key,row in [*selection['groups'].items(),*selection['families'].items()]:
        if not isinstance(row,dict) or row.get('selected') not in ARMS or row.get('approved') not in (*ARMS,None) or type(row.get('veto',False)) is not bool:raise ValueError('Seleção inválida')
    return selection

def strategy_policy(base,mode,selection=None):
    from self_play import policy_id
    if not base.get('integrated') or any(base.get(k) for k in ('archetype_strategy','coordinated','strategic_sequence')):raise ValueError('Referência integrada obrigatória')
    if mode not in (*ARMS,'strict','screen'):raise ValueError('Modo desconhecido')
    if mode in ('strict','screen'):validate(selection,policy_id(base))
    elif selection is not None:raise ValueError('Braço fixo não usa seleção')
    return dict(base,name=NAME if mode=='strict' else SCREEN_NAME if mode=='screen' else 'Perfil '+mode+' · experimental',
                archetype_strategy=dict(schema=SCHEMA,mode=mode,selection=selection))

def _paired(results,deck_ids,arm):
    up=down=n=0
    for (d,j),runs in results.items():
        if d not in deck_ids:continue
        a,b=runs['base'],runs[arm]
        if len(a)!=len(b):raise ValueError('Partidas não pareadas')
        n+=len(a);up+=sum(x!='left' and y=='left' for x,y in zip(a,b));down+=sum(x=='left' and y!='left' for x,y in zip(a,b))
    return dict(n=n,up=up,down=down,delta=(up-down)/max(1,n))

def index_runs(rows):
    out=defaultdict(dict);seen=set();series={}
    for r in rows:
        d,j,k=r['deck'],r['rival'],r['kind']
        key=(d,j,k)
        if key in seen or k not in ARMS or len(r['results'])!=r['games'] or any(x not in ('left','right','draw') for x in r['results']):raise ValueError('Série inválida')
        pair=(r.get('seed'),r['games'])
        if type(pair[0]) is not int or (d,j) in series and series[d,j]!=pair:raise ValueError('Sementes não pareadas')
        series[d,j]=pair;seen.add(key);out[d,j][k]=r['results']
    if any(set(v)!=set(ARMS) for v in out.values()):raise ValueError('Portfólio incompleto')
    return out

def select(train_rows,metadata,reference_id):
    runs=index_runs(train_rows);decks={d for d,j in runs};groups={g:{d for d in decks if metadata[d]['group']==g} for g in GROUPS}
    out=dict(schema=SCHEMA,reference_id=reference_id,groups={},families={})
    for g,ids in groups.items():
        scores={a:_paired(runs,ids,a) for a in ARMS}
        # Strictly positive observed improvement required before screen.
        best=max(ARMS,key=lambda a:scores[a]['delta'])
        out['groups'][g]=dict(selected=best,approved=None,train=scores)
    families=defaultdict(set)
    for d in decks:families[metadata[d]['family']].add(d)
    for f,ids in families.items():
        g=metadata[next(iter(ids))]['group'];scores={a:_paired(runs,ids,a) for a in ARMS}
        def pooled(a):
            r=scores[a];anchor=out['groups'][g]['train'][a]['delta']
            return (r['up']-r['down']+256*anchor)/(r['n']+256)
        best=max(ARMS,key=pooled)
        out['families'][f]=dict(selected=best,approved=None,train=scores,group=g,deck_count=len(ids),veto=best=='base')
    return validate(out,reference_id)

def calibrate(selection,cal_rows,metadata):
    from copy import deepcopy
    out=deepcopy(selection);runs=index_runs(cal_rows);decks={d for d,j in runs}
    # Families and groups selected beforehand; no alternate-arm reselection.
    comparisons=len(out['groups'])+len(out['families'])
    for key,row in [*out['groups'].items(),*out['families'].items()]:
        ids={d for d in decks if (metadata[d]['group'] if key in GROUPS else metadata[d]['family'])==key}
        arm=row['selected'];r=_paired(runs,ids,arm)
        lo,hi=paired_interval(r['up'],r['down'],r['n'],comparisons)
        r.update(lower=lo,upper=hi);row['calibration']=r
        minimum=512 if key in GROUPS else 192
        if arm!='base' and r['n']>=minimum and r['up']+r['down']>=20 and lo>0:
            row['approved']=arm
        elif key not in GROUPS and r['n']>=minimum and (arm=='base' or r['delta']<0):
            row['approved']='base';row['veto']=True
        else:row['approved']=None
    return validate(out,out['reference_id'])

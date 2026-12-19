"""Partial pooling of verified action preferences by the own deck's main Pokemon.

Selection/fit and calibration use disjoint seed groups. No knowledge of the
opposing deck list, hidden cards, matchup results or player name at inference.
Unseen families and unsupported heads retain the frozen general policy.
"""
from collections import Counter,defaultdict
from hashlib import sha256
import json
import numpy as np
from action_adaptive import _rows, _calibrate, basis
from learning_cycle import partition
from action_learning import validate_model,N
from training_center import signature
from matchup_compatibility import load_compiled_deck
from battle_engine import validate_deck
from sequence_pilot import SequencePilot

NAME='Especialista · experimental'
SCHEMA=1


def family_key(roster,energy):
    pokemon=[c for c in roster if c.kind=='pokemon']
    main=sorted({c.id for c in pokemon if c.stage>0 or c.points>=2})
    if not main:main=sorted({c.id for c in pokemon})
    return sha256(json.dumps([main,sorted(energy)],separators=(',',':')).encode()).hexdigest()


def _fit_local(groups,head):
    a=head['adaptive'];non=a['variant'].startswith('nonlinear')
    anchor=np.asarray(a['weights'],dtype=float)
    rows=[];weights=[]
    for g in groups.values():
        for v,d,n in g:
            rows.append(v)
            weights.append(d*n/(n+2)/len(g))
    x=basis(rows,non);q=np.asarray(weights)
    q=q/max(1e-12,q.sum())
    w=anchor.copy()
    # More conservative with less evidence. Anchor on the general policy.
    reg=.06+8/len(groups)
    for _ in range(100):
        err=q/(1+np.exp(np.clip(x@w,-40,40)))
        w=np.clip(w+.35*(np.einsum('ij,i->j',x,err)-reg*(w-anchor)),-10,10)
    return w


def fit_specialists(memory,gameplay,planner):
    base=validate_model(planner['model'])
    if not base.get('adaptive_schema'):raise ValueError('Prepare a Adaptativa antes de treinar especialistas.')
    labels=memory.get('action_labels',[])
    relevant={x.get('deck') for x in labels if isinstance(x,dict)}
    mapping={};names=defaultdict(set);skipped=[]
    for d in memory['decks']:
        key=signature(d)
        if key not in relevant:continue
        try:
            cards=load_compiled_deck(d,gameplay)
            validate_deck(cards,tuple(d['energy_types']))
            f=family_key(cards,d['energy_types'])
        except (ValueError,KeyError,TypeError,RuntimeError) as exc:
            skipped.append(dict(deck=d['name'],reason=str(exc)[:200]));continue
        mapping[key]=f;names[f].add(d['name'])
    report=[];families=defaultdict(dict)
    for k,head in base['heads'].items():
        if 'adaptive' not in head:continue
        gs,reserve=partition(_rows(labels,k))
        by=defaultdict(dict);cal=defaultdict(dict)
        for key,g in gs.items():
            if key[0] in mapping:by[mapping[key[0]]][key]=g
        for key,g in reserve.items():
            if key[0] in mapping:cal[mapping[key[0]]][key]=g
        for f in sorted(set(by)|set(cal)):
            train=by[f];test=cal[f]
            row=dict(family=f,names=sorted(names[f]),decision=k,train_games=len(train),
                     calibration_games=len(test),selected_games=0,accuracy=None,
                     global_accuracy=None,lower=None,enabled=False,reason='pouca evidência')
            report.append(row)
            if len(train)<40 or len(test)<25:continue
            a=head['adaptive'];non=a['variant'].startswith('nonlinear')
            w=_fit_local(train,head)
            pairs=[]
            for g in test.values():
                x=basis([v for v,_,_ in g],non);s=x@w
                i=int(np.argmax(np.abs(s)))
                pairs.append((float(s[i]),float(x[i]@np.asarray(a['weights']))))
            _,choice=_calibrate([s for s,_ in pairs])
            row['reason']='calibração insuficiente'
            if choice is None:continue
            compared=[(s,g) for s,g in pairs if abs(s)>=choice['cutoff']]
            acc=sum(g>0 for s,g in compared)/len(compared)
            row.update(selected_games=choice['games'],accuracy=choice['accuracy'],
                       global_accuracy=acc,lower=choice['lower'])
            # A head with no general intervention can qualify independently.
            # Otherwise require improvement on the SAME comparisons.
            if a['cutoff'] is not None:
                global_selected=[g for _,g in pairs if abs(g)>=a['cutoff']]
                from action_adaptive import _lower
                global_correct=sum(g>0 for g in global_selected)
                global_lower=_lower(global_correct,len(global_selected))
                local_evidence=choice['games']*(2*choice['lower']-1)
                global_evidence=len(global_selected)*max(0,2*global_lower-1)
                row.update(global_selected_games=len(global_selected),global_lower=global_lower)
                # A local cutoff may cover more states without reducing
                # reliability. Compare conservative net-correct evidence.
                if choice['accuracy']<acc or (choice['accuracy']==acc and local_evidence<=global_evidence):
                    row['reason']='sem melhora sobre a geral';continue
            row.update(enabled=True,reason='calibrado em sementes separadas')
            families[f][k]=dict(n=len(train),weights=w[:N].tolist(),
                                adaptive=dict(variant=a['variant'],weights=w.tolist(),cutoff=choice['cutoff']))
    return dict(schema=SCHEMA,families=dict(families),report=report,skipped=skipped)


def specialist_policy(planner,result):
    if result.get('schema')!=SCHEMA or not planner.get('planner') or planner.get('position'):
        raise ValueError('Especialista incompatível')
    return dict(planner,name=NAME,specialist=dict(schema=SCHEMA,families=result['families']))


class SpecialistPilot(SequencePilot):
    def __init__(self,line,profile,model,specialist):
        super().__init__(line,profile,model)
        if specialist['schema']!=SCHEMA:raise ValueError('Versão de especialista desconhecida')
        self.general=model;self.families=specialist['families'];self._specialist_ready=False
        self._local_heads=set()

    def configure_own_deck(self,cards):
        roster=tuple(cards)
        from battle_engine import Card
        if len(roster)!=20 or not all(isinstance(c,Card) for c in roster):
            raise ValueError('Perfil próprio requer as 20 cartas originais')
        self._own_deck_roster=roster
        parent=getattr(super(),'configure_own_deck',None)
        if parent:parent(roster)
        self._specialist_ready=False
        self._local_heads=set()
        self.model=self.general
        return self

    def play_turn(self,battle):
        if not self._specialist_ready:
            roster=getattr(self,'_own_deck_roster',())
            key=family_key(roster,battle.players[battle.current].energy_types)
            local=self.families.get(key,{}) if roster else {}
            if local:
                heads=dict(self.general['heads'])
                for k,h in local.items():
                    heads[k]=dict(heads[k],**h)
                self.model=validate_model(dict(self.general,heads=heads))
                self._local_heads=set(local)
                self.pilot_counts['specialist_games']+=1
                for k in local:self.pilot_counts['specialist_'+k+'_games']+=1
            else:self.pilot_counts['specialist_fallback_games']+=1
            self._specialist_ready=True
        return super().play_turn(battle)

    def choose(self,b,p,k,chosen):
        out=super().choose(b,p,k,chosen)
        if k in self._local_heads and out is not chosen:
            self.pilot_counts['specialist_'+k+'_changes']+=1
        return out

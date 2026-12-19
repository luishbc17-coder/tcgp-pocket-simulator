"""Private portfolio train/calibrate/test, no held-out outcome feedback."""
import argparse,json
from time import process_time
from concurrent.futures import ProcessPoolExecutor
import development_experiment as de
from development_model import integrated_policy
from archetype_strategy import ARMS,archetype,strategy_family,strategy_policy,select,calibrate
from self_play import policy_id
from deck_pilot import factories,versus
from batch_runner import run_technical_batch

def init(memory,gameplay,artifact,mode):
    global base,policies,metadata
    de.init(memory,gameplay,artifact,'test');a=de.read(artifact)
    base=integrated_policy(de.planner,de.opening,de.development)
    metadata={i:dict(group=archetype(d),family=strategy_family(d,de.zones[i])) for i,d in enumerate(de.decks)}
    policies={'base':base}
    for k in ARMS[1:]:policies[k]=strategy_policy(base,k)
    if mode=='test':
        for k in ('strict','screen'):policies[k]=strategy_policy(base,k,a['archetype_selection'])

def task(t):
    i,j,k,n,seed=t
    start=process_time()
    r=run_technical_batch(de.decks[i],de.decks[j],de.zones[i],de.zones[j],line_map=de.line,seed=seed,games=n,agent_mode='strategic',agent_factories=factories(versus(policies[k],None)),keep_replay=False,collect_details=False,collect_outcomes=True)
    if r['failed'] or r['completed']!=n:raise ValueError(r['errors'][:2])
    return dict(deck=i,rival=j,kind=k,games=n,seed=seed,results=r['round_outcomes'],counts=r['pilot_counts']['left'],cpu=process_time()-start)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode',choices=['train','calibration','fit','test'])
    for k in ('memory','gameplay','artifact'):p.add_argument('--'+k,required=True)
    p.add_argument('--train');p.add_argument('--calibration');p.add_argument('--decks');p.add_argument('--rivals');p.add_argument('--games',type=int,default=64);p.add_argument('--seed',type=int,default=2010000000);p.add_argument('--workers',type=int,default=8);p.add_argument('--arms',default='base,screen,strict')
    a=p.parse_args()
    if a.mode=='fit':
        init(a.memory,a.gameplay,a.artifact,'train');art=de.read(a.artifact)
        if a.train.endswith('.json.gz'):data=de.read(a.train);t=data['train'];c=data['calibration']
        else:
            with open(a.train) as f:t=[json.loads(x) for x in f]
            with open(a.calibration) as f:c=[json.loads(x) for x in f]
        if {r['seed']+i for r in t if r['kind']=='base' for i in range(r['games'])}&{r['seed']+i for r in c if r['kind']=='base' for i in range(r['games'])}:raise ValueError('Sementes sobrepostas')
        sel=calibrate(select(t,metadata,policy_id(base)),c,metadata)
        print(json.dumps(dict(schema=1,planner_reference=art['planner_reference'],opening=art['opening'],development=art.get('development'),archetype_selection=sel)));return
    ids=list(map(int,a.decks.split(',')));rivals=list(map(int,a.rivals.split(',')))
    if len(set(ids))!=len(ids) or len(set(rivals))!=len(rivals) or not 4<=a.games<=512 or a.games%4:raise ValueError('Plano inválido')
    ks=a.arms.split(',') if a.mode=='test' else ARMS
    tasks=[(i,j,k,a.games,a.seed+10000*x+1000*y) for x,i in enumerate(ids) for y,j in enumerate(rivals) if i!=j for k in ks]
    with ProcessPoolExecutor(max_workers=a.workers,initializer=init,initargs=(a.memory,a.gameplay,a.artifact,a.mode)) as ex:
        for row in ex.map(task,tasks):print(json.dumps(row),flush=True)
if __name__=='__main__':main()

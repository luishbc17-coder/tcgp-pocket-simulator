"""Reproduce early-energy training and fresh paired tests from private input files.

Run from the repository. Output JSONL is streamed per matchup; fitting is a
separate step. Never put private memory/weights in the repository.
"""
import argparse,gzip,json
from concurrent.futures import ProcessPoolExecutor
from gameplay_catalog import evolution_line_map
from matchup_compatibility import load_compiled_deck
from training_agent import Profile
from development_model import collect_case,fit_development,development_policy,integrated_policy
from opening_model import opening_policy
from turn_combo import fast_draw_policy
from self_play import policy_id
from deck_pilot import factories,versus
from batch_runner import run_technical_batch

def read(path):
    with (gzip.open(path,'rt') if path.endswith('.gz') else open(path,encoding='utf-8')) as f:return json.load(f)

def init(memory,gameplay,artifact,mode,rival_policy="strategic"):
    global decks,zones,line,planner,opening,development,profile,policies,rival
    m=read(memory);g=read(gameplay);a=read(artifact)
    planner=a['planner_reference'];opening=a['opening'];development=a.get('development')
    profile=Profile(**planner['profile']);line=evolution_line_map(g)
    decks=[load_compiled_deck(x,g) for x in m['decks']];zones=[tuple(x['energy_types']) for x in m['decks']]
    policies=[fast_draw_policy(planner),opening_policy(planner,opening)]
    rival=policies[1] if rival_policy=='opening' else None
    if mode=='test':
        if development and development.get('cutoff') is not None:policies.append(development_policy(planner,opening,development))
        else:development=None
        policies.append(integrated_policy(planner,opening,development))

def evaluate(task):
    i,j,k,n,seed=task
    if k is None:
        rows=[];runs=0
        for index in range(n):
            r,c=collect_case(decks[i],decks[j],zones[i],zones[j],line,profile,planner['model'],opening,seed+index,index)
            runs+=c
            if r:r.update(deck=i,rival=j);rows.append(r)
        return dict(deck=i,rival=j,rows=rows,games=runs,errors=[])
    out=run_technical_batch(decks[i],decks[j],zones[i],zones[j],line_map=line,seed=seed,games=n,agent_mode='strategic',agent_factories=factories(versus(policies[k],rival)),keep_replay=False,collect_details=False,collect_outcomes=True)
    if out['failed'] or out['completed']!=n:raise ValueError(out['errors'][:2])
    return [i,j,k,out['outcomes']['left'],out['round_outcomes'],out['pilot_counts']['left'],out['elapsed_seconds']]

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode',choices=['collect','fit','test'])
    p.add_argument('--artifact',required=True,help='JSON containing planner_reference and opening')
    p.add_argument('--memory');p.add_argument('--gameplay');p.add_argument('--decks');p.add_argument('--rivals')
    p.add_argument('--games',type=int,default=160);p.add_argument('--seed',type=int,default=1610000000);p.add_argument('--workers',type=int,default=4)
    p.add_argument('--rival-policy',choices=['strategic','opening'],default='strategic')
    p.add_argument('--training',help='JSONL produced by collect; fit mode')
    args=p.parse_args()
    if args.mode=='fit':
        if not args.training:p.error('--training required')
        a=read(args.artifact)
        with open(args.training,encoding='utf-8') as f:runs=[json.loads(x) for x in f]
        if any(r.get('errors') for r in runs):raise ValueError('Training errors present')
        model=fit_development([x for r in runs for x in r['rows']],policy_id(opening_policy(a['planner_reference'],a['opening'])))
        print(json.dumps(dict(planner_reference=a['planner_reference'],opening=a['opening'],development=model),ensure_ascii=False));return
    if args.mode=='collect' and args.rival_policy!='strategic':p.error('collector requires strategic rival')
    if not all((args.memory,args.gameplay,args.decks,args.rivals)):p.error('--memory --gameplay --decks --rivals required')
    if not 1<=args.games<=1000 or not 1<=args.workers<=16:p.error('invalid games or workers')
    ids=list(map(int,args.decks.split(',')));rivals=list(map(int,args.rivals.split(',')))
    if len(set(ids))!=len(ids) or len(set(rivals))!=len(rivals):p.error('duplicate deck indexes')
    init(args.memory,args.gameplay,args.artifact,args.mode,args.rival_policy)
    if any(not 0<=i<len(decks) for i in ids+rivals):p.error('deck index outside memory')
    ks=[None] if args.mode=='collect' else range(len(policies))
    tasks=[(i,j,k,args.games,args.seed+10000*idx+1000*h) for idx,i in enumerate(ids) for h,j in enumerate(rivals) if i!=j for k in ks]
    with ProcessPoolExecutor(max_workers=args.workers,initializer=init,initargs=(args.memory,args.gameplay,args.artifact,args.mode,args.rival_policy)) as ex:
        for r in ex.map(evaluate,tasks):print(json.dumps(r,ensure_ascii=False),flush=True)

if __name__=='__main__':main()

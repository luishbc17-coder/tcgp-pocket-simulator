"""Optional offline action training: no Streamlit session or server required.
Use a local gameplay catalog matching the original checkpoint, not a mutable URL.
"""
import argparse,json,sys,shutil
from pathlib import Path
from action_execution import Store,Execution,Paused,resources
from action_lab import learn,read_memory
from training_memory import read_json,compressed

def write_atomic(path,data):
    p=Path(path);tmp=p.with_name(p.name+'.tmp');tmp.write_bytes(data);tmp.replace(p)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--memory',required=True);ap.add_argument('--gameplay',required=True,help='cards.gameplay.min.json do catálogo usado no aplicativo')
    source=ap.add_mutually_exclusive_group(required=True);source.add_argument('--config');source.add_argument('--resume',help='checkpoint portátil JSON.GZ')
    ap.add_argument('--workers',type=int,default=2);ap.add_argument('--seconds',type=int,default=90,help='Duração aproximada por etapa; 0 = contínuo')
    ap.add_argument('--output',default='resultado_v09232');args=ap.parse_args()
    if args.workers<1 or args.seconds<0:ap.error('Parâmetros inválidos')
    dest=Path(args.output);dest.mkdir(parents=True,exist_ok=True)
    db=dest/'checkpoint.sqlite3'
    if args.resume:
        if db.exists():ap.error('Use uma pasta de saída nova para importar um checkpoint portátil.')
        imported=Store.restore(Path(args.resume).read_bytes());shutil.move(imported.path,db);store=Store(db);cfg=store.manifest()['config']
    else:
        cfg=json.loads(Path(args.config).read_text(encoding='utf-8'));store=Store(db)
    m=read_memory(read_json(Path(args.memory).read_bytes()));g=read_json(Path(args.gameplay).read_bytes())
    execution=Execution(store,workers=args.workers,seconds=args.seconds or None)
    print('Recursos:',resources(),flush=True)
    def progress(n,total,msg):
        if n==total or n%64==0:print(f'{msg}: {n}/{total} | novos lotes {execution.new_chunks} | partidas novas {execution.new_games}',flush=True)
    try:
        cfg=dict(cfg);t=cfg.pop('train_decks');v=cfg.pop('holdout_decks')
        r=learn(m,t,v,g,**cfg,execution=execution,progress=progress)
        write_atomic(dest/'aprendizado_v09232.json',json.dumps({k:v for k,v in r.items() if k!='memory'},ensure_ascii=False).encode())
        write_atomic(dest/'memoria_ia_v09232.json.gz',compressed(r['memory']))
        print('Concluído.',flush=True)
    except Paused:print('Etapa pausada. Repita o comando com --config e a mesma pasta ou use --resume em outra pasta.',flush=True)
    finally:
        execution.close()
        if store.manifest():write_atomic(dest/'checkpoint_v09232.json.gz',store.export())
        print(execution.stats(),flush=True)

if __name__=='__main__':main()

"""Portable cache of completed Montador blocks, not an executable object.
A checksum checks accidental corruption, not authenticity of imported results.
Exact search specification must match before any block can be reused.
"""
import json
from deck_memory import digest

VERSION='0.9.24.1'
MAX_BYTES=60_000_000
MAX_ROWS=12000

def export_checkpoint(scope,spec,state):
    body=dict(kind='deck_search_checkpoint',version=VERSION,scope=scope,spec=digest(spec),blocks={k:[[list(key),value] for key,value in state.get(k,{}).items()] for k in ('screens','opening')})
    return json.dumps(dict(body,checksum=digest(body)),ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()

def _tuple(x):
    return tuple(_tuple(v) for v in x) if isinstance(x,list) else x

def restore_checkpoint(payload,scope,spec):
    if len(payload)>MAX_BYTES:raise ValueError('Checkpoint excede 60 MB')
    body=json.loads(payload)
    if not isinstance(body,dict) or body.get('kind')!='deck_search_checkpoint' or body.get('version')!=VERSION or body.get('scope')!=scope or body.get('spec')!=digest(spec):raise ValueError('Checkpoint incompatível: restaure as mesmas cartas, memória, política, catálogo, rivais e parâmetros.')
    check=body.pop('checksum',None)
    if check!=digest(body):raise ValueError('Checksum do checkpoint divergente')
    blocks=body['blocks'];state={}
    if set(blocks)!= {'screens','opening'}:raise ValueError('Blocos inválidos')
    for kind,rows in blocks.items():
        if not isinstance(rows,list) or len(rows)>MAX_ROWS:raise ValueError('Quantidade de blocos inválida')
        state[kind]={}
        for key,value in rows:
            key=_tuple(key)
            if not isinstance(key,tuple) or not key or not isinstance(key[0],str) or not isinstance(value,dict) or key in state[kind]:raise ValueError('Bloco inválido ou duplicado')
            if kind=='screens':
                if len(key)!=4 or type(key[-1]) is not int or not 1<=key[-1]<=1000:raise ValueError('Chave de simulação inválida')
                wins,games=value.get('wins'),value.get('games');rr=value.get('rivals',[])
                if type(wins)is not int or type(games)is not int or not 0<=wins<=games or not rr or any(r.get('played')!=key[-1] or not 0<=r.get('wins',-1)<=key[-1] for r in rr) or games!=sum(r['played'] for r in rr) or wins!=sum(r['wins'] for r in rr):raise ValueError('Totais incompatíveis')
            elif len(key) not in (5,6):raise ValueError('Chave de abertura inválida')
            state[kind][key]=value
    return state

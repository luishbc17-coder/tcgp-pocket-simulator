"""Independent Streamlit route for opt-in, exportable policy calibration."""
import json
import streamlit as st
from c2_training import prepare_c2
from training_center import parse_imports, train, identity, signature, MAX_GAMES
from training_memory import read_json, compressed


def render_training(active_payload,presets,get_preset,get_gameplay):
    st.header('Centro de Treinamento de IA · v0.9.21.3')
    st.caption('Busca evolutiva de parâmetros de mobilidade, energia e treinadores experimentais. Nenhuma lista é alterada. O agente Estratégica continua padrão. Não é uma rede neural.')
    files=st.file_uploader('Importar decks, relatórios de ablação/pilotagem/otimização ou memória de treino (JSON ou JSON.GZ)',type=['json','gz'],accept_multiple_files=True,key='train_uploads')
    if st.button('Carregar experiências',key='train_load',disabled=not files):
        def documents():
            for f in files:
                try:
                    obj=read_json(f.getvalue())
                    if not isinstance(obj,dict):raise ValueError('JSON deve conter um objeto')
                    yield obj
                except Exception as exc:st.error(f'{f.name}: {type(exc).__name__}: {exc}')
        try:
            imported=parse_imports(documents())
            st.session_state['training_imports']=imported
            if imported['seed_blocks']:
                fresh=max(b[1] for b in imported['seed_blocks'])+10000
                if fresh<=2_000_000_000:st.session_state['training_seed']=fresh
        except Exception as exc:st.error(f'Importação incompleta: {type(exc).__name__}: {exc}')
    if st.button('Limpar experiências importadas',key='train_clear'):
        st.session_state.pop('training_imports',None)
    imp=st.session_state.get('training_imports') or parse_imports([])
    st.write(f'{len(imp["decks"])} listas importadas · {len(imp["evidence"])} relatórios de evidência · {len(imp["situations"]):,} registros de decisões · {len(imp["profiles"])} perfis iniciais')
    st.caption(f'{len(imp.get("champions",[]))} perfis históricos preservados · {len(imp.get("counterfactual_labels",[]))} preferências contrafactuais importadas.')
    pool={}
    def add(d):
        try:
            d=identity(d)
            if sum(d['cards'].values())==20:pool.setdefault(signature(d),d)
        except (ValueError,KeyError,TypeError):pass
    for d in imp['decks']:add(d)
    add(active_payload)
    for slug in presets:
        if presets[slug].get('release_stage')=='catalog_only':continue
        try:add(get_preset(slug))
        except (KeyError,ValueError,RuntimeError):pass
    keys=list(pool)
    prepare_c2(st, presets, pool, 'training_decks_selection', 'training_holdout_selection')
    if len(keys)<4:
        st.warning('São necessárias pelo menos quatro listas diferentes para separar treino e validação.');return
    # Prefer imported focal decks (not historical opponents) only when explicitly selected by the user.
    labels=lambda k:f'{pool[k]["name"]} · {k[:6]}'
    if 'training_decks_selection' in st.session_state:
        st.session_state['training_decks_selection']=[k for k in st.session_state['training_decks_selection'] if k in keys]
    t=st.multiselect('Decks de treinamento (2–6)',keys,default=keys[:min(4,len(keys)-2)],max_selections=6,format_func=labels,key='training_decks_selection')
    available=[k for k in keys if k not in t]
    # Do not leave stale selections after the training pool changes.
    if 'training_holdout_selection' in st.session_state:
        st.session_state['training_holdout_selection']=[k for k in st.session_state['training_holdout_selection'] if k in available]
    historical={signature(d) for d in imp['decks']}
    defaults=([k for k in available if k not in historical]+[k for k in available if k in historical])[:2]
    v=st.multiselect('Decks reservados para confirmação (2–4)',available,default=defaults,max_selections=4,format_func=labels,key='training_holdout_selection')
    st.caption('Cada lista enfrenta uma adversária por geração; a rotação opcional percorre os outros adversários em ciclos. Ambos os grupos usam listas fixas; não é todos contra todos. Listas de confirmação podem ter sido usadas em experimentos anteriores, mas não entram na busca desta execução.')
    rival=st.radio('IA adversária fixa',['strategic','decision_v0921'],format_func=lambda x:'Estratégica (controle histórico)' if x=='strategic' else 'Experimental v0.9.21',key='training_rival')
    games=st.select_slider('Partidas por candidato e confronto',options=[32,64,128,256,512,1000],value=128,key='training_games')
    gens=st.slider('Gerações de treinamento',1,10,3,key='training_generations')
    limit=st.select_slider('Limite de registros de situações na memória (inclui importadas)',options=[0,1000,5000,10000,25000,50000,100000],value=100000,key='training_situation_limit')
    if limit<len(imp['situations']):st.warning('A capacidade escolhida é menor que a memória importada: parte dos registros será substituída. Preserve o arquivo original.')
    seed=int(st.number_input('Semente inicial (use uma nova ao continuar o treino)',min_value=0,max_value=2_000_000_000,value=39571041,step=1,key='training_seed'))
    rotate=st.checkbox('Variar adversários a cada geração',value=True,key='training_rotate')
    audits=st.slider('Contrafactuais por geração (até duas partidas adicionais por caso)',0,4,2 if rival=='strategic' else 0,disabled=rival!='strategic',key='training_audits') if rival=='strategic' else 0
    total=games*(4*len(t)*gens+2*len(v))
    maximum=total+2*audits*gens
    st.caption(f'Até {2*audits*gens} partidas adicionais de auditoria, só no treino. Total máximo {maximum:,}.')
    st.metric('Partidas configuradas (busca + confirmação)',f'{total:,}'.replace(',','.'))
    st.caption('Quatro políticas por geração (controle e três candidatas). Sementes novas por geração; mesma semente dentro de cada comparação. A confirmação usa outras listas e outras sementes. Limite de situações não é promessa de preencher o banco.')
    if maximum>MAX_GAMES:st.warning('Reduza gerações, listas ou partidas: limite de 100 mil partidas por execução.')
    if st.button('Treinar e confirmar IA',type='primary',key='training_run',disabled=not(2<=len(t)<=6 and 2<=len(v)<=4 and maximum<=MAX_GAMES)):
        bar=st.progress(0,text='Preparando ambiente de treinamento…')
        try:
            st.session_state.pop('training_compressed_result',None)
            st.session_state['training_result']=train([pool[k] for k in t],[pool[k] for k in v],get_gameplay(),games=games,generations=gens,seed=seed,situation_limit=limit,imports=imp,rival_mode=rival,audit_cases=audits,rotate=rotate,progress=lambda n,total:bar.progress(min(1.,n/total),text=f'{n}/{total} partidas configuradas processadas'))
        except Exception as exc:st.error(f'Treinamento não concluído: {type(exc).__name__}: {exc}')
        finally:bar.empty()
    r=st.session_state.get('training_result')
    if not r:return
    st.divider();st.subheader('Última execução concluída')
    st.caption(f'Semente {r["seed"]} · rival {r["rival_mode"]} · treino: '+', '.join(d['name'] for d in r['training_decks'])+' · confirmação: '+', '.join(d['name'] for d in r['validation_decks']))
    a,b,c=st.columns(3)
    a.metric('Partidas válidas',f'{r["completed"]}/{r["configured"]}');b.metric('Novas situações salvas',f'{r["situations_new"]:,}');c.metric('Memória total',f'{r["situations_saved"]:,}')
    if 'memory_summary' in r:
        st.write('Memória por sessão e geração/bloco histórico');st.json(r['memory_summary'])
        st.caption(f'{r["redundant_outcome_candidates"]} candidatos com resultados idênticos em uma geração (não prova comportamento idêntico). {r["counterfactual_games_attempted"]} execuções de auditoria adicionais.')
        st.write(f'{len(r["memory"]["counterfactual_labels"])} preferências locais guardadas; {len(r["memory"]["champions"])} perfis históricos.')
        if r['counterfactual_audits']:st.dataframe([{k:c.get(k) for k in ('generation','seed','decision','status','actual','counterfactual')} for c in r['counterfactual_audits']],hide_index=True)
    table=[]
    for g in r['generations']:
        for i,x in enumerate(g['candidates']):
            s=x['screen'];q=x['comparison'];table.append({'Geração':g['generation'],'Candidato':i,'Mobilidade':x['profile']['mobility'],'Energia':x['profile']['energy'],'Treinadores':x['profile'].get('trainer',False),'Idêntico ao candidato':x.get('same_outcomes_as'),'Margem recuo':x['profile']['margin'],'Guarda de dano':x['profile']['damage_guard'],'Vitórias':s['wins'],'Partidas':s['games'],'Taxa (%)':round(100*s['wins']/s['games'],2) if s['games'] else None,'Δ vs controle (p.p.)':round(100*q['delta'],2) if q else None})
    st.dataframe(table,hide_index=True,width='stretch')
    st.write('Perfil experimental selecionado antes da confirmação');st.json(r['selected'])
    h=r['holdout'];q=h['comparison']
    if q:st.write(f'Confirmação: {100*q["delta"]:+.2f} p.p. (intervalo aproximado: {100*q["lower"]:+.2f} a {100*q["upper"]:+.2f}). Resultado: {h["status"]}.')
    else:st.warning('Confirmação incompleta: não interpretar taxas como resultado comparável.')
    if r['validation_previously_seen']:st.caption('Listas de confirmação presentes nos imports: '+', '.join(r['validation_previously_seen'])+'. Não são totalmente inéditas no histórico.')
    if r['errors']:st.warning(f'{len(r["errors"])} erros auditados. Consulte o relatório.')
    st.caption('A política experimental não substitui automaticamente a Estratégica. Registros de situação são observações de decisão e resultado, não exemplos de ação ótima. Exportar a memória é necessário para reutilizá-la após reiniciar o app.')
    st.download_button('Baixar relatório de treinamento (JSON)',json.dumps({k:v for k,v in r.items() if k!='memory'},ensure_ascii=False),'treinamento_v09213.json','application/json',key='training_report')
    if st.session_state.get('training_compressed_result_seed')!=r['seed'] or 'training_compressed_result' not in st.session_state:
        st.session_state['training_compressed_result']=compressed(r['memory'])
        st.session_state['training_compressed_result_seed']=r['seed']
    st.download_button('Baixar memória e perfil aprendido (JSON.GZ)',st.session_state['training_compressed_result'],'memoria_ia_v09213.json.gz','application/gzip',key='training_memory')

    def resume():
        st.session_state['training_imports']=parse_imports([r['memory']])
        # Fresh seed beyond the previous reserved blocks (editable on the next run).
        next_seed=max(b[1] for b in r['used_seed_blocks'])+10000
        if next_seed<=2_000_000_000:st.session_state['training_seed']=next_seed
    st.button('Continuar a partir desta memória',on_click=resume,key='training_resume')

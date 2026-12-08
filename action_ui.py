"""Opt-in training and fixed-roster integration, no automatic model deployment."""
import json
import streamlit as st
from action_lab import learn,benchmark,read_memory
from action_learning import validate_model,MIN_LABELS
from training_center import identity,signature
from training_memory import read_json,compressed


def _load(key):
    f=st.file_uploader('Memória de IA (JSON ou JSON.GZ)',type=['json','gz'],key=key+'_file')
    if st.button('Carregar memória',disabled=f is None,key=key+'_load'):
        try:
            m=read_memory(read_json(f.getvalue()));st.session_state['action_memory']=m
            st.session_state.pop('action_result',None);st.session_state.pop('action_benchmark',None);st.session_state.pop('action_compressed',None)
            fresh=max((b[1] for b in m['used_seed_blocks']),default=180000000)+10000
            if fresh<=2_000_000_000:
                st.session_state['action_seed']=fresh;st.session_state['action_bench_seed']=min(fresh+1000000,2_000_000_000)
        except Exception as e:st.error(f'Memória não carregada: {type(e).__name__}: {e}')
    return st.session_state.get('action_memory')

def _pool(m,active,presets,get_preset):
    out={}
    for d in [*m['decks'],active,*[get_preset(k) for k in presets if presets[k].get('release_stage')!='catalog_only']]:
        try:
            x=identity(d)
            if sum(x['cards'].values())==20:out.setdefault(signature(x),x)
        except (ValueError,TypeError,KeyError):pass
    return out

def _scores(h):
    names={'strategic':'Estratégica original','champion':'Perfil calibrado','learned':'Perfil + modelo de ações','energy_only':'Somente energia aprendida','retreat_only':'Somente recuo aprendido','supporter_only':'Somente apoiadores aprendidos'}
    rows=[]
    for k,s in h['screens'].items():
        rows.append({'Política':names[k],'Vitórias':s['wins'],'Partidas':s['games'],'Taxa (%)':round(100*s['wins']/s['games'],2) if s['games'] else None})
    st.dataframe(rows,hide_index=True,width='stretch')
    for k,c in h['comparisons'].items():
        if c:st.write(f'{k}: {100*c["delta"]:+.2f} p.p. (IC aproximado ajustado {100*c["lower"]:+.2f} a {100*c["upper"]:+.2f})')
        else:st.warning(k+': comparação incompleta')
    st.write('Decisões comparadas e modificadas pelo modelo:',h['action_counts'])
    if h.get('action_counts_by_policy'):st.write('Intervenções por política:',h['action_counts_by_policy'])
    if h['errors']:st.warning(f'{len(h["errors"])} falhas auditadas; veja o relatório.')

def render_action_training(active,presets,get_preset,get_gameplay):
    st.header('Laboratório de decisões · v0.9.22.1')
    st.caption('Treino de preferências para energia, recuo comum e apoiadores de compra/cura (Research, Copycat, Irida). A memória observacional seleciona partidas para reprodução, não rotula ações pela vitória final. A IA histórica e o perfil calibrado continuam intactos.')
    m=_load('action_train')
    if not m:return
    st.write(f'{len(m["situations"]):,} observações preservadas · {len(m.get("champions",[]))} perfis históricos · {len(m.get("action_labels",[]))} rótulos de ação já disponíveis.')
    st.caption('Perfil-base importado: '+str(m.get('validation_status','?')))
    with st.expander('Perfil calibrado utilizado'):st.json(m['profile'])
    pool=_pool(m,active,presets,get_preset);keys=list(pool)
    if len(keys)<4:st.warning('São necessários pelo menos quatro decks.');return
    fmt=lambda k:pool[k]['name']+' · '+k[:6]
    # Prioritize known training decks and leave genuinely unused lists to confirmation.
    known={signature(d) for d in m['decks']}
    t=st.multiselect('Treino (2–6 listas)',keys,default=keys[:min(6,len(keys)-2)],max_selections=6,format_func=fmt,key='action_t')
    available=[k for k in keys if k not in t]; defaults=([k for k in available if k not in known]+[k for k in available if k in known])[:4]
    if 'action_v' in st.session_state:st.session_state['action_v']=[k for k in st.session_state['action_v'] if k in available]
    v=st.multiselect('Confirmação (2–4 listas, fora do treino)',available,default=defaults,max_selections=4,format_func=fmt,key='action_v')
    if any(k in known for k in v):st.warning('Algumas listas de confirmação já constam da memória; prefira listas inéditas.')
    historic=st.select_slider('Casos de memória para tentar reproduzir',options=[0,64,128,256,512,1024,2048,4096],value=256,key='action_hist')
    fresh=st.select_slider('Casos novos por deck de treino',options=[32,64,128,256,512,1000],value=128,key='action_fresh')
    games=st.select_slider('Partidas de confirmação por política e confronto',options=[32,64,128,256,512,1000],value=256,key='action_games')
    rotate=st.number_input('Rotação de adversários (0 = próximo deck da lista)',min_value=0,max_value=10,value=1,key='action_rot')
    seed=int(st.number_input('Semente nova',min_value=0,max_value=2_000_000_000,value=180000041,key='action_seed'))
    versus=st.checkbox('Confirmar também contra o perfil campeão',value=True,key='action_vs')
    alts=st.select_slider('Alternativas adicionais por estado',options=[1,2,3],value=2,key='action_alts')
    repeats=st.select_slider('Continuidades por ação (2 = repetir com RNG futuro novo)',options=[1,2],value=2,key='action_repeats')
    ablation=st.checkbox('Validar módulos aprendidos isoladamente',value=True,key='action_ablation')
    max_games=2*historic+(1+alts)*repeats*len(t)*fresh+(6 if ablation else 3)*len(v)*games*(2 if versus else 1)
    st.metric('Orçamento máximo de partidas',f'{max_games:,}'.replace(',','.'))
    st.caption('Históricos: até duas partidas por caso. Novos: até (1 + alternativas) × continuidades, com prefixo e RNG verificados. A repetição muda somente a aleatoriedade futura, não as cartas ocultas já sorteadas. Rótulos exigem diferença líquida de vitórias; cada partida tem peso limitado. Limiar por módulo estimado em validação cruzada por deck; confirmação final não ajusta o modelo.')
    if st.button('Aprender decisões e confirmar',type='primary',disabled=not(2<=len(t)<=6 and 2<=len(v)<=4 and max_games<=100000),key='action_run'):
        bar=st.progress(0,text='Preparando coleta…')
        try:
            st.session_state.pop('action_compressed',None)
            st.session_state['action_result']=learn(m,[pool[k] for k in t],[pool[k] for k in v],get_gameplay(),seed=seed,historical_cases=historic,fresh_per_deck=fresh,games=games,rotation=int(rotate),champion_rival=versus,explore=True,max_alternatives=alts,repetitions=repeats,ablation=ablation,progress=lambda n,total,msg:bar.progress(min(1,n/max(1,total)),text=f'{msg}: {n}/{total}'))
        except Exception as e:st.error(f'Treino não concluído: {type(e).__name__}: {e}')
        finally:bar.empty()
    r=st.session_state.get('action_result')
    if not r:return
    st.subheader('Última execução · '+str(r['seed']))
    st.write('Coleta:',r['case_status']);st.metric('Rótulos elegíveis',r['labels_eligible']);st.write(f'{r["historical_cases_used"]} casos históricos selecionados; {r["fresh_cases"]} novos; {r["counterfactual_games_attempted"]} partidas de auditoria executadas.')
    for k,h in r['model']['heads'].items():
        st.write(f'{k}: {h["n"]} rótulos; '+('habilitado experimentalmente' if h['n']>=MIN_LABELS else 'insuficiente: manter política calibrada'))
    st.write('Exploração e novos rótulos:',r.get('exploration',{}))
    with st.expander('Pesos, validação cruzada por deck e limiares'):st.json(r['model'])
    st.subheader('Confirmação contra Estratégica');_scores(r['holdout'])
    if r['champion_holdout']:st.subheader('Confirmação contra campeão');_scores(r['champion_holdout'])
    st.write('Resultado adicional do modelo:',r['model_status'])
    st.caption('Sem promoção automática. Mesmo uma preferência que reverte uma partida não prova ação ótima em outros estados. Modelos com poucos rótulos ou sem intervenções continuam experimentais.')
    st.download_button('Baixar relatório de ações',json.dumps({k:v for k,v in r.items() if k!='memory'},ensure_ascii=False),'aprendizado_v09221.json','application/json',key='action_report')
    if 'action_compressed' not in st.session_state:st.session_state['action_compressed']=compressed(r['memory'])
    st.download_button('Baixar memória + modelo',st.session_state['action_compressed'],'memoria_ia_v09221.json.gz','application/gzip',key='action_export')
    def resume():
        st.session_state['action_memory']=r['memory'];st.session_state['action_seed']=min(max(b[1] for b in r['memory']['used_seed_blocks'])+10000,2_000_000_000)
    st.button('Continuar com esta memória (ou testar no Montador)',on_click=resume,key='action_resume')

def render_action_benchmark(current,presets,get_preset,get_gameplay,defaults):
    st.divider();st.subheader('Pilotagem aprendida · v0.9.22.1 (experimental)')
    st.caption('Compara listas fixas, sem interferir no otimizador. Importar memória com modelo ou carregar a última memória no Laboratório de decisões.')
    m=_load('action_bench')
    if not m or 'action_model' not in m:return
    archive=[x for x in m.get('action_model_archive',[]) if isinstance(x,dict) and isinstance(x.get('model'),dict)]
    selection=st.selectbox('Modelo aprendido para testar',list(range(len(archive)+1)),format_func=lambda i:'Modelo atual' if i==0 else f'Histórico {i} · '+str(archive[i-1].get('status','?')),key='action_bench_model')
    if selection:
        entry=archive[selection-1];m=dict(m,action_model=entry['model'],action_model_profile=entry.get('profile',m['profile']))
    try:validate_model(m['action_model'])
    except ValueError as e:st.error(str(e));return
    chosen=st.multiselect('Rivais da pilotagem aprendida',list(presets),default=[k for k in defaults if k in presets][:3],max_selections=6,format_func=lambda k:presets[k]['name'],key='action_bench_rivals')
    games=st.select_slider('Partidas por política e rival',options=[64,128,256,512,1000],value=256,key='action_bench_games')
    seed=int(st.number_input('Semente inédita de comparação',min_value=0,max_value=2_000_000_000,value=190000041,key='action_bench_seed'))
    if st.button('Comparar Estratégica, campeão e modelo',disabled=not chosen,key='action_bench_run'):
        try:st.session_state['action_benchmark']=benchmark(m,current,[get_preset(k) for k in chosen],get_gameplay(),games=games,seed=seed)
        except Exception as e:st.error(f'Comparação não concluída: {type(e).__name__}: {e}')
    r=st.session_state.get('action_benchmark')
    if r:
        st.caption(f'Último teste: {r["deck"]["name"]} · semente {r["seed"]}');_scores(r)
        st.download_button('Baixar comparação de ações',json.dumps(r,ensure_ascii=False),'pilotagem_aprendida_v09221.json','application/json',key='action_bench_report')

"""Opt-in training and fixed-roster integration, no automatic model deployment."""
import json
import streamlit as st
from c2_training import prepare_c2
from validation_cache import position_key
from learning_cycle import coverage, NAMES, builder_lists, verdict
from action_lab import learn,benchmark,read_memory,historical_models
from action_execution import Store,Execution,Paused,resources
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
    names={'strategic':'Estratégica original','champion':'Perfil calibrado','learned':'Perfil + modelo de ações','energy_only':'Somente energia aprendida','retreat_only':'Somente recuo aprendido','supporter_only':'Somente apoiadores aprendidos','tactic_only':'Somente táticas de treinador'}
    rows=[]
    for k,s in h['screens'].items():
        rows.append({'Política':names.get(k,k.replace('historical_','Modelo histórico ')),'Vitórias':s['wins'],'Partidas':s['games'],'Taxa (%)':round(100*s['wins']/s['games'],2) if s['games'] else None})
    st.dataframe(rows,hide_index=True,width='stretch')
    for k,c in h['comparisons'].items():
        if c:st.write(f'{k}: {100*c["delta"]:+.2f} p.p. (IC aproximado ajustado {100*c["lower"]:+.2f} a {100*c["upper"]:+.2f})')
        else:st.warning(k+': comparação incompleta')
    st.write('Decisões comparadas e modificadas pelo modelo:',h['action_counts'])
    if h.get('action_counts_by_policy'):st.write('Intervenções por política:',h['action_counts_by_policy'])
    if h.get('reused_policy_games'):st.caption('Partidas equivalentes reaproveitadas (módulo comprovadamente inativo): '+str(h['reused_policy_games']))
    if h['errors']:st.warning(f'{len(h["errors"])} falhas auditadas; veja o relatório.')

def render_action_training(active,presets,get_preset,get_gameplay):
    st.header('Laboratório de decisões · v0.10.0 beta')
    st.caption('Treino de preferências para energia, recuo comum e apoiadores de compra/cura (Research, Copycat, Irida), além de táticas de controle, cura, aceleração e ferramentas. A memória observacional seleciona partidas para reprodução, não rotula ações pela vitória final. A IA histórica e o perfil calibrado continuam intactos.')
    m=_load('action_train')
    if not m:return
    groups=coverage(m.get('action_labels',[]))
    unique=set().union(*groups.values())
    metrics=st.columns(3)
    metrics[0].metric('Observações',f"{len(m['situations']):,}".replace(',','.'))
    metrics[1].metric('Partidas com evidência',f"{len(unique):,}".replace(',','.'))
    metrics[2].metric('Decks pilotados',len({key[0] for key in unique}))
    with st.container(border=True):
        st.subheader('Cobertura por decisão')
        peak=max([1]+[len(g) for g in groups.values()])
        for k,g in groups.items():
            st.progress(len(g)/peak,text=f'{NAMES[k]} · {len(g)} partidas · {sum(map(len,g.values()))} comparações')
        st.caption('Barras relativas à categoria com mais partidas. Uma partida pode contribuir para várias decisões.')
    st.caption('A amostragem direcionada reserva espaço para decisões pouco estudadas. Nos replays históricos, derrotas têm prioridade dentro de cada confronto.')
    with st.expander('Perfil calibrado utilizado'):st.json(m['profile'])
    pool=_pool(m,active,presets,get_preset)
    obs_key=position_key(m['situations'])
    with st.expander('Avaliar posições · diagnóstico experimental'):
        st.caption('O modelo aprende com o tabuleiro, a mão própria e os recursos disponíveis. Cada partida recebe o mesmo peso. Em cada teste, o deck avaliado fica fora dos dois lados do treino.')
        if st.button('Treinar e validar o avaliador',key='position_fit'):
            from position_value import evaluate
            try:
                with st.spinner('Validando por deck…'):
                    st.session_state['position_report']=(obs_key,evaluate(m['situations']))
            except ValueError as e:
                st.warning(str(e))
        report=st.session_state.get('position_report')
        value=report[1] if report and report[0]==obs_key else None
        if isinstance(value,dict) and value.get('schema')==1 and isinstance(value.get('folds'),list):
            try:
                a,b=st.columns(2)
                a.metric('Erro de Brier',f"{value['brier']:.4f}")
                b.metric('Referência constante',f"{value['baseline']:.4f}")
                st.caption(f"{value['positions']} posições · {value['evaluated_games']} de {value['games']} partidas avaliadas. Menor é melhor. O erro mede previsão, não ganho em vitórias.")
                st.dataframe([{'Deck':pool.get(f['deck'],{}).get('name',f['deck'][:8]),'Partidas':f['games'],'Modelo':round(f['brier'],4),'Referência':round(f['baseline'],4)} for f in value['folds']],hide_index=True)
                st.download_button('Exportar avaliador e validação',json.dumps(value,ensure_ascii=False),'avaliador_v0100.json','application/json',on_click='ignore')
            except (KeyError,ValueError,TypeError):
                st.warning('Recalcule o diagnóstico com a memória atual.')
    builder=builder_lists(st.session_state.get('builder_memory') or {})
    if builder:
        st.info(f'{len(builder)} listas do Montador disponíveis para treino. As partidas serão simuladas novamente para verificar cada alternativa.')
        for key,d in builder.items():
            pool.setdefault(key,d)
        with st.expander('Conferir listas do Montador'):
            st.dataframe([{'Lista':pool[k]['name']+' · '+k[:6],'Cartas':', '.join(f'{q}× {cid}' for cid,q in d['cards'].items())} for k,d in builder.items()],hide_index=True)
    st.subheader('Processamento e recuperação')
    st.caption('A memória anterior continua compatível. Comece um novo checkpoint na versão 0.10.')
    f=st.file_uploader('Retomar checkpoint exportado (.json.gz)',type=['gz'],key='action_checkpoint_upload',help='Carregue também a memória original usada para iniciar o experimento. O checkpoint não contém as 100 mil observações.')
    if st.button('Importar checkpoint',disabled=f is None,key='action_checkpoint_import'):
        try:
            restored=Store.restore(f.getvalue());cfg=restored.manifest()['config']
            try:
                for d in cfg['train_decks']+cfg['holdout_decks']:
                    d=identity(d);pool[signature(d)]=d
                settings={'action_t':[signature(d) for d in cfg['train_decks']],'action_v':[signature(d) for d in cfg['holdout_decks']], 'action_hist':cfg['historical_cases'],'action_fresh':cfg['fresh_per_deck'],'action_games':cfg['games'],'action_rot':cfg['rotation'],'action_seed':cfg['seed'],'action_vs':cfg['champion_rival'],'action_alts':cfg['max_alternatives'],'action_repeats':cfg['repetitions'],'action_ablation':cfg['ablation'],'action_directed':cfg.get('directed',False),'action_history':cfg.get('compare_history',False),'action_self_play':cfg.get('self_play_generations',0),'action_review':cfg.get('review_mode',False),'action_resample':cfg.get('resample_hidden',False),'action_selection':cfg.get('selection_games',0)}
            except Exception:restored.delete();raise
            old=st.session_state.get('action_checkpoint_path')
            if old:Store(old).delete()
            st.session_state.update(settings);st.session_state['action_checkpoint_path']=restored.path
            st.session_state.pop('action_result',None);st.session_state.pop('action_compressed',None)
            st.success('Checkpoint importado. Configurações restauradas; a memória e o catálogo serão verificados antes de retomar.')
        except Exception as e:st.error(f'Checkpoint não importado: {type(e).__name__}: {e}')
    path=st.session_state.get('action_checkpoint_path');store=Store(path) if path else None
    manifest=store.manifest() if store else None
    if manifest:
        for d in manifest['config']['train_decks']+manifest['config']['holdout_decks']:
            d=identity(d);pool[signature(d)]=d
        st.caption(f'Checkpoint local · semente {manifest["config"]["seed"]}. Preserve a memória original até concluir.')
        if st.button('Encerrar checkpoint local / iniciar outro experimento',key='action_checkpoint_clear'):
            store.delete();st.session_state.pop('action_checkpoint_path',None);st.session_state.pop('action_result',None);st.session_state.pop('action_compressed',None);st.rerun()
    info=resources();cap=info['worker_cap']
    if 'action_workers' in st.session_state:st.session_state['action_workers']=min(cap,max(1,int(st.session_state['action_workers'])))
    workers=st.selectbox('Processos simultâneos',list(range(1,cap+1)),index=min(2,cap)-1,key='action_workers')
    st.caption(f'CPU detectada: {info["cpu"]} · limite conservador de processos: {cap}. Cada processo recebe apenas cartas compiladas, não a memória inteira.')
    if info['memory_limit'] is not None:st.caption(f'RAM do grupo: {info["memory_used"]/2**20:.0f} / {info["memory_limit"]/2**20:.0f} MiB (inclui outros processos).')
    seconds=st.selectbox('Modo de execução',['45 segundos por etapa','90 segundos por etapa','180 segundos por etapa','Contínuo (com checkpoints locais)'],key='action_slice')
    seconds={'45 segundos por etapa':45,'90 segundos por etapa':90,'180 segundos por etapa':180,'Contínuo (com checkpoints locais)':None}[seconds]
    st.caption('A etapa pausa entre lotes, não no meio de uma partida. A duração pode exceder o limite enquanto termina o lote ou ajusta o modelo. Não há execução em segundo plano entre etapas. Salve o checkpoint após cada etapa.')
    keys=list(pool)
    prepare_c2(st, presets, pool, 'action_t', 'action_v')
    if len(keys)<4:st.warning('São necessários pelo menos quatro decks.');return
    fmt=lambda k:pool[k]['name']+' · '+k[:6]
    # Prioritize known training decks and leave genuinely unused lists to confirmation.
    known={signature(d) for d in m['decks']} | {x.get(k) for x in m.get('action_labels',[]) for k in ('deck','rival')}
    if 'action_t' in st.session_state:
        st.session_state['action_t']=[k for k in st.session_state['action_t'] if k in pool]
    t=st.multiselect('Treino (2–10 listas)',keys,default=keys[:min(6,len(keys)-2)],max_selections=10,format_func=fmt,key='action_t')
    available=[k for k in keys if k not in t and k not in builder]; defaults=([k for k in available if k not in known]+[k for k in available if k in known])[:4]
    if len(available)<2:st.warning('Reserve pelo menos duas listas fora do Montador e do treino para confirmação.')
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
    repeats=st.select_slider('Continuidades por ação',options=[1,2,4,6],value=4,key='action_repeats')
    ablation=st.checkbox('Validar módulos aprendidos isoladamente',value=True,key='action_ablation')
    directed=st.checkbox('Exploração direcionada de treinadores e ferramentas',value=True,key='action_directed')
    history=st.checkbox('Comparar modelos históricos e gerações intermediárias',value=True,key='action_history')
    generations=st.select_slider('Gerações de self-play (0 = método anterior)',options=[0,1,2,3,4],value=2,key='action_self_play')
    st.caption('Casos novos por deck são o orçamento TOTAL, dividido entre gerações. Modelos congelados jogam entre si; a confirmação final não retroalimenta o ajuste.')
    review=st.checkbox('Revisão prioritária das decisões aprendidas (50% dos grupos de casos)',value=True,key='action_review',disabled=not generations) and generations>0
    resample=st.checkbox('Reamostrar ordem oculta de compra quando compatível',value=True,key='action_resample')
    selection=st.select_slider('Partidas por confronto na seleção entre gerações (0 = desativada)',options=[0,16,32,64,128],value=32,key='action_selection',disabled=generations<2)
    if generations<2:selection=0
    st.caption('Seleção intermediária usa listas de treino e sementes separadas. Candidata assume a âncora somente se a vantagem pareada tiver limite inferior positivo; confirmação final não participa.')
    historical_count=(len(historical_models(m,limit=4 if generations else 3))+max(0,generations-1)) if history else 0
    st.caption(f'Modelos adicionais na confirmação: {historical_count}. Casos direcionados dependem das cartas presentes nas listas; nem todos gerarão rótulos.')
    max_games=2*historic+(1+alts)*repeats*len(t)*fresh+(((7 if directed else 6) if ablation else 3)+historical_count)*len(v)*games*(2 if versus else 1)
    max_games+=4*len(t)*selection*max(0,generations-1)
    st.metric('Orçamento máximo de partidas',f'{max_games:,}'.replace(',','.'))
    st.caption('Históricos: até duas partidas por caso. Novos: até (1 + alternativas) × continuidades, com prefixo e RNG verificados. A primeira continuidade é original; as demais mudam o RNG e, se habilitado e seguro, a ordem das pilhas de compra. Mãos são preservadas. Rótulos exigem diferença líquida de vitórias. No self-play, cinco variantes lineares/não lineares competem em validação cruzada por deck; corte por pontuação, não probabilidade de vitória. Memória reaproveitada antes da primeira geração. Confirmação final não ajusta o modelo.')
    if 2<=len(t)<=10 and 2<=len(v)<=4 and max_games<=100000:
        cfg=dict(train_decks=[pool[k] for k in t],holdout_decks=[pool[k] for k in v],seed=seed,historical_cases=historic,fresh_per_deck=fresh,games=games,rotation=int(rotate),champion_rival=versus,explore=True,max_alternatives=alts,repetitions=repeats,ablation=ablation,directed=directed,compare_history=history,self_play_generations=generations,review_mode=review,resample_hidden=resample,selection_games=selection)
        st.download_button('Exportar configuração para processamento local',json.dumps(cfg,ensure_ascii=False),'config_treino_v0100.json','application/json',key='action_config_download',on_click='ignore')
        with st.expander('Executar fora do Streamlit (opcional)'):
            st.caption('Baixe a configuração, a memória original e o catálogo exato. Use action_cli.py em um computador ou servidor Python.')
            if st.button('Preparar catálogo para download',key='action_catalog_snapshot'):
                try:st.download_button('Baixar catálogo de jogo',compressed(get_gameplay()),'catalogo_gameplay_v0100.json.gz','application/gzip',key='action_catalog_download',on_click='ignore')
                except Exception as e:st.error(f'Catálogo não exportado: {e}')

    if st.button('Processar / continuar treinamento',type='primary',disabled=not(2<=len(t)<=10 and 2<=len(v)<=4 and max_games<=100000),key='action_run'):
        bar=st.progress(0,text='Preparando coleta…');status=st.empty()
        if store is None:
            store=Store();st.session_state['action_checkpoint_path']=store.path
        execution=Execution(store,workers=workers,seconds=seconds)
        try:
            st.session_state.pop('action_compressed',None);st.session_state.pop('action_result',None)
            def progress(n,total,msg):
                bar.progress(min(1,n/max(1,total)),text=f'{msg}: {n}/{total}')
                status.caption(f'Lotes novos nesta etapa: {execution.new_chunks} · recuperados: {execution.cached_chunks} · partidas novas: {execution.new_games} · processos: {execution.workers}')
            st.session_state['action_result']=learn(m,[pool[k] for k in t],[pool[k] for k in v],get_gameplay(),seed=seed,historical_cases=historic,fresh_per_deck=fresh,games=games,rotation=int(rotate),champion_rival=versus,explore=True,max_alternatives=alts,repetitions=repeats,ablation=ablation,directed=directed,compare_history=history,self_play_generations=generations,review_mode=review,resample_hidden=resample,selection_games=selection,execution=execution,progress=progress)
            st.success('Treinamento concluído.')
        except Paused:st.info('Etapa concluída. Baixe o checkpoint abaixo e clique em Processar / continuar treinamento para retomar.')
        except Exception as e:st.error(f'Etapa interrompida: {type(e).__name__}: {e}. Lotes já gravados foram preservados, se o servidor ainda estiver disponível.')
        finally:bar.empty();status.empty()
        metrics=execution.stats()
        st.metric('Partidas novas por segundo nesta etapa',metrics['new_games_per_second'])
        st.caption(f'{metrics["new_games"]} partidas novas executadas em {metrics["slice_seconds"]:.1f} s, incluindo recuperação, ajuste e preparação.')
        st.write('Desempenho da etapa:',metrics)
    if store and store.manifest():
        st.write('Checkpoint acumulado:',store.stats())
        st.download_button('Baixar checkpoint parcial / completo',store.export(),f'checkpoint_v0100_{store.manifest()["config"]["seed"]}.json.gz','application/gzip',key='action_checkpoint_download',on_click='ignore')
        st.caption('Em caso de reboot, importe este checkpoint e a memória original. Não use um checkpoint de outra pessoa para validar resultados.')
    r=st.session_state.get('action_result')
    if not r:return
    st.subheader('Última execução · '+str(r['seed']))
    st.info(verdict(r))
    st.caption('Meta de +5 p.p. sobre a Estratégica com limite inferior positivo contra as duas referências. A confirmação exige listas inéditas na memória de IA.')
    if r['model'].get('adaptive_schema'):
        st.dataframe([{'Decisão':NAMES[k],'Ajuste':h['n'],'Calibração':h.get('reserved_games',0),'Uso':'Ativo' if h['adaptive']['cutoff'] is not None else 'Manter regra'} for k,h in r['model']['heads'].items()],hide_index=True)
        st.caption('A calibração usa sementes separadas do ajuste. O teste final usa outros decks.')
    st.write('Coleta:',r['case_status']);st.metric('Rótulos elegíveis',r['labels_eligible']);st.write(f'{r["historical_cases_used"]} casos históricos selecionados; {r["fresh_cases"]} novos; {r["counterfactual_games_attempted"]} partidas de auditoria executadas.')
    for k,h in r['model']['heads'].items():
        st.write(f'{k}: {h.get("pairs",h["n"])} rótulos / {h["n"]} partidas de origem')
        if 'adaptive' in h:
            a=h['adaptive'];st.caption(f'{a["variant"]} · corte de pontuação: {a["cutoff"]:.4f}' if a['cutoff'] is not None else 'Sem suporte cruzado: manter a calibrada')
            with st.expander('Comparação matemática · '+k):st.json(a['candidates'],expanded=False)
        else:st.caption('Modelo histórico; limiar '+str(h.get('threshold',r['model']['threshold'])))
    st.write('Exploração e novos rótulos:',r.get('exploration',{}))
    if r.get('self_play',{}).get('enabled'):
        st.subheader('Gerações de self-play')
        for gen in r['self_play']['generations']:
            with st.expander(f'Geração {gen["generation"]} · {gen["new_labels"]} novos rótulos'):
                st.write('Intervenções na partida original:',gen['baseline_action_counts']);st.write('Preferências em decisões alteradas pela IA:',gen['learned_override_labels']);st.write('Revisão direcionada:',gen.get('targeted_review',{}));st.write('Comparações diretas com a decisão calibrada:',gen.get('direct_calibrated_review',{}));st.write('Continuidades e bloqueios de reamostragem:',gen.get('future_sampling',{}),gen.get('sampling_blockers',{}));st.dataframe(gen['matchups']);st.json(gen['heads'])
        for sel in r['self_play'].get('selection',[]):
            with st.expander(f'Seleção após geração {sel["generation"]} · {sel["selected_name"]}'):
                st.write({k:v for k,v in sel.items() if k!='screens'});st.dataframe([dict(policy=k,wins=z['wins'],games=z['games']) for k,z in sel['screens'].items()])
    with st.expander('Pesos, validação cruzada por deck e limiares'):st.json(r['model'])
    st.subheader('Confirmação contra Estratégica');_scores(r['holdout'])
    if r['champion_holdout']:st.subheader('Confirmação contra campeão');_scores(r['champion_holdout'])
    st.write('Resultado adicional do modelo:',r['model_status'])
    st.caption('Sem promoção automática. Mesmo uma preferência que reverte uma partida não prova ação ótima em outros estados. Modelos com poucos rótulos ou sem intervenções continuam experimentais.')
    st.download_button('Baixar relatório de ações',json.dumps({k:v for k,v in r.items() if k!='memory'},ensure_ascii=False),'aprendizado_v0100.json','application/json',key='action_report')
    if 'action_compressed' not in st.session_state:st.session_state['action_compressed']=compressed(r['memory'])
    st.download_button('Baixar memória + modelo',st.session_state['action_compressed'],'memoria_ia_v0100.json.gz','application/gzip',key='action_export')
    def resume():
        path=st.session_state.pop('action_checkpoint_path',None)
        if path:Store(path).delete()
        st.session_state['action_memory']=r['memory'];st.session_state['action_seed']=min(max(b[1] for b in r['memory']['used_seed_blocks'])+10000,2_000_000_000)
    st.button('Continuar com esta memória (ou testar no Montador)',on_click=resume,key='action_resume')

def render_action_benchmark(current,presets,get_preset,get_gameplay,defaults):
    st.divider();st.subheader('Pilotagem aprendida · v0.10.0 beta (experimental)')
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
        st.download_button('Baixar comparação de ações',json.dumps(r,ensure_ascii=False),'pilotagem_aprendida_v0100.json','application/json',key='action_bench_report')

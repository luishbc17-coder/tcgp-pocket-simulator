"""Independent fixed-deck comparison in Montador."""
import json
import streamlit as st
from validation_cache import position_key,model_key
from deck_memory import finalists,digest,merge
from deck_pilot import describe
from deck_search import SearchPaused
from deck_checkpoint import export_checkpoint,restore_checkpoint
from sequence_benchmark import benchmark


def render_sequence(*,archive,draft,energy,focus,core,get_gameplay,policies,by_id,priority,screen_rivals,get_preset,objective,workers,stage_seconds):
    with st.expander('Planejamento · comparar pilotagens no mesmo deck',expanded=False):
        st.caption('Teste a Planejadora sem confundir mudanças no deck ou na IA adversária. Nenhuma política é promovida automaticamente.')
        if 'Planejadora · memória importada' not in policies:
            frozen=next((p for p in policies.values() if p and p.get('planner') and not any(p.get(k) for k in ('opening','development','integrated','coordinated','strategic_sequence','archetype_strategy','fast_draw','combo','position','specialist','rollout','selective','direct','win_proof'))),None)
            if frozen is None:
                st.info('Importe e prepare a memória de pilotagem ou um artefato congelado.');return
            # The legacy comparison helpers expect these two keys. Both
            # aliases retain their exact policy IDs; no weights are refitted.
            policies={k:p for k,p in policies.items() if p is not frozen}
            st.caption('Comparação com a referência congelada do artefato, sem novo ajuste.')
            policies['Planejadora · memória importada']=frozen
            from self_play import entry
            policies['Adaptativa · memória importada']=entry('Adaptativa · referência congelada',frozen['profile'],frozen['model'])
        pool=finalists(archive,draft,energy,focus)
        if sum(draft.values())==20:
            pool=[r for r in pool if r['cards']!=draft]+[dict(cards=dict(draft),selected=True,games=0,wins=0)]
        if not pool:
            st.info('Importe a memória do Montador e confira rascunho, foco e energia.');return
        by={digest(r['cards']):r for r in pool}
        keys=sorted(by,key=lambda k:(by[k]['selected'],by[k]['games']>=96,by[k]['wins']/max(1,by[k]['games']),by[k]['games']),reverse=True)
        def label(k):
            r=by[k];mons=', '.join(f'{q}× {by_id.get(cid,{}).get("name",cid)}' for cid,q in r['cards'].items() if by_id.get(cid,{}).get('type')=='Pokémon')
            if not r['games']:return f'Rascunho atual · {mons} · {k[:6]}'
            return f'{mons or "Lista"} · {r["wins"]}/{r["games"]} histórico · {k[:6]}'
        chosen=st.selectbox('Deck fixo para comparação de pilotagem',keys,format_func=label,key='sequence_base_'+digest(sorted(keys))[:10]);cards=by[chosen]['cards']
        defaults=['Estratégica original','Adaptativa · memória importada','Planejadora · memória importada']
        from value_policy import NAME,position_policy
        from position_value import evaluate
        memory=st.session_state.get('action_memory') or {}
        observations=memory.get('situations',[])
        obs_key=position_key(observations)
        # Fetch the gameplay catalogue only if training or verifying a cached result.
        loaded_gameplay=[]
        def gameplay_data():
            if not loaded_gameplay:loaded_gameplay.append(get_gameplay())
            return loaded_gameplay[0]
        model_keys={}
        def key_for(reference):
            if reference not in model_keys:
                model_keys[reference]=model_key(memory,gameplay_data(),reference,obs_key)
            return model_keys[reference]
        def matches(saved,reference):
            if not saved:return False
            try:return saved==key_for(reference)
            except Exception as exc:
                st.warning(f'Não foi possível verificar o catálogo do modelo: {exc}')
                return False
        policies=dict(policies)
        st.subheader('Avaliador de posições')
        st.caption('A quarta pilotagem usa o tabuleiro para revisar energia, recuo e cura. Fica disponível somente nesta comparação.')
        if st.button('Preparar IA Posicional',disabled=not observations,key='sequence_position_fit'):
            try:
                with st.spinner('Treinando e validando por deck…'):
                    st.session_state['position_report']=(obs_key,evaluate(observations))
            except ValueError as exc:
                st.warning(str(exc))
        fitted=st.session_state.get('position_report')
        if fitted and fitted[0]==obs_key:
            try:
                report=fitted[1]
                policies[NAME]=position_policy(policies[defaults[2]],report)
                defaults.append(NAME)
                st.caption(f"Erro de Brier de {report['brier']:.4f} contra {report['baseline']:.4f} da referência. Menor é melhor. A comparação pode incluir decks já vistos.")
            except ValueError as exc:
                st.warning(str(exc))
        from archetype_policy import NAME as EXPERT,fit_specialists,specialist_policy
        with st.container(border=True):
            st.subheader('Aprendizado por arquétipo')
            st.caption('A Especialista usa a composição conhecida do próprio deck e calibra cada tipo de decisão com sementes separadas. Sem evidência suficiente, mantém a Planejadora.')
            if st.button('Treinar Especialistas',disabled=not memory.get('action_labels'),key='sequence_expert_fit'):
                try:
                    with st.spinner('Ajustando os modelos por família…'):
                        expert_report=fit_specialists(memory,gameplay_data(),policies[defaults[2]])
                    st.session_state['sequence_expert']=(key_for(describe(policies[defaults[2]])['id']),expert_report)
                except Exception as exc:st.warning(f'Treino não concluído: {exc}')
            fitted_expert=st.session_state.get('sequence_expert')
            if fitted_expert and matches(fitted_expert[0],describe(policies[defaults[2]])['id']):
                expert_report=fitted_expert[1]
                cols=st.columns(2)
                cols[0].metric('Famílias calibradas',len(expert_report['families']))
                cols[1].metric('Módulos calibrados',sum(map(len,expert_report['families'].values())))
                st.dataframe([{'Família':' / '.join(r['names']),'Decisão':r['decision'],'Ajuste':r['train_games'],'Calibração':r['calibration_games'],'Uso':r['reason']} for r in expert_report['report']],hide_index=True)
                st.download_button('Exportar diagnóstico por arquétipo',json.dumps(expert_report,ensure_ascii=False),'especialistas_v0100.json','application/json',on_click='ignore')
                if expert_report['families']:
                    policies[EXPERT]=specialist_policy(policies[defaults[2]],expert_report)
                    defaults=[k for k in defaults if k!='Adaptativa · memória importada']+[EXPERT]
                else:st.info('Nenhum módulo passou pelos critérios nesta rodada. A Planejadora continua sendo a referência.')
        with st.expander('Comparar com uma memória anterior'):
            st.caption('Importe a memória usada antes do novo treino para manter uma referência congelada. Só o modelo ajustado fica na sessão adicional.')
            ref_upload=st.file_uploader('Memória anterior de IA (JSON ou GZ)',type=['json','gz'],key='sequence_old_memory')
            if st.button('Preparar referência anterior',disabled=ref_upload is None,key='sequence_old_prepare'):
                try:
                    from action_lab import read_memory
                    from training_memory import read_json
                    from deck_pilot import from_memory,planner_from_adaptive
                    with st.spinner('Ajustando a referência anterior…'):
                        ref=planner_from_adaptive(from_memory(read_memory(read_json(ref_upload.getvalue()))))
                    st.session_state['sequence_old_policy']=dict(ref,name='Planejadora · memória anterior')
                except Exception as exc:st.warning(f'Referência não carregada: {exc}')
            ref=st.session_state.get('sequence_old_policy')
            if ref:
                if describe(ref)['id'] not in {describe(p)['id'] for p in policies.values()}:
                    policies[ref['name']]=ref
                    defaults=[k for k in defaults if k!='Adaptativa · memória importada']
                    if len(defaults)>=4:defaults=[k for k in defaults if k!='Estratégica original']
                    defaults.append(ref['name'])
                    st.success('Referência anterior disponível para confronto.')
                else:st.info('A referência anterior é igual a uma pilotagem já disponível.')
        from monte_carlo import NAME as MC,rollout_policy,MAX_SEARCHES,SAMPLES,HORIZON
        with st.container(border=True):
            st.subheader('Planejamento Monte Carlo')
            st.caption(f'Até {MAX_SEARCHES} buscas por partida, {SAMPLES} cenários pareados por busca e {HORIZON} turnos completos após o ataque atual. Usa hipóteses da memória, sem ler cartas ocultas reais; execução experimental e mais lenta.')
            mc_bases=[k for k,p in policies.items() if p and p.get('planner') and not any(p.get(f) for f in ('specialist','position','rollout','combo','fast_draw','selective','direct','opening','win_proof','development','integrated','coordinated','strategic_sequence','archetype_strategy'))]
            mc_base=st.selectbox('Referência da busca',mc_bases,key='sequence_mc_base')
            mc_ref=describe(policies[mc_base])['id']
            if st.button('Preparar Monte Carlo',disabled=not observations,key='sequence_mc_fit'):
                try:
                    with st.spinner('Preparando hipóteses e avaliador…'):
                        found=st.session_state.get('position_report')
                        value=found[1] if found and found[0]==obs_key else evaluate(observations)
                        st.session_state['position_report']=(obs_key,value)
                        st.session_state['sequence_mc']=(key_for(mc_ref),rollout_policy(policies[mc_base],memory,gameplay_data(),value))
                except Exception as exc:st.warning(f'Monte Carlo não preparado: {exc}')
            mc=st.session_state.get('sequence_mc')
            if mc and matches(mc[0],mc_ref):
                policies[MC]=mc[1]
                st.metric('Listas hipotéticas compatíveis com o catálogo',len(mc[1]['rollout']['pool']))
                defaults=[mc_base,MC]+[k for k in defaults if k not in (mc_base,MC)][:2]
                st.caption('Compare com a referência selecionada para medir apenas a contribuição da busca.')
        from turn_combo import NAME as COMBO,FAST_NAME,combo_policy,fast_draw_policy
        with st.container(border=True):
            st.subheader('Planejamento de turno combinado')
            st.caption('Compara um Apoiador ou uma sequência de Treinador, energia e recuo com o restante completo do turno. Após compra, permite evoluções e habilidades recém-disponíveis. Seis cenários, até duas buscas por partida.')
            combo_base=st.selectbox('Referência do turno combinado',mc_bases,key='sequence_combo_base')
            combo_ref=describe(policies[combo_base])['id']
            policies[FAST_NAME]=fast_draw_policy(policies[combo_base])
            st.caption('Evolução rápida também fica disponível como alternativa leve: antecipa a compra apenas se houver evolução alcançável e sem Apoiador concorrente.')
            if st.button('Preparar Turno Combinado',disabled=not observations,key='sequence_combo_fit'):
                try:
                    with st.spinner('Preparando hipóteses e avaliador…'):
                        found=st.session_state.get('position_report')
                        value=found[1] if found and found[0]==obs_key else evaluate(observations)
                        st.session_state['position_report']=(obs_key,value)
                        st.session_state['sequence_combo']=(key_for(combo_ref),combo_policy(policies[combo_base],memory,gameplay_data(),value))
                except Exception as exc:st.warning(f'Turno combinado não preparado: {exc}')
            combo=st.session_state.get('sequence_combo')
            if combo and matches(combo[0],combo_ref):
                policies[COMBO]=combo[1]
                defaults=[combo_base,COMBO,FAST_NAME]+[k for k in defaults if k not in (combo_base,COMBO,FAST_NAME)][:1]
                st.metric('Listas hipotéticas',len(combo[1]['combo']['pool']))
                st.caption('Experimento separado. Compare com a referência congelada para medir somente a contribuição desta busca.')
        from selective_search import NAME as SELECTIVE,DIRECT_NAME,selective_policy,direct_policy
        with st.container(border=True):
            st.subheader('Aprendizado de decisões combinadas')
            st.caption('Carregue um modelo calibrado em partidas contrafactuais verificadas. A busca seletiva usa o escore para decidir se vale simular. A decisão aprendida é a ablação sem rollouts.')
            gate_file=st.file_uploader('Aprendizado seletivo (JSON)',type=['json'],key='sequence_gate_upload')
            if gate_file is not None:
                try:
                    if len(gate_file.getvalue())>20_000_000:raise ValueError('Arquivo muito grande')
                    uploaded=json.loads(gate_file.getvalue())
                    gate=uploaded.get('gate',uploaded)
                    if gate.get('reference_id')!=describe(policies[combo_base])['id']:
                        st.warning('Selecione a mesma Planejadora congelada utilizada na coleta (referência '+str(gate.get('reference_id','—'))+').')
                    else:
                        policies[DIRECT_NAME]=direct_policy(policies[combo_base],gate)
                        st.caption(f"{gate['train']} casos de ajuste · {gate['calibration']} de calibração. Nenhuma promoção automática.")
                        if st.button('Preparar busca seletiva',disabled=not observations,key='sequence_selective_fit'):
                            with st.spinner('Preparando cenários…'):
                                found=st.session_state.get('position_report')
                                value=found[1] if found and found[0]==obs_key else evaluate(observations)
                                st.session_state['sequence_selective']=(key_for(combo_ref),digest(gate),selective_policy(policies[combo_base],memory,gameplay_data(),value,gate))
                        fitted_gate=st.session_state.get('sequence_selective')
                        if fitted_gate and matches(fitted_gate[0],combo_ref) and fitted_gate[1]==digest(gate):
                            policies[SELECTIVE]=fitted_gate[2]
                            defaults=[FAST_NAME,DIRECT_NAME,SELECTIVE,combo_base]
                        else:defaults=[FAST_NAME,DIRECT_NAME,combo_base]
                except Exception as exc:st.warning(f'Modelo não preparado: {exc}')
        from opening_model import NAME as OPENING,opening_policy
        from winning_turn import NAME as PROOF,proof_policy
        with st.container(border=True):
            st.subheader('Abertura e finalização')
            st.caption('Escolha do Ativo inicial treinada em partidas completas; busca de vitória determinística usando apenas o tabuleiro e a mão conhecidos.')
            policies[PROOF]=proof_policy(policies[combo_base])
            opened=st.file_uploader('Aprendizado de abertura (JSON)',type=['json'],key='sequence_opening_upload')
            if opened is not None:
                try:
                    if len(opened.getvalue())>20_000_000:raise ValueError('Arquivo muito grande')
                    loaded=json.loads(opened.getvalue())
                    model=loaded.get('opening',loaded)
                    policies[OPENING]=opening_policy(policies[combo_base],model)
                    st.caption(f"{model['train']} casos de ajuste · {model['calibration']} de calibração. Avalie antes de promover.")
                    defaults=[FAST_NAME,OPENING,PROOF,combo_base]
                except Exception as exc:st.warning(f'Abertura não preparada: {exc}')
        from development_model import NAME as DEVELOPMENT,INTEGRATED_NAME,development_policy,integrated_policy
        with st.container(border=True):
            st.subheader('Desenvolvimento de atacantes')
            st.caption('Treino de alocação manual de energia nos quatro primeiros turnos próprios; compara a partida inteira após uma única decisão.')
            dev_file=st.file_uploader('Aprendizado de desenvolvimento (JSON)',type=['json'],key='sequence_dev_upload')
            if dev_file is not None:
                try:
                    if len(dev_file.getvalue())>20_000_000:raise ValueError('Arquivo muito grande')
                    data=json.loads(dev_file.getvalue())
                    om=data['opening'];dm=data['development']
                    policies[OPENING]=opening_policy(policies[combo_base],om)
                    if dm.get('cutoff') is not None:
                        policies[DEVELOPMENT]=development_policy(policies[combo_base],om,dm)
                        policies[INTEGRATED_NAME]=integrated_policy(policies[combo_base],om,dm)
                        defaults=[FAST_NAME,OPENING,DEVELOPMENT,INTEGRATED_NAME]
                    else:
                        st.info('O módulo de energia ainda não passou na calibração. Sem alterações de energia.')
                        policies[INTEGRATED_NAME]=integrated_policy(policies[combo_base],om)
                        defaults=[FAST_NAME,OPENING,INTEGRATED_NAME,combo_base]
                except Exception as exc:st.warning(f'Desenvolvimento não preparado: {exc}')
            elif OPENING in policies:
                policies[INTEGRATED_NAME]=integrated_policy(policies[combo_base],policies[OPENING]['opening'])
        with st.container(border=True):
            st.subheader('Coordenação de energia e recuo')
            st.caption('Experimental: compara alternativas legais imediatamente antes da ação. Módulos sem evidência de ganho ficam desligados.')
            coord_file=st.file_uploader('Aprendizado de coordenação (JSON)',type=['json'],key='sequence_coord_upload')
            if coord_file is not None:
                try:
                    from coordinated_pilot import NAME as COORD,coordinated_policy
                    if len(coord_file.getvalue())>20_000_000:raise ValueError('Arquivo muito grande')
                    data=json.loads(coord_file.getvalue());om=data['opening'];dm=data.get('development')
                    base=integrated_policy(policies[combo_base],om,dm if dm and dm.get('cutoff') is not None else None)
                    candidate=coordinated_policy(base,data['coordinated'])
                    policies[INTEGRATED_NAME]=base
                    policies[COORD]=candidate
                    enabled=[k for k,h in candidate['coordinated']['heads'].items() if h['cutoff'] is not None]
                    st.caption('Módulos ativos: '+(', '.join(enabled) if enabled else 'nenhum — referência preservada'))
                    if enabled:defaults=[INTEGRATED_NAME,COORD,FAST_NAME]
                except Exception as exc:st.warning(f'Coordenação não preparada: {exc}')
        with st.container(border=True):
            st.subheader('Planejamento estratégico')
            st.caption('Compara intenções de pressão e proteção com três futuros hipotéticos pareados; no máximo uma busca por partida. Experimental.')
            strat_file=st.file_uploader('Aprendizado de sequências (JSON)',type=['json'],key='sequence_strategic_upload')
            if strat_file is not None:
                try:
                    from strategic_sequence import NAME as STRATEGY,LEARNED_NAME,GUIDED_NAME,strategic_policy
                    if len(strat_file.getvalue())>20_000_000:raise ValueError('Arquivo muito grande')
                    data=json.loads(strat_file.getvalue());om=data['opening'];dm=data.get('development')
                    base=integrated_policy(policies[combo_base],om,dm if dm and dm.get('cutoff') is not None else None)
                    policies[INTEGRATED_NAME]=base
                    policies[STRATEGY]=strategic_policy(base,data['sequence_gate'],data['belief'],'search')
                    if data['sequence_gate']['cutoff'] is not None:
                        policies[LEARNED_NAME]=strategic_policy(base,data['sequence_gate'],data['belief'],'learned')
                        st.caption('Modelo direto calibrado; ainda exige comparação independente.')
                    else:st.info('Modelo direto não calibrado: apenas a busca experimental está disponível.')
                    defaults=[INTEGRATED_NAME,STRATEGY]
                    if 'search_floor' in data['sequence_gate']:
                        policies[GUIDED_NAME]=strategic_policy(base,data['sequence_gate'],data['belief'],'guided')
                        st.caption('Busca guiada: usa o aprendizado para priorizar somente a sequência mais promissora; mantém a checagem de futuros.')
                        defaults.append(GUIDED_NAME)
                except Exception as exc:st.warning(f'Planejamento não preparado: {exc}')
        with st.container(border=True):
            st.subheader('Especialização por arquétipo')
            st.caption('Perfis de pressão, controle e desenvolvimento avaliados em partidas completas. A especialização estrita usa apenas escolhas aprovadas em calibração; famílias sem evidência usam o arquétipo calibrado ou a Integrada.')
            archetype_file=st.file_uploader('Aprendizado de arquétipos (JSON)',type=['json'],key='sequence_archetype_upload')
            if archetype_file is not None:
                try:
                    from archetype_strategy import NAME as SPECIAL_STRICT,SCREEN_NAME,strategy_policy
                    if len(archetype_file.getvalue())>20_000_000:raise ValueError('Arquivo muito grande')
                    data=json.loads(archetype_file.getvalue());om=data['opening'];dm=data.get('development')
                    base=integrated_policy(policies[combo_base],om,dm if dm and dm.get('cutoff') is not None else None)
                    selection=data['archetype_selection']
                    policies[INTEGRATED_NAME]=base
                    policies[SPECIAL_STRICT]=strategy_policy(base,'strict',selection)
                    policies[SCREEN_NAME]=strategy_policy(base,'screen',selection)
                    active_groups=sum(v['approved'] not in (None,'base') for v in selection['groups'].values())
                    active_families=sum(v['approved'] not in (None,'base') for v in selection['families'].values())
                    st.caption(f'{active_groups} arquétipos e {active_families} famílias com perfil calibrado; a versão exploratória não é aprovada para uso padrão.')
                    defaults=[INTEGRATED_NAME,SPECIAL_STRICT]
                except Exception as exc:st.warning(f'Especialização não preparada: {exc}')
        selected=st.multiselect('Pilotagens do nosso deck (primeira = referência)',list(policies),default=defaults,max_selections=4,key='sequence_policies_'+digest(sorted(policies))[:12])
        rival=st.selectbox('IA fixa dos rivais na comparação',list(policies),index=list(policies).index('Estratégica original'),key='sequence_rival')
        games=st.select_slider('Partidas por política e rival',options=[32,64,128,256,512],value=64,key='sequence_games')
        seed=int(st.number_input('Semente da comparação de pilotagem',min_value=0,max_value=2_000_000_000,value=310000041,step=1,key='sequence_seed'))
        picked=tuple(dict.fromkeys(([priority] if priority else [])+screen_rivals))[:3]
        st.caption(f'Orçamento: {len(selected)*games*len(picked)} partidas. Pausas entre séries completas; duração aproximada.')
        spec=digest([cards,draft,list(energy),list(focus),[describe(policies[k])['id'] for k in selected],describe(policies[rival])['id'],games,seed,picked,objective])
        upload=st.file_uploader('Restaurar checkpoint de pilotagem (opcional)',type=['json'],key='sequence_upload')
        restore=st.button('Importar checkpoint de pilotagem',disabled=len(selected)<2 or upload is None,key='sequence_restore')
        run=st.button('Executar / continuar comparação de pilotagem',disabled=len(selected)<2,key='sequence_run')
        full=None
        if run or restore or st.session_state.get('sequence_result') or st.session_state.get('sequence_paused'):
            try:
                gameplay=gameplay_data();opponents=[get_preset(k) for k in picked]
                full=digest(["cycle2",spec,core,gameplay,opponents])
            except Exception as exc:st.warning(f'Contexto da comparação não verificável: {exc}')
        if (run or restore) and full is not None:
            try:
                cache=st.session_state.get('sequence_cache')
                if restore:cache=(full,restore_checkpoint(upload.getvalue(),'sequence',full))
                if not cache or cache[0]!=full:cache=(full,{})
                st.session_state['sequence_cache']=cache;bar=st.progress(0,text='Preparando comparação…')
                def progress(done,total,new,reused):bar.progress(done/max(1,total),text=f'{done}/{total} políticas · {new} partidas novas · {reused} séries recuperadas')
                report=benchmark(cards,draft,energy,focus,core,gameplay,opponents,policies=[policies[k] for k in selected],rival_policy=policies[rival],seed=seed,games=games,workers=workers,state=cache[1],seconds=stage_seconds or None,progress=progress,objective=objective)
                st.session_state['sequence_result']=(full,report);st.session_state.pop('sequence_paused',None)
                st.session_state['builder_memory']=merge(st.session_state['builder_memory'],report['records'])
                bar.progress(1.,text='Comparação concluída e incorporada à memória')
            except SearchPaused:st.session_state['sequence_paused']=full;st.info('Etapa pausada. Continue sem alterar parâmetros.')
            except Exception as exc:st.error(f'Comparação não concluída: {exc}')
        if full is not None and st.session_state.get('sequence_paused')==full:
            c=st.session_state['sequence_cache'];st.download_button('Baixar checkpoint da comparação',export_checkpoint('sequence',c[0],c[1]),'checkpoint_pilotagem_v0100.json','application/json',key='sequence_ckpt',on_click='ignore')
        result=st.session_state.get('sequence_result')
        if result and full is not None and result[0]==full:
            report=result[1]
            def count(row,key):return sum(r['pilot_counts']['left'].get(key,0) for r in row['screen']['rivals'])
            st.dataframe([{'IA':x['policy']['name'],'Vitórias':f'{x["screen"]["wins"]}/{x["screen"]["games"]}','Δ p.p.':round(x['comparison']['delta']*100,2) if x['comparison'] else 0,'IC p.p.':f'{x["comparison"]["lower"]*100:.1f} a {x["comparison"]["upper"]*100:.1f}' if x['comparison'] else '—','Foco % ataques':round((x['focus']['attack_share'] or 0)*100,1),'Objetivo':x['eligible'],'Sequências executadas':count(x,'sequence_committed'),'Candidatos avaliados':count(x,'sequence_candidates'),**{r['name']:f'{r["wins"]}/{r["played"]}' for r in x['screen']['rivals']}} for x in report['rows']],hide_index=True,width='stretch')
            if report.get('performance'):
                st.caption('Desempenho desta execução · tempo de parede por política, incluindo preparação; cache não representa novas partidas. Máquinas e cargas diferentes não são diretamente comparáveis.')
                names={r['policy']['id']:r['policy']['name'] for r in report['rows']}
                st.dataframe([{'IA':names.get(p['policy_id'],p['policy_id']),
                               'Partidas novas':p['new_games'],
                               'Séries reutilizadas':p['cached_screens'],
                               'Tempo (s)':round(p['wall_seconds'],2) if p['wall_seconds'] is not None else None,
                               'Partidas/s':round(p['games_per_second'],2) if p['games_per_second'] is not None else None}
                              for p in report['performance']],hide_index=True,width='stretch')
            st.caption('Triagem: pelo menos 100 partidas por rival; limite inferior global ≥ +3 p.p. e por rival ≥ −3 p.p., com intervalos ajustados. Empates contam como não vitórias.')
            for row in report['rows']:
                gate=row.get('validation_gate')
                if gate is not None:
                    if gate['accepted']:st.success(f"{row['policy']['name']}: triagem estatística aprovada; exige validação independente.")
                    else:
                        risks=', '.join(gate.get('regression_risks',[]))
                        st.caption(f"{row['policy']['name']}: evidência insuficiente para promoção. "+(f"Risco de regressão: {risks}." if risks else gate.get('reason','Confira amostra e intervalo de confiança.')))
                divergences=count(row,'win_proof_divergences')
                if divergences:
                    st.warning(f"{row['policy']['name']}: {divergences} provas divergentes descartadas; estado restaurado e pilotagem normal retomada. Investigue antes de promover.")
            for name,c in report.get('development_comparison',{}).items():
                row=next(x for x in report['rows'] if x['policy']['name']==name)
                st.write(f"**{name} × {c['reference']}**: {c['delta']*100:+.2f} p.p. (IC {c['lower']*100:+.2f} a {c['upper']*100:+.2f})")
                if row['policy'].get('archetype_strategy_reference'):
                    st.caption(f"Perfis por partida: base {count(row,'archetype_arm_base_games')} · pressão {count(row,'archetype_arm_pressure_games')} · controle {count(row,'archetype_arm_control_games')} · desenvolvimento {count(row,'archetype_arm_develop_games')}")
                elif row['policy'].get('strategic_sequence_reference'):
                    st.caption(f"Busca: {count(row,'strategic_plan_searches')} · futuros pareados: {count(row,'strategic_plan_pairs')} · sequências executadas: {count(row,'strategic_plan_committed')} · proteção: {count(row,'strategic_plan_protection')}")
                elif row['policy'].get('coordinated_reference'):
                    st.caption(f"Coordenação: {count(row,'coord_energy_changed')} energias e {count(row,'coord_retreat_changed')} recuos alterados.")
                else:
                    st.caption(f"Energias redirecionadas: {count(row,'development_changes')} · para o Banco: {count(row,'development_to_bench')} · vitórias comprovadas: {count(row,'win_proofs')}")
            for name,c in report.get('opening_finish_comparison',{}).items():
                row=next(x for x in report['rows'] if x['policy']['name']==name)
                st.write(f"**{name} × {c['reference']}**: {c['delta']*100:+.2f} p.p. (IC {c['lower']*100:+.2f} a {c['upper']*100:+.2f})")
                st.caption(f"Aberturas alternativas: {count(row,'opening_changes')} · vitórias comprovadas: {count(row,'win_proofs')} · preparações: {count(row,'win_proof_preparations')}")
            for name,c in report.get('selective_comparison',{}).items():
                st.subheader(name+' × '+c['reference'])
                a,b,d=st.columns(3)
                a.metric('Vitórias ganhas',c['improved_pairs'])
                b.metric('Vitórias perdidas',c['worsened_pairs'])
                d.metric('Diferença',f"{100*c['delta']:+.2f} p.p.")
                row=next(x for x in report['rows'] if x['policy']['name']==name)
                st.caption(f"Intervalo aproximado de {100*c['lower']:+.2f} a {100*c['upper']:+.2f} p.p.")
                st.dataframe([{'Métrica':label,'Total':count(row,key)} for key,label in {'selective_skipped':'Buscas evitadas','selective_searches':'Buscas realizadas','selective_pairs':'Cenários pareados','selective_changes':'Intervenções confirmadas','selective_invalid':'Falhas na busca','direct_changes':'Intervenções diretas'}.items() if count(row,key)],hide_index=True)
            if report.get('fast_comparison'):
                c=report['fast_comparison']
                st.subheader('Evolução rápida × '+c['reference'])
                a,b,d=st.columns(3)
                a.metric('Vitórias ganhas',c['improved_pairs'])
                b.metric('Vitórias perdidas',c['worsened_pairs'])
                d.metric('Diferença',f"{100*c['delta']:+.2f} p.p.")
                row=next(x for x in report['rows'] if x['policy']['name']==FAST_NAME)
                st.caption(f"Intervalo aproximado de {100*c['lower']:+.2f} a {100*c['upper']:+.2f} p.p. · {count(row,'fast_draw')} compras antecipadas.")
            if report.get('combo_comparison'):
                c=report['combo_comparison']
                st.subheader('Turno combinado × '+c['reference'])
                u,v,w=st.columns(3)
                u.metric('Vitórias ganhas',c['improved_pairs'])
                v.metric('Vitórias perdidas',c['worsened_pairs'])
                w.metric('Diferença',f"{100*c['delta']:+.2f} p.p.")
                st.caption(f"Intervalo aproximado de {100*c['lower']:+.2f} a {100*c['upper']:+.2f} p.p. Nenhuma promoção automática.")
                row=next(x for x in report['rows'] if x['policy']['name']==COMBO)
                st.dataframe([{'Métrica':label,'Total':count(row,k)} for k,label in {
                    'combo_searches':'Buscas','combo_candidates':'Candidatos','combo_pairs':'Cenários pareados','combo_committed':'Sequências executadas','combo_actions':'Ações executadas','combo_draw':'Compra antecipada','combo_tactical':'Combinações táticas','combo_no_hypothesis':'Sem lista compatível','combo_invalid':'Cenário inválido','combo_invalid_candidate':'Candidato inválido'}.items()],hide_index=True)
            if report.get('rollout_comparison'):
                c=report['rollout_comparison']
                st.subheader('Monte Carlo × '+c['reference'])
                u,v,w=st.columns(3)
                u.metric('Vitórias ganhas',c['improved_pairs'])
                v.metric('Vitórias perdidas',c['worsened_pairs'])
                w.metric('Diferença',f"{100*c['delta']:+.2f} p.p.")
                st.caption(f"Intervalo aproximado de {100*c['lower']:+.2f} a {100*c['upper']:+.2f} p.p. Nenhuma promoção automática.")
                mc_row=next(x for x in report['rows'] if x['policy']['name']==MC)
                st.dataframe([{'Métrica':label,'Total':count(mc_row,k)} for k,label in {
                    'rollout_searches':'Buscas','rollout_pairs':'Cenários pareados','rollout_energy_changes':'Mudanças de energia','rollout_retreat_changes':'Mudanças de recuo','rollout_no_hypothesis':'Sem lista compatível','rollout_invalid':'Cenário inválido'}.items()],hide_index=True)
            if report.get('specialist_comparison'):
                c=report['specialist_comparison']
                st.subheader('Especialista × Planejadora')
                a,b=st.columns(2)
                a.metric('Vitórias ganhas',c['improved_pairs'])
                b.metric('Vitórias perdidas',c['worsened_pairs'])
                st.caption(f"Diferença de {100*c['delta']:+.2f} p.p. · intervalo de {100*c['lower']:+.2f} a {100*c['upper']:+.2f} p.p.")
                if c['lower']<=0:st.info('Ganho de pilotagem ainda não demonstrado.')
                expert=next(x for x in report['rows'] if x['policy']['name']==EXPERT)
                st.write(f"Partidas com especialista: {count(expert,'specialist_games')} · fallback geral: {count(expert,'specialist_fallback_games')}")
            if report.get('position_comparison'):
                c=report['position_comparison']
                st.subheader('Posicional × Planejadora')
                a,b,d=st.columns(3)
                a.metric('Saldo de vitórias',f"{c['improved_pairs']-c['worsened_pairs']:+d}")
                b.metric('Vitórias ganhas',c['improved_pairs'])
                d.metric('Vitórias perdidas',c['worsened_pairs'])
                st.caption(f"Diferença de {100*c['delta']:+.2f} p.p. · intervalo aproximado de {100*c['lower']:+.2f} a {100*c['upper']:+.2f} p.p.")
                if c['lower']<=0<=c['upper']:st.info('O intervalo inclui zero. Ainda não há evidência de superioridade.')
                screens={x['policy']['name']:x['screen']['rivals'] for x in report['rows']}
                breakdown=[]
                for old,new in zip(screens['Planejadora · memória importada'],screens[NAME]):
                    breakdown.append({'Adversário':old['name'],'Partidas por IA':old['played'],'Planejadora':old['wins'],'Posicional':new['wins'],'Saldo':new['wins']-old['wins']})
                st.dataframe(breakdown,hide_index=True)
            changes=[{'IA':r['policy']['name'],'Vitórias ganhas':r['comparison']['improved_pairs'],'Vitórias perdidas':r['comparison']['worsened_pairs']} for r in report['rows'][1:] if r['comparison']['paired']]
            if changes:
                st.caption('Mudanças de resultado em relação à primeira IA, com as mesmas sementes.')
                st.dataframe(changes,hide_index=True)
            st.caption('Cada busca de recuo ou cura avalia várias opções e executa no máximo uma. Finalizações por habilidade são contadas separadamente.')
            for row in report['rows']:
                if row['policy'].get('planner'):
                    st.write(row['policy']['name'])
                    labels={'sequence_searches':'Buscas','sequence_committed':'Executadas','sequence_skip_stay':'Manter ativo','sequence_skip_guard':'Proteção','sequence_skip_margin':'Ganho insuficiente','sequence_skip_empty':'Sem opções','sequence_skip_no_reference':'Sem referência','sequence_skip_invalid':'Prévia inválida','ability_finishes':'Vitórias por habilidade planejada'}
                    if row['policy']['name']==NAME:
                        labels.update(position_energy_checks='Comparações de energia',position_energy_changes='Mudanças de alvo',position_funded_guard='Ativo já abastecido',position_sequences='Buscas com avaliação',position_reranked='Mudanças de classificação')
                    st.dataframe([{'Decisão':label,'Total':count(row,key)} for key,label in labels.items()],hide_index=True)
            st.caption(report['note']);st.download_button('Baixar relatório de pilotagem',json.dumps(report,ensure_ascii=False),'comparacao_pilotagem_v0100.json','application/json',key='sequence_report',on_click='ignore')

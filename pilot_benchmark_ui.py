"""Streamlit fixed-roster A/B benchmark, independent of deck optimization."""
import json
import streamlit as st
from pilot_benchmark import benchmark_pilots


def render_pilot_benchmark(current, presets, get_preset, get_gameplay, focus, defaults):
    st.divider()
    st.subheader('Comparação de pilotagem · v0.9.21')
    st.caption('Sem alterar cartas. Estratégica v0.9.7 é a referência usada no otimizador v0.9.20. Quatro combinações de agentes, mesmas sementes e posições.')
    chosen=st.multiselect('Adversários da comparação de pilotagem',list(presets),
        default=[x for x in defaults if x in presets][:3],max_selections=5,
        format_func=lambda x:presets[x]['name'],key='pilot21_rivals')
    games=st.select_slider('Partidas por condição e adversário',options=[32,64,128,256,512,1000],value=128,key='pilot21_games')
    seed=int(st.number_input('Semente reservada da pilotagem',min_value=0,max_value=2_000_000_000,value=77531041,step=1,key='pilot21_seed'))
    st.caption(f'Total configurado: {4*len(chosen)*games:,} partidas. O agente novo faz projeções adicionais e pode ser mais lento.')
    spec=(current,tuple(chosen),games,seed,tuple(focus))
    if st.button('Comparar IA antiga e nova (listas fixas)',key='pilot21_run',disabled=not chosen):
        bar=st.progress(0,text='Preparando teste de pilotagem…')
        try:
            report=benchmark_pilots(current,{presets[x]['name']:get_preset(x) for x in chosen},get_gameplay(),
                games=games,seed=seed,focus_ids=focus,progress=lambda n,t:bar.progress(min(1.,n/t),text=f'{n}/{t} partidas configuradas'))
            st.session_state['pilot21_result']=(spec,report)
        except Exception as exc:
            st.error(f'Não foi possível concluir a comparação: {type(exc).__name__}: {exc}')
        finally: bar.empty()
    result=st.session_state.get('pilot21_result')
    if not result or result[0]!=spec: return
    r=result[1]; st.metric('Partidas concluídas',f'{r["completed"]}/{r["configured"]}')
    names={'old_old':'Antiga × antiga','new_old':'Nova × antiga','old_new':'Antiga × nova','new_new':'Nova × nova'}
    rows=[]
    for key,s in r['screens'].items():
        for x in s['rivals']:
            f=x['first_player_splits']; n=x['played']; a=f['left_first']; b=f['right_first']
            pct=lambda w,t:f'{w/t:.2%}' if t else '—'
            rows.append({'Condição':names[key],'Rival':x['name'],'Vitórias':x['wins'],'Partidas':n,'Taxa':pct(x['wins'],n),
                         'Primeiro':pct(a['left'],sum(a.values())),'Segundo':pct(b['left'],sum(b.values())),
                         'Falhas':x['failed']+x['not_attempted']})
    st.dataframe(rows,hide_index=True,width='stretch')
    labels={'new_vs_old_fixed_old':'Ganho do nosso agente (rival antigo)','new_vs_old_fixed_new':'Ganho do nosso agente (rival novo)','rival_policy_effect':'Efeito do agente novo no rival'}
    for name,c in r['contrasts'].items():
        if c is None: st.warning(labels[name]+': comparação incompleta.'); continue
        a=c['overall']; st.write(f'{labels[name]}: {100*a["delta"]:+.2f} p.p. (intervalo {100*a["lower"]:+.2f} a {100*a["upper"]:+.2f} p.p.)')
    st.caption('A telemetria de recuo, contribuição, alternativas da IA e erros está no relatório. Resultados simulados, não probabilidades reais de vitória.')
    st.download_button('Baixar comparação de pilotagem (JSON)',json.dumps(r,ensure_ascii=False),'pilotagem_v0921.json','application/json',key='pilot21_export')


def render_policy_panel(current, presets, get_preset, get_gameplay, defaults, imported):
    """Optional multi-list benchmark; only measured results are displayed."""
    from pilot_panel import benchmark_panel, resolve
    st.subheader('Benchmark de pilotagem em vários decks')
    st.caption('Compara decisões com listas fixas e adversários iguais. Não treina nem promove políticas.')
    eligible=[k for k,p in presets.items() if p.get('release_stage')!='catalog_only'
              and not p.get('simulation_blocked_reason')]
    pool={'Estratégica original':'strategic','Planejadora clássica':'planning',
          'Decisões v0.9.21':'decision_v0921'}
    known={resolve(v)[0] for v in pool.values()}
    for name,value in imported.items():
        pid=resolve(value)[0]
        if pid not in known:
            pool[name]=value
            known.add(pid)
    extra=st.multiselect('Listas adicionais para avaliar',eligible,max_selections=5,
        format_func=lambda k:presets[k]['name'],key='panel_pilot_players')
    rivals=st.multiselect('Adversários fixos do painel',eligible,max_selections=5,
        default=[k for k in defaults if k in eligible][:2],
        format_func=lambda k:presets[k]['name'],key='panel_pilot_rivals')
    reference=st.selectbox('IA de referência',list(pool),key='panel_pilot_ref')
    candidates=st.multiselect('IAs candidatas',[k for k in pool if k!=reference],
        max_selections=3,key='panel_pilot_candidates')
    rival_policy=st.selectbox('IA fixa dos adversários',list(pool),key='panel_pilot_rival_policy')
    games=st.select_slider('Partidas por lista, rival e IA',[32,64,128,256],value=64,key='panel_pilot_games')
    seed=int(st.number_input('Semente do painel',min_value=0,max_value=2_000_000_000,
                             value=913000001,step=1,key='panel_pilot_seed'))
    count=(1+len(extra))*len(rivals)*(1+len(candidates))*games
    st.caption(f'{count:,} partidas previstas (máximo 12.000).')
    key='panel_pilot_result'
    spec=(current,tuple(extra),tuple(rivals),reference,tuple(candidates),rival_policy,games,seed,
          tuple((k,resolve(pool[k])[0]) for k in [reference,*candidates,rival_policy]))
    if st.button('Comparar pilotagens',key='panel_pilot_run',
                 disabled=not (extra and rivals and candidates and count<=12000)):
        from battle_engine import RuleError, UnsupportedEffect
        bar=st.progress(0.,text='Comparando em painel fixo…')
        st.session_state.pop(key,None)
        try:
            report=benchmark_panel({'Meu deck':current,**{k:get_preset(k) for k in extra}},
                {k:get_preset(k) for k in rivals},get_gameplay(),
                {k:pool[k] for k in [reference,*candidates]},reference=reference,
                rival_policy=pool[rival_policy],games=games,seed=seed,
                progress=lambda n,t:bar.progress(min(1.,n/t),text=f'{n}/{t} partidas'))
            st.session_state[key]=(spec,report)
        except (ValueError,KeyError,TypeError,RuleError,UnsupportedEffect) as exc:
            st.warning(f'Painel não concluído: {exc}')
        finally:bar.empty()
    saved=st.session_state.get(key)
    if not saved or saved[0]!=spec:return
    report=saved[1]
    st.caption(f"{report['completed_games']}/{report['planned_games']} partidas concluídas.")
    for name,result in report['comparisons'].items():
        if not result:
            st.warning(name+' · teste incompleto')
            continue
        a=result['overall']
        st.write(f"{name}: {100*a['delta']:+.2f} p.p. (IC aproximado: {100*a['lower']:+.2f} a {100*a['upper']:+.2f})")
        st.caption('Triagem favorável; requer confirmação independente.' if result['screening_pass']
                   else 'Ganho robusto não demonstrado nesta amostra.')
        st.dataframe([{'Lista':presets.get(label,{}).get('name',label),
                       'Δ (p.p.)':round(100*x['delta'],2),
                       'Limite inferior (p.p.)':round(100*x['lower'],2)}
                      for label,x in result['by_deck'].items()],hide_index=True,width='stretch')
    st.download_button('Baixar relatório do painel',json.dumps(report,ensure_ascii=False),
                       'benchmark_pilotagem_painel.json','application/json',key='panel_pilot_export')

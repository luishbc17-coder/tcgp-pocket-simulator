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

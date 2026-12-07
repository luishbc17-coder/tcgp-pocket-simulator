"""Streamlit view for the opt-in ablation experiment; no automatic adoption."""
import json
import streamlit as st
from pilot_ablation import benchmark_ablation,LABELS


def render_pilot_ablation(current,presets,get_preset,get_gameplay,focus,defaults):
    st.divider()
    st.subheader('Ablação e calibração de pilotagem · v0.9.21.1')
    st.caption('Listas fixas. Todos os rivais usam a IA Estratégica. Mobilidade e Energia reproduzem os componentes da 0.9.21; Ataque é uma extensão experimental restrita a ataques simples.')
    chosen=st.multiselect('Adversários da ablação',list(presets),default=[x for x in defaults if x in presets][:3],max_selections=5,format_func=lambda x:presets[x]['name'],key='ablation_rivals')
    games=st.select_slider('Partidas por variante e adversário',options=[32,64,128,256,512,1000],value=128,key='ablation_games')
    attack=st.checkbox('Incluir componente experimental de ataque (8 variantes; desmarcado: 4)',value=True,key='ablation_attack')
    confirm=st.checkbox('Confirmar a variante selecionada com sementes independentes',value=True,key='ablation_confirm')
    seed=int(st.number_input('Semente de descoberta',min_value=0,max_value=2_000_000_000,value=77531041,step=1,key='ablation_seed'))
    limit=st.select_slider('Máximo de derrotas reproduzidas por rival',options=[0,1,2],value=1,key='ablation_replay')
    total=games*len(chosen)*((8 if attack else 4)+(2 if confirm else 0))
    st.caption(f'Até {total:,} partidas de avaliação; mais até {4*limit*len(chosen)} partidas adicionais de auditoria (replay e contrafactual). Confirmação usa semente +10.000.000. Não altera o agente padrão.')
    spec=(current,tuple(chosen),games,seed,tuple(focus),attack,confirm,limit)
    if st.button('Executar ablação de pilotagem',key='ablation_run',disabled=not chosen):
        bar=st.progress(0,text='Preparando ablação…')
        try:
            result=benchmark_ablation(current,{presets[x]['name']:get_preset(x) for x in chosen},get_gameplay(),games=games,seed=seed,focus_ids=focus,include_attack=attack,confirm=confirm,replay_limit=limit,progress=lambda n,t:bar.progress(min(1.,n/t),text=f'{n}/{t} partidas de avaliação; auditoria ao final'))
            st.session_state['ablation_result']=(spec,result)
        except Exception as exc: st.error(f'Erro na ablação: {type(exc).__name__}: {exc}')
        finally: bar.empty()
    stored=st.session_state.get('ablation_result')
    if not stored or stored[0]!=spec:return
    r=stored[1]; st.metric('Partidas concluídas (avaliação)',f'{r["completed"]}/{r["configured"]}')
    rows=[]
    for code,s in r['screens'].items():
        n=s['games']; c=r['contrasts'].get(code); a=c['overall'] if c else None
        m={k:sum(g.get(k,0) for x in s['rivals'] for g in (x.get('match_diagnostics') or {}).get('mobility',{}).values()) for k in ('retreats','energy_paid','temporary_discount_energy_saved','retreats_from_payable_attack_without_resolved_attack')}
        rows.append({'Variante':LABELS[code],'Vitórias':s['wins'],'Partidas':n,'Taxa':f'{s["wins"]/n:.2%}' if n else '—','Δ vs controle (p.p.)':round(100*a['delta'],2) if a else None,'Limite inferior':round(100*a['lower'],2) if a else None,'Limite superior':round(100*a['upper'],2) if a else None,'Recuos':m['retreats'],'Energia poupada':m['temporary_discount_energy_saved'],'Recuos de ataque pagável sem ataque':m['retreats_from_payable_attack_without_resolved_attack'],'Tempo (s)':round(sum(x['elapsed_seconds'] for x in s['rivals']),2)})
    st.dataframe(rows,hide_index=True,width='stretch')
    if r['factorial_effects'] is not None:
        st.caption('Efeitos fatoriais descritivos, em p.p. (M: mobilidade, E: energia, A: ataque). Interações por codificação ±1.')
        st.dataframe([{'Componente/interação':k,'Efeito':round(v*100,2)} for k,v in r['factorial_effects'].items()],hide_index=True,width='stretch')
    if r['selected']: st.write('Selecionado na descoberta: '+LABELS[r['selected']])
    if r['holdout']:
        h=r['holdout']; a=h['overall']
        if a: st.write(f'Confirmação independente: {100*a["delta"]:+.2f} p.p. (intervalo {100*a["lower"]:+.2f} a {100*a["upper"]:+.2f}). Nenhuma promoção automática.')
        else: st.warning('Confirmação incompleta; não interpretar diferenças.')
    with st.expander('Reprodução de derrotas e contrafactuais'):
        if not r['replay_cases']: st.caption('Nenhum caso selecionado/reproduzido.')
        for x in r['replay_cases']:
            st.write(f'{x["rival"]} · semente {x["seed"]} · resultado do replay {"reproduzido" if x["verified"] else "divergente"}')
            st.json({'first_divergence':x['first_divergence'],'decision_counterfactual':{k:v for k,v in (x['decision_counterfactual'] or {}).items() if not k.endswith('_events')}})
    st.download_button('Baixar ablação e calibração (JSON)',json.dumps(r,ensure_ascii=False),'ablacao_v09211.json','application/json',key='ablation_export')

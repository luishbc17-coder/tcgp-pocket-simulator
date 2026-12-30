"""Isolated, manually activated experimental decision report."""
import json

LABELS={"attach":"Energia","retreat":"Recuo","attack":"Ataque","evolution":"Evolução","support":"Apoiador"}
OUTCOME={"left":"Meu deck","right":"Adversário","draw":"Empate"}

def render_ismcts_trial(left,right,catalog,seed):
    import streamlit as st
    from ismcts_trial import trial_match,ROLLOUTS_PER_ACTION,MAX_ROLLOUTS
    with st.expander("ISMCTS protegida — experimental",expanded=False):
        st.warning("Teste independente da IA padrão. Busca em uma decisão inicial e até duas decisões posteriores; não é uma IA completa por turno. Assume listas conhecidas e uma distribuição aproximada das cartas ocultas.")
        rival=st.selectbox("Política adversária",["strategic","planning"],format_func=lambda x:{"strategic":"Estratégica","planning":"Planejadora"}[x],key="ismcts394_rival")
        start=st.radio("Quem começa",["Meu deck","Adversário"],horizontal=True,key="ismcts394_start")
        offset=int(start=="Adversário")
        st.caption(f"{ROLLOUTS_PER_ACTION} simulações por ação considerada; limite de {MAX_ROLLOUTS} por partida. Pode demorar. As estimativas da seleção não são probabilidades calibradas nem validação independente.")
        spec=json.dumps([left,right,seed,rival,offset],sort_keys=True,ensure_ascii=False)
        if st.button("Executar uma partida ISMCTS",key="ismcts394_run"):
            st.session_state.pop("ismcts394_result",None)
            try:
                from matchup_compatibility import load_compiled_deck
                from gameplay_catalog import evolution_line_map
                with st.spinner("Investigando ações e simulando futuros possíveis…"):
                    result=trial_match(load_compiled_deck(left,catalog),load_compiled_deck(right,catalog),
                        left["energy_types"],right["energy_types"],evolution_line_map(catalog),
                        seed=seed,opponent=rival,offset=offset)
                st.session_state["ismcts394_result"]=(spec,result)
            except Exception as exc:
                st.error(f"Execução experimental interrompida: {exc}")
        stored=st.session_state.get("ismcts394_result")
        if not stored or stored[0]!=spec:return
        r=stored[1];d=r["decision"]
        c1,c2,c3=st.columns(3)
        c1.metric("Resultado",OUTCOME[r["result"]["outcome"]])
        c2.metric("Simulações",r["simulations"])
        c3.metric("Tempo (s)",f'{r["elapsed_seconds"]:.1f}')
        st.caption(f'Referência na mesma semente: {OUTCOME[r["baseline"]["outcome"]]}. Uma partida não mede a força de uma política.')
        if d is None:
            st.info("Nenhuma decisão elegível para busca nesta partida; a política de referência foi preservada.")
        else:
            st.markdown(f'**Decisão analisada:** {LABELS.get(d["kind"],d["kind"])} · turno {d["turn"]+1}')
            rows=[]
            for i,k in enumerate(d["legal"]):
                marks=[]
                if i==d["base"]:marks.append("referência")
                if i==d["flat"]:marks.append("busca simples")
                if i==d["root"]:marks.append("escolhida")
                rows.append({"Opção do motor":str(k),"Papel":", ".join(marks),
                    "Estimativa simples (%)":round(100*d["flat_means"][i],2),
                    "Estimativa com sequência (%)":round(100*d["plan_means"][i],2),
                    "Limite inferior da diferença (p.p.)":round(100*d["bounds"][i],2)})
            st.dataframe(rows,hide_index=True,use_container_width=True)
            st.caption("Empates contam como meia vitória. As opções são identificadores internos do motor. O limite é uma triagem estatística aproximada, não uma garantia.")
            if r["suffix"]:
                st.markdown("**Decisões posteriores consultadas na árvore**")
                st.dataframe([{"Turno":s["turn"]+1,"Tipo":LABELS.get(s["kind"],s["kind"]),
                    "Referência":s["reference"],"Escolhida":s["selected"],"Mudou":s["changed"]} for s in r["suffix"]],
                    hide_index=True,use_container_width=True)
            else:st.caption("Não houve uma decisão posterior com nó conhecido.")
        st.download_button("Exportar diagnóstico da IA (JSON)",json.dumps(r,ensure_ascii=False,indent=2,default=str),
            file_name="ismcts_diagnostico.json",mime="application/json",key="ismcts394_download")

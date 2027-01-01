"""Isolated, manually activated experimental decision report."""
import json

LABELS={"attach":"Energia","retreat":"Recuo","attack":"Ataque","evolution":"Evolução","support":"Apoiador"}
OUTCOME={"left":"Meu deck","right":"Adversário","draw":"Empate"}
MODES={"single":"Uma decisão inicial","rolling":"Até quatro turnos elegíveis"}

def decision_rows(d):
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
    return rows

def render_ismcts_trial(left,right,catalog,seed):
    import streamlit as st
    from ismcts_trial import trial_match,ROLLOUTS_PER_ACTION,MAX_ROLLOUTS
    from ismcts_rolling_trial import rolling_trial_match,MAX_ROLLING_ROLLOUTS
    with st.expander("ISMCTS protegida — experimental",expanded=False):
        st.warning("Teste independente da IA padrão. Assume listas conhecidas e uma distribuição aproximada das cartas ocultas.")
        mode=st.radio("Horizonte de busca",list(MODES),format_func=MODES.__getitem__,key="ismcts409_mode")
        structural=False
        if mode=="rolling":
            structural=st.checkbox("Usar cópia estrutural otimizada (experimental)",value=False,key="ismcts509_structural")
            st.caption("Replaneja uma vez por turno próprio elegível, até quatro vezes. Entre buscas usa a árvore anterior e a política de referência; ainda não cobre todas as decisões.")
        else:
            st.caption("Busca em uma decisão inicial e até duas decisões posteriores na árvore.")
        rival=st.selectbox("Política adversária",["strategic","planning"],format_func=lambda x:{"strategic":"Estratégica","planning":"Planejadora"}[x],key="ismcts394_rival")
        start=st.radio("Quem começa",["Meu deck","Adversário"],horizontal=True,key="ismcts394_start")
        offset=int(start=="Adversário")
        limit=MAX_ROLLING_ROLLOUTS if mode=="rolling" else MAX_ROLLOUTS
        st.caption(f"{ROLLOUTS_PER_ACTION} simulações por ação considerada; limite de {limit} por partida. Pode demorar. As estimativas da seleção não são probabilidades calibradas nem validação independente.")
        spec=json.dumps([left,right,seed,rival,offset,mode,structural],sort_keys=True,ensure_ascii=False)
        if st.button("Executar uma partida ISMCTS",key="ismcts394_run"):
            st.session_state.pop("ismcts394_result",None)
            try:
                from matchup_compatibility import load_compiled_deck
                from gameplay_catalog import evolution_line_map
                execute=rolling_trial_match if mode=="rolling" else trial_match
                kwargs={}
                if structural:
                    from checkpoint_trial_backend import checkpoint_trial_match
                    execute=checkpoint_trial_match
                    kwargs["structural"]=True
                with st.spinner("Investigando ações e simulando futuros possíveis…"):
                    result=execute(load_compiled_deck(left,catalog),load_compiled_deck(right,catalog),
                        left["energy_types"],right["energy_types"],evolution_line_map(catalog),
                        seed=seed,opponent=rival,offset=offset,**kwargs)
                st.session_state["ismcts394_result"]=(spec,result)
            except Exception as exc:
                st.error(f"Execução experimental interrompida: {exc}")
        stored=st.session_state.get("ismcts394_result")
        if not stored or stored[0]!=spec:return
        r=stored[1]
        if structural:
            backend=r["backend"]
            if backend["used"]=="structural":
                st.caption("Backend utilizado: cópia estrutural.")
            else:
                st.warning(f'Backend de referência utilizado: {backend["fallback_reason"]}')
        decisions=r["decisions"] if mode=="rolling" else ([r["decision"]] if r["decision"] else [])
        c1,c2,c3=st.columns(3)
        c1.metric("Resultado",OUTCOME[r["result"]["outcome"]])
        c2.metric("Simulações",r["simulations"])
        c3.metric("Tempo (s)",f'{r["elapsed_seconds"]:.1f}')
        if mode=="single":
            st.caption(f'Referência na mesma semente: {OUTCOME[r["baseline"]["outcome"]]}. Uma partida não mede a força de uma política.')
        else:
            st.caption(f'{len(decisions)} de até quatro replanejamentos executados. Uma partida não mede a força de uma política.')
        if not decisions:
            st.info("Nenhuma decisão elegível para busca nesta partida; a política de referência foi preservada.")
        for pos,d in enumerate(decisions,1):
            st.markdown(f'**Decisão {pos}:** {LABELS.get(d["kind"],d["kind"])} · turno {d["turn"]+1}')
            st.dataframe(decision_rows(d),hide_index=True,use_container_width=True)
            if mode=="rolling":
                st.caption(f'{d["suffix_nodes"]} decisões posteriores consultadas na árvore; {d["suffix_changes"]} alteradas. {d["simulations"]} simulações neste replanejamento.')
        if decisions:
            st.caption("Empates contam como meia vitória. As opções são identificadores internos do motor. O limite é uma triagem estatística aproximada, não uma garantia.")
        if mode=="single" and r["suffix"]:
            st.markdown("**Decisões posteriores consultadas na árvore**")
            st.dataframe([{"Turno":s["turn"]+1,"Tipo":LABELS.get(s["kind"],s["kind"]),
                "Referência":s["reference"],"Escolhida":s["selected"],"Mudou":s["changed"]} for s in r["suffix"]],
                hide_index=True,use_container_width=True)
        st.download_button("Exportar diagnóstico da IA (JSON)",json.dumps(r,ensure_ascii=False,indent=2,default=str),
            file_name="ismcts_diagnostico.json",mime="application/json",key="ismcts394_download")

"""Streamlit controls for the bounded evolutionary optimizer."""
import json
import streamlit as st
import requests
from deck_evolution import optimize_deck, BUDGETS
from battle_engine import RuleError, UnsupportedEffect


def rate(v): return '—' if v is None else f'{v:.1%}'.replace('.',',')


def render_evolution(*, spec, options, draft, energy, focus, objective, allow_indirect,
                     core, by_id, get_gameplay, presets, get_preset, eligible, priority, screen_rivals, seed, draft_key):
    st.divider()
    st.subheader('Otimização evolutiva automática · v0.9.19')
    st.caption('Várias gerações, limite global de partidas e validação independente. A Zona permanece fixa. Orçamentos altos podem exceder os recursos do Streamlit Cloud.')
    budget=st.select_slider('Orçamento máximo de partidas completas',options=list(BUDGETS),value=5000,key='evo_budget')
    seeds=list(options)
    if sum(draft.values())==20 and energy:
        seeds=[{'name':'Rascunho','cards':dict(draft),'energy_types':list(energy),'diagnosis':{'focus_ids':list(focus)}}]
    if sum(draft.values())<20:
        fixed=dict(draft)
        st.caption('Rascunho parcial: todas as cartas selecionadas são obrigatórias.')
    else:
        locked=st.multiselect('Cartas obrigatórias na evolução (todas as cópias)',list(draft),default=list(focus),
            format_func=lambda cid:by_id.get(cid,{}).get('name',cid),key='evo_locked_'+','.join(sorted(draft)))
        fixed={cid:draft[cid] for cid in locked}
    defaults=list(dict.fromkeys(([priority] if priority else [])+screen_rivals))[:3]
    rivals=st.multiselect('Adversários da otimização',eligible,default=[x for x in defaults if x in eligible],max_selections=3,
        format_func=lambda slug:presets[slug]['name'],key='evo_rivals')
    run_spec=(spec,budget,tuple(sorted(fixed.items())),tuple(rivals),tuple(tuple(sorted(x['cards'].items())) for x in seeds))
    if not seeds: st.info('Gere as sugestões de deck ou complete um rascunho de 20 cartas.')
    if st.button('Otimizar automaticamente',disabled=not seeds or not rivals,key='evo_run',width='stretch'):
        try:
            bar=st.progress(0,text='Preparando busca…')
            def notify(done,total,gen,phase):
                label={'search':'busca','intermediate':'seleção intermediária','validation':'validação'}[phase]
                bar.progress(min(1.,done/total),text=f'{done:,}/{total:,} partidas reservadas · geração {gen} · {label}')
            r=optimize_deck(seeds,fixed,core,get_gameplay(),opponents=[get_preset(x) for x in rivals],
                priority=presets[priority]['name'] if priority in rivals else None,objective=objective,budget=budget,seed=seed,
                progress=notify,allow_indirect=allow_indirect)
            st.session_state['evo_result']=(run_spec,r)
            bar.progress(1.,text=f'Concluído: {r["completed_games"]:,} partidas válidas.')
        except (requests.RequestException,ValueError,TypeError,KeyError,RuleError,UnsupportedEffect) as exc:
            st.error(f'Otimização interrompida: {exc}')
    state=st.session_state.get('evo_result')
    if not state or state[0]!=run_spec: return
    r=state[1]
    st.caption(f'{r["candidates"]} listas simuladas · {len(r["history"])} gerações · {r["completed_games"]:,} partidas válidas · {r["charged_games"]:,}/{r["budget"]:,} reservadas · {r["failed_screens"]} testes inválidos.')
    if r['recommended']: st.success('Melhoria aprovada pelos critérios da validação independente.')
    else: st.warning('Nenhuma melhoria atingiu os critérios; referência preservada. Alternativas disponíveis para análise.')
    if not r['preferred_meets_objective']: st.warning('A referência preservada não demonstrou atender ao objetivo selecionado.')
    if r['excluded_rivals']: st.caption('Rivais excluídos (incompatibilidade, duplicata ou espelho): '+', '.join(r['excluded_rivals']))
    if r['history']:
        st.dataframe([{'Geração':h['generation'],'Novos candidatos':h['new_candidates'],'Melhor taxa na busca':rate(h['best_win']),'Objetivo atendido':h['eligible'],'Partidas reservadas':h['charged_games']} for h in r['history']],hide_index=True,width='stretch')
    st.markdown('**Validação independente — referência e finalistas**')
    st.dataframe([{'Lista':'Original' if j==0 else f'Finalista {j}','Vitórias':rate(x['metrics']['win']),'Rival prioritário':rate(x['metrics']['priority']), 'Começando':rate(x['metrics']['first']), 'Em segundo':rate(x['metrics']['second']), 'Foco atacou':rate(x['metrics']['focus']['attack_presence']), 'Foco nos ataques':rate(x['metrics']['focus']['attack_share']), 'Objetivo atendido':x['eligible'],'Aprovada':x['approved']} for j,x in enumerate(r['finalists'])],hide_index=True,width='stretch')
    st.caption('Aprovação: +2 p.p. de vitórias gerais, sem perda maior que 2 p.p. no rival prioritário, e objetivo atendido. Filtro heurístico, não teste de significância.')
    for j,x in enumerate(r['finalists']):
        st.download_button(f'Baixar lista {"original" if j==0 else "finalista "+str(j)}',json.dumps({'name':f'Evolução {j}','cards':x['cards'],'energy_types':r['energy_types']},ensure_ascii=False),f'evolucao_deck_{j}.json','application/json',key=f'evo_deck_{j}')
    st.download_button('Baixar relatório completo da evolução (JSON)',json.dumps(r,ensure_ascii=False),'otimizacao_v0919.json','application/json',key='evo_export')
    if r['recommended'] and st.button('Aplicar melhor deck validado',key='evo_apply'):
        st.session_state[draft_key]=dict(r['preferred_cards']); st.session_state['_deck_lab_next_focus']=r['focus']; st.rerun()

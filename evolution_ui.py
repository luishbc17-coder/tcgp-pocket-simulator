"""Streamlit controls for the bounded evolutionary optimizer."""
import json
import streamlit as st
import requests
from deck_evolution import optimize_deck, BUDGETS
from battle_engine import RuleError, UnsupportedEffect


def rate(v): return '—' if v is None else f'{v:.1%}'.replace('.',',')


def render_evolution(*, spec, options, draft, energy, focus, objective, allow_indirect,
                     core, by_id, get_gameplay, presets, get_preset, eligible, priority, screen_rivals, seed, draft_key,pilot_entry=None,archive=None,on_records=None):
    st.divider()
    st.subheader('Otimização evolutiva automática · v0.10.0 beta')
    st.caption('Várias gerações, limite global de partidas e validação independente. A Zona permanece fixa. Orçamentos altos podem exceder os recursos do Streamlit Cloud.')
    package_search=st.checkbox('Combinar trocas avaliadas separadamente (experimental)',value=False,key='evo_packages')
    use_memory=st.checkbox('Reavaliar listas compatíveis da memória do Montador',value=True,key='evo_history')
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
    with st.expander('População adicional — importar decks de outros objetivos',expanded=False):
        st.caption('Importe listas JSON de finalistas ou relatórios evolutivos. Serão reavaliados do zero; taxas antigas não entram na seleção. Mesma Zona e cartas obrigatórias da referência.')
        imports=st.file_uploader('Listas ou relatórios JSON',type=['json'],accept_multiple_files=True,key='evo_import_v0920')
        extra=[]
        for f in imports or []:
            try:
                if f.size>5_000_000: raise ValueError('Arquivo acima de 5 MB')
                data=json.loads(f.getvalue())
                if not isinstance(data,dict): raise ValueError('Objeto JSON esperado')
                rows=data.get('finalists',[data]); zone=data.get('energy_types',[])
                if not isinstance(rows,list): raise ValueError('Finalistas inválidos')
                for row in rows:
                    if not isinstance(row,dict): continue
                    cards=row.get('cards',{}); e=row.get('energy_types',zone)
                    if not isinstance(cards,dict) or not isinstance(e,list) or not all(isinstance(x,str) for x in e): continue
                    if not all(isinstance(cid,str) and cid in by_id and type(n) is int and 1<=n<=2 for cid,n in cards.items()): continue
                    if sum(cards.values())!=20 or any(cards.get(cid,0)<n for cid,n in fixed.items()): continue
                    if not seeds or set(e)!=set(seeds[0]['energy_types']): continue
                    if any(x['cards']==cards for x in seeds+extra): continue
                    if len(extra)<12: extra.append(dict(name='Importado',cards=cards,energy_types=e))
            except (ValueError,TypeError,UnicodeError) as exc: st.warning(f'{f.name}: {exc}')
        seeds+=extra
        if imports: st.caption(f'{len(extra)} listas adicionais preliminarmente aceitas; o motor verifica a estrutura antes de simular.')
    defaults=list(dict.fromkeys(([priority] if priority else [])+screen_rivals))[:3]
    rivals=st.multiselect('Adversários da otimização',eligible,default=[x for x in defaults if x in eligible],max_selections=3,
        format_func=lambda slug:presets[slug]['name'],key='evo_rivals')
    run_spec=('0.10.0-c8',spec,budget,package_search,use_memory,tuple(sorted(fixed.items())),tuple(rivals),tuple(tuple(sorted(x['cards'].items())) for x in seeds))
    if not seeds: st.info('Gere as sugestões de deck ou complete um rascunho de 20 cartas.')
    if st.button('Otimizar automaticamente',disabled=not seeds or not rivals,key='evo_run',width='stretch'):
        try:
            bar=st.progress(0,text='Preparando busca…')
            def notify(done,total,gen,phase):
                label={'search':'busca','intermediate':'seleção intermediária','validation':'validação'}[phase]
                bar.progress(min(1.,done/total),text=f'{done:,}/{total:,} partidas reservadas · geração {gen} · {label}')
            r=optimize_deck(seeds,fixed,core,get_gameplay(),opponents=[get_preset(x) for x in rivals],
                priority=presets[priority]['name'] if priority in rivals else None,objective=objective,budget=budget,seed=seed,
                progress=notify,allow_indirect=allow_indirect,pilot_entry=pilot_entry,package_search=package_search,memory=archive if use_memory else None)
            st.session_state['evo_result']=(run_spec,r)
            if on_records:
                try:on_records(r['records'])
                except ValueError as exc:st.warning(f'Resultado concluído; memória não atualizada: {exc}')
            bar.progress(1.,text=f'Concluído: {r["completed_games"]:,} partidas válidas.')
        except (requests.RequestException,ValueError,TypeError,KeyError,RuleError,UnsupportedEffect) as exc:
            st.error(f'Otimização interrompida: {exc}')
    state=st.session_state.get('evo_result')
    if not state or state[0]!=run_spec: return
    r=state[1]
    st.caption(f'{r["candidates"]} listas simuladas · {len(r["history"])} gerações · {r["completed_games"]:,} partidas válidas · {r["charged_games"]:,}/{r["budget"]:,} reservadas · {r["failed_screens"]} testes inválidos.')
    st.caption(f"{r['historical_seeds']} listas históricas reavaliadas · {len(r['packages'])} combinações medidas.")
    if r.get('historical_proposals'):
        with st.expander('Histórico usado na busca'):
            st.dataframe([{'Lista':i+1,'Partidas anteriores':row['source_games'],
                'Rivais coincidentes (nome)':', '.join(row['matched_rivals']) or 'Nenhum',
                'Piloto de origem':row['source_policy'],'Reavaliada':row['screened']}
                for i,row in enumerate(r['historical_proposals'])],hide_index=True,width='stretch')
            st.caption('A memória prioriza candidatos; apenas partidas novas contam na classificação.')
    if r['packages']:
        with st.expander('Combinações de duas trocas — hipóteses de sinergia'):
            def swap_names(changes):
                return ' / '.join(f"{by_id.get(a,{}).get('name',a)} → {by_id.get(b,{}).get('name',b)}" for a,b in changes)
            st.dataframe([{'Trocas':swap_names(x['changes']),'Original':rate(x['base_rate']),'A':rate(x['a_rate']),'B':rate(x['b_rate']),'A+B':rate(x['combined_rate']),'Interação (p.p.)':round(100*x['interaction'],2),'Partidas por lista':x['games']} for x in r['packages']],hide_index=True,width='stretch')
            st.caption('Contraste A+B − A − B + original nas sementes da busca. É hipótese exploratória; só a validação independente pode aprovar o deck completo.')
    if r['recommended']: st.success('Melhoria aprovada pelos critérios da validação independente.')
    else: st.warning('Nenhuma melhoria atingiu os critérios; referência preservada. Alternativas disponíveis para análise.')
    if not r['preferred_meets_objective']: st.warning('A referência preservada não demonstrou atender ao objetivo selecionado.')
    if r['excluded_rivals']: st.caption('Rivais excluídos (incompatibilidade, duplicata ou espelho): '+', '.join(r['excluded_rivals']))
    if r['history']:
        st.dataframe([{'Geração':h['generation'],'Novos candidatos':h['new_candidates'],'Melhor taxa na busca':rate(h['best_win']),'Objetivo atendido':h['eligible'],'Partidas reservadas':h['charged_games']} for h in r['history']],hide_index=True,width='stretch')
    st.markdown('**Validação independente — referência e finalistas**')
    st.dataframe([{'Lista':'Original' if j==0 else f'Finalista {j}','Vitórias':rate(x['metrics']['win']),'Rival prioritário':rate(x['metrics']['priority']), 'Começando':rate(x['metrics']['first']), 'Em segundo':rate(x['metrics']['second']), 'Foco atacou':rate(x['metrics']['focus']['attack_presence']), 'Foco nos ataques':rate(x['metrics']['focus']['attack_share']), 'Objetivo atendido':x['eligible'],'Δ vitórias (p.p.)':round(100*x['delta'],2),'Limite inferior (p.p.)':round(100*x['comparison']['lower'],2),'Limite superior (p.p.)':round(100*x['comparison']['upper'],2),'Situação':{'reference':'Referência','approved':'Aprovada','ineligible':'Fora do objetivo','promising_unconfirmed':'Promissora, não confirmada','not_improved':'Sem ganho observado'}[x['status']],'Aprovada':x['approved']} for j,x in enumerate(r['finalists'])],hide_index=True,width='stretch')
    st.caption('Aprovação: ganho observado ≥2 p.p., limite inferior aproximado acima de zero na comparação emparelhada (Wilson/Bonferroni, três finalistas), perda no rival prioritário ≤2 p.p. e objetivo atendido. O filtro do rival e do foco é heurístico. Empate não é vitória. Resultados de busca são exploratórios.')
    with st.expander('Intervenções controladas e aprendizado da execução',expanded=False):
        def names(cards): return ', '.join(f'{n}× {by_id.get(cid,{}).get("name",cid)}' for cid,n in cards.items())
        st.caption('Trocas de uma única cópia, comparadas com seu deck pai nas mesmas sementes da busca. Não são confirmações independentes; a ordem da busca influencia as escolhas.')
        st.dataframe([{'Geração':x['generation'],'Sai':names(x['removed']),'Entra':names(x['added']),'Δ vitórias (p.p.)':round(100*x['effect']['delta'],2),'Limite inferior (p.p.)':round(100*x['effect']['lower'],2),'Limite superior (p.p.)':round(100*x['effect']['upper'],2),'Partidas por lista':x['effect']['games']} for x in r['interventions']],hide_index=True,width='stretch')
        st.dataframe([{'Operação':m,'Testes':d['tests'],'Melhorias observadas':d['positive'],'Δ médio (p.p.)':round(100*d['sum_delta']/d['tests'],2)} for m,d in r['learning']['methods'].items()],hide_index=True,width='stretch')
    if r['failure_log']:
        with st.expander('Falhas de simulação — sementes, listas e erros'):
            st.json(r['failure_log'])
    with st.expander('Contribuição observada das cartas — finalistas',expanded=False):
        for j,x in enumerate(r['finalists']):
            st.markdown('**'+('Original' if j==0 else f'Finalista {j}')+'**')
            for rival in x['screen']['rivals']:
                d=rival.get('match_diagnostics') or {}; st.caption(rival['name'])
                rows=[]
                for cid,c in d.get('contributions',{}).items():
                    total=lambda key:sum(g.get(key,0) for g in c['groups'].values())
                    rows.append({'Carta':c['name'],'Ações':total('actions'),'Dano de ataque registrado':total('reported_attack_damage'),'Cura imediata HP':total('immediate_heal_hp'),'Energia recebida':total('immediate_energy_gain_on_targets'),'Energia removida':total('immediate_energy_loss_on_targets'),'Capacidade HP adicionada':total('immediate_hp_capacity_gain'),'Proteção registrada HP':total('logged_prevention_hp')})
                if rows: st.dataframe(rows,hide_index=True,width='stretch')
                opportunities=[]
                for cid,c in d.get('trainers',{}).items():
                    if not any('retreat_opportunity_games' in g for g in c['groups'].values()): continue
                    total=lambda key:sum(g.get(key,0) for g in c['groups'].values())
                    opportunities.append({'Carta':c['name'],'Mão observada':total('seen'),'Usada':total('used'),'Recuo com desconto possível':total('retreat_opportunity_games'),'Desbloquearia recuo':total('retreat_unlock_games'),'Oportunidade sem uso na partida':total('retreat_opportunity_unused_games')})
                if opportunities: st.dataframe(opportunities,hide_index=True,width='stretch')
                if d.get('contribution_note'): st.caption(d['contribution_note'])
    for j,x in enumerate(r['finalists']):
        st.download_button(f'Baixar lista {"original" if j==0 else "finalista "+str(j)}',json.dumps({'name':f'Evolução {j}','cards':x['cards'],'energy_types':r['energy_types']},ensure_ascii=False),f'evolucao_deck_{j}.json','application/json',key=f'evo_deck_{j}')
    st.download_button('Baixar relatório completo da evolução (JSON)',json.dumps(r,ensure_ascii=False),'otimizacao_v0920.json','application/json',key='evo_export')
    if r['recommended'] and st.button('Aplicar melhor deck validado',key='evo_apply'):
        st.session_state[draft_key]=dict(r['preferred_cards']); st.session_state['_deck_lab_next_focus']=r['focus']; st.rerun()

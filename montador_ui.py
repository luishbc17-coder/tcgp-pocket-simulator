"""Streamlit view for a draft with measured opening and full-duel checks."""
from collections import Counter
import json
import unicodedata

import requests
import streamlit as st

from battle_engine import RuleError, UnsupportedEffect
from deck_lab import composition_report, completion_options
from matchup_compatibility import inspect_deck
from meta_gauntlet import run_meta_gauntlet
from visual_theme import section

DRAFT = 'deck_lab_draft'
LABELS = dict(water='Água', fire='Fogo', grass='Planta', lightning='Elétrica',
              psychic='Psíquica', fighting='Lutador', darkness='Sombria', metal='Metal')


def _norm(value):
    return ''.join(c for c in unicodedata.normalize('NFD', str(value).casefold())
                   if unicodedata.category(c) != 'Mn')


def _rate(value):
    return '—' if value is None else f'{100*value:.1f}%'.replace('.', ',')


def _show_report(report):
    analytical = report.get('metrics') or {}
    issues = report.get('issues', [])
    advice = report.get('advice', [])
    if issues:
        st.markdown('**Pendências do rascunho ou da simulação**')
        for issue in issues:
            st.write('• '+str(issue))
    if analytical and analytical.get('completed', 0):
        cols=st.columns(2)
        cols[0].metric('Causou dano até o 2º turno próprio',_rate(analytical.get('damage_by_turn_2')))
        cols[1].metric('Só 1 Básico na mão inicial',_rate(analytical.get('opening_only_one_basic')))
        st.caption(f'{analytical.get("completed",0)} situações válidas de {analytical.get("trials",0)}; '
                   f'{analytical.get("failed",0)} falhas. Turnos próprios são os turnos de quem usa o deck.')
        lines = [('Ataque até o 1º turno', 'attack_by_turn_1'), ('Ataque até o 2º turno', 'attack_by_turn_2'),
                 ('Ataque até o 3º turno', 'attack_by_turn_3'),
                 ('Dano até o 2º turno', 'damage_by_turn_2'), ('Dano até o 3º turno', 'damage_by_turn_3'),
                 ('Banco até o 2º turno', 'bench_by_turn_2'),
                 ('Só 1 Básico na mão inicial', 'opening_only_one_basic')]
        st.dataframe([{'Situação':label,
                       'Geral':_rate(analytical.get(key)),
                       'Começando':_rate((analytical.get('first') or {}).get(key)),
                       'Jogando em segundo':_rate((analytical.get('second') or {}).get(key))}
                      for label,key in lines], width='stretch', hide_index=True)
        st.caption('O teste de abertura mede o ritmo do próprio deck contra um alvo passivo, '
                   'sem pressão do adversário. Não é uma taxa de vitória.')
    elif analytical:
        st.warning('Nenhuma situação válida foi concluída. Os indicadores não foram calculados.')
    if advice:
        st.markdown('**O que pode melhorar e por quê**')
        for note in advice:
            st.write('• '+str(note))


def render_montador(*, core, by_id, energies, get_gameplay, active_payload, load_payload,
                    go_to, presets, get_preset):
    st.markdown(section('Montador de deck', 'Escolha as cartas, teste a abertura e veja como completar a lista.',
                        'CRIAR · DIAGNOSTICAR · TESTAR'), unsafe_allow_html=True)
    st.caption('O rascunho é separado de Meu deck. Nenhuma sugestão troca suas cartas ou energias sem você aplicar.')
    st.session_state.setdefault(DRAFT, dict(active_payload['cards']))
    st.session_state.setdefault('deck_lab_name', active_payload['name'] or 'Meu rascunho')
    st.session_state.setdefault('deck_lab_energy', list(active_payload['energy_types']))
    def copy_current():
        st.session_state[DRAFT] = dict(active_payload['cards'])
        st.session_state['deck_lab_name'] = active_payload['name'] or 'Meu rascunho'
        st.session_state['deck_lab_energy'] = list(active_payload['energy_types'])
    starter, reset = st.columns(2)
    starter.button('Copiar Meu deck', on_click=copy_current, width='stretch', key='deck_lab_copy')
    reset.button('Limpar cartas do rascunho', on_click=lambda:st.session_state.update({DRAFT:{}}),
                 width='stretch', key='deck_lab_reset')
    draft = st.session_state[DRAFT]
    name = st.text_input('Nome do rascunho', key='deck_lab_name', max_chars=100)
    energy = st.multiselect('Zona de Energia', energies, format_func=LABELS.__getitem__, max_selections=3,
                            key='deck_lab_energy')
    n_cards = sum(draft.values())
    st.metric('Cartas no rascunho', f'{n_cards}/20')
    term = _norm(st.text_input('Buscar carta por nome ou ID', key='deck_lab_search')).strip()
    if term:
        matches = [c for c in core if term in _norm(c['name']) or term in _norm(c['id'])]
        matches.sort(key=lambda c:(not _norm(c['name']).startswith(term), _norm(c['name']),c['id']))
        if matches:
            options = [c['id'] for c in matches[:80]]
            if len(matches)>80:
                st.caption('Mostrando até 80 resultados. Digite mais letras para refinar.')
            cid = st.selectbox('Carta a adicionar', options, key='deck_lab_add_choice',
                               format_func=lambda cid:f'{by_id[cid]["name"]} · {cid.upper()}')
            max_by_name = sum(q for ident,q in draft.items()
                              if _norm(by_id.get(ident,{}).get('name',ident)) == _norm(by_id[cid]['name']))
            if st.button('＋ Adicionar uma cópia', key='deck_lab_add', disabled=(n_cards>=20 or max_by_name>=2)):
                st.session_state[DRAFT] = {**draft,cid:draft.get(cid,0)+1}
                st.rerun()
        else:
            st.info('Nenhuma carta encontrada.')
    if draft:
        st.dataframe([{'Carta':by_id.get(cid,{}).get('name',cid),'ID':cid.upper(),'Cópias':n}
                      for cid,n in draft.items()], width='stretch', hide_index=True)
        remove = st.selectbox('Carta a remover', list(draft), key='deck_lab_remove_choice',
                              format_func=lambda cid:f'{by_id.get(cid,{}).get("name",cid)} · {cid.upper()}')
        if st.button('− Remover uma cópia', key='deck_lab_remove'):
            updated=dict(draft)
            updated[remove]-=1
            if not updated[remove]:
                del updated[remove]
            st.session_state[DRAFT]=updated
            st.rerun()
    current={'name':name or 'Meu rascunho','cards':dict(draft),'energy_types':list(energy)}
    if st.button('Enviar rascunho para Meu deck', key='deck_lab_send', disabled=not (draft and energy)):
        try:
            load_payload(current)
            st.session_state['_next_lab_route']='Meu deck'
            st.rerun()
        except ValueError as exc:
            st.error(str(exc))

    st.divider()
    st.subheader('Situações de abertura e sugestões')
    sample_col, seed_col = st.columns(2)
    with sample_col:
        trials=st.select_slider('Situações de abertura', options=[64,128,256,512,1024], value=256,
                                key='deck_lab_trials')
    with seed_col:
        seed=int(st.number_input('Semente das situações', min_value=0, max_value=2_000_000_000,
                                 step=1, value=20261204,key='deck_lab_seed'))
    spec=(current,int(trials),seed)
    diagnose, suggest=st.columns(2)
    do_report=diagnose.button('Diagnosticar rascunho', key='deck_lab_diagnose',
                              disabled=not (draft and energy), width='stretch')
    do_options=suggest.button('Sugerir até 3 formas de completar', key='deck_lab_suggest',
                              disabled=not (draft and energy and n_cards<20), width='stretch')
    if n_cards<20:
        st.caption('O rascunho incompleto recebe um diagnóstico de estrutura. Nas sugestões com 20 cartas, '
                   'a IA mede o ritmo em situações de abertura antes de apresentar as opções.')
    if do_report or do_options:
        try:
            with st.spinner('Analisando as cartas e as situações…'):
                gameplay=get_gameplay()
                if do_report:
                    report=composition_report(draft,energy,core,gameplay,trials=int(trials),seed=seed)
                    st.session_state['deck_lab_report']=(spec,report)
                if do_options:
                    if not do_report:
                        st.session_state['deck_lab_report']=(spec,composition_report(
                            draft,energy,core,gameplay,trials=int(trials),seed=seed))
                    options=completion_options(draft,energy,core,gameplay,
                        candidate_decks=tuple(get_preset(slug) for slug in presets),
                        trials=int(trials),seed=seed,limit=3)
                    st.session_state['deck_lab_options']=(spec,options)
        except (requests.RequestException, ValueError, TypeError, KeyError, RuleError, UnsupportedEffect) as exc:
            st.error(f'Não foi possível analisar: {exc}')
    report_state=st.session_state.get('deck_lab_report')
    options_state=st.session_state.get('deck_lab_options')
    if report_state and report_state[0]==spec:
        _show_report(report_state[1])
    if options_state and options_state[0]==spec:
        if not options_state[1]:
            st.warning('Nenhuma opção compatível preservou todas as escolhas. '
                       'Revise cartas bloqueadas, Pokémon Básicos e tipos de Energia.')
        for i, option in enumerate(options_state[1],1):
            with st.expander(f'Opção {i}: {option["name"]}', expanded=i==1):
                st.write(option['rationale'])
                st.dataframe([{'Adicionar':by_id.get(cid,{}).get('name',cid),'ID':cid.upper(),'Cópias':q}
                              for cid,q in option['added'].items()], width='stretch',hide_index=True)
                _show_report(option['diagnosis'])
                if st.button('Aplicar ao rascunho',key=f'deck_lab_apply_{i}'):
                    proposed=dict(option['cards'])
                    if sum(proposed.values())==20 and all(proposed.get(cid,0)>=qty for cid,qty in draft.items()):
                        st.session_state[DRAFT]=proposed
                        st.rerun()
                    st.error('Esta opção não preserva todas as cartas ou não soma 20.')

    if n_cards==20 and energy:
        st.divider()
        st.subheader('Validação em partidas completas')
        st.caption('Aqui há um adversário real do simulador. A abertura rápida acima não substitui este teste.')
        default_rivals=[k for k in ('mega_altaria_greninja','hoopa_mega_absol','suicune_baxcalibur') if k in presets]
        chosen=st.multiselect('Adversários do teste', list(presets), default=default_rivals,
                              max_selections=5, format_func=lambda slug:presets[slug]['name'],
                              key='deck_lab_rivals')
        games=st.select_slider('Partidas por adversário de teste', options=[4,8,16,32], value=8,
                               key='deck_lab_full_games')
        contest=(current,list(chosen),games,seed)
        if st.button('Testar rascunho em partidas', disabled=not chosen, key='deck_lab_duel'):
            try:
                with st.spinner('Rodando partidas com a IA Estratégica…'):
                    gameplay=get_gameplay()
                    diag=inspect_deck(current,core,gameplay)
                    if not diag['technical_demo_ready']:
                        st.warning('O deck tem cartas ou regras da lista que impedem partidas completas.')
                        for issue in diag['issues']:
                            st.write('• '+issue)
                        for card in diag['cards']:
                            if card['reason']:
                                st.write('• '+card['name']+': '+card['reason'])
                    else:
                        out=run_meta_gauntlet(current,{k:get_preset(k) for k in chosen},core,gameplay,
                            games_per_opponent=games,seed=seed,agent_mode='strategic')
                        st.session_state['deck_lab_duel_report']=(contest,out)
            except (requests.RequestException, ValueError, TypeError, KeyError, RuleError, UnsupportedEffect) as exc:
                st.error(f'Partidas não executadas: {exc}')
        tested=st.session_state.get('deck_lab_duel_report')
        if tested and tested[0]==contest:
            out=tested[1]
            st.caption(f'{out["completed"]} partidas concluídas; {out["failed"]} falhas. IA Estratégica dos dois lados.')
            rows=[]
            for row in out['results']:
                scores=row.get('outcomes') or {}
                rows.append({'Adversário':row['name'],'Estado':{
                    'completed':'Concluído','partial':'Parcial','error':'Erro',
                    'blocked':'Incompatível','mirror':'Espelhado'}.get(row['status'],row['status']),
                    'Vitórias':scores.get('left'),'Derrotas':scores.get('right'),
                    'Empates':scores.get('draw'),'Concluídas':row['completed']})
            st.dataframe(rows,width='stretch',hide_index=True)
            st.download_button('Baixar validação (JSON)',json.dumps(out,ensure_ascii=False),
                               'validacao_montador.json','application/json', key='deck_lab_duel_export')

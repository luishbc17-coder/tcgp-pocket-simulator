"""Optional one-card experiments following a builder comparison."""
import json
import subprocess

import builder13


def render_optimizer(st, raw, result, draft, by_id):
    from builder28 import optimize
    key = json.dumps([result['policy'], result['options'], result['rivals'],
                      result['seed'], result['count'], draft], sort_keys=True)
    st.caption('Teste até duas trocas de Treinadores por vez. Seus Pokémon, energias e cartas fixadas serão mantidos.')
    if st.button('Otimizar deck', key='optimize28', type='primary', width='stretch'):
        st.session_state.pop('optimization28', None)
        status = st.empty()
        def progress(stage):
            status.caption(f'Testando trocas · rodada {stage} de 2' if stage < 3
                           else 'Conferindo a finalista em partidas novas…')
        try:
            report = optimize(raw, result, draft, by_id, progress)
            st.session_state['optimization28'] = (key, report)
        except (subprocess.SubprocessError, OSError, ValueError, KeyError):
            st.error('Não foi possível concluir. Tente menos rivais. Seu rascunho foi preservado.')
        finally:
            status.empty()
    saved = st.session_state.get('optimization28')
    if not saved or saved[0] != key:
        return
    report = saved[1]
    number = report['source_index'] + 1
    if not report['rounds']:
        st.info('Sem novas trocas possíveis. Compare opções com Treinadores diferentes e a mesma energia.')
        return
    if report['recommended']:
        st.success(f'Uma variação da opção {number} melhorou o resultado geral na validação.')
    else:
        st.info(f'Mantenha a opção {number}. Nenhuma troca demonstrou vantagem suficiente.')
    if 'validation' in report:
        check = report['validation']
        a, b = check['overall']['wins']
        lo, hi = report['interval']
        st.write(f"Validação · {a} vitórias com a base e {b} com a finalista em {check['overall']['games']} partidas por lista.")
        st.caption(f"Variação de {report['delta']:+.2f} p.p. · IC aproximado de 95% de {lo:+.2f} a {hi:+.2f} p.p.")
        if report['declines']:
            st.caption('Menos vitórias na validação contra ' + ', '.join(report['declines']))
    else:
        st.caption('Nenhuma troca passou pela triagem. A validação final foi dispensada.')
    with st.expander('Ver trocas e resultados'):
        for n, item in enumerate(report['rounds'], 1):
            panel = item['panel']
            st.write(f"Rodada {n} · foco em {item['target']}")
            for i, option in enumerate(panel['options']):
                name = option['name'] if i else 'Base da rodada'
                mark = ' · mantida' if i == item['index'] else ''
                st.write(f"{name} · {panel['overall']['wins'][i]}/{panel['overall']['games']}{mark}")
        if 'validation' in report:
            st.dataframe([{'Rival': m['name'], 'Base': m['wins'][0], 'Finalista': m['wins'][1]}
                          for m in check['matchups']], hide_index=True)
        st.download_button('Baixar relatório', json.dumps(report, ensure_ascii=False),
                           'otimizacao28.json', 'application/json', key='opt_report28')
    if report['recommended']:
        for item in report['rounds']:
            if item['index']:
                st.write(item['panel']['options'][item['index']]['name'])
        if st.button('Usar deck otimizado', key='apply28'):
            st.session_state['deck_lab_draft'] = dict(report['selected']['cards'])
            st.session_state['_deck_lab_next_energy'] = list(report['selected']['energy_types'])
            st.rerun()
    st.download_button('Baixar deck recomendado', json.dumps(report['selected'], ensure_ascii=False),
                       'deck28.json', 'application/json', key='opt_deck28')


def render_discovery(st, raw, result, draft):
    from builder29 import explore

    key = json.dumps([result['policy'], result['options'], result['rivals'],
                      result['seed'], result['count'], draft], sort_keys=True)
    st.caption('Teste até três Pokémon Básicos fora das sugestões. Cada teste troca um Treinador da lista com mais vitórias e mantém as cartas fixadas e a energia.')
    if st.button('Buscar e testar Pokémon', key='run29', width='stretch'):
        st.session_state.pop('discovery29', None)
        status = st.empty()

        def progress(stage):
            status.caption('Testando novos Pokémon…' if stage < 7
                           else 'Conferindo a melhor troca em novas partidas…')

        try:
            report = explore(raw, result, draft, progress)
            st.session_state['discovery29'] = (key, report)
        except (subprocess.SubprocessError, OSError, ValueError, KeyError):
            st.error('Teste interrompido. Tente menos rivais. Seu rascunho foi preservado.')
        finally:
            status.empty()
    saved = st.session_state.get('discovery29')
    if not saved or saved[0] != key:
        return
    report = saved[1]
    if not report['trials']:
        st.info('Nenhuma troca compatível encontrada com as cartas fixadas e a energia atual.')
        return
    number = report['source'] + 1
    if report['recommended']:
        winner = report['trials'][report['winner']]
        st.success(f"Na opção {number}, troque {winner['removed']} por {winner['added']}.")
    else:
        st.info(f'Mantenha a opção {number}. Nenhuma troca mostrou vantagem suficiente.')
    for t in report['trials']:
        st.write(f"**{t['added']}** · {t['role']} · sai {t['removed']}")
        st.caption(f"Triagem · {t['wins']} vitórias contra {t['baseline']} da original em {t['games']} partidas por lista.")
    if 'validation' in report:
        check = report['validation']
        a, b = check['overall']['wins']
        lo, hi = report['interval']
        name = report['trials'][report['winner']]['added']
        st.write(f"Confirmação · {b} vitórias com {name} e {a} com a original em {check['overall']['games']} partidas por lista.")
        st.caption(f"Variação de {report['delta']:+.2f} p.p. · IC aproximado de 95% de {lo:+.2f} a {hi:+.2f} p.p.")
        st.dataframe([{'Rival': m['name'], 'Original': m['wins'][0], name: m['wins'][1]}
                      for m in check['matchups']], hide_index=True)
    if report['recommended'] and st.button('Usar esta troca', key='apply29'):
        st.session_state['deck_lab_draft'] = dict(report['selected']['cards'])
        st.session_state['_deck_lab_next_energy'] = list(report['selected']['energy_types'])
        st.rerun()
    st.download_button('Baixar lista indicada', json.dumps(report['selected'], ensure_ascii=False),
                       'deck29.json', 'application/json', key='deck29')
    st.download_button('Baixar resultados da busca', json.dumps(report, ensure_ascii=False),
                       'otimizacao29.json', 'application/json', key='report29')


def render_trials(st, raw, result, draft, by_id):
    if result.get('matchups'):
        render_optimizer(st, raw, result, draft, by_id)
        with st.expander('Explorar novos Pokémon'):
            render_discovery(st, raw, result, draft)
    with st.expander('Testar uma troca manualmente'):
        render_single(st, raw, result, draft, by_id)


def render_single(st, raw, result, draft, by_id):
    st.subheader('Testar trocas de uma carta')
    trials = builder13.propose(result, draft, by_id)
    if not trials:
        st.caption('Sem troca inédita disponível. Compare listas com a mesma energia e Treinadores diferentes, deixando espaço no rascunho.')
        return
    stats = result['overall']
    best = stats['wins'].index(max(stats['wins']))
    st.write(f"Base do teste · opção {best+1} — {result['options'][best]['name']}")
    st.caption('A lista com mais vitórias serve de base. As diferenças entre listas sugerem hipóteses. Cada teste mede a troca inteira, mantendo os Pokémon, a energia e suas cartas fixadas.')
    for trial in trials:
        st.write(trial['option']['name'])
    key = json.dumps([result.get('policy'), result['options'], result['rivals'], result['seed'],
                      result['count'], stats['wins'], draft], sort_keys=True)
    total = stats['games']*(1+len(trials))
    if st.button(f'Testar com novas sementes · {total} partidas', key='builder13_run'):
        st.session_state.pop('builder13_result', None)
        try:
            with st.spinner('Comparando a base e as trocas nos mesmos confrontos…'):
                report = builder13.confirm(raw, result, draft, by_id)
                st.session_state['builder13_result'] = (key, report)
        except subprocess.TimeoutExpired:
            st.error('Tempo esgotado. Reduza o número de partidas ou de rivais.')
        except (subprocess.SubprocessError, OSError, ValueError):
            st.error('Não foi possível concluir o teste. O rascunho foi preservado.')
    saved = st.session_state.get('builder13_result')
    if not saved or saved[0] != key:
        return
    report = saved[1]
    check = report['validation']
    scores = check['overall']['wins']
    n = check['overall']['games']
    st.write(f'Base na nova amostra · {scores[0]}/{n} vitórias')
    for change in report['changes']:
        i = change['index']
        option = check['options'][i]
        lo, hi = change['ci_pp']
        st.write(f"**{option['name']}** · {scores[i]}/{n} vitórias · {change['delta_pp']:+.2f} p.p.")
        st.caption(f'Intervalo aproximado de 95% ajustado para múltiplas comparações · {lo:+.2f} a {hi:+.2f} p.p.')
        if change['supported']:
            st.success('Troca recomendada para estes confrontos.')
        elif hi < 0:
            st.warning('A troca reduziu o desempenho nesta amostra.')
        else:
            st.info('Resultado inconclusivo. Mantenha a base por enquanto.')
        st.download_button('Baixar lista experimental', json.dumps(option, ensure_ascii=False),
                           f'troca_{i}.json', 'application/json', key=f'builder13_list_{i}')
        if st.button('Aplicar troca ao rascunho', key=f'builder13_apply_{i}'):
            st.session_state['deck_lab_draft'] = dict(option['cards'])
            st.rerun()
    st.download_button('Baixar relatório das trocas', json.dumps(report, ensure_ascii=False, indent=2),
                       'trocas_montador13.json', 'application/json', key='builder13_report')

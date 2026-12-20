"""Optional one-card experiments following a builder comparison."""
import json
import subprocess

import builder13


def render_trials(st, raw, result, draft, by_id):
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

"""Optional paired comparisons for completed builder suggestions."""
import json
import subprocess
from zipfile import BadZipFile

import builder12
import lab11


def render_comparison(st, options, draft=None, by_id=None):
    st.caption('Montador v0.10.8 · Compare as sugestões contra até cinco rivais. Para testar uma escolha por rival, use duas ou mais sugestões e pelo menos dois rivais.')
    st.caption('Envie IA_Privada_v0102.zip para usar a IA v0.10.2 ou o backup do ciclo 6.4 para usar a 10.1. Use somente um servidor de confiança.')
    upload = st.file_uploader('Backup da IA (.zip)', type=['zip'], key='builder12_zip')
    if upload is None:
        st.session_state.pop('builder12_result', None)
        return
    raw = upload.getvalue()
    try:
        backup, model = lab11.unpack(raw) if isinstance(raw, bytes) else (raw, None)
        _, decks = lab11.read_snapshot(backup)
    except (ValueError, BadZipFile, OSError, RuntimeError, EOFError):
        st.error('Confira se enviou o ZIP original da v0.10.2 ou do ciclo 6.4.')
        return
    policy = 'v0.10.2' if model is not None else '10.1'
    st.caption(f'IA selecionada · {policy}')
    rivals = st.multiselect('Rivais para todas as sugestões', list(range(len(decks))),
                            default=[0, 1, 3], max_selections=5,
                            format_func=lambda i: decks[i]['name'], key='builder12_rivals')
    count = st.selectbox('Partidas por opção contra cada rival', lab11.SIZES, index=1,
                         key='builder12_count')
    seed = st.number_input('Semente da comparação', 0, 10**10, 5800000000, key='builder12_seed')
    payloads = [{k: o[k] for k in ('name', 'cards', 'energy_types')} for o in options]
    request = dict(options=payloads, rivals=rivals, count=count, seed=seed)
    key = json.dumps([policy, request], sort_keys=True)
    total = count*len(rivals)*len(options)
    if st.button(f'Simular {total} partidas', disabled=not rivals, key='builder12_run'):
        st.session_state.pop('builder12_result', None)
        try:
            with st.spinner('Testando as listas com as mesmas sementes…'):
                st.session_state['builder12_result'] = (key, builder12.isolated(raw, request))
        except subprocess.TimeoutExpired:
            st.error('Tempo esgotado. Reduza o número de partidas ou de rivais.')
        except (subprocess.SubprocessError, OSError, ValueError):
            st.error('A comparação não terminou. Confira se as cartas estão no catálogo do backup. Nenhum resultado parcial foi usado.')
    saved = st.session_state.get('builder12_result')
    if not saved or saved[0] != key:
        return
    result = saved[1]
    overall = result['overall']
    leader = overall['leader']
    if leader is not None:
        st.success(f"Opção {leader+1} teve vantagem sobre as demais nesta amostra.")
    elif len(options) > 1:
        st.info('Sem vantagem conclusiva. Veja os confrontos individuais antes de escolher.')
    for i, option in enumerate(payloads):
        n = overall['games']
        wins = overall['wins'][i]
        st.write(f"**{i+1} · {option['name']}**  {wins}/{n} vitórias ({wins/n:.1%})")
    st.dataframe([{'Rival': m['name'], **{f'Opção {i+1}': f"{w}/{count}"
                  for i, w in enumerate(m['wins'])}} for m in result['matchups']], hide_index=True)
    for pair in overall['comparisons']:
        lo, hi = pair['ci_pp']
        st.caption(f"Opção {pair['a']+1} menos {pair['b']+1} · {pair['delta_pp']:+.2f} p.p. "
                   f"· intervalo de 95% de {lo:+.2f} a {hi:+.2f} p.p.")
    st.caption('Empates contam como não vitória. Para usar uma lista, abra a opção abaixo e escolha Aplicar ao rascunho.')
    plan = result.get('plan')
    if plan:
        st.subheader('Uma lista ou uma por rival?')
        n = plan['half']
        st.caption(f"As primeiras {n} partidas por rival escolheram a opção geral {plan['base']+1} e uma opção por rival. A tabela mostra as {n} partidas seguintes. Empates na escolha favorecem a opção geral.")
        st.dataframe([{'Rival': decks[d['rival']]['name'], 'Opção por rival': d['pick']+1,
                       'Vitórias da geral': d['fixed'], 'Vitórias por rival': d['selected']}
                      for d in plan['details']], hide_index=True)
        stats = plan['stats']
        if all(d['pick'] == plan['base'] for d in plan['details']):
            st.caption('A mesma lista foi escolhida para todos os rivais.')
        else:
            lo, hi = plan['ci_pp']
            st.write(f"Saldo na validação · {stats['up']} vitórias recuperadas e {stats['down']} perdidas em {stats['pairs']} pares.")
            st.caption(f"Variação de {stats['delta_pp']:+.2f} p.p. · IC aproximado de 95% de {lo:+.2f} a {hi:+.2f} p.p.")
        st.caption('Diagnóstico exploratório. A escolha por rival pressupõe conhecer o adversário. O rascunho permanece intacto.')
    st.download_button('Baixar comparação e listas', json.dumps(result, ensure_ascii=False, indent=2),
                       'comparacao_montador12.json', 'application/json', key='builder12_download')
    if draft is not None and by_id is not None:
        from builder13_ui import render_trials
        render_trials(st, raw, result, draft, by_id)

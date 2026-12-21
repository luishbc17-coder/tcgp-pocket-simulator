"""Streamlit view for a draft with measured opening and full-duel checks."""
from collections import Counter
import json
import unicodedata

import requests
import streamlit as st

from battle_engine import RuleError, UnsupportedEffect
from deck_lab import composition_report, completion_options, SCREEN_RIVALS, _compiler, _indexes, compare_energy_zones
from deck_objectives import OBJECTIVES, energy_review, focus_summary, objective_eligible
from evolution_ui import render_evolution
from pilot_benchmark_ui import render_pilot_benchmark, render_policy_panel
from pilot_ablation_ui import render_pilot_ablation
from deck_plans import role_plan_options
from deck_refinement import LABELS as REFINEMENT_LABELS, refine_option
from matchup_compatibility import inspect_deck
from meta_gauntlet import run_meta_gauntlet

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
        focus = ', '.join(report.get('focus_names',()))
        if focus:
            st.markdown(f'**Pokémon em foco: {focus}**')
            cols[0].metric('Foco em jogo até o 3º turno',_rate(analytical.get('focus_play_by_turn_3')))
            cols[1].metric('Foco atacou até o 3º turno',_rate(analytical.get('focus_attack_by_turn_3')))
        else:
            cols[0].metric('Causou dano até o 2º turno próprio',_rate(analytical.get('damage_by_turn_2')))
            cols[1].metric('Só 1 Básico na mão inicial',_rate(analytical.get('opening_only_one_basic')))
        st.caption(f'{analytical.get("completed",0)} situações válidas de {analytical.get("trials",0)}; '
                   f'{analytical.get("failed",0)} falhas. Turnos próprios são os turnos de quem usa o deck.')
        lines = [('Ataque até o 1º turno', 'attack_by_turn_1'), ('Ataque até o 2º turno', 'attack_by_turn_2'),
                 ('Ataque até o 3º turno', 'attack_by_turn_3'),
                 ('Dano até o 2º turno', 'damage_by_turn_2'), ('Dano até o 3º turno', 'damage_by_turn_3'),
                 ('Banco até o 2º turno', 'bench_by_turn_2'),
                 ('Só 1 Básico na mão inicial', 'opening_only_one_basic')]
        if focus:
            focus_lines = [('Foco em jogo até o 2º turno','focus_play_by_turn_2'),
                           ('Foco em jogo até o 3º turno','focus_play_by_turn_3'),
                           ('Foco atacou até o 3º turno','focus_attack_by_turn_3'),
                           ('Ataque do foco causou dano até o 3º turno','focus_attack_damage_by_turn_3')]
            if report.get('focus_snowy'):
                focus_lines.append(('Terreno Nevado causou dano até o 3º turno','focus_snowy_by_turn_3'))
            lines = focus_lines + lines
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


def _show_match_diagnostics(rows):
    available = [r for r in rows if r.get('match_diagnostics')]
    if not available:
        return
    with st.expander('Diagnóstico v0.9.20 — partidas completas', expanded=False):
        st.caption('Compara vitórias e derrotas separadamente. São indícios observacionais, não causas comprovadas. '
                   'A IA pode influenciar os resultados. Aberturas sem pressão não entram aqui.')
        for row in available:
            d=row['match_diagnostics']; groups=d['groups']
            w=groups['win'].get('games',0); l=groups['loss'].get('games',0); tie=groups['draw'].get('games',0)
            st.markdown('**'+str(row['name'])+'**')
            st.caption(f'{w} vitórias · {l} derrotas · {tie} empates; denominadores separados.')
            if w<20 or l<20:
                st.caption('Amostra pequena ou desequilibrada: trate diferenças como exploratórias.')
            issues=d['issues']
            if issues:
                st.dataframe([{'Sinal observado':x['label'], 'Derrotas':f'{x["loss_games"]}/{l} ({_rate(x["loss_rate"])})',
                               'Vitórias':f'{x["win_games"]}/{w} ({_rate(x["win_rate"])})',
                               'Excesso nas derrotas (p.p.)':None if x['excess_loss_rate'] is None else round(100*x['excess_loss_rate'],1)}
                              for x in issues], width='stretch',hide_index=True)
                ranked=[x for x in issues if x['key']!='empty_board' and x['loss_games'] and (x['excess_loss_rate'] is None or x['excess_loss_rate']>0)]
                if ranked:
                    st.markdown('**Hipóteses para testar (não trocas validadas)**')
                    for x in ranked[:3]:
                        st.write('• '+x['hypothesis'])
            cards=[]
            for cid,card in d['trainers'].items():
                for group,label in [('loss','Derrotas'),('win','Vitórias')]:
                    v=card['groups'][group]
                    if v.get('games'):
                        cards.append({'Carta':card['name'],'ID':cid,'Resultado':label,'Partidas':v['games'],
                                      'Observada na mão / usada':v.get('seen',0),'Usada':v.get('used',0),
                                      'Observada sem uso':v.get('seen_unused',0)})
            if cards:
                st.dataframe(cards,width='stretch',hide_index=True)
            st.caption(d['note'])


def _show_refinement(result, by_id, *, i, current, draft):
    if result.get('reason'):
        st.info(result['reason'])
        return
    st.markdown(f'**Geração {result.get("generation",1)} — original × refinado**')
    target = result['target']
    st.write('**Alvo:** '+REFINEMENT_LABELS[target]+'.')
    if target not in result['diagnosed']:
        st.caption('O diagnóstico não apontou um gargalo utilizável para esse alvo. Esta é uma tentativa exploratória.')
    st.caption(f'{result["evaluated"]} trocas passaram pela triagem. A tabela compara as duas listas em '
               f'{result["trials"]} aberturas cada, com sementes novas em relação à triagem. '
               'A abertura não mede vitória.')
    groups = []
    for label, changes in (('Sai',result['removed']),('Entra',result['added'])):
        for cid,q in changes.items():
            groups.append({'Troca':label,'Carta':by_id.get(cid,{}).get('name',cid),'ID':cid.upper(),'Cópias':q})
    st.dataframe(groups,width='stretch',hide_index=True)
    keys = [target,*(k for k in result['diagnosed'] if k!=target)]
    keys += [k for k in ('reserve','first_damage','damage','focus_play','focus_damage','matchup')
             if k not in keys and (not k.startswith('focus_') or result['focus'])]
    st.dataframe([{'Indicador':REFINEMENT_LABELS[k],
                   'Original':_rate(result['before'][k]), 'Refinado':_rate(result['after'][k]),
                   'Diferença':f'{100*(result["after"][k]-result["before"][k]):+.1f} p.p.'.replace('.',',')}
                  for k in keys if result['before'][k] is not None],
                 width='stretch',hide_index=True)
    before,after = result['screen_before'],result['screen_after']
    if before and after:
        n=before['games_per_rival']; half=n//2
        st.caption(f'{n} partidas por lista e adversário, {half} em cada ordem. Mesmas sementes e política congelada nas duas listas.')
        st.dataframe([{'Adversário':a['name'],'Original':f'{a["wins"]}/{a["played"]}',
                       'Refinado':f'{b["wins"]}/{b["played"]}',
                       'Começando (antes → depois)':f'{a["first_wins"]}/{half} → {b["first_wins"]}/{half}',
                       'Em segundo (antes → depois)':f'{a["second_wins"]}/{half} → {b["second_wins"]}/{half}'}
                     for a,b in zip(before['rivals'],after['rivals'])],width='stretch',hide_index=True)
    else:
        st.caption('Nenhum adversário comparável estava disponível. A avaliação só cobre as aberturas.')
    if before and after:
        changes=[]
        for ra,rb in zip(before['rivals'],after['rivals']):
            da,db=ra.get('match_diagnostics'),rb.get('match_diagnostics')
            if not da or not db: continue
            for key in ('no_attack','late_attack','energy_block','focus_absent','focus_no_attack'):
                ga,gb=da['groups']['loss'],db['groups']['loss']
                from match_diagnostics import ISSUES
                if not (ga.get(key,0) or gb.get(key,0)): continue
                changes.append({'Rival':ra['name'],'Sinal':ISSUES[key][0],
                    'Original (derrotas)':f'{ga.get(key,0)}/{ga.get("games",0)}',
                    'Refinado (derrotas)':f'{gb.get(key,0)}/{gb.get("games",0)}'})
        if changes:
            st.caption('Mudança nos sinais observados nas derrotas; grupos podem ter tamanhos distintos.')
            st.dataframe(changes,width='stretch',hide_index=True)
        _show_match_diagnostics(after['rivals'])
    role_labels={'energy_team':'Energização de aliados','energy_self':'Autoenergização','transfer':'Transferência',
                 'recovery_energy':'Recuperação de energia','tempo':'Pressão cedo','survival':'Sobrevivência',
                 'search':'Busca','draw':'Compra','refresh':'Renovação de mão','evolution':'Evolução','mobility':'Mobilidade',
                 'heal':'Cura','control':'Controle','reserve':'Reserva','pressure':'Dano','status':'Condições especiais'}
    if result.get('role_priorities'):
        st.markdown('**Funções investigadas a partir do diagnóstico**')
        st.write(' · '.join(role_labels.get(k,k) for k in list(result['role_priorities'])[:6]))
    for cid,p in result.get('added_profiles',{}).items():
        st.caption(f'{by_id.get(cid,{}).get("name",cid)}: '+', '.join(role_labels.get(k,k) for k in p['roles'])+'. '+' '.join(p['notes']))
    if result.get('experiments'):
        with st.expander('Experimentos de troca — triagem exploratória'):
            st.caption('Troca isolada mede a diferença entre duas listas nesta amostra, não o valor universal da carta. Até três finalistas passam por nova amostra; confirme em outra semente.')
            def names(changes): return ', '.join(f'{n}× {by_id.get(cid,{}).get("name",cid)}' for cid,n in changes.items())
            st.dataframe([{'Sai':names(x['removed']),'Entra':names(x['added']), 'Função':role_labels.get(x['role'],x['role']),
                           'Partidas':x['games'],'Δ geral (p.p.)':None if x['win_delta'] is None else round(100*x['win_delta'],1),
                           'Δ rival prioritário (p.p.)':None if x['priority_delta'] is None else round(100*x['priority_delta'],1)}
                          for x in result['experiments']],width='stretch',hide_index=True)
    if result.get('finalists'):
        st.markdown('**Finalistas — nova amostra**')
        st.caption('Seleção entre finalistas nesta amostra; confirme em outra semente antes de adotar.')
        st.dataframe([{'Entra':', '.join(f'{n}× {by_id.get(cid,{}).get("name",cid)}' for cid,n in v['added'].items()),
                       'Sai':', '.join(f'{n}× {by_id.get(cid,{}).get("name",cid)}' for cid,n in v['removed'].items()),
                       'Vitórias':_rate(v['win_rate']),'Foco atacou':_rate(v['focus']['attack_presence']),
                       'Parcela dos ataques do foco':_rate(v['focus']['attack_share']),
                       'Aprovado no objetivo':v['recommended'],'Ressalvas':' '.join(v['cautions'])} for v in result['finalists']],width='stretch',hide_index=True)
        for j,v in enumerate(result['finalists']):
            st.download_button(f'Baixar finalista {j+1}',json.dumps({'name':f'Finalista {j+1}', 'cards':v['cards'],'energy_types':result['energy_types']},ensure_ascii=False),f'finalista_{i}_{j+1}.json','application/json',key=f'finalista_{i}_{j}')
    if result.get('focus_after'):
        a,b=result['focus_before'],result['focus_after']
        st.markdown('**Participação do foco em partidas completas**')
        st.dataframe([{'Indicador':label,'Original':_rate(a[k]),'Refinado':_rate(b[k])} for k,label in [('presence','Entrou em jogo'),('attack_presence','Atacou ao menos uma vez'),('attack_share','Parcela dos ataques')]],width='stretch',hide_index=True)
    if result['recommended']:
        st.success('A troca passou pelos filtros nesta amostra. Isso não garante ganho em outras partidas.')
    else:
        st.warning('Alternativa experimental. Eu manteria a lista original: '+' '.join(result['cautions']))
    payload={'name':f'{current["name"]} · Refinado', 'cards':result['cards'],
             'energy_types':result['energy_types']}
    st.download_button('Baixar diagnóstico do refinamento (JSON)',json.dumps(result,ensure_ascii=False),
                       f'diagnostico_refinado_{i}.json','application/json',key=f'deck_lab_export_refinement_{i}')
    st.download_button('Baixar deck refinado',json.dumps(payload,ensure_ascii=False),
                       f'deck_refinado_{i}.json','application/json',key=f'deck_lab_download_refined_{i}')
    if st.button('Aplicar refinado ao rascunho',key=f'deck_lab_apply_refined_{i}',disabled=not result['recommended']):
        proposed=dict(result['cards'])
        if (sum(proposed.values())==20 and result['energy_types']==current['energy_types']
                and all(proposed.get(cid,0)>=qty for cid,qty in draft.items())):
            st.session_state['_deck_lab_next_focus']=result['focus']
            st.session_state[DRAFT]=proposed
            st.rerun()
        st.error('A versão refinada não preserva o rascunho e a Zona de Energia.')


def render_montador(*, core, by_id, energies, get_gameplay, active_payload, load_payload,
                    go_to, presets, get_preset):
    st.subheader('Montador de deck')
    pilot_status = st.empty()
    editor = st.container()
    actions = st.container()
    results = st.container()
    memory_panel = st.expander('Memória do Montador', expanded=False)
    advanced = st.expander('Opções avançadas', expanded=False)
    with advanced:
        settings = st.container()
        tools = st.container()
    with tools:
        from deck_pilot import from_memory,describe,planner_from_adaptive
        from action_lab import historical_models,read_memory
        from training_memory import read_json
        from self_play import entry
        from hashlib import sha256
        # Import directly here or reuse the session memory from the training tab.
        with st.expander('Configurar IA',expanded=False):
            from champion_runtime import (activate as activate_champion,
                available as champion_available, server_entry, uses_champion,
                NAME as CHAMPION_NAME, ID as CHAMPION_ID)
            try:
                champion = server_entry()
            except ValueError as exc:
                champion = None
                st.warning(str(exc))
            if champion is None:
                if (st.session_state.get('champion_session') == CHAMPION_ID
                        and champion_available()):
                    from champion_runtime import MARKER
                    champion = dict(MARKER)
                else:
                    private_upload = st.file_uploader('Ativar IA v0.10.2 (pacote privado)',
                        type=['zip'],key='montador_champion_bundle')
                    st.caption('Use apenas uma instalação de confiança. O pacote não será publicado nem incluído nos relatórios.')
                    if st.button('Ativar IA validada',disabled=private_upload is None,
                                 key='montador_champion_activate'):
                        try:
                            with st.spinner('Verificando pacote e preparando a IA…'):
                                champion = activate_champion(private_upload.getvalue())
                            st.session_state['champion_session'] = CHAMPION_ID
                        except (ValueError,OSError,ImportError,KeyError,TypeError) as exc:
                            st.warning(f'Pacote não ativado: {type(exc).__name__}.')
            if champion:
                st.success('v0.10.2 disponível como padrão. A Estratégica original continua selecionável.')
            else:
                st.info('Modo de contingência: IA original disponível. Ative o pacote privado para usar a campeã.')
            f=st.file_uploader('Importar memória de IA para o Montador',type=['json','gz'],key='montador_memory_file')
            if st.button('Carregar e preparar pilotagem',disabled=f is None,key='montador_memory_load'):
                try:st.session_state['action_memory']=read_memory(read_json(f.getvalue()))
                except Exception as exc:st.error(f'Memória inválida: {exc}')
            memory=st.session_state.get('action_memory');policies={'Estratégica original':None}
            if memory:
                labels=memory.get('action_labels',[])
                fingerprint=sha256(json.dumps([labels,memory['profile']],sort_keys=True,separators=(',',':')).encode()).hexdigest()
                cached=st.session_state.get('montador_adaptive_policy')
                if not cached or cached[0]!=fingerprint:
                    with st.spinner('Ajustando a pilotagem uma vez com a memória importada…'):
                        cached=(fingerprint,from_memory(memory));st.session_state['montador_adaptive_policy']=cached
                policies={'Adaptativa · memória importada':cached[1],**policies,'Campeã calibrada':entry('Campeã calibrada',memory['profile']),'Planejadora · memória importada':planner_from_adaptive(cached[1])}
                for i,h in enumerate(historical_models(memory,limit=8)):
                    title=f'Histórica {i+1} · {sum(x.get("pairs",x["n"]) for x in h["model"]["heads"].values())} exemplos'
                    policies[title]=entry(title,h['profile'],h['model'])
                st.caption(f'{len(labels):,} rótulos disponíveis. A adaptativa é experimental: no ensaio sintético perdeu para a calibrada. Compare políticas antes de confiar no ranking.')
            else:st.caption('Sem memória de treino carregada. A Estratégica original e artefatos congelados continuam disponíveis.')
            from pilot_artifacts import load_pilot_artifact
            artifact=st.file_uploader('Importar aprendizado congelado v0.10.0 (abertura, desenvolvimento, coordenação, sequências ou arquétipos)',type=['json'],key='montador_frozen_artifact')
            experimental=st.checkbox('Mostrar variantes experimentais do artefato',value=False,key='montador_experimental_artifact')
            if artifact is not None:
                payload=artifact.getvalue();artifact_key=sha256(payload).hexdigest()
                stored=st.session_state.get('montador_artifact_policy')
                if not stored or stored[0]!=artifact_key:
                    try:
                        stored=(artifact_key,load_pilot_artifact(payload),None)
                    except (ValueError,TypeError,KeyError,AttributeError,OverflowError) as exc:
                        stored=(artifact_key,None,str(exc))
                    st.session_state['montador_artifact_policy']=stored
                if stored[1] is None:st.warning('Artefato não preparado: '+stored[2])
                else:
                    policies.update(stored[1]['standard'])
                    if experimental:policies.update(stored[1]['experimental'])
                    st.success('Pilotagens congeladas disponíveis para busca, evolução e confirmação. Sem reajuste da memória.')
                    if not stored[1]['development_enabled']:st.caption('Módulo de desenvolvimento não calibrado; permanece desligado.')
            if champion:
                policies={CHAMPION_NAME:champion,**policies}
            policy_key=sha256(json.dumps([(k,describe(v)['id']) for k,v in policies.items()]).encode()).hexdigest()[:12]
            choice=st.selectbox('IA congelada para as partidas completas dos candidatos e adversários',list(policies),key='montador_pilot_'+policy_key)
            from deck_pilot import versus
            separate=st.checkbox('Fixar outra pilotagem para os adversários',key='montador_asymmetric')
            rival_choice=st.selectbox('Pilotagem dos adversários',list(policies),index=list(policies).index('Estratégica original'),key='montador_rival_policy_'+policy_key) if separate else choice
            pilot_entry=versus(policies[choice],policies[rival_choice]) if separate else policies[choice]
            pilot_meta=describe(pilot_entry)
            pilot_status.caption('Pilotagem ativa · '+pilot_meta['name']
                + (' (contingência: pacote v0.10.2 não ativado)' if not champion and choice=='Estratégica original' else ''))
            if uses_champion(pilot_entry):
                st.caption('A pilotagem privada roda neste processo, sem enviar pesos a workers.')
            if pilot_meta.get('heads'):st.json(pilot_meta['heads'],expanded=False)
            st.caption('Planejadora experimental: busca limitada de energia, descontos, recuo e cura; usa a Adaptativa como referência. Não é busca exaustiva nem promoção automática.')
            st.caption('Políticas congeladas para cada lado, iguais entre listas comparadas. Aberturas rápidas ainda usam heurísticas; nenhuma promoção automática.')
        from deck_memory import empty as empty_deck_memory,read as read_deck_memory,merge as merge_deck_memory,from_diagnostic,digest as deck_digest,finalists as archived_finalists
        st.session_state.setdefault('builder_memory',empty_deck_memory())
    with memory_panel:
        st.caption('A evolução usa o histórico desta sessão. Para continuar em outro dia, salve o arquivo e importe ao voltar.')
        uploads=st.file_uploader('Importar memória do Montador ou diagnósticos anteriores',type=['json'],accept_multiple_files=True,key='builder_memory_upload')
        if st.button('Incorporar experiências',disabled=not uploads,key='builder_memory_load'):
            try:
                combined=st.session_state['builder_memory']
                for upload in uploads:combined=merge_deck_memory(combined,read_deck_memory(upload.getvalue())['records'])
                st.session_state['builder_memory']=combined
                st.session_state.pop('deck_lab_search_cache',None);st.session_state.pop('deck_lab_search_paused',None)
                st.success('Experiências incorporadas sem duplicar registros iguais.')
            except (ValueError,TypeError,KeyError,AttributeError) as exc:st.error(f'Memória não incorporada: {exc}')
        builder_memory=st.session_state['builder_memory']
        memory_status = st.empty()
        memory_download = st.empty()
    st.session_state.setdefault(DRAFT, dict(active_payload['cards']))
    st.session_state.setdefault('deck_lab_name', active_payload['name'] or 'Meu rascunho')
    st.session_state.setdefault('deck_lab_energy', list(active_payload['energy_types']))
    def clear_draft():
        st.session_state[DRAFT] = {}
        st.session_state['deck_lab_focus'] = []
    def copy_current():
        st.session_state[DRAFT] = dict(active_payload['cards'])
        st.session_state['deck_lab_name'] = active_payload['name'] or 'Meu rascunho'
        st.session_state['deck_lab_energy'] = list(active_payload['energy_types'])
        st.session_state['deck_lab_focus'] = []
    draft = st.session_state[DRAFT]
    if '_deck_lab_next_energy' in st.session_state:
        st.session_state['deck_lab_energy']=st.session_state.pop('_deck_lab_next_energy')
    n_cards = sum(draft.values())
    with editor:
        st.progress(min(1.0, n_cards/20), text=f'{n_cards} de 20 cartas')
        if n_cards < 20:
            term = _norm(st.text_input('Buscar carta', placeholder='Ex. Glaceon ex ou C2', key='deck_lab_search')).strip()
            if term:
                matches = [c for c in core if term in _norm(c['name']) or term in _norm(c['id'])]
                matches.sort(key=lambda c:(not _norm(c['name']).startswith(term), _norm(c['name']),c['id']))
                if matches:
                    limit = len(matches) if term in ('c2', 'c2-') else 80
                    options = [c['id'] for c in matches[:limit]]
                    if len(matches)>limit:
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
        energy = st.multiselect('Energia do deck', energies, format_func=LABELS.__getitem__, max_selections=3,
                                key='deck_lab_energy')
        if draft:
            if len(draft) <= 3:
                st.caption(' · '.join(f"{n}× {by_id.get(cid, {}).get('name', cid)}" for cid, n in draft.items()))
            with st.expander('Ver ou remover cartas'):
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
    with settings:
        with st.expander('Editar rascunho'):
            name = st.text_input('Nome do rascunho', key='deck_lab_name', max_chars=100)
            starter, reset = st.columns(2)
            starter.button('Copiar Meu deck', on_click=copy_current, width='stretch', key='deck_lab_copy')
            reset.button('Limpar cartas do rascunho', on_click=clear_draft,
                         width='stretch', key='deck_lab_reset')
        with st.expander('Estratégia e simulação'):
            sample_col, seed_col = st.columns(2)
            with sample_col:
                trials=st.select_slider('Situações de abertura', options=[64,128,256,512,1024], value=256,
                                        key='deck_lab_trials')
            with seed_col:
                seed=int(st.number_input('Semente das situações', min_value=0, max_value=2_000_000_000,
                                         step=1, value=20261204,key='deck_lab_seed'))
            battle_games=st.select_slider('Partidas por adversário na validação do refinamento',options=[64,128,256,512],value=128,key='deck_lab_refinement_games')
            pokemon = [cid for cid in draft if by_id.get(cid,{}).get('type') == 'Pokémon']
            if '_deck_lab_next_focus' in st.session_state:
                st.session_state['deck_lab_focus'] = st.session_state.pop('_deck_lab_next_focus')
            prior_focus = st.session_state.get('deck_lab_focus') or []
            valid_prior = [cid for cid in prior_focus if cid in pokemon]
            if prior_focus != valid_prior:
                st.session_state['deck_lab_focus'] = valid_prior
            selected_focus = st.multiselect('Pokémon em foco (opcional)', pokemon,
                format_func=lambda cid:f'{by_id[cid]["name"]} · {cid.upper()}', key='deck_lab_focus')
            effective_focus = tuple(selected_focus) if selected_focus else None
            automatic = tuple(cid for cid in pokemon if by_id[cid].get('stage') not in ('Basic',None,''))
            if not automatic:
                automatic = tuple(pokemon) if n_cards < 20 or len({by_id[cid]['name'] for cid in pokemon})==1 else ()
            analysis_focus = effective_focus if effective_focus is not None else automatic
            objective=st.selectbox('Objetivo estratégico',list(OBJECTIVES),format_func=OBJECTIVES.__getitem__,key='deck_lab_objective')
            allow_indirect=st.checkbox('Permitir foco sem ataque pagável diretamente (energização indireta experimental)',value=False,key='deck_lab_indirect')
            if objective=='support': st.caption('Presença é um indicador de suporte; o benefício específico da habilidade ainda não é medido.')
            st.caption('O foco é medido separadamente de outros Pokémon. Sem seleção, o Montador prioriza as evoluções do rascunho ao sugerir.')
            screen_rivals = [k for k in SCREEN_RIVALS if k in presets]
            # Keep the previous seed-to-rival assignments for general comparisons.
            screen_rivals.sort(key=lambda k: k != 'hoopa_mega_absol')
            mode = st.radio('Tipo de sugestão',('Planos distintos','Variações e trocas'),
                            key='deck_lab_plan_mode', horizontal=True)
            eligible = [k for k,p in presets.items() if p.get('release_stage')!='catalog_only'
                        and not p.get('simulation_blocked_reason')]
            from action_execution import resources
            from deck_search import SearchPaused
            search_mode=st.radio('Velocidade da busca dos planos',('Rápido','Equilibrado','Completo'),horizontal=True,key='deck_lab_search_mode',disabled=mode!='Planos distintos')
            cap=min(2,resources()['worker_cap'])
            workers=1 if uses_champion(pilot_entry) else st.selectbox('Processos para triagem dos planos',list(range(1,cap+1)),index=cap-1,key='deck_lab_search_workers',disabled=mode!='Planos distintos')
            stage_seconds=st.selectbox('Duração aproximada por etapa',[90,180,0],format_func=lambda n:f'{n} segundos' if n else 'Contínuo',key='deck_lab_search_seconds',disabled=mode!='Planos distintos')
            st.caption('O modo Rápido compara até 2 finalistas por plano. O Equilibrado compara até 3. O Completo testa toda a seleção inicial.')
    from deck_plans import BUILD_PROFILES
    style, priority = 'Competitivo', None
    if mode == 'Planos distintos' and n_cards < 20:
        with actions:
            style = st.radio('Perfil do deck', BUILD_PROFILES, horizontal=True, key='builder_style')
            if style == 'Contra-meta':
                priority = st.selectbox('Qual deck você quer enfrentar?', eligible,
                    index=eligible.index('hoopa_mega_absol') if 'hoopa_mega_absol' in eligible else 0,
                    format_func=lambda k:presets[k]['name'], key='builder_target')
                screen_rivals = [priority] if priority else []
                st.caption('A busca testa as listas somente contra esse adversário.')
            elif style == 'Alternativo':
                st.caption('Testa outros parceiros até 10 pontos percentuais abaixo do líder de cada plano.')
            else:
                st.caption('Ordena as sugestões pelas vitórias contra três adversários.')
    current={'name':name or 'Meu rascunho','cards':dict(draft),'energy_types':list(energy)}
    spec=(current,int(trials),seed,effective_focus,mode,priority,objective,allow_indirect,battle_games,pilot_meta["id"],search_mode,'profiles-v1',style)
    from deck_checkpoint import export_checkpoint,restore_checkpoint
    with tools:
        with st.expander('Checkpoint portátil da busca',expanded=False):
            resume_file=st.file_uploader('Restaurar checkpoint do Montador',type=['json'],key='builder_checkpoint_upload')
            resume_search=st.button('Importar checkpoint e continuar',disabled=resume_file is None or mode!='Planos distintos' or not(draft and energy and n_cards<20),key='builder_checkpoint_restore')
            st.caption('Use somente seus próprios checkpoints. Importe primeiro as mesmas memórias e mantenha as configurações originais. O checksum não autentica os resultados.')
    with actions:
        paused = st.session_state.get('deck_lab_search_paused') == spec
        do_options = False
        if n_cards < 20:
            missing = not draft or (not pokemon and mode == 'Planos distintos')
            if missing:
                st.caption('Adicione um Pokémon para começar.')
            elif not energy:
                st.caption('Escolha a energia do deck para continuar.')
            do_options = st.button(
                'Continuar busca' if paused and mode == 'Planos distintos' else 'Completar deck',
                key='deck_lab_suggest', type='primary', width='stretch',
                disabled=missing or not energy or (style == 'Contra-meta' and not priority))
        elif not energy:
            st.caption('Escolha a energia do deck para continuar.')
        do_options = do_options or resume_search
        if draft:
            with st.expander('Outras ações' if n_cards < 20 else 'Salvar e analisar', expanded=n_cards == 20):
                if st.button('Enviar para Meu deck', key='deck_lab_send', disabled=not (draft and energy)):
                    try:
                        load_payload(current)
                        st.session_state['_next_lab_route']='Meu deck'
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))

                do_report = st.button('Analisar deck', key='deck_lab_diagnose', disabled=not energy)
        else:
            do_report = False
    with results:
        if do_report or do_options:
            try:
                with st.spinner('Analisando a linha principal e testando as sugestões…'):
                    gameplay=get_gameplay()
                    get=_compiler(*_indexes(core,gameplay))
                    review=energy_review([get(cid)[0] for cid in analysis_focus],energy)
                    st.session_state['deck_lab_energy_review']=(spec,review)
                    if do_report:
                        report=composition_report(draft,energy,core,gameplay,trials=int(trials),seed=seed,focus_ids=analysis_focus)
                        st.session_state['deck_lab_report']=(spec,report)
                    if do_options:
                        if not do_report:
                            st.session_state['deck_lab_report']=(spec,composition_report(
                                draft,energy,core,gameplay,trials=int(trials),seed=seed,focus_ids=analysis_focus))
                        if mode=='Planos distintos':
                            picked=tuple(dict.fromkeys(([priority] if priority else [])+screen_rivals))[:3]
                            search_spec=(spec,deck_digest([core,gameplay,[get_preset(slug) for slug in picked]]))
                            cache=st.session_state.get('deck_lab_search_cache')
                            if resume_search:
                                restored=restore_checkpoint(resume_file.getvalue(),'plans',search_spec)
                                cache=(search_spec,restored);st.session_state['deck_lab_search_cache']=cache
                                st.session_state['deck_lab_options']=(spec,[])
                            if not cache or cache[0]!=search_spec:
                                cache=(search_spec,{})
                                st.session_state['deck_lab_search_cache']=cache
                                st.session_state['deck_lab_options']=(spec,[])
                            bar=st.progress(0,text='Preparando planos…');detail=st.empty()
                            def progress(phase,done,total,games,reused):
                                bar.progress(done/max(1,total),text=phase)
                                detail.caption(f'{done}/{total} listas nesta etapa · {games:,} partidas concluídas nesta execução · {reused} triagens recuperadas')
                            def publish(partial):
                                st.session_state['deck_lab_options']=(spec,partial)
                            options=role_plan_options(draft,energy,core,gameplay,
                                screen_opponents=tuple(get_preset(slug) for slug in picked),
                                priority=presets[priority]['name'] if priority else None,
                                trials=int(trials),seed=seed,focus_ids=effective_focus,objective=objective,allow_indirect=allow_indirect,pilot_entry=pilot_entry,
                                search_mode=search_mode,workers=workers,search_state=cache[1],progress=progress,publish=publish,seconds=stage_seconds or None,discover=True,style=style)
                            rows=[r for option in options for r in from_diagnostic(option)]
                            st.session_state['builder_memory']=merge_deck_memory(builder_memory,rows)
                            bar.progress(1.,text='Busca concluída · experiências incorporadas')
                            st.session_state.pop('deck_lab_search_paused',None)
                        else:
                            options=completion_options(draft,energy,core,gameplay,
                                candidate_decks=(),
                                screen_opponents=tuple(get_preset(slug) for slug in screen_rivals),
                                trials=int(trials),seed=seed,limit=3,focus_ids=effective_focus,objective=objective,allow_indirect=allow_indirect,pilot_entry=pilot_entry)
                        st.session_state['deck_lab_options']=(spec,options)
                        st.session_state['deck_lab_refinements']={}
                        st.session_state['deck_lab_refinement_history']={}
            except SearchPaused:
                st.session_state['deck_lab_search_paused']=spec
                st.info('Busca pausada. Toque em Continuar busca para retomar.')
            except (requests.RequestException, ValueError, TypeError, KeyError, RuleError, UnsupportedEffect) as exc:
                st.error(f'Não foi possível analisar: {exc}')
        if st.session_state.get('deck_lab_search_paused')==spec:
            cached=st.session_state.get('deck_lab_search_cache')
            if cached and cached[0][0]==spec:
                st.download_button('Baixar checkpoint parcial do Montador',export_checkpoint('plans',cached[0],cached[1]),'checkpoint_montador_v09241.json','application/json',key='builder_checkpoint_download',on_click='ignore')
        energy_state=st.session_state.get('deck_lab_energy_review')
        if energy_state and energy_state[0]==spec:
            review=energy_state[1]
            if review['blocked']:
                st.warning('Sem ataque pagável diretamente pela Zona: '+', '.join(review['blocked'])+'. Pode depender de efeitos de energização indireta.')
                if review['suggested']:
                    st.caption('Zona sugerida por cobertura de custos, ainda não testada: '+', '.join(LABELS[e] for e in review['suggested']))
                    if st.button('Usar Zona sugerida',key='deck_lab_fix_energy'):
                        st.session_state['_deck_lab_next_energy']=review['suggested']; st.rerun()
        report_state=st.session_state.get('deck_lab_report')
        options_state=st.session_state.get('deck_lab_options')
        if report_state and report_state[0]==spec:
            with st.expander('Análise do rascunho', expanded=do_report):
                _show_report(report_state[1])
        if options_state and options_state[0]==spec:
            if not options_state[1] and st.session_state.get('deck_lab_search_paused')!=spec:
                st.warning('Nenhuma opção compatível preservou todas as escolhas. '
                           'Revise cartas bloqueadas, Pokémon Básicos e tipos de Energia.')
            if mode=='Planos distintos' and options_state[1] and st.session_state.get('deck_lab_search_paused')!=spec:
                if options_state[1][0].get('screen'):
                    if style == 'Alternativo':
                        if any(o.get('alternative_partner') for o in options_state[1]):
                            st.caption('Outro parceiro indica uma troca de Pokémon e pelo menos três cartas em relação ao líder do plano.')
                        else:
                            st.caption('Nenhum parceiro diferente passou pelo limite de 10 pontos. Exibindo os líderes de cada plano.')
                    elif style == 'Contra-meta':
                        st.caption('Resultados contra ' + presets[priority]['name'] + '.')
                    else:
                        st.caption('A primeira opção teve mais vitórias entre as sugestões.')
                if len(options_state[1]) < 3:
                    st.caption('A busca não encontrou três planos distintos que passassem nos testes.')
            for i, option in enumerate(options_state[1],1):
                with st.expander(option['name'], expanded=False):
                    st.write(option['rationale'])
                    st.dataframe([{'Adicionar':by_id.get(cid,{}).get('name',cid),'ID':cid.upper(),'Cópias':q}
                                  for cid,q in option['added'].items()], width='stretch',hide_index=True)
                    screen = option.get('screen')
                    if not objective_eligible(objective,screen,option['diagnosis'].get('focus_ids',())):
                        st.warning('Alternativa exploratória: não demonstrou atender ao objetivo estratégico selecionado nesta triagem.')
                    if screen:
                        st.caption(f"Teste inicial · {screen['wins']} vitórias em {screen['games']} partidas")
                    if mode == 'Planos distintos' and screen:
                        key = f'quick_evolution_{i}'
                        identity = ('memory-v3', spec, i, tuple(tuple(sorted(o['cards'].items())) for o in options_state[1]))
                        if st.button('Evoluir esta opção', key=key+'_start',
                                     help='Testa Pokémon e Treinadores em até 3.000 partidas. Mantém suas cartas e as energias escolhidas.'):
                            from deck_evolution import optimize_deck
                            rivals = list(dict.fromkeys(([priority] if priority else []) + screen_rivals))[:3]
                            bar = st.progress(0, text='Preparando as trocas…')
                            def update(done, total, generation, phase):
                                label = {'search':f'Geração {generation}', 'intermediate':'Seleção', 'validation':'Validação'}[phase]
                                bar.progress(min(1., done/total), text=f'{label} · {done} de até {total} partidas')
                            st.session_state.pop(key, None)
                            st.session_state.pop(key+'_confirmation', None)
                            try:
                                from deck_memory import next_evolution_seed
                                history = st.session_state['builder_memory']
                                fresh_seed = next_evolution_seed(history, seed)
                                report = optimize_deck(
                                    [option] + [o for o in options_state[1] if o is not option],
                                    draft, core, get_gameplay(),
                                    opponents=[get_preset(x) for x in rivals],
                                    priority=presets[priority]['name'] if priority else None,
                                    objective=objective, budget=3000, seed=fresh_seed,
                                    progress=update, allow_indirect=allow_indirect,
                                    pilot_entry=pilot_entry, evolve_team=True, package_search=True, memory=history)
                                try:
                                    st.session_state['builder_memory'] = merge_deck_memory(history, report['records'])
                                except ValueError as exc:
                                    st.warning(f'Teste concluído, mas a memória não foi atualizada. {exc}')
                                original, *others = report['finalists']
                                best = max(others, key=lambda x: (x['approved'], x['eligible'], x['delta']), default=None)
                                if report['recommended']:
                                    best = next(x for x in others if x['cards'] == report['preferred_cards'])
                                from loss_guidance import describe as describe_loss
                                explanation = describe_loss(report['loss_signal'], report['targeted_trainers'],
                                                            original['screen'], best['screen'] if best else None)
                                st.session_state[key] = (identity, len(report['history']), report['candidates'],
                                                         report['completed_games'], original['screen']['wins'], best, report['team_variants'], explanation, report['historical_seeds'], fresh_seed, len(report['packages']))
                            except ValueError as exc:
                                st.warning(f'Não foi possível comparar as trocas. {exc}')
                            finally:
                                bar.empty()
                        saved = st.session_state.get(key)
                        if saved and saved[0] == identity:
                            _, rounds, count, games, wins, best, variants, explanation, retested, tested_seed, packages = saved
                            st.caption(f'{rounds} gerações · {count} listas · {games} partidas')
                            st.caption(f'Listas com mudanças nos Pokémon sugeridos · {variants}')
                            if packages:
                                st.caption(f'Combinações de duas trocas testadas · {packages}')
                            if retested:
                                st.caption(f'Listas do histórico testadas de novo · {retested}. O placar usa só as partidas novas.')
                            with st.expander('O que aconteceu nas derrotas?'):
                                st.write(explanation)
                            if best:
                                def describe_changes(changes):
                                    return ', '.join(f'{n}× {by_id.get(cid, {}).get("name", cid)}' for cid, n in changes.items())
                                st.write('Sai · ' + describe_changes(best['removed']))
                                st.write('Entra · ' + describe_changes(best['added']))
                                st.caption(f"Validação separada · {wins} vitórias na original e {best['screen']['wins']} na variação, em {best['screen']['games']} partidas por lista.")
                                confirm_key = key+'_confirmation'
                                if (best['eligible'] and best['delta'] > 0
                                        and st.button('Confirmar com mais partidas', key=key+'_confirm',
                                                      disabled=bool(st.session_state.get(confirm_key, (None, None))[:2] == (identity, tested_seed)),
                                                      help='1.000 partidas por rival para cada lista, sem novas trocas.')):
                                    from deck_evolution import confirm_evolution
                                    from deck_memory import next_evolution_seed
                                    history = st.session_state['builder_memory']
                                    confirmation_seed = next_evolution_seed(history, tested_seed+110_000)+80_000_000
                                    rivals = list(dict.fromkeys(([priority] if priority else []) + screen_rivals))[:3]
                                    bar = st.progress(0., text='Comparando em novas sementes…')
                                    try:
                                        confirmation = confirm_evolution(
                                            option, best['cards'], draft, core, get_gameplay(),
                                            opponents=[get_preset(x) for x in rivals],
                                            objective=objective, seed=confirmation_seed,
                                            priority=presets[priority]['name'] if priority else None,
                                            pilot_entry=pilot_entry,
                                            progress=lambda done, total: bar.progress(done/total))
                                        st.session_state[confirm_key] = (saved[0], tested_seed, confirmation)
                                        st.session_state['builder_memory'] = merge_deck_memory(history, confirmation['records'])
                                    except ValueError as exc:
                                        st.warning(f'Confirmação: {exc}')
                                    finally:
                                        bar.empty()
                                checked = st.session_state.get(confirm_key)
                                confirmed = checked[2] if checked and checked[:2] == (identity, tested_seed) else None
                                approved = best['approved'] if confirmed is None else confirmed['approved']
                                if confirmed:
                                    effect = confirmed['comparison']
                                    st.caption(f"Novo teste · {confirmed['original']['wins']} vs {confirmed['candidate']['wins']} vitórias em {effect['games']} partidas por lista.")
                                    st.caption(f"Variação: {100*effect['delta']:+.1f} p.p. · Intervalo aproximado: {100*effect['lower']:+.1f} a {100*effect['upper']:+.1f} p.p.")
                                if approved:
                                    st.success('Ganho confirmado nos confrontos testados.')
                                    if st.button('Usar versão evoluída', key=key+'_apply'):
                                        st.session_state['_deck_lab_next_focus'] = option['diagnosis']['focus_ids']
                                        st.session_state[DRAFT] = dict(best['cards'])
                                        st.rerun()
                                else:
                                    st.info('Sem ganho confirmado. A opção original foi mantida.')
                            else:
                                st.caption('Nenhuma troca válida chegou à validação.')
                    if st.button('Usar esta opção',key=f'deck_lab_apply_{i}'):
                        proposed=dict(option['cards'])
                        if sum(proposed.values())==20 and all(proposed.get(cid,0)>=qty for cid,qty in draft.items()):
                            st.session_state['_deck_lab_next_focus'] = option['diagnosis']['focus_ids']
                            st.session_state[DRAFT]=proposed
                            st.rerun()
                        st.error('Esta opção não preserva todas as cartas ou não soma 20.')
                    with st.expander('Detalhes e ajustes'):
                        search=option.get('search')
                        if search:
                            st.caption(f"Busca {search['mode']} · {search['shortlisted']} listas triadas · {search['joint_packages']} pacotes de duas trocas · {search['workers']} processo(s).")
                            if search['errors']:st.warning('Alguns testes não concluíram; resultados ausentes não contam como derrotas.')
                            if search['mode']!='Completo':st.caption('Resultado mostrado: finalistas em sementes novas. A triagem curta pode eliminar listas boas; confirme com séries maiores.')
                        e=option.get('plan_evidence')
                        if e:
                            key=option['plan_key']
                            label2,label3,m2,m3={
                                'consistency':('Foco em jogo até o turno 2','Foco em jogo até o turno 3','in_play2','in_play3'),
                                'tempo':('Atacante secundário causou dano até o turno 2','Atacante secundário causou dano até o turno 3','damage2','damage3'),
                                'energy':('Acelerador anexou Energia ao foco ou à linha até o turno 2',
                                          'Acelerador anexou Energia ao foco ou à linha até o turno 3','extra2','extra3'),
                            }[key]
                            c2,c3=st.columns(2)
                            c2.metric(label2,_rate(e[m2]))
                            c3.metric(label3,_rate(e[m3]))
                            st.caption(f'{e["valid"]} aberturas sem pressão, em turnos próprios. Os resultados contra rivais vêm das partidas completas.')
                        for role in option.get('roles',()):
                            st.write('• '+role)
                        if screen:
                            fs=focus_summary(screen)
                            if fs['games']: st.caption(f'Foco atacou em {_rate(fs["attack_presence"])} das partidas; {_rate(fs["attack_share"])} dos ataques registrados.')
                            st.metric('Vitórias na triagem', f'{screen["wins"]}/{screen["games"]}')
                            st.dataframe([{'Rival':row['name'],'Vitórias':row['wins'],'Derrotas':row['losses'],
                                          'Empates':row['draws'],
                                          'Vitórias começando':f'{row["first_wins"]}/{row["played"]//2}',
                                          'Vitórias em segundo':f'{row["second_wins"]}/{row["played"]//2}'}
                                          for row in screen['rivals']],
                                         width='stretch', hide_index=True)
                        else:
                            st.caption('Sem resultado comparável na triagem por adversários.')
                        swaps = option.get('swaps')
                        if swaps:
                            st.markdown('**Trocas testadas nas mesmas partidas**')
                            rows = []
                            for row in swaps['rows']:
                                result = row['screen']
                                label = ' + '.join(row['changes']) or 'Lista base'
                                wins = f'{result["wins"]}/{result["games"]}' if result else 'Não concluído'
                                rows.append({'Versão':label,'Vitórias':wins,
                                             **({r['name']:f'{r["wins"]}/{r["played"]}' for r in result['rivals']} if result else {})})
                            st.dataframe(rows, width='stretch', hide_index=True)
                            st.caption(('A lista exibida incorporou a melhor troca nesta triagem. ' if swaps['changed']
                                        else 'A lista exibida manteve a base. ') +
                                       f'O filtro exige pelo menos {swaps["margin"]} vitórias a mais nesta amostra para trocar. '
                                       'Não é prova de superioridade; confira com outra semente.')
                        if screen:
                            _show_match_diagnostics(screen['rivals'])
                            st.download_button('Baixar diagnóstico da sugestão (JSON)',json.dumps(option,ensure_ascii=False),
                                f'diagnostico_opcao_{i}.json','application/json',key=f'deck_lab_export_diagnosis_{i}')
                        _show_report(option['diagnosis'])
                        if option.get('plan_key'):
                            payload = {'name':f'{current["name"]} · {option["name"]}',
                                       'cards':option['cards'],'energy_types':option['energy_types']}
                            st.download_button('Baixar deck desta opção',json.dumps(payload,ensure_ascii=False),
                                f'deck_{option["plan_key"]}.json','application/json',key=f'deck_lab_export_option_{i}')
                        if st.button('Comparar Zonas de Energia (mesmas cartas)',key=f'deck_lab_zones_{i}'):
                            try:
                                picked=tuple(dict.fromkeys(([priority] if priority else [])+screen_rivals))[:3]
                                with st.spinner('Comparando tipos de Energia em partidas completas…'):
                                    zones=compare_energy_zones(option,core,get_gameplay(),opponents=tuple(get_preset(slug) for slug in picked),games=battle_games,seed=seed+8_000_000,pilot_entry=pilot_entry)
                                    st.session_state[f'deck_lab_zones_result_{i}']=(spec,zones)
                            except (requests.RequestException,ValueError,TypeError,KeyError,RuleError,UnsupportedEffect) as exc:
                                st.error(f'Não foi possível comparar Zonas: {exc}')
                        zone_result=st.session_state.get(f'deck_lab_zones_result_{i}')
                        if zone_result and zone_result[0]==spec:
                            zdata=zone_result[1]
                            st.caption('Comparação exploratória: mesmas cartas e sementes; até quatro Zonas. Não altera a lista automaticamente.')
                            if len(zdata['rows'])==1:
                                st.info('Apenas a Zona atual foi testada: nenhuma alternativa de cobertura direta ampliava os custos de ataque destas cartas. Adicionar um tipo sem uso não é uma melhoria presumida.')
                            st.dataframe([{'Zona':', '.join(LABELS[e] for e in row['energy_types']), 'Vitórias':_rate((row['screen'] or {}).get('rate')), 'Foco atacou':_rate(row['focus']['attack_presence']), 'Partidas':(row['screen'] or {}).get('games',0)} for row in zdata['rows']],width='stretch',hide_index=True)
                            st.download_button('Baixar comparação de Zonas (JSON)',json.dumps(zdata,ensure_ascii=False),f'zonas_{i}.json','application/json',key=f'deck_lab_zones_export_{i}')
                        if st.button('Gerar novamente com base no diagnóstico',key=f'deck_lab_refine_{i}',
                                     width='stretch'):
                            try:
                                with st.spinner('Testando trocas e comparando com a sugestão original…'):
                                    picked=tuple(dict.fromkeys(([priority] if priority and mode=='Planos distintos'
                                                                else [])+screen_rivals))[:3]
                                    rival_name=presets[priority]['name'] if priority and mode=='Planos distintos' else None
                                    history=st.session_state.get('deck_lab_refinement_history',{})
                                    history_key=(repr(spec),i)
                                    previous=history.get(history_key,[])
                                    refined=refine_option(option,draft,core,get_gameplay(),
                                        opponents=tuple(get_preset(slug) for slug in picked),
                                        priority=rival_name,seed=seed,trials=int(trials),battle_games=battle_games,objective=objective,allow_indirect=allow_indirect,pilot_entry=pilot_entry,
                                        excluded=tuple(x['cards'] for x in options_state[1] if x is not option)+tuple(previous))
                                    if refined.get('cards'):
                                        history[history_key]=previous+[refined['cards']]
                                        st.session_state['deck_lab_refinement_history']=history
                                state=st.session_state.get('deck_lab_refinements',{})
                                st.session_state['deck_lab_refinements']={**state,i:(spec,refined)}
                            except (requests.RequestException, ValueError, TypeError, KeyError, RuleError, UnsupportedEffect) as exc:
                                st.error(f'Não foi possível refinar esta opção: {exc}')
                        refined_state=st.session_state.get('deck_lab_refinements',{}).get(i)
                        if refined_state and refined_state[0]==spec:
                            refined=refined_state[1]
                            _show_refinement(refined,by_id,i=i,current=current,draft=draft)
                            if refined.get('recommended') and st.button('Refinar novamente a melhor versão',key=f'deck_lab_evolve_{i}'):
                                try:
                                    with st.spinner('Buscando a próxima geração sem mudar suas cartas obrigatórias…'):
                                        gameplay=get_gameplay()
                                        generation=refined.get('generation',1)+1
                                        next_seed=seed+generation*10_000_000
                                        next_option={'cards':refined['cards'],'energy_types':refined['energy_types'],
                                            'screen':refined['screen_after'],'diagnosis':composition_report(refined['cards'],refined['energy_types'],core,gameplay,trials=int(trials),seed=next_seed,focus_ids=refined['focus'])}
                                        picked=tuple(dict.fromkeys(([priority] if priority else [])+screen_rivals))[:3]
                                        step=refine_option(next_option,draft,core,gameplay,opponents=tuple(get_preset(slug) for slug in picked),
                                            priority=presets[priority]['name'] if priority else None,seed=next_seed,trials=int(trials),battle_games=battle_games,objective=objective,allow_indirect=allow_indirect,pilot_entry=pilot_entry,
                                            excluded=tuple(refined.get('lineage',[]))+ (refined['baseline_cards'],))
                                        if step.get('recommended'):
                                            step['generation']=generation
                                            step['lineage']=refined.get('lineage',[])+[refined['baseline_cards']]
                                            st.session_state['deck_lab_refinements'][i]=(spec,step); st.rerun()
                                        else:
                                            st.warning('Nenhuma nova versão aprovada. A melhor versão anterior foi mantida.')
                                            st.session_state[f'deck_lab_failed_step_{i}']=(spec,step,generation)
                                except (requests.RequestException, ValueError, TypeError, KeyError, RuleError, UnsupportedEffect) as exc:
                                    st.error(f'Não foi possível avançar: {exc}')
                            failed_step=st.session_state.get(f'deck_lab_failed_step_{i}')
                            if failed_step and failed_step[0]==spec:
                                st.download_button('Baixar tentativa de nova geração',json.dumps(failed_step[1],ensure_ascii=False),f'geracao_{i}_{failed_step[2]}.json','application/json',key=f'geracao_export_{i}')
            if options_state[1] and st.session_state.get('deck_lab_search_paused') != spec:
                from builder12_ui import render_comparison
                with st.expander('Comparar sugestões com a IA'):
                    render_comparison(st, options_state[1], draft, by_id)
    with tools:
        with st.expander('Finalistas históricos · confirmação com pilotagem comum',expanded=False):
            from deck_confirmation import confirmation,STAGES
            from deck_memory import available_zones
            archive=st.session_state['builder_memory']
            pool=archived_finalists(archive,draft,energy,analysis_focus)
            labels={deck_digest(r['cards']):r for r in pool}
            if not pool:
                zone_text=', '.join(LABELS.get(e,e) for e in energy) or 'nenhuma'
                focus_text=', '.join(by_id.get(cid,{}).get('name',cid) for cid in analysis_focus) or 'nenhum'
                st.warning(f"Nenhuma lista compatível entre {len(archive['records'])} registros. Zona atual: {zone_text}. Foco: {focus_text}.")
                zones=available_zones(archive,draft,analysis_focus)
                if zones:
                    st.caption('Há listas com o mesmo rascunho e foco nas zonas abaixo. Selecione a zona explicitamente para comparar.')
                    for zone,count in zones:
                        zone_name=', '.join(LABELS.get(e,e) for e in zone)
                        if st.button(f'Usar {zone_name} · {count} listas disponíveis',key='builder_history_zone_'+deck_digest(zone)[:12]):
                            st.session_state['_deck_lab_next_energy']=zone
                            st.rerun()
                else:
                    st.caption('Nenhuma zona histórica contém listas que satisfaçam simultaneamente todas as cartas do rascunho e o foco. Confira os IDs e a memória importada.')
            def label_history(k):
                r=labels[k]; names=', '.join(f'{q}× {by_id.get(cid,{}).get("name",cid)}' for cid,q in r['cards'].items() if by_id.get(cid,{}).get('type')=='Pokémon')
                return f"{names or 'Lista'} · {r['plan']} · {r['wins']}/{r['games']} histórico · {k[:6]}"
            st.caption('Escolha listas antigas ou novas. Todas são simuladas com a mesma política, adversários e sementes por etapa. Resultados históricos não contam como vitórias novas.')
            selected=st.multiselect('Listas a confirmar (2–12)',list(labels),format_func=label_history,default=list(labels)[:min(6,len(labels))],max_selections=12,key='builder_confirm_lists_'+deck_digest(sorted(labels))[:12])
            common_choice=st.selectbox('Pilotagem dos candidatos',list(policies),index=list(policies).index(choice),key='builder_confirm_policy_'+policy_key)
            common_rival=st.selectbox('Pilotagem fixa dos rivais',['Igual à dos candidatos']+list(policies),key='builder_confirm_rival')
            common_pilot=policies[common_choice] if common_rival=='Igual à dos candidatos' else versus(policies[common_choice],policies[common_rival])
            max_games=st.select_slider('Maior etapa: partidas por rival',options=list(STAGES),value=128,key='builder_confirm_max')
            confirm_seed=int(st.number_input('Nova semente da confirmação',min_value=0,max_value=2_000_000_000,value=270000041,step=1,key='builder_confirm_seed'))
            all_finalists=[r for r in pool if r['selected'] or r['stage']=='finalistas' or r['stage'].startswith('confirmation_')]
            if all_finalists:
                st.download_button('Exportar todos os finalistas históricos compatíveis',json.dumps([dict(name=f"{r['plan']} · {deck_digest(r['cards'])[:6]}",cards=r['cards'],energy_types=r['energy_types']) for r in all_finalists],ensure_ascii=False),'todos_finalistas_montador.json','application/json',key='builder_all_finalists_download',on_click='ignore')
            if selected:
                st.download_button('Exportar todas as listas selecionadas',json.dumps([dict(name=label_history(k),cards=labels[k]['cards'],energy_types=labels[k]['energy_types']) for k in selected],ensure_ascii=False),'finalistas_montador.json','application/json',key='builder_finalists_download',on_click='ignore')
            confirm_key=deck_digest([selected,draft,list(energy),list(analysis_focus),common_choice,describe(common_pilot)['id'],max_games,confirm_seed,priority,objective])
            confirm_upload=st.file_uploader('Restaurar checkpoint da confirmação',type=['json'],key='builder_confirm_checkpoint_upload')
            restore_confirm=st.button('Importar checkpoint e continuar confirmação',disabled=confirm_upload is None or len(selected)<2,key='builder_confirm_checkpoint_restore')
            start_confirm=st.button('Executar / continuar confirmação comum',disabled=len(selected)<2,key='builder_confirm_run')
            if start_confirm or restore_confirm:
                try:
                    gameplay=get_gameplay();picked=tuple(dict.fromkeys(([priority] if priority else [])+screen_rivals))[:3];opponents=[get_preset(k) for k in picked]
                    full_key=deck_digest([confirm_key,core,gameplay,opponents])
                    cache=st.session_state.get('builder_confirm_cache')
                    if restore_confirm:
                        cache=(full_key,restore_checkpoint(confirm_upload.getvalue(),'confirmation',full_key));st.session_state['builder_confirm_cache']=cache
                    if not cache or cache[0]!=full_key:cache=(full_key,{});st.session_state['builder_confirm_cache']=cache
                    bar=st.progress(0,text='Preparando confirmação…')
                    def confirm_progress(phase,done,total,games,reused):bar.progress(done/max(1,total),text=f'{phase} · {games} partidas novas')
                    report=confirmation([labels[k] for k in selected],draft,energy,analysis_focus,core,gameplay,opponents,seed=confirm_seed,pilot=common_pilot,maximum=max_games,workers=workers,state=cache[1],seconds=stage_seconds or None,progress=confirm_progress,priority=presets[priority]['name'] if priority else None,objective=objective)
                    st.session_state['builder_memory']=merge_deck_memory(st.session_state['builder_memory'],report['records'])
                    st.session_state['builder_confirm_result']=(confirm_key,report);st.session_state.pop('builder_confirm_paused',None);bar.progress(1.,text='Confirmação concluída')
                except SearchPaused:
                    st.info('Etapa pausada. Clique novamente sem alterar a seleção ou parâmetros.')
                    st.session_state['builder_confirm_paused']=confirm_key
                except (ValueError,TypeError,KeyError,RuleError,UnsupportedEffect,requests.RequestException) as exc:st.error(f'Confirmação não concluída: {exc}')
            if st.session_state.get('builder_confirm_paused')==confirm_key:
                cached=st.session_state.get('builder_confirm_cache')
                if cached:st.download_button('Baixar checkpoint parcial da confirmação',export_checkpoint('confirmation',cached[0],cached[1]),'checkpoint_confirmacao_v09241.json','application/json',key='builder_confirm_checkpoint_download',on_click='ignore')
            result=st.session_state.get('builder_confirm_result')
            if result and result[0]==confirm_key:
                report=result[1]
                for stage in report['stages']:
                    st.markdown(f"**{stage['games_per_rival']} partidas por adversário**")
                    st.dataframe([{'Lista':deck_digest(r['cards'])[:6],'Vitórias':f"{r['screen']['wins']}/{r['screen']['games']}",'Taxa':_rate(r['screen']['rate']),'Foco atacou':_rate(r['focus']['attack_presence']),'Objetivo atendido':r['eligible'],**{x['name']:f"{x['wins']}/{x['played']}" for x in r['screen']['rivals']}} for r in stage['rows']],hide_index=True,width='stretch')
                st.download_button('Exportar relatório da confirmação comum',json.dumps(report,ensure_ascii=False),'confirmacao_montador_v09243.json','application/json',key='builder_confirm_export',on_click='ignore')
                st.caption(report['note']+' A seleção considera primeiro o objetivo estratégico, depois o confronto prioritário e a taxa geral.')

        from sequence_ui import render_sequence
        render_sequence(archive=st.session_state['builder_memory'],draft=draft,energy=energy,focus=analysis_focus,core=core,get_gameplay=get_gameplay,policies={k:v for k,v in policies.items() if not uses_champion(v)},by_id=by_id,priority=priority,screen_rivals=screen_rivals,get_preset=get_preset,objective=objective,workers=workers,stage_seconds=stage_seconds)
        from synergy_ui import render_synergy
        render_synergy(archive=st.session_state['builder_memory'],draft=draft,energy=energy,focus=analysis_focus,core=core,get_gameplay=get_gameplay,policies=policies,by_id=by_id,presets=presets,priority=priority,screen_rivals=screen_rivals,get_preset=get_preset,objective=objective,workers=workers,stage_seconds=stage_seconds)
        def save_evolution_records(records):
            st.session_state['builder_memory']=merge_deck_memory(st.session_state['builder_memory'],records)
        render_evolution(spec=spec,options=options_state[1] if options_state and options_state[0]==spec else [],
            draft=draft,energy=energy,focus=analysis_focus,objective=objective,allow_indirect=allow_indirect,
            core=core,by_id=by_id,get_gameplay=get_gameplay,presets=presets,get_preset=get_preset,
            eligible=eligible,priority=priority,screen_rivals=screen_rivals,seed=seed,draft_key=DRAFT,pilot_entry=pilot_entry,
            archive=st.session_state['builder_memory'],on_records=save_evolution_records)

        updated_memory=st.session_state['builder_memory']
        memory_status.caption(f"{len(updated_memory['records'])} registros · {len({deck_digest([r['cards'],r['energy_types']]) for r in updated_memory['records']})} listas distintas")
        if updated_memory['records']:
            memory_download.download_button('Salvar memória no aparelho', json.dumps(updated_memory,ensure_ascii=False),
                'memoria_montador.json', 'application/json', key='builder_memory_download', on_click='ignore')
    if n_cards==20 and energy:
        with results.expander('Testar em partidas'):
            default_rivals=list(dict.fromkeys(([priority] if priority and mode=='Planos distintos' else [])+screen_rivals))[:5]
            chosen=st.multiselect('Adversários do teste', list(presets), default=default_rivals,
                                  max_selections=5, format_func=lambda slug:presets[slug]['name'],
                                  key='deck_lab_rivals')
            games=st.select_slider('Partidas por adversário de teste', options=[4,8,16,32,64,128], value=32,
                                   key='deck_lab_full_games')
            contest=(current,list(chosen),games,seed,tuple(analysis_focus),pilot_meta["id"])
            if st.button('Simular partidas', disabled=not chosen, key='deck_lab_duel'):
                try:
                    with st.spinner('Rodando partidas com a pilotagem selecionada…'):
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
                                games_per_opponent=games,seed=seed,agent_mode='strategic',
                                diagnose=True,focus_ids=analysis_focus,pilot_entry=pilot_entry)
                            st.session_state['deck_lab_duel_report']=(contest,out)
                except (requests.RequestException, ValueError, TypeError, KeyError, RuleError, UnsupportedEffect) as exc:
                    st.error(f'Partidas não executadas: {exc}')
            tested=st.session_state.get('deck_lab_duel_report')
            if tested and tested[0]==contest:
                out=tested[1]
                st.caption(f'{out["completed"]} partidas concluídas; {out["failed"]} falhas. Política: {pilot_meta["name"]}.')
                if out['completed']:
                    rate = out['outcomes']['left']/out['completed']
                    st.metric('Vitórias nestes confrontos', f'{out["outcomes"]["left"]}/{out["completed"]} ({_rate(rate)})')
                    if rate < .35:
                        st.warning('Esta lista teve dificuldade contra estes rivais, mesmo que cause dano cedo na abertura.')
                rows=[]
                for row in out['results']:
                    scores=row.get('outcomes') or {}
                    rows.append({'Adversário':row['name'],'Estado':{
                        'completed':'Concluído','partial':'Parcial','error':'Erro',
                        'blocked':'Incompatível','mirror':'Espelhado'}.get(row['status'],row['status']),
                        'Vitórias':scores.get('left'),'Derrotas':scores.get('right'),
                        'Empates':scores.get('draw'),'Taxa de vitória':_rate(row['win_rate']/100 if row.get('win_rate') is not None else None),'Concluídas':row['completed']})
                st.dataframe(rows,width='stretch',hide_index=True)
                _show_match_diagnostics(out['results'])
                st.download_button('Baixar validação (JSON)',json.dumps(out,ensure_ascii=False),
                                   'validacao_montador.json','application/json', key='deck_lab_duel_export')
        with tools:
            with st.expander('Comparação de IAs em vários decks'):
                render_policy_panel(current,presets,get_preset,get_gameplay,default_rivals,policies)
            render_pilot_benchmark(current,presets,get_preset,get_gameplay,analysis_focus,default_rivals)
            render_pilot_ablation(current,presets,get_preset,get_gameplay,analysis_focus,default_rivals)
            from action_ui import render_action_benchmark
            render_action_benchmark(current,presets,get_preset,get_gameplay,default_rivals)

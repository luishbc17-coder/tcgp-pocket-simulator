"""TCG Pocket Lab: deck analysis and audited technical simulations."""
import json
from collections import defaultdict
from time import monotonic
import streamlit as st
import requests
from catalog_online import fetch_catalog, validate_selection, URL
from deckbuilder import make_experiment
from layout_helpers import paginate, PAGE_SIZE
from gameplay_catalog import GAMEPLAY_URL, audit_core_cards, audit_gameplay_records, compile_deck, evolution_line_map
from engine_diagnostics import run_smoke_checks
from matchup_compatibility import parse_payload, inspect_matchup, inspect_deck, load_compiled_deck
from battle_engine import play_fixture_match, RuleError, UnsupportedEffect
from meta_decks import DECKS, TOURNAMENT_BATCH_SLUGS, DOUBLE_BATCH_SLUGS, TRAINER20_BATCH_SLUGS, NEW_TRAINER_SLUGS, ARCHIVED_TRAINER_SLUGS, MEWTWO_Y_BATCH_SLUGS, MEWTWO_Y_DECK_SLUGS, FOSSIL_DECK_SLUGS, FOSSIL_RELEASE_SLUGS, FINAL_TRAINER_SLUGS, get_preset, verify_presets
# Derive the group from the loaded catalog even during a rolling refresh.
C2_SLUGS = tuple(slug for slug in DECKS if slug.startswith('c2_'))
from offmeta_builder import generate_favorite_candidates
from offmeta_benchmark import evaluate_candidate_field
from limitless_meta import default_snapshot, validate_snapshot, evaluate_reference_coverage, REFERENCE_URL
from card_support import build_support_index, coverage_summary
from meta_gauntlet import (build_gauntlet_plan, run_meta_gauntlet, allocate_long_series,
                            run_long_gauntlet, MAX_TOTAL_GAMES, MAX_LONG_SERIES_GAMES,
                            LONG_SERIES_LOCK)
from meta_matrix import (build_matrix_plan, run_meta_matrix, MAX_GAMES_PER_PAIR,
                         MAX_TOTAL_MATRIX_GAMES, MAX_COMPACT_MATRIX_GAMES)
from comparison_fields import resolve_comparison_field
from comparison_report_ui import render_comparison_metrics, series_rows
from matrix_insights import score_interval, interesting_rounds
from matrix_replay import replay_matrix_round
from deck_transfer import stage_transfer, apply_pending_transfer
from batch_runner import (compare_tempo_pilot, run_technical_batch, MAX_BATCH_GAMES, MODE_AGENTS, verify_engine_compatibility,
                          ComparisonMetrics)
from policy_duel import duel_policies
from deck_identity import describe_compiled, describe_selection, compare_decks
from visual_theme import (CSS, VERSION, section, is_pokemon, card_caption,
                          deck_overview, matchup_preview, result_bars, status_pill, library_summary,
                          matrix_rank_cards, matrix_pair_cards, matrix_heatmap, compact_header)

META = [entry['name'] for entry in DECKS.values()]
ENERGIES = ['water', 'fire', 'grass', 'lightning', 'psychic', 'fighting', 'darkness', 'metal']
st.set_page_config(page_title='TCG Pocket Lab', page_icon='🃏', layout='wide')
st.markdown(CSS, unsafe_allow_html=True)

for key, default in {'counts':{},'deck_name':'Meu deck','energy':['water'],'saved_decks':{},'page':1}.items():
    if key not in st.session_state: st.session_state[key] = default
# Preserve visible test settings when navigating away. Streamlit otherwise
# cleans unrendered widget keys; that would make a saved report appear stale
# just because the user opened their deck to inspect it.
for widget_key in ('opponent_mode', 'preset_opponent', 'technical_seed', 'batch_n_v09', 'batch_seed_v09',
                   'gauntlet_field_v093', 'gauntlet_mirror_v093', 'gauntlet_games_v093', 'gauntlet_seed_v093',
                   'gauntlet_size_mode', 'gauntlet_total_games', 'series_scope_mode', 'matrix_scope_mode',
                   'matrix_selected_v094', 'deck_lab_name', 'deck_lab_energy'):
    if widget_key in st.session_state:
        st.session_state[widget_key] = st.session_state[widget_key]
if 'preset_opponent' not in st.session_state:
    # Altaria is typically the left deck; default to the intended opposing archetype.
    st.session_state.preset_opponent = 'hoopa_mega_absol'
# Migrate energy selections saved by older versions of the UI.
if any(e not in ENERGIES for e in st.session_state.energy):
    st.session_state.energy = [e for e in st.session_state.energy if e in ENERGIES] or ['water']

@st.cache_data(ttl=3600, show_spinner=False)
def fetch_gameplay_catalog():
    """Fetch gameplay data independently of the optional catalog adapter.

    Compatibility with earlier catalog_online.py versions prevents a startup
    ImportError if Streamlit Cloud refreshes files in different deployments.
    """
    response = requests.get(GAMEPLAY_URL, timeout=30,
                            headers={'User-Agent': 'TCGPocketLab/0.7'})
    response.raise_for_status()
    data = response.json()
    if isinstance(data, dict):
        data = data.get('cards', [])
    if not isinstance(data, list) or len(data) < 100:
        raise ValueError('Catálogo gameplay incompleto ou esquema alterado')
    return data


@st.cache_data(ttl=3600, show_spinner=False)
def get_cards():
    return fetch_catalog()


@st.cache_data(ttl=3600, show_spinner=False)
def get_card_support_index():
    """Compile the optional catalog badge index only once per cache window."""
    return build_support_index(get_cards(), fetch_gameplay_catalog())

try:
    cards = get_cards()
except Exception as exc:
    st.error('Não foi possível carregar o catálogo. Tente novamente mais tarde.')
    st.caption(str(exc))
    st.stop()
by_id = {c['id']:c for c in cards}

def total(): return sum(st.session_state.counts.values())
def name_count(name):
    return sum(n for cid,n in st.session_state.counts.items() if cid in by_id and by_id[cid]['name'].casefold()==name.casefold())
def can_add(card):
    return total()<20 and st.session_state.counts.get(card['id'],0)<2 and name_count(card['name'])<2
def add(cid):
    card=by_id[cid]
    if can_add(card): st.session_state.counts[cid]=st.session_state.counts.get(cid,0)+1
def remove(cid):
    n=st.session_state.counts.get(cid,0)
    if n==1: del st.session_state.counts[cid]
    elif n>1: st.session_state.counts[cid]=n-1

def payload():
    return {'format':'tcgp-lab-v0.9.3','name':st.session_state.deck_name,'energy_types':list(st.session_state.energy),'cards':dict(st.session_state.counts)}

def load_payload(data):
    """Validate and stage import; apply it on the next Streamlit script run.

    It is unsafe to edit session_state.energy after the energy multiselect has
    been instantiated in this run (the old Copy button did exactly that).
    """
    stage_transfer(st.session_state, data, by_id, ENERGIES)


# This executes BEFORE st.text_input(deck_name) and st.multiselect(energy).
# It works for Copy preset, Import JSON, and Open saved deck alike.
_imported_deck = apply_pending_transfer(st.session_state)
if _imported_deck is not None:
    # The editor keys are widget-owned; staged imports take priority on next render.
    st.session_state.pop('deck_name_editor_v0933', None)
    st.session_state.pop('energy_editor_v0933', None)

# Six visible destinations. Native radios retain one route across reruns,
# and sub-navigation only renders the active tool (no hidden simulations).
NAV_ITEMS = ('Meu deck', 'Montador', 'Cartas', 'Duelo', 'Comparar', 'Treinamento', 'Mais')
COMPARE_ITEMS = ('Contra vários', 'Matriz entre decks')
TOOLS_ITEMS = ('Testar ideias', 'Diagnóstico', 'Controle IA', 'Sobre')

def go_to(destination, comparison=None, tool=None):
    st.session_state['main_view_v0933'] = destination
    if comparison is not None:
        st.session_state['compare_route'] = comparison
    if tool is not None:
        st.session_state['tools_route'] = tool

def open_route_after_rerun(destination):
    st.session_state['_next_lab_route'] = destination
    st.rerun()

# Keep a user's pre-update route when possible, without displaying retired labels.
old_routes = {
    '🔎 Cartas': ('Cartas', None, None),
    '🧩 Meu deck': ('Meu deck', None, None),
    '⚔️ Meta': ('Duelo', None, None),
    '🏆 Matriz': ('Comparar', 'Matriz entre decks', None),
    '🧪 Off-meta': ('Mais', None, 'Testar ideias'),
    '⚙️ Motor': ('Mais', None, 'Diagnóstico'),
    'ℹ️ Sobre': ('Mais', None, 'Sobre'),
}
pending_route = st.session_state.pop('_next_lab_route', None)
if pending_route in NAV_ITEMS:
    go_to(pending_route)
elif st.session_state.get('main_view_v0933') in old_routes:
    go_to(*old_routes[st.session_state['main_view_v0933']])

st.markdown(compact_header(st.session_state.deck_name, total(), st.session_state.energy), unsafe_allow_html=True)
with st.container(key='lab_navigation_v0933'):
    primary = st.radio('Navegação principal', NAV_ITEMS, horizontal=True,
                       label_visibility='collapsed', key='main_view_v0933')
current_view = primary
if primary == 'Comparar':
    st.session_state.setdefault('compare_route', st.session_state.get('_compare_saved', COMPARE_ITEMS[0]))
    with st.container(key='lab_compare_navigation'):
        current_view = st.radio('Tipo de comparação', COMPARE_ITEMS, horizontal=True,
                                key='compare_route', label_visibility='collapsed')
    st.session_state['_compare_saved'] = current_view
elif primary == 'Mais':
    st.session_state.setdefault('tools_route', st.session_state.get('_tools_saved', TOOLS_ITEMS[0]))
    with st.container(key='lab_tools_navigation'):
        current_view = st.radio('Ferramentas', TOOLS_ITEMS, horizontal=True,
                                key='tools_route', label_visibility='collapsed')
    st.session_state['_tools_saved'] = current_view
_notice = st.session_state.pop('_deck_transfer_notice', None)
if _notice:
    st.success(f'Deck «{_notice}» carregado. Você pode editar em Meu deck ou levar a lista para Duelo.')



def save_deck_name():
    st.session_state.deck_name = st.session_state.deck_name_editor_v0933


def save_deck_energy():
    st.session_state.energy = list(st.session_state.energy_editor_v0933)

def reset_page():
    st.session_state.page = 1


def show_expansion(code):
    reset_page()
    st.session_state.update(chosen_set=code, chosen_type='Todas', catalog_query='',
                            catalog_group_v091='Todas', only_my_cards_v091=False,
                            catalog_support_filter_v092='Todas')


def previous_page():
    st.session_state.page = max(1, st.session_state.page - 1)


def next_page():
    st.session_state.page += 1


def card_tile(card, location, support=None):
    """Create one compact card inside a Streamlit grid cell."""
    if card['image']:
        st.image(card['image'], use_container_width=True)
    else:
        st.caption('🃏 Imagem indisponível')
    n = st.session_state.counts.get(card['id'], 0)
    st.markdown(card_caption(card, n), unsafe_allow_html=True)
    if support:
        st.markdown(status_pill(support['status']), unsafe_allow_html=True)
    # This inner row must also stay horizontal on mobile.
    minus, plus = st.columns(2, gap='xsmall', wrap=False)
    minus.button('−', key=f'{location}_minus_{card["id"]}',
                 disabled=n == 0, on_click=remove, args=(card['id'],),
                 use_container_width=True)
    plus.button(f'+ {n}', key=f'{location}_plus_{card["id"]}',
                disabled=not can_add(card), on_click=add, args=(card['id'],),
                use_container_width=True)


if current_view == 'Montador':
    from montador_ui import render_montador
    render_montador(core=cards,by_id=by_id,energies=ENERGIES,get_gameplay=fetch_gameplay_catalog,
        active_payload=payload(),load_payload=load_payload,go_to=go_to,presets=DECKS,get_preset=get_preset)


if current_view == 'Treinamento':
    from training_ui import render_training
    from action_ui import render_action_training
    mode=st.radio('Modo de treinamento',['Laboratório de decisões (v0.9.24)','Evolução de parâmetros (v0.9.21.3)'],key='training_mode')
    if mode.startswith('Laboratório'):
        render_action_training(payload(),DECKS,get_preset,fetch_gameplay_catalog)
    else:
        render_training(payload(),DECKS,get_preset,fetch_gameplay_catalog)


if current_view == 'Cartas':
    st.markdown(section('Explore as cartas',
        'Busque por nome, filtre por expansão e adicione cartas ao seu deck.',
        'COLEÇÃO'), unsafe_allow_html=True)
    c2_cards = [c for c in cards if c['set'].lower() == 'c2']
    if c2_cards:
        selected_c2 = st.session_state.get('chosen_set') == c2_cards[0]['set']
        st.button('Ver todas as expansões' if selected_c2 else
                  f'C2 · Legend of the Silver Ocean · {len(c2_cards)} cartas',
                  on_click=show_expansion, args=('Todas' if selected_c2 else c2_cards[0]['set'],),
                  key='switch_c2', width='stretch')
        if selected_c2:
            st.caption('C2 · Legend of the Silver Ocean · Cartas para montagem, sem artes alternativas.')
    st.text_input('Buscar carta', placeholder='Pesquise um Pokémon ou treinador…',
                  key='catalog_query', on_change=reset_page)
    st.radio('Tipo de carta', ['Todas', 'Pokémon', 'Treinadores'],
             horizontal=True, key='catalog_group_v091', on_change=reset_page)
    st.checkbox('🔬 Mostrar quais cartas já são simuláveis',
                key='show_support_v092', on_change=reset_page,
                help='Consulta a base de jogabilidade somente quando ativado. '
                     'Não garante fidelidade ao jogo oficial.')
    support_index = None
    if st.session_state.get('show_support_v092'):
        try:
            with st.spinner('Analisando compatibilidade das cartas...'):
                support_index = get_card_support_index()
            scope = c2_cards if c2_cards and selected_c2 else cards
            stats = coverage_summary({c['id']: 1 for c in scope}, support_index)
            st.caption((f'Compatíveis com o motor: {stats["supported"]:,} de {stats["total"]:,} cartas. '
                        'As demais permanecem no catálogo para montagem.').replace(',', '.'))
            st.selectbox('Filtrar pelo suporte do motor',
                         ['Todas', 'Com efeitos reconhecidos', 'Aguardando implementação'],
                         key='catalog_support_filter_v092', on_change=reset_page)
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            st.warning(f'Não foi possível verificar os efeitos agora: {exc}')
    with st.expander('⚙️ Filtros avançados', expanded=False):
        sets = sorted({c['set'] for c in cards if c['set']})
        types = sorted({c['type'] for c in cards if c['type']})
        c1, c2 = st.columns(2)
        with c1:
            st.selectbox('Expansão', ['Todas'] + sets, key='chosen_set',
                         on_change=reset_page)
        with c2:
            st.selectbox('Categoria', ['Todas'] + types, key='chosen_type',
                         on_change=reset_page)
        st.selectbox('Ordenação', ['Nome (A–Z)', 'Expansão', 'No meu deck primeiro'],
                     key='catalog_sort_v091', on_change=reset_page)
        st.checkbox('Mostrar somente cartas do meu deck',
                    key='only_my_cards_v091', on_change=reset_page)

    query = st.session_state.get('catalog_query', '').strip().casefold()
    chosen_set = st.session_state.get('chosen_set', 'Todas')
    chosen_type = st.session_state.get('chosen_type', 'Todas')
    card_group = st.session_state.get('catalog_group_v091', 'Todas')
    selected_ids = st.session_state.counts
    support_filter = st.session_state.get('catalog_support_filter_v092', 'Todas')
    filtered = [c for c in cards
                if (query in c['name'].casefold() or query in c['id'].casefold())
                and (support_index is None or support_filter == 'Todas'
                     or (support_filter == 'Com efeitos reconhecidos' and support_index[c['id']]['status'] == 'supported')
                     or (support_filter == 'Aguardando implementação' and support_index[c['id']]['status'] != 'supported'))
                and (chosen_set == 'Todas' or c['set'] == chosen_set)
                and (chosen_type == 'Todas' or c['type'] == chosen_type)
                and (card_group == 'Todas'
                     or (card_group == 'Pokémon' and is_pokemon(c))
                     or (card_group == 'Treinadores' and not is_pokemon(c)))
                and (not st.session_state.get('only_my_cards_v091', False)
                     or selected_ids.get(c['id'], 0) > 0)]
    ordering = st.session_state.get('catalog_sort_v091', 'Nome (A–Z)')
    if ordering == 'No meu deck primeiro':
        filtered.sort(key=lambda c: (-selected_ids.get(c['id'], 0), c['name'].casefold(), c['id']))
    elif ordering == 'Expansão':
        filtered.sort(key=lambda c: (c['set'].casefold(), c['number'], c['name'].casefold()))
    else:
        filtered.sort(key=lambda c: (c['name'].casefold(), c['set'], c['id']))
    visible, page, pages = paginate(filtered, st.session_state.page, PAGE_SIZE)
    st.session_state.page = page
    st.caption(f'{len(filtered):,} cartas encontradas · página {page} de {pages}'.replace(',', '.'))
    back, current, forward = st.columns([1, 1.15, 1], gap='xsmall', wrap=False)
    back.button('◀ Voltar', key='catalog_prev_top', on_click=previous_page,
                disabled=page <= 1, use_container_width=True)
    current.markdown(f'<div style="text-align:center;padding:.55rem 0;font-size:.80rem">'
                     f'{page} / {pages}</div>', unsafe_allow_html=True)
    forward.button('Próxima ▶', key='catalog_next_top', on_click=next_page,
                   disabled=page >= pages, use_container_width=True)
    if not visible:
        st.info('Nenhuma carta encontrada. Experimente alterar os filtros.')
    else:
        # Native wrapping: typically two cards per row on Android, four on desktop.
        gallery = st.grid(4, min_column_width=146, gap='small',
                          border=True, key='catalog_gallery')
        for card in visible:
            with gallery.cell():
                card_tile(card, 'catalog', support_index[card['id']] if support_index else None)
        st.caption('Use os botões + e − em cada carta para ajustar as cópias do deck.')
        prev_bottom, page_bottom, next_bottom = st.columns([1, 1.15, 1],gap='xsmall',wrap=False)
        prev_bottom.button('◀ Voltar', key='catalog_prev_bottom',
                           on_click=previous_page, disabled=page <= 1,
                           use_container_width=True)
        page_bottom.markdown(f'<div style="text-align:center;padding:.55rem 0;font-size:.80rem">'
                             f'{page} / {pages}</div>', unsafe_allow_html=True)
        next_bottom.button('Próxima ▶', key='catalog_next_bottom',
                           on_click=next_page, disabled=page >= pages,
                           use_container_width=True)

if current_view == 'Meu deck':
    st.markdown(section('Monte seu deck',
        'Comece com uma lista pronta, importe seu JSON ou adicione cartas do catálogo.',
        'LISTA DE 20 CARTAS'), unsafe_allow_html=True)
    actions = st.columns(2, gap='small')
    actions[0].button('Adicionar cartas', key='builder_open_catalog',
                      on_click=go_to, args=('Cartas',), use_container_width=True)
    actions[1].button('Testar este deck', key='builder_open_duel', type='primary',
                      on_click=go_to, args=('Duelo',),
                      disabled=total()!=20 or not st.session_state.energy,
                      help='Abre o Duelo com as cartas e energias atuais, mesmo sem salvar.',
                      use_container_width=True)
    with st.expander(f'📚 Biblioteca de decks — {len(DECKS)} listas de 20 cartas', expanded=(total()==0)):
        st.caption('Comece com uma lista pronta ou ajuste uma lista que já usa. '
                   'Decks novos são liberados somente após a verificação completa de seus efeitos.')
        folders = {
            'Todos': tuple(DECKS),
            **({'Limitless · C2': C2_SLUGS} if C2_SLUGS else {}),
            'Fósseis': FOSSIL_DECK_SLUGS,
            'Treinadores finais': FINAL_TRAINER_SLUGS,
            'Mega Mewtwo Y ex': MEWTWO_Y_DECK_SLUGS,
            'Novos do lote Mewtwo Y': MEWTWO_Y_BATCH_SLUGS,
            'Treinadores 40': NEW_TRAINER_SLUGS,
            'Arquivo Treinadores 20': ARCHIVED_TRAINER_SLUGS,
            'Biblioteca anterior': tuple(slug for slug in DECKS
                if slug not in (*C2_SLUGS, *NEW_TRAINER_SLUGS, *ARCHIVED_TRAINER_SLUGS, *MEWTWO_Y_BATCH_SLUGS,
                                *FOSSIL_RELEASE_SLUGS, *FINAL_TRAINER_SLUGS)),

        }
        folder = st.selectbox('Grupo de decks', tuple(folders), key='preset_deck_folder_tr40')
        available_my_presets = folders[folder]
        if not available_my_presets:
            st.info('Ainda não há uma lista original validada neste grupo.')
        else:
            if st.session_state.get('preset_player_v092') not in available_my_presets:
                st.session_state.pop('preset_player_v092', None)
            my_preset_slug = st.selectbox('Escolha o deck para importar', available_my_presets,
                                         format_func=lambda slug: DECKS[slug]['name'],
                                         key='preset_player_v092')
            my_preset = get_preset(my_preset_slug)
            st.markdown(library_summary(my_preset['name'], my_preset['energy_types'],
                                        my_preset.get('release_stage','catalog_only'),
                                        sum(my_preset['cards'].values())),
                        unsafe_allow_html=True)
            if my_preset_slug in C2_SLUGS:
                st.caption(f"[Lista de torneio {my_preset['source_list']}]({my_preset['source']}) · Energia sugerida pelo simulador.")
                if my_preset.get('simulation_blocked_reason'):
                    st.warning(my_preset['simulation_blocked_reason'])
            if st.button('🧩 Carregar lista no Meu deck', key='load_preset_v092',
                         use_container_width=True):
                try:
                    load_payload(my_preset)
                    st.rerun()
                except (ValueError, KeyError, TypeError) as exc:
                    st.error(f'Não foi possível carregar este deck: {exc}')
    st.session_state.setdefault('deck_name_editor_v0933', st.session_state.deck_name)
    st.session_state.setdefault('energy_editor_v0933', list(st.session_state.energy))
    st.text_input('Nome do deck', key='deck_name_editor_v0933', on_change=save_deck_name)
    st.multiselect('Energias (até 3)', ENERGIES, key='energy_editor_v0933',
                   max_selections=3, on_change=save_deck_energy)
    st.markdown(deck_overview(st.session_state.counts, by_id, st.session_state.energy),
                unsafe_allow_html=True)
    selected = list(st.session_state.counts.items())
    if not selected:
        st.info('Seu deck está vazio. Comece na aba Cartas: escolha um Pokémon e toque em +.')
    else:
        selected_cards = [(cid, n, by_id.get(cid)) for cid,n in selected]
        for title, group in [('Pokémon', [(cid,n,c) for cid,n,c in selected_cards if c and is_pokemon(c)]),
                             ('Treinadores', [(cid,n,c) for cid,n,c in selected_cards if c and not is_pokemon(c)])]:
            if group:
                st.markdown(section(title, f'{sum(n for _, n, _ in group)} cartas selecionadas',
                                    'COMPOSIÇÃO'), unsafe_allow_html=True)
                gallery = st.grid(4, min_column_width=146, gap='small',
                                  border=True, key=f'my_deck_{title.lower()}_gallery_v091')
                for cid,n,c in group:
                    with gallery.cell():
                        card_tile(c, 'deck')
        missing = [cid for cid,n,c in selected_cards if c is None]
        for cid in missing:
            st.warning(f'Carta ausente no catálogo: {cid}')
    issues=validate_selection(st.session_state.counts,cards)
    if not st.session_state.energy: issues.append('Selecione ao menos um tipo de energia.')
    if issues: st.warning(' | '.join(issues))
    else: st.success('Passou nas verificações estruturais disponíveis; legalidade completa ainda não confirmada.')
    st.download_button('⬇️ Exportar deck JSON',json.dumps(payload(),ensure_ascii=False,indent=2),file_name='meu_deck.json',mime='application/json',use_container_width=True)
    uploaded=st.file_uploader('Importar deck (.json)',type=['json'])
    if uploaded and st.button('Importar arquivo'):
        try:
            load_payload(json.load(uploaded)); st.rerun()
        except (ValueError,KeyError,TypeError,json.JSONDecodeError) as exc: st.error(f'Importação recusada: {exc}')
    st.divider()
    st.subheader('Decks salvos nesta sessão')
    st.caption('Estes slots são temporários: para guardar permanentemente, exporte o JSON. Não há armazenamento em nuvem.')
    if st.button('💾 Salvar nesta sessão'):
        st.session_state.saved_decks[st.session_state.deck_name]=payload()
        st.success('Salvo na sessão atual.')
    for name,data in list(st.session_state.saved_decks.items()):
        col1,col2,col3=st.columns([3,1,1])
        col1.write(name)
        if col2.button('Abrir',key='open_'+name):
            try: load_payload(data); st.rerun()
            except ValueError as exc: st.error(str(exc))
        if col3.button('Excluir',key='delete_'+name):
            del st.session_state.saved_decks[name]; st.rerun()


# Keep internal IDs stable so the engine and historical replays stay compatible.
SIMULATION_MODES = ('strategic', 'planning_v0915', 'tempo_pilot', 'decision_v0921', 'neural_195_direct', 'neural_195')
POLICY_LABELS = {
    'neural_195_direct': 'Neural 195 direta (experimental)',
    'neural_195': '195 histórica (Planejadora v0.9.9 em decks só de básicos)',
    'decision_v0921': 'Planejamento tático v0.9.21 (experimental)',
    'tempo_pilot': 'Piloto de Ritmo (experimental)',
    'strategic': 'Estratégica v0.9.7',
    'planning_v0915': 'Planejadora v0.9.15',
    'planning': 'Planejadora v0.9.14 (referência)',
}
AB_MODES = ('planning_v0915', 'planning', 'strategic', 'tempo_pilot', 'decision_v0921', 'neural_195_direct', 'neural_195')

def neural_summary(*modes):
    if 'neural_195_direct' in modes:
        st.caption('A Neural 195 direta avalia energia e recuo também nos decks sem evoluções. '
                   'Os pesos são fixos durante a simulação.')
        st.caption('Em 83 decks só de básicos contra a Estratégica, com o mesmo deck dos dois lados, '
                   'a taxa média de vitória por deck foi 53,04% na direta e 40,50% na histórica. '
                   'A direta melhorou em 74 listas, empatou em uma e piorou em oito. '
                   'Em uma lista de Hoopa ex/Mega Absol ex, a queda foi de 8,25 pontos percentuais.')
        st.markdown('[Ver comparação no GitHub](https://github.com/luishbc17-coder/tcgp-pocket-simulator/actions/runs/52434557981)')
    if 'neural_195' in modes:
        st.info('A versão histórica usa a Planejadora v0.9.9 em decks só de básicos. '
                'Para usar a rede nesses decks, selecione Neural 195 direta.')


def render_pilot_notes(trace):
    decisions = trace.get('pilot_decisions') or []
    if not decisions:
        return
    with st.expander('Por que a IA anexou ou recuou?', expanded=True):
        st.caption('São estimativas da IA naquele estado, sem ver a mão rival. A ação executada vem do histórico do motor.')
        st.dataframe([{'Meio-turno':d['turn']+1,'Lado':f'P{d["player"]}',
                       'Decisão':{'energy':'Anexação','retreat':'Recuo'}.get(d['decision'],d['decision']),
                       'Escolha avaliada':d.get('chosen') or 'Rotina específica',
                       'O que aconteceu':d.get('executed') or 'Nenhuma ação deste tipo',
                       'Motivo':d.get('reason')}
                      for d in decisions],width='stretch',hide_index=True)
        st.json([{'turno':d['turn']+1,'lado':d['player'],'tipo':d['decision'],
                  'alternativas':d.get('alternatives',[])} for d in decisions],expanded=False)


def available_policy(key, modes, default):
    # Migrate stale Streamlit choices after policies are hidden in the UI.
    if key in st.session_state and st.session_state[key] not in modes:
        st.session_state[key] = default

FIELD_CHOICES={'all':'Todos os decks da biblioteca', 'manual':'Escolher decks',
               'top50':'Top 50 · C2'}


def comparison_scope(mode):
    config=resolve_comparison_field(mode,DECKS)
    if mode=='top50':
        ranked=config.get('ranked_count',0)
        used=len(config['slugs'])
        source=config.get('source_url')
        observed=config.get('source_date') or 'data não informada'
        ready=len(config['runnable_slugs'])
        caption=f'Limitless · C2 Standard · Top {ranked} em {observed} · {ready} de {used} listas simuláveis.'
        st.caption(caption+ (f' [Fonte do ranking]({source})' if source else ''))
        st.caption('As energias são sugestões do simulador. As participações publicadas podem se sobrepor.')
        if config['blocked']:
            st.caption(f"{len(config['blocked'])} listas aguardam efeitos de cartas anteriores à C2 e ficam fora das partidas.")
        unmatched=len(config.get('unmatched',()))
        repeated=len(config.get('duplicate_ranks',()))
        if unmatched or repeated:
            st.info(f'{unmatched} sem lista correspondente; {repeated} repetem arquétipos já representados. '
                    'Nenhuma posição foi substituída por um deck de fora do ranking.')
        if config.get('entries'):
            with st.expander('Ver posições e cobertura do Top 50'):
                st.dataframe([{'Posição':r['rank'],'Arquétipo publicado':r['archetype'],
                    'Inscrições':r['count'],'Participação (%)':r['share_pct'],
                    'Lista do app':r['name'] if r.get('slug') else None,
                    'Estado':{'registered':'Cadastrado','blocked':'Bloqueado','unmatched':'Sem lista',
                              'duplicate':'Repetido'}.get(r['status'],r['status']),'Motivo':r.get('reason')}
                    for r in config['entries']],width='stretch',hide_index=True)
    return list(config['runnable_slugs'] if mode == 'top50' else config['slugs'])


if current_view == 'Matriz entre decks':
    st.markdown(section('Matriz entre decks',
        'Compare cada deck com todos os outros e identifique tendências do simulador.',
        'COMPARAR · TODOS CONTRA TODOS'), unsafe_allow_html=True)
    st.caption('Resultados técnicos com IA heurística, não probabilidades reais do meta. '
               'O ranking atribui 1 ponto por vitória e meio ponto por empate, '
               'com o mesmo número de partidas por adversário.')
    matrix_scope = st.radio('Campo da matriz', tuple(FIELD_CHOICES), index=1,
        format_func=FIELD_CHOICES.__getitem__, horizontal=True, key='matrix_scope_mode')
    if matrix_scope=='manual':
        shortcuts = st.columns(4, gap='small', wrap=True) + st.columns(4, gap='small', wrap=True)
        groups = (
            ('Selecionar os 15 do torneio', 'matrix_select_torneio15', TOURNAMENT_BATCH_SLUGS),
            ('Selecionar Lote A', 'matrix_select_dupla_A', DOUBLE_BATCH_SLUGS['A']),
            ('Selecionar Lote B', 'matrix_select_dupla_B', DOUBLE_BATCH_SLUGS['B']),
            ('Treinadores 20', 'matrix_select_tr20', TRAINER20_BATCH_SLUGS),
            ('15 do Treinadores 40', 'matrix_select_tr40', NEW_TRAINER_SLUGS[:15]),
            ('Mega Mewtwo Y', 'matrix_select_mmy', MEWTWO_Y_DECK_SLUGS[:15]),
            ('Fósseis', 'matrix_select_fossils', FOSSIL_DECK_SLUGS[:15]),
            ('Treinadores finais', 'matrix_select_trainers_final', FINAL_TRAINER_SLUGS[:15]),
        )
        for col, (label, shortcut_key, slugs) in zip(shortcuts, groups):
            col.button(label, key=shortcut_key, on_click=lambda selection=slugs: st.session_state.update(
                {'matrix_selected_v094': list(selection)}), use_container_width=True, disabled=not slugs)
        selected_matrix=st.multiselect('Decks participantes', options=list(DECKS),
            default=list(DECKS)[:7],format_func=lambda slug:DECKS[slug]['name'],key='matrix_selected_v094')
    else:
        selected_matrix=comparison_scope(matrix_scope)
        st.caption(f'{len(selected_matrix)} decks selecionados para a matriz.')
    compact_matrix=len(selected_matrix)>16
    matrix_cap=MAX_COMPACT_MATRIX_GAMES if compact_matrix else MAX_TOTAL_MATRIX_GAMES
    if compact_matrix:
        st.caption('Matriz grande: mínimo de 2 partidas por par, alternando quem começa. '
                   'Serve para triagem, não para concluir quem é melhor com uma amostra tão pequena por par.')
        matrix_games=st.select_slider('Partidas por confronto', options=[2,4,8,10,20,40,100],value=2,
                                      key='matrix_games_compact')
    else:
        matrix_games=st.select_slider('Partidas por confronto',options=[20,40,100],value=20,
                                      key='matrix_games_v094')
    available_policy('matrix_policy_v094', SIMULATION_MODES, 'strategic')
    matrix_policy = st.selectbox('Política usada pelos dois jogadores',
        SIMULATION_MODES, format_func=POLICY_LABELS.__getitem__,
        key='matrix_policy_v094')
    neural_summary(matrix_policy)
    if compact_matrix and matrix_policy=='planning_v0915':
        st.warning('Em um campo grande, a Planejadora demora mais. Prefira a Estratégica para triagem.')
    matrix_seed = st.number_input('Semente da matriz', min_value=0, max_value=2_000_000_000,
        step=1, value=20261116, key='matrix_seed_v094')
    matrix_request = {'decks':list(selected_matrix), 'games_per_pair':int(matrix_games),
                      'agent_mode':matrix_policy, 'seed':int(matrix_seed), 'compact':compact_matrix, 'scope':matrix_scope}
    matrix_data = None
    matrix_field = None
    matrix_plan = None
    if len(selected_matrix) >= 2:
        try:
            matrix_data = fetch_gameplay_catalog()
            matrix_field = {slug:get_preset(slug) for slug in DECKS if slug in selected_matrix}
            matrix_plan = build_matrix_plan(matrix_field, cards, matrix_data)
            st.markdown('<div class="lab-matrix-lead">'
                f'<span class="lab-matrix-hint">🃏 {len(selected_matrix)} decks</span>'
                f'<span class="lab-matrix-hint">⚔️ {matrix_plan["total_pairs"]} pares diferentes</span>'
                f'<span class="lab-matrix-hint">✅ {matrix_plan["ready_pairs"]} simuláveis</span>'
                f'<span class="lab-matrix-hint">🎲 {matrix_plan["ready_pairs"]*int(matrix_games)} partidas previstas</span>'
                '</div>', unsafe_allow_html=True)
            if matrix_plan['blocked_pairs']:
                st.warning(f'{matrix_plan["blocked_pairs"]} par(es) pendente(s). '
                           'Eles aparecerão sem pontuação e não entrarão no ranking.')
                with st.expander('Ver os efeitos e os confrontos pendentes'):
                    blocked=[pair for pair in matrix_plan['pairs'] if pair['status']=='blocked']
                    for pair in blocked[:30]:
                        st.markdown(f'**{pair["left_name"]} × {pair["right_name"]}**')
                        for reason in pair['reasons'][:4]:
                            st.caption(reason)
                    if len(blocked)>30:
                        st.caption('Mostrando os primeiros 30. O relatório inclui todos os pares.')
        except (requests.RequestException, ValueError, KeyError,
                TypeError, RuleError, UnsupportedEffect) as exc:
            st.error(f'Não foi possível verificar os decks: {type(exc).__name__}: {exc}')
    else:
        st.info('Selecione pelo menos dois decks para montar a matriz.')
    matrix_requested_games = (matrix_plan['ready_pairs'] * int(matrix_games)
                              if matrix_plan else 0)
    if matrix_requested_games > matrix_cap:
        st.warning((f'Esta seleção exigiria {matrix_requested_games:,} partidas. '
                    f'O limite por execução é {matrix_cap:,}. '
                    'Reduza o número de decks ou de partidas por confronto.').replace(',', '.'))
    can_run_matrix = bool(matrix_plan and matrix_plan['ready_pairs'] > 0
                          and matrix_requested_games <= matrix_cap)
    if st.button('▶ Executar matriz de confrontos', key='run_matrix_v094',
                 use_container_width=True, disabled=not can_run_matrix):
        if compact_matrix and not LONG_SERIES_LOCK.acquire(blocking=False):
            st.info('Já tem uma simulação longa neste servidor. Tente novamente quando ela terminar.')
        else:
            try:
                bar = st.progress(0, text='Preparando matriz auditada…')
                last=[0]
                def update_matrix(done, expected):
                    if expected and (not compact_matrix or done==expected or done-last[0]>=100):
                        last[0]=done
                        bar.progress(min(1.0,done/expected),
                                     text=f'{done}/{expected} partidas técnicas')
                matrix_result = run_meta_matrix(matrix_field, cards, matrix_data,
                    games_per_pair=int(matrix_games),seed=int(matrix_seed),
                    agent_mode=matrix_policy,progress=update_matrix,compact=compact_matrix)
                st.session_state['matrix_report_v094'] = {
                    'request':matrix_request,'report':matrix_result}
                bar.progress(1.0,text=f'{matrix_result["completed"]} partidas concluídas')
                st.session_state.pop('matrix_error_v094',None)
            except (RuleError, UnsupportedEffect, ValueError, IndexError,
                    TypeError, KeyError, AttributeError, RuntimeError) as exc:
                st.session_state.pop('matrix_report_v094',None)
                st.error(f'A matriz não pôde ser concluída: {type(exc).__name__}: {exc}')
                st.session_state['matrix_error_v094'] = {
                    'kind':'technical_meta_matrix_failure', 'version':VERSION,
                    'request':matrix_request, 'type':type(exc).__name__,
                    'message':str(exc)[:500]}
            finally:
                if compact_matrix:
                    LONG_SERIES_LOCK.release()
    last_matrix_error = st.session_state.get('matrix_error_v094')
    if last_matrix_error and last_matrix_error['request']==matrix_request:
        st.download_button('⬇️ Diagnóstico da falha (JSON)',
            data=json.dumps(last_matrix_error,ensure_ascii=False,indent=2),
            file_name='erro_matriz_v094.json',mime='application/json',
            key='matrix_error_download_v094',use_container_width=True)
    saved_matrix = st.session_state.get('matrix_report_v094')
    if saved_matrix and saved_matrix['request']==matrix_request:
        matrix_report = saved_matrix['report']
        summary = matrix_report['summary']
        m1,m2,m3 = st.columns(3)
        m1.metric('Pares concluídos',f'{summary["completed_pairs"]}/{summary["total_pairs"]}')
        m2.metric('Partidas auditadas',matrix_report['completed'])
        m3.metric('Falhas',matrix_report['failed'])
        if not summary['ranking_complete']:
            st.warning('Matriz incompleta: não há ranking geral comparável. '
                       'A pontuação disponível é parcial e pares pendentes não contam como derrota.')
        st.markdown('### 🏆 Ranking experimental')
        st.caption('Pontuação = (vitórias + 0,5 × empates) ÷ partidas. '
                   'A posição só é atribuída quando todos os pares terminam sem falhas.')
        enriched_rank = []
        for rank_row in summary['ranking']:
            interval = score_interval(rank_row['wins'],rank_row['losses'],rank_row['draws'])
            enriched_rank.append({**rank_row,
                'ci_lower':interval['lower_pct'],'ci_upper':interval['upper_pct']})
        if compact_matrix:
            st.dataframe([{'Posição':r['rank'],'Deck':r['name'],'Pontuação (%)':r['score_pct'],
                           'Vitórias':r['wins'],'Derrotas':r['losses'],'Empates':r['draws'],
                           'Partidas':r['games'],'Pares válidos':r['played_pairs'],
                           'Faixa amostral de 95%':None if r['ci_lower'] is None else
                             f'{r["ci_lower"]:.1f}%–{r["ci_upper"]:.1f}%'}
                          for r in enriched_rank],width='stretch',hide_index=True)
        else:
            st.markdown(matrix_rank_cards(enriched_rank), unsafe_allow_html=True)
        st.caption('IC de 95% aproximado pelo método de Wilson (empate vale meia vitória). '
                   'Reflete apenas variação amostral do simulador, não erros da IA ou do motor.')
        st.markdown('### 🔄 Quem começa leva vantagem?')
        first = summary['first_player']
        if first['games']:
            c1,c2,c3=st.columns(3)
            c1.metric('Vitórias de quem começou',first['first_wins'])
            c2.metric('Vitórias do segundo',first['second_wins'])
            c3.metric('Empates',first['draws'])
            st.caption(f'De {first["games"]} partidas nos pares completos: '
                       f'quem começou venceu {first["first_win_pct"]:.1f}%. '
                       'Isso não isola o efeito causal de jogar primeiro.')
        st.markdown('### 🧩 Matriz de resultados')
        st.caption('Em cada célula: pontuação percentual do deck da linha contra '
                   'o deck da coluna; empate vale meio ponto. Deslize lateralmente no celular.')
        if compact_matrix:
            st.info('No modo grande, baixe a tabela completa ou filtre por deck abaixo. '
                    'A matriz de cores e o replay individual ficam no modo de até 16 decks.')
        else:
            st.markdown(matrix_heatmap(matrix_report),unsafe_allow_html=True)
        completed_with_ci=[]
        for pair in matrix_report['pairs']:
            if pair['status']=='completed':
                o=pair['outcomes']
                ci=score_interval(o['left'],o['right'],o['draw'])
                completed_with_ci.append((ci['half_width_pct'],pair,ci))
        if completed_with_ci:
            widest=max(completed_with_ci,key=lambda item:item[0])
            st.caption(f'Maior incerteza amostral: {widest[1]["left_name"]} × '
                       f'{widest[1]["right_name"]} — '
                       f'{widest[2]["lower_pct"]:.1f}% a {widest[2]["upper_pct"]:.1f}% '
                       'para o primeiro deck.')
        with st.expander('⚔️ Ver os confrontos individualmente',expanded=False):
            focus=st.selectbox('Filtrar confrontos por deck',
                options=['Todos']+list(selected_matrix),
                format_func=lambda slug: DECKS[slug]['name'] if slug in DECKS else slug,
                key='matrix_pair_filter_v095')
            visible_pairs=[p for p in matrix_report['pairs'] if focus=='Todos' or
                           focus in (p['left_slug'],p['right_slug'])]
            st.caption(f'{len(visible_pairs)} confronto(s) nesta seleção.')
            if compact_matrix and len(visible_pairs)>80:
                st.caption('Mostrando os primeiros 80. Use o filtro por deck ou baixe o CSV completo.')
            st.markdown(matrix_pair_cards(visible_pairs[:80] if compact_matrix else visible_pairs),unsafe_allow_html=True)
        if not compact_matrix:
            st.markdown('### 🔍 Reproduzir uma partida por semente')
            st.caption('Escolha uma rodada do relatório para reconstruir as jogadas e os estados do campo. '
                       'O replay é comparado com o resultado original; divergências ficam explícitas.')
        shortest=[] if compact_matrix else interesting_rounds(matrix_report,5)
        if shortest:
            st.caption('Rodadas mais rápidas: '+ ' · '.join(
                f'{x["left_name"]} × {x["right_name"]}: '
                f'rodada {x["round"]} ({x["half_turns"]} meios-turnos)'
                for x in shortest[:3]))
        completed_pairs=[] if compact_matrix else [p for p in matrix_report['pairs'] if p['status']=='completed']
        if completed_pairs:
            pair_idx=st.selectbox('Confronto para investigar',
                options=list(range(len(completed_pairs))),
                format_func=lambda idx:(f'{completed_pairs[idx]["left_name"]} × '
                                        f'{completed_pairs[idx]["right_name"]}'),
                key='matrix_replay_pair_v095')
            replay_pair=completed_pairs[pair_idx]
            if st.session_state.get('matrix_replay_round_v095',1) > replay_pair['completed']:
                st.session_state['matrix_replay_round_v095']=1
            replay_round=st.number_input('Rodada do confronto',min_value=1,
                max_value=int(replay_pair['completed']),step=1,value=1,
                key='matrix_replay_round_v095')
            if st.button('🔁 Reproduzir rodada auditada',key='run_matrix_replay_v095',
                         use_container_width=True):
                try:
                    replay=replay_matrix_round(matrix_report,matrix_field,matrix_data,
                        replay_pair['left_slug'],replay_pair['right_slug'],int(replay_round))
                    st.session_state['matrix_replay_result_v095']={
                        'request':matrix_request,'pair':(replay_pair['left_slug'],
                          replay_pair['right_slug']),'round':int(replay_round),
                        'data':replay}
                except (RuleError,UnsupportedEffect,ValueError,IndexError,
                        TypeError,KeyError,RuntimeError,AssertionError) as exc:
                    st.error(f'Replay não disponível: {type(exc).__name__}: {exc}')
            replay_saved=st.session_state.get('matrix_replay_result_v095')
            if replay_saved and replay_saved['request']==matrix_request and \
               replay_saved['pair']==(replay_pair['left_slug'],replay_pair['right_slug']) and \
               replay_saved['round']==int(replay_round):
                replay=replay_saved['data']
                if replay['matches_record']:
                    st.success(f'✅ Replay confirmado: mesma vitória, duração e semente {replay["seed"]}.')
                else:
                    st.error('⚠️ A execução não coincide com o resultado original. '
                             'Não considere esta rodada validada.')
                with st.expander('📜 Jogadas registradas',expanded=False):
                    st.code('\n'.join(replay['events']),language='text')
                with st.expander('🩺 Estado do campo após cada ação',expanded=False):
                    st.json(replay['snapshots'],expanded=False)
                st.download_button('⬇️ Baixar replay completo',
                    data=json.dumps(replay,ensure_ascii=False,indent=2),
                    file_name='replay_matriz_v095.json',mime='application/json',
                    key='download_matrix_replay_v095',use_container_width=True)
        if not compact_matrix:
            st.download_button('⬇️ Baixar matriz completa em JSON',
                data=json.dumps(matrix_report,ensure_ascii=False,indent=2),
                file_name='matriz_meta_v099.json',mime='application/json',
                key='download_matrix_json_v094',use_container_width=True)
        # A compact export is easier to inspect in a spreadsheet on a phone.
        import csv
        import io
        buffer=io.StringIO()
        writer=csv.writer(buffer)
        writer.writerow(['Deck A','Deck B','Estado','Partidas','Vitorias A',
                         'Vitorias B','Empates','Pontuacao A (%)','Pontuacao B (%)',
                         'Semente','Duração média (meios-turnos)','Falhas','Motivos'])
        for item in matrix_report['pairs']:
            outcome=item.get('outcomes') or {}
            writer.writerow([item['left_name'],item['right_name'],item['status'],
                item.get('completed',0),outcome.get('left',''),outcome.get('right',''),
                outcome.get('draw',''),item.get('score_left_pct',''),
                item.get('score_right_pct','')])
        st.download_button('⬇️ Baixar confrontos em CSV',
            data='\ufeff'+buffer.getvalue(),file_name='matriz_meta_v099.csv',
            mime='text/csv',key='download_matrix_csv_v094',use_container_width=True)
    elif saved_matrix:
        st.info('A configuração da matriz mudou. Execute novamente para atualizar os resultados.')



    # Direct, mirror-deck policy duel isolates AI choices from deck strength.
    with st.expander('🧠 Comparar IAs (A/B)', expanded=False):
        st.caption('Duas IAs jogam entre si com o mesmo deck, alternando quem começa. '
                   'A Planejadora v0.9.14 fica aqui como referência para medir o que mudou.')
        current_deck_option = '__my_current_deck__'
        duel_slug = st.selectbox('Deck de referência para ambas as IAs',
            [*DECKS, current_deck_option],
            format_func=lambda slug: 'Meu deck atual (edições incluídas)'
                if slug == current_deck_option else DECKS[slug]['name'],
            key='direct_duel_deck_v098')
        using_current = duel_slug == current_deck_option
        shared_deck = payload() if using_current else get_preset(duel_slug)
        duel_deck_ready = not using_current or (total() == 20 and bool(shared_deck['energy_types']))
        if using_current:
            st.text(f'As duas IAs usam: {shared_deck["name"] or "Meu deck"} · {total()}/20 cartas')
            if not duel_deck_ready:
                st.info('Complete as 20 cartas e selecione energia em Meu deck para comparar as IAs.')
        available_policy('direct_duel_a_v098', AB_MODES, 'planning_v0915')
        available_policy('direct_duel_b_v098', AB_MODES, 'planning')
        duel_col1, duel_col2 = st.columns(2)
        with duel_col1:
            ai_a = st.selectbox('IA A', AB_MODES,
                format_func=POLICY_LABELS.__getitem__, key='direct_duel_a_v098')
        with duel_col2:
            ai_b = st.selectbox('IA B', AB_MODES, index=1,
                format_func=POLICY_LABELS.__getitem__, key='direct_duel_b_v098')
        neural_summary(ai_a, ai_b)
        duel_games = st.select_slider('Partidas do confronto entre IAs',
            options=[20,100,200,400],value=100,key='direct_duel_n_v098')
        duel_seed = st.number_input('Semente para comparação direta', min_value=0,
            max_value=2_000_000_000, value=77531041, step=1,
            key='direct_duel_seed_v098')
        benchmark_split = st.radio('Conjunto de sementes', ['development', 'holdout'],
            format_func=lambda v:'Desenvolvimento (ajuste)' if v=='development' else
                'Validação reservada (teste independente)',
            horizontal=True, key='direct_duel_split_v098')
        st.caption('Na validação reservada, as sementes são deslocadas em +10 milhões. '
                   'Não use o resultado de validação para ajustar pesos e depois '
                   'afirmar que essa mesma amostra é independente.')
        duel_block = shared_deck.get('simulation_blocked_reason', '')
        duel_config = (shared_deck, ai_a, ai_b, int(duel_games), int(duel_seed), benchmark_split)
        if ai_a == ai_b:
            st.info('🪞 Self-play ativado: uma IA enfrenta uma cópia idêntica. A taxa de vitória entre clones NÃO indica força; avalie equilíbrio entre primeiro/segundo, recuos, evolução e ataques.')
        if duel_block:
            st.warning(f'Deck ainda não auditado: {duel_block}')
        can_duel = duel_deck_ready and not duel_block
        if st.button('🪞 Executar self-play' if ai_a==ai_b else '⚔️ Comparar políticas',
                     key='run_direct_duel_v098',use_container_width=True,
                     disabled=not can_duel):
            progress_duel = st.progress(0,text='Preparando confronto entre IAs…')
            try:
                game_cards_duel = matrix_data if matrix_data is not None else fetch_gameplay_catalog()
                diagnosis_duel=inspect_deck(shared_deck,cards,game_cards_duel)
                if not diagnosis_duel['technical_demo_ready']:
                    raise ValueError('Deck incompatível. Revise as cartas pendentes no catálogo antes de jogar.')
                duel_report=duel_policies(
                    load_compiled_deck(shared_deck,game_cards_duel),
                    tuple(shared_deck['energy_types']),
                    evolution_line_map(game_cards_duel),
                    policy_a=ai_a,policy_b=ai_b,games=int(duel_games),
                    seed=int(duel_seed), benchmark_split=benchmark_split,
                    keep_replay=True,deck_name=shared_deck['name'],
                    progress=lambda done,target:progress_duel.progress(
                        min(1.,done/target),text=f'{done}/{target} partidas')
                        if target else None)
                st.session_state['direct_duel_report_v098']={
                    'config':duel_config,
                    'report':duel_report}
                progress_duel.progress(1.,text='Comparação concluída')
            except (RuleError,UnsupportedEffect,ValueError,TypeError,IndexError,
                    KeyError,AssertionError,AttributeError,RuntimeError) as exc:
                st.error(f'Confronto das IAs não pôde ser executado: {type(exc).__name__}: {exc}')
        saved_duel=st.session_state.get('direct_duel_report_v098')
        if saved_duel and saved_duel['config']==duel_config:
            report=saved_duel['report']
            st.metric('Partidas auditadas',report['completed'])
            st.caption('Deck: '+str(report.get('deck_name',shared_deck['name'])))
            st.caption('Conjunto: '+str(report.get('benchmark_split','development'))+
                ' · primeira semente: '+str(report.get('effective_seed',report['seed'])))
            o=report['outcomes'];ci=report['a_score_interval']
            st.markdown(f'**{ai_a}**: {o["a"]} vitórias · '
                        f'**{ai_b}**: {o["b"]} vitórias · {o["draw"]} empates')
            if report.get('self_play_diagnostics'):
                sp=report['self_play_diagnostics']
                st.markdown('**Diagnóstico de self-play (clones idênticos)**')
                st.caption(f'Quem começou venceu {sp["first_player_wins"]} partidas; quem começou em segundo, {sp["second_player_wins"]}. '
                           'Compare ritmo e ações; a vitória de A ou B não representa melhoria da política.')
                if sp['first_player_score_interval']:
                    sc=sp['first_player_score_interval']
                    st.caption(f'Pontuação de quem começou: {sc["score_pct"]:.1f}% (IC 95%: '
                               f'{sc["lower_pct"]:.1f}–{sc["upper_pct"]:.1f}%).')
                if sp.get('starting_position_signal')=='second_player_advantage_in_this_sample':
                    st.warning('Neste conjunto houve vantagem para quem começou em segundo. Investigue o efeito das regras, da política e das sementes antes de generalizar.')
                elif sp.get('starting_position_signal')=='first_player_advantage_in_this_sample':
                    st.warning('Neste conjunto houve vantagem para quem começou primeiro. Investigue com novos decks e sementes antes de generalizar.')
            if ci and not report.get('self_play_diagnostics'):
                st.caption(f'Pontuação da IA A: {ci["score_pct"]:.1f}% '
                           f'(IC aproximado de 95%: {ci["lower_pct"]:.1f}–{ci["upper_pct"]:.1f}%). '
                           'Não é uma taxa de vitória contra jogadores humanos.')
            st.caption('Indicadores observados no histórico, não uma avaliação perfeita das jogadas. Os totais devem ser lidos junto com o número de turnos de cada IA.')
            if report.get('scenario_intervals'):
                by_start = report['scenario_intervals']
                a_first = by_start['a_first']['score_pct']
                b_first = by_start['b_first']['score_pct']
                st.caption(f'Pontuação da IA A: {a_first:.1f}% começando primeiro; '
                           f'{b_first:.1f}% começando em segundo. Consulte os '
                           'intervalos completos no JSON; subgrupos têm menor amostra.')
            st.dataframe([{'IA': 'A · '+ai_a,'Energia anexada':report['telemetry']['left']['counts'].get('energy_attached',0),
                 'Turnos sem ataque':report['telemetry']['left']['counts'].get('turns_without_attack',0),
                 'Nocautes':report['telemetry']['left']['counts'].get('knockouts',0),
                 'Pontos marcados':report['telemetry']['left']['counts'].get('points_scored',0),
                 'Evoluções':report['telemetry']['left']['counts'].get('evolutions',0),
                 'Recuos':report['telemetry']['left']['counts'].get('retreats',0)},
                 {'IA':'B · '+ai_b,'Energia anexada':report['telemetry']['right']['counts'].get('energy_attached',0),
                 'Turnos sem ataque':report['telemetry']['right']['counts'].get('turns_without_attack',0),
                 'Nocautes':report['telemetry']['right']['counts'].get('knockouts',0),
                 'Pontos marcados':report['telemetry']['right']['counts'].get('points_scored',0),
                 'Evoluções':report['telemetry']['right']['counts'].get('evolutions',0),
                 'Recuos':report['telemetry']['right']['counts'].get('retreats',0)}],
                 hide_index=True,use_container_width=True)
            for side,label in [('left','IA A'),('right','IA B')]:
                counts=report['telemetry'][side]['counts']
                turns=counts.get('turns',0)
                if turns:
                    st.caption(f'{label}: {counts.get("turns_without_attack",0)/turns:.1%} '
                               f'dos turnos sem ataque · {counts.get("energy_attached",0)/turns:.2f} '
                               'energias anexadas por turno (média).')
            if report.get('efficiency'):
                rows_eff=[]
                for key,name in [('a',ai_a),('b',ai_b)]:
                    data=report['efficiency'][key]
                    rows_eff.append({'IA':name,'Turnos sem ataque (%)':data['turns_without_attack_pct'],
                                     'Nocautes / 100 ataques':data['knockouts_per_100_attacks'],
                                     'Pontos / 100 ataques':data['points_per_100_attacks'],
                                     'Anexos / 100 turnos':data['energy_per_100_turns'],
                                     'Dano nominal / ataque':data['gross_damage_per_attack']})
                st.markdown('**Eficiência normalizada por IA**')
                st.dataframe(rows_eff,hide_index=True,use_container_width=True)
                st.caption('Métricas descritivas do histórico: não atribuem causa às decisões nem comprovam superioridade.')
            with st.expander('🎯 Eficiência por atacante · métricas observadas', expanded=False):
                st.caption('Dano = valor numérico registrado no evento de ataque; pode incluir excesso sobre o HP restante e não incorpora todos os efeitos. Nocautes e pontos permanecem totais por IA, sem atribuição especulativa ao Pokémon.')
                attackers=[]
                for side,label in [('left','IA A · '+ai_a),('right','IA B · '+ai_b)]:
                    data=report['telemetry'][side]
                    for mon,n in sorted(data.get('attacks_by_pokemon',{}).items()):
                        dmg=data.get('reported_damage_by_pokemon',{}).get(mon,0)
                        attackers.append({'Política':label,'Atacante':mon,
                                          'Ataques':n,'Dano reportado':dmg,
                                          'Dano reportado/ataque':round(dmg/n,1) if n else None})
                if attackers:
                    st.dataframe(attackers,hide_index=True,use_container_width=True)
                else:
                    st.info('Nenhum ataque registrado neste relatório.')
            if report.get('decision_audit'):
                st.caption('Cobertura da auditoria: '+', '.join(
                    f'{k.upper()}={v}' for k,v in report['decision_audit'].get('coverage',{}).items())+
                    '. Políticas anteriores podem oferecer somente ações observadas, sem escores internos.')
                with st.expander('🔍 Auditoria — alternativas avaliadas pela IA', expanded=False):
                    st.caption('Registra as alternativas consideradas nos turnos amostrados, '
                               'pontuação heurística e motivo. Não é prova de jogada ótima.')
                    sample_rows = []
                    for entry in report['decision_audit'].get('examples', []):
                        if entry.get('projected_margin') is None:
                            continue
                        sample_rows.append({
                            'Partida': entry.get('round'),
                            'IA': entry.get('policy'),
                            'Decisão': entry.get('decision'),
                            'Escolha': entry.get('chosen'),
                            'Pontuação escolhida': entry.get('chosen_projected_score'),
                            'Melhor alternativa': entry.get('best_rejected_projected_score'),
                            'Margem projetada': entry.get('projected_margin'),
                        })
                    if sample_rows:
                        st.markdown('**Comparação contrafactual estimada (amostra)**')
                        st.dataframe(sample_rows, hide_index=True, use_container_width=True)
                        st.caption('Margens são diferenças de pontuação heurística no mesmo estado, '
                                   'não resultados de partidas alternativas. A auditoria registra '
                                   'somente uma amostra limitada de decisões.')
                    st.json(report['decision_audit'], expanded=False)
            if report.get('sample_replay'):
                render_pilot_notes(report['sample_replay'])
                with st.expander('🎞️ Replay auditado da primeira partida', expanded=False):
                    st.code('\n'.join(report['sample_replay'].get('events',[])),language='text')
                    st.json(report['sample_replay'].get('snapshots',[]),expanded=False)
            st.caption('As energias anexadas são contadas no formato real do log e '
                       'separadas em anexação manual ou por efeito. Isso não mede '
                       'automaticamente a qualidade de cada anexação.')
            if report['errors']:
                st.error('Algumas partidas falharam; não interprete as vitórias como resultado completo.')
            st.download_button('⬇️ Baixar benchmark de IA',
                data=json.dumps(report,ensure_ascii=False,indent=2),
                file_name='duelo_ias_v0913.json',mime='application/json',
                key='download_direct_duel_v098',use_container_width=True)



if current_view == 'Testar ideias':
    st.markdown(section('Teste novas ideias de deck',
        'Escolha sua carta favorita, crie hipóteses de decks e teste somente as listas compatíveis.',
        'LABORATÓRIO · EXPERIMENTAL'), unsafe_allow_html=True)
    st.info('A IA ainda NÃO aprende nem inventa regras: esta etapa gera hipóteses a partir de '
            'listas existentes. Só recomenda desempenho após partidas realmente executadas.')

    # External data is a dated snapshot, not inferred from current local games.
    if 'limitless_snapshot_20261220' not in st.session_state:
        st.session_state['limitless_snapshot_20261220'] = default_snapshot()
    with st.expander('📊 Referência externa — Play Limitless', expanded=False):
        st.caption('Play Limitless · Pocket · Tabela padrão do site. Os resultados são de torneios. A atualização é manual.')
        st.link_button('Abrir dados do Limitless', REFERENCE_URL)
        snapshot_file = st.file_uploader('Importar snapshot JSON validado (opcional)',type=['json'],
                                         key='limitless_import_v0913')
        if snapshot_file is not None and st.button('Validar e aplicar snapshot',key='limitless_apply_v0913'):
            try:
                incoming=json.loads(snapshot_file.getvalue().decode('utf-8'))
                st.session_state['limitless_snapshot_20261220']=validate_snapshot(incoming)
                st.success('Snapshot validado; participações externas atualizadas nesta sessão.')
            except (UnicodeDecodeError, ValueError, TypeError, json.JSONDecodeError) as exc:
                st.error(f'Não foi possível importar o snapshot: {exc}')
        snapshot=st.session_state['limitless_snapshot_20261220']
        st.caption(f"{snapshot['observed_on']} · {len(snapshot['archetypes'])} arquétipos")
        if snapshot == default_snapshot():
            pop = snapshot['population']
            st.caption(f"{pop['tournaments']} torneios · {pop['players']} jogadores · "
                       f"{pop['matches_or_games']} partidas. {snapshot['scope_note']}")
        st.dataframe([{'Arquétipo':a['name'], 'Participação (%)':a['share_pct'],
                       'Win rate externo (%)':a.get('observed_win_pct'),
                       'Decks registrados':a.get('count'), 'Lista local':'Sim' if a['slug'] in DECKS else 'Não'}
                      for a in snapshot['archetypes']],
                     use_container_width=True,hide_index=True)
        st.download_button('Baixar snapshot versionado (JSON)',
                           data=json.dumps(snapshot,ensure_ascii=False,indent=2),
                           file_name=f'limitless_pocket_snapshot_{snapshot["observed_on"]}.json',mime='application/json',
                           key='limitless_download_v0913')

    st.markdown('### Começar por uma carta favorita')
    query_fav=st.text_input('Busque pelo nome do Pokémon ou da carta',
        placeholder='Ex.: Dragonite, Greninja, Gengar…',key='favorite_query_v0913')
    matches=([c for c in cards if query_fav.strip().casefold() in c['name'].casefold()]
             if query_fav.strip() else [])
    matches=sorted(matches,key=lambda c:(c['name'].casefold(),c['id']))[:100]
    if query_fav.strip() and not matches:
        st.warning('Nenhuma carta com esse nome no catálogo carregado.')
    if matches:
        candidate_favorite=st.selectbox('Carta / edição específica',
            [c['id'] for c in matches],
            format_func=lambda cid:f"{by_id[cid]['name']} · {cid}",
            key='favorite_card_v0913')
        st.caption('Geração determinística: variações de listas conhecidas mantendo a carta escolhida. '
                   'Uma evolução sem linha prévia cadastrada não é completada por suposição.')
        if st.button('✨ Gerar hipóteses de deck',key='generate_offmeta_v0913',use_container_width=True):
            st.session_state['offmeta_request_v0913'] = candidate_favorite
        chosen=st.session_state.get('offmeta_request_v0913')
        if chosen==candidate_favorite:
            options=generate_favorite_candidates(chosen,cards,DECKS,
                        current=payload() if total()==20 else None,max_candidates=5)
            if not options:
                st.warning('Não há uma construção segura a partir das listas atuais para esta evolução. '
                           'É necessário cadastrar/validar sua linha evolutiva antes de propor uma lista completa.')
            else:
                st.markdown(f'**{len(options)} hipóteses para {by_id[chosen]["name"]}**')
                st.caption('A ordem das opções NÃO representa um ranking de força. '
                           'Listas catalogadas/bloqueadas não recebem percentuais de vitória.')
                try:
                    game_catalog=fetch_gameplay_catalog()
                except (requests.RequestException,ValueError,TypeError) as exc:
                    game_catalog=None
                    st.warning(f'Compatibilidade temporariamente indisponível: {exc}')
                opponent_options=[r['slug'] for r in snapshot['archetypes'] if r['slug'] in DECKS]
                chosen_rivals=st.multiselect('Adversários do Limitless para testar',
                    opponent_options, default=[slug for slug in ('hoopa_mega_absol','mega_altaria_greninja')
                                              if slug in opponent_options],
                    format_func=lambda slug: DECKS[slug]['name'],key='offmeta_rivals_v0913')
                games_off=st.select_slider('Partidas por adversário compatível',
                    options=[20,40,100],value=40,key='offmeta_games_v0913')
                seed_off=st.number_input('Semente experimental',min_value=0,
                    max_value=2_000_000_000,value=77531041,step=1,key='offmeta_seed_v0913')
                if 'offmeta_results_v0913' not in st.session_state:
                    st.session_state['offmeta_results_v0913']={}
                if st.button('🧪 Simular todas as hipóteses elegíveis e comparar',
                             key='offmeta_all_v0913',disabled=not game_catalog or not chosen_rivals,
                             use_container_width=True):
                    try:
                        rivals={slug:get_preset(slug) for slug in chosen_rivals}
                        comparison=evaluate_candidate_field(options,rivals,cards,game_catalog,
                            games_per_opponent=int(games_off),seed=int(seed_off),snapshot=snapshot)
                        st.session_state['offmeta_all_results_v0913']={
                            'request':[chosen,chosen_rivals,int(games_off),int(seed_off)],
                            'result':comparison}
                    except (RuleError,UnsupportedEffect,ValueError,TypeError,KeyError,RuntimeError) as exc:
                        st.error(f'Não foi possível comparar as hipóteses: {exc}')
                combined=st.session_state.get('offmeta_all_results_v0913')
                if combined and combined['request']==[chosen,chosen_rivals,int(games_off),int(seed_off)]:
                    report_all=combined['result']
                    st.markdown('**Avaliação conjunta das candidatas**')
                    st.dataframe([{'Construção':r['name'], 'Ranking técnico':r['rank'],
                                   'Status':r['status'], 'Partidas':r['completed'],
                                   'Cobertura do meta (%)':r['covered_meta_share_pct'],
                                   'Score ponderado (%)':r['technical_weighted_score_pct']}
                                   for r in report_all['candidates']],
                                 use_container_width=True,hide_index=True)
                    st.caption(report_all['warnings'])
                    if not report_all['ranked']:
                        st.info('Sem ranking comparável: faltam duas candidatas simuláveis '
                                'com exatamente os mesmos adversários e número de partidas.')
                    st.download_button('Baixar comparação completa JSON',
                        data=json.dumps(report_all,ensure_ascii=False,indent=2),
                        file_name='offmeta_comparacao_v0913.json',mime='application/json',
                        key='offmeta_all_download_v0913')

                for candidate in options:
                    deck=candidate['deck']
                    with st.expander(candidate['label'],expanded=False):
                        st.caption(f"Fonte de construção: {candidate['source_name']} · "
                                   f"{candidate['favorite_copies']} cópia(s) da carta escolhida · "
                                   f"{candidate['changes_from_source']} substituição(ões) · "
                                   f"energia: {', '.join(deck['energy_types'])}")
                        inspection=inspect_deck(deck,cards,game_catalog) if game_catalog else None
                        blocked=deck.get('simulation_blocked_reason','')
                        ready=bool(inspection and inspection['technical_demo_ready'] and not blocked)
                        if ready:
                            st.success('20/20 cartas reconhecidas. Elegível para duelo técnico (não homologação competitiva).')
                        else:
                            reasons=([blocked] if blocked else []) + (
                                inspection['issues'] if inspection else ['Catálogo de jogabilidade indisponível'])
                            st.warning('Não simulável nesta versão: '+'; '.join(reasons[:3]))
                            if inspection:
                                missing=[f"{c['name']}: {c['reason']}" for c in inspection['cards']
                                         if c['status']=='bloqueada']
                                if missing: st.caption('; '.join(missing[:4]))
                        with st.container():
                            st.download_button('Baixar deck JSON',
                                data=json.dumps(deck,ensure_ascii=False,indent=2),
                                file_name=f"offmeta_{candidate['id']}_v0913.json",mime='application/json',
                                key=f"offmeta_download_{candidate['id']}")
                            if st.button('🧩 Carregar para editar',key=f"offmeta_load_{candidate['id']}"):
                                try:
                                    load_payload(deck)
                                    open_route_after_rerun('Meu deck')
                                except (ValueError,KeyError,TypeError) as exc:
                                    st.error(str(exc))
                            if st.button('⚔️ Simular esta hipótese',key=f"offmeta_sim_{candidate['id']}",
                                         disabled=not ready or not chosen_rivals):
                                rival_field={slug:get_preset(slug) for slug in chosen_rivals}
                                try:
                                    report=run_meta_gauntlet(deck,rival_field,cards,game_catalog,
                                      games_per_opponent=int(games_off),seed=int(seed_off),
                                      agent_mode='planning')
                                    report['limitless_reference']=evaluate_reference_coverage(
                                        report['results'],snapshot)
                                    st.session_state['offmeta_results_v0913'][candidate['id']]=(
                                        {'request':[chosen,chosen_rivals,int(games_off),int(seed_off),
                                                    deck['cards']], 'report':report})
                                except (RuleError,UnsupportedEffect,ValueError,IndexError,
                                        KeyError,TypeError,RuntimeError) as exc:
                                    st.error(f'Erro de simulação: {exc}')
                            saved=st.session_state['offmeta_results_v0913'].get(candidate['id'])
                            request=[chosen,chosen_rivals,int(games_off),int(seed_off),deck['cards']]
                            if saved and saved['request']==request:
                                report=saved['report']
                                weighted=report['limitless_reference']
                                st.metric('Partidas concluídas',report['completed'])
                                st.metric('Participação do meta coberta por simulações',
                                          f"{weighted['completed_share_pct']:.2f}%")
                                if weighted['conditional_score_pct'] is None:
                                    st.info('Nenhum adversário escolhido possui mecânicas plenamente suportadas. '
                                            'Não há taxa de vitória a informar.')
                                else:
                                    st.metric('Resultado técnico ponderado, SOMENTE cobertura',
                                              f"{weighted['conditional_score_pct']:.1f}%")
                                st.caption(weighted['warning'])
                                st.dataframe([{'Adversário':r['name'],'Status':r['status'],
                                               'Jogos':r.get('completed',0),'Win rate técnico (%)':r.get('win_rate')}
                                              for r in report['results']],use_container_width=True,
                                             hide_index=True)
                                st.download_button('Baixar relatório de simulações JSON',
                                    data=json.dumps(report,ensure_ascii=False,indent=2),
                                    file_name=f"offmeta_resultado_{candidate['id']}_v0913.json",
                                    mime='application/json',key=f"offmeta_report_{candidate['id']}")

def simulation_policy():
    # A separate saved value survives Streamlit removing off-screen widget state.
    key = 'policy_choice_v09'
    saved = st.session_state.get('_policy_saved', 'strategic')
    if saved == 'Planejadora v0.9.15 — confirma nocautes e escolhe alvo':
        saved = 'planning_v0915'
    if saved not in SIMULATION_MODES:
        saved = 'strategic'
    if st.session_state.get(key) not in SIMULATION_MODES:
        st.session_state[key] = saved
    with st.expander('Configurações da simulação', expanded=False):
        mode = st.selectbox('Política da IA', SIMULATION_MODES, key=key,
            format_func=POLICY_LABELS.__getitem__,
            help='A mesma IA joga dos dois lados. A Estratégica prioriza recursos e '
                 'sobrevivência; a Planejadora calcula sequências e confirma nocautes possíveis.')
        neural_summary(mode)
    st.session_state['_policy_saved'] = mode
    return mode

if current_view == 'Contra vários':
    st.markdown(section('Meu deck contra vários adversários',
        'Compare sua lista com todos os arquétipos cadastrados em uma única execução, '
        'sem simular cartas cujo efeito ainda esteja pendente.',
        'SÉRIE · VÁRIOS ADVERSÁRIOS'), unsafe_allow_html=True)
    agent_mode = simulation_policy()
    st.caption('As taxas exibidas refletem somente duelos técnicos executados com IA heurística. '
               'Adversários incompatíveis são identificados e excluídos dos percentuais.')
    st.markdown(f'**Seu deck atual:** {st.session_state.deck_name} · '
                f'{total()}/20 cartas · Energia: {", ".join(st.session_state.energy)}')
    if st.button('🧩 Carregar Mega Altaria / Greninja de exemplo',
                 key='gauntlet_starter_deck_v0933', use_container_width=True):
        try:
            load_payload(get_preset('mega_altaria_greninja'))
            st.rerun()
        except (ValueError, KeyError, TypeError) as exc:
            st.error(f'Não foi possível carregar o deck de referência: {exc}')
    with st.expander('🔄 Catálogo de combate e diagnóstico', expanded=False):
        st.caption('O catálogo de combate pode permanecer em cache. Se habilidades novas ' 
                   'aparecerem como não reconhecidas, atualize a fonte antes de testar.')
        if st.button('Atualizar dados de cartas e rever compatibilidade',
                     key='refresh_gameplay_v0931', use_container_width=True):
            fetch_gameplay_catalog.clear()
            get_card_support_index.clear()
            st.rerun()
        st.caption('A exportação diagnóstica abaixo contém somente textos públicos ' 
                   'de cartas dos decks cadastrados; não inclui dados pessoais.')
    gauntlet_sizes = (5, 10, 25, 50, 100, 250)
    initial_field = list(DECKS)[:MAX_TOTAL_GAMES // min(gauntlet_sizes)]
    initial_games = max(n for n in gauntlet_sizes
                        if n <= 25 and max(1, len(initial_field)) * n <= MAX_TOTAL_GAMES)
    series_scope=st.radio('Adversários da série',tuple(FIELD_CHOICES),
        format_func=FIELD_CHOICES.__getitem__, horizontal=True, key='series_scope_mode')
    if series_scope=='manual':
        chosen_gauntlet=st.multiselect('Decks do meta a enfrentar',options=list(DECKS),
            default=[slug for slug in ('hoopa_mega_absol','mega_altaria_greninja') if slug in DECKS],
            format_func=lambda slug:DECKS[slug]['name'],key='gauntlet_field_v093')
    else:
        chosen_gauntlet=comparison_scope(series_scope)
        st.caption(f'{len(chosen_gauntlet)} decks selecionados para a série.')
    include_mirror = st.checkbox('Incluir confronto espelhado (se houver)',
        value=False, key='gauntlet_mirror_v093')
    gauntlet_mode = st.radio('Como definir a série', ('Por adversário', 'Total da série'),
                             horizontal=True, key='gauntlet_size_mode')
    use_long_series = gauntlet_mode == 'Total da série'
    if use_long_series:
        total_requested = int(st.number_input('Total de partidas (até 100.000)', min_value=1,
            max_value=MAX_LONG_SERIES_GAMES, value=MAX_LONG_SERIES_GAMES, step=1,
            key='gauntlet_total_games'))
        gauntlet_games = 0
        st.caption('Divide o total entre os adversários compatíveis. A série longa pode levar alguns minutos. '
                   'Mantenha a aba aberta e na mesma tela; se o servidor reiniciar, inicie uma nova série.')
        if agent_mode == 'planning_v0915':
            st.warning('A IA Planejadora leva bem mais tempo. Para uma série de 100 mil, prefira a Estratégica.')
    else:
        total_requested = 0
        gauntlet_games = st.select_slider('Partidas por adversário compatível',
            options=gauntlet_sizes, value=initial_games, key='gauntlet_games_v093')
    gauntlet_seed = st.number_input('Semente da série', min_value=0, max_value=2_000_000_000,
        value=20261116, step=1, key='gauntlet_seed_v093')
    gauntlet_player = payload()
    gauntlet_request = {
        'player': gauntlet_player, 'field': list(chosen_gauntlet),
        'mirror': bool(include_mirror), 'games': int(gauntlet_games),
        'mode': gauntlet_mode, 'total': total_requested, 'scope': series_scope,
        'seed': int(gauntlet_seed), 'agent_mode': agent_mode,
    }
    gauntlet_data = None
    gauntlet_plan = None
    if chosen_gauntlet:
        try:
            gauntlet_data = fetch_gameplay_catalog()
            gauntlet_field = {slug:get_preset(slug) for slug in chosen_gauntlet}
            gauntlet_plan = build_gauntlet_plan(
                gauntlet_player, gauntlet_field, cards, gauntlet_data,
                include_mirror=include_mirror)
            from visual_theme import gauntlet_status_summary, gauntlet_cards
            if not gauntlet_plan['player']['technical_demo_ready']:
                st.error('Seu deck atual ainda não pode ser simulado. '
                         'Escolha uma lista compatível ou corrija as cartas abaixo.')
                for issue in gauntlet_plan['player']['issues'][:3]:
                    st.warning(issue)
                for blocked in [c for c in gauntlet_plan['player']['cards']
                                if c['status'] == 'bloqueada'][:5]:
                    st.caption(f'{blocked["name"]}: {blocked["reason"]}')
            st.markdown(gauntlet_status_summary(gauntlet_plan), unsafe_allow_html=True)
            with st.expander('📋 Ver compatibilidade por adversário', expanded=False):
                st.markdown(gauntlet_cards(gauntlet_plan['opponents']),
                            unsafe_allow_html=True)
            with st.expander('Detalhes das cartas e mecânicas pendentes'):
                for row in gauntlet_plan['opponents']:
                    if row['reasons']:
                        st.markdown(f"**{row['name']}**")
                        for reason in row['reasons'][:6]:
                            st.write('• ' + reason)
            from meta_diagnostics import blocked_catalog_diagnostics
            debug_export = blocked_catalog_diagnostics(gauntlet_plan,
                gauntlet_field, gauntlet_data)
            if debug_export['blocked_cards']:
                st.download_button('⬇ Baixar diagnóstico das cartas pendentes (JSON)',
                    data=json.dumps(debug_export, ensure_ascii=False, indent=2),
                    file_name='diagnostico_cartas_v0931.json', mime='application/json',
                    key='download_catalog_diag_v0931', use_container_width=True)
            if gauntlet_plan['ready'] == 0:
                st.warning('Nenhum dos adversários selecionados é simulável com seu deck. '
                           'Confira os motivos ou escolha outro confronto.')
            ready = gauntlet_plan['ready']
            if use_long_series and ready and total_requested >= ready:
                allocation = allocate_long_series(gauntlet_plan, total_requested)
                low, high = min(allocation.values()), max(allocation.values())
                interval = str(low) if low == high else f'{low}–{high}'
                st.caption(f'Execução prevista: {total_requested:,} partidas auditadas em {ready} '
                           f'confronto(s), {interval} por adversário.'.replace(',', '.'))
            elif not use_long_series:
                st.caption(f"Execução prevista: {ready * int(gauntlet_games)} partidas "
                           f"auditadas em {ready} confronto(s).")
        except (requests.RequestException, ValueError, TypeError, KeyError, RuleError) as exc:
            st.error(f'Falha na verificação do meta: {exc}')
    else:
        st.info('Escolha pelo menos um deck adversário para montar a série.')
    gauntlet_ready = gauntlet_plan['ready'] if gauntlet_plan else 0
    count = total_requested if use_long_series else gauntlet_ready * int(gauntlet_games)
    can_run_gauntlet = ((0 < gauntlet_ready <= count <= MAX_LONG_SERIES_GAMES) if use_long_series
                         else (0 < count <= MAX_TOTAL_GAMES))
    if gauntlet_ready:
        st.info(f'{gauntlet_plan["ready"]} confronto(s) disponível(is). Os decks pendentes serão ignorados, não contam como derrota.')
    if use_long_series and 0 < count < gauntlet_ready:
        st.warning(f'Escolha pelo menos {gauntlet_ready} partidas para incluir todos os adversários compatíveis.')
    if not use_long_series and count > MAX_TOTAL_GAMES:
        suggested = max((n for n in gauntlet_sizes if n * gauntlet_ready <= MAX_TOTAL_GAMES), default=None)
        detail = (f' Selecione {suggested} ou menos em Partidas por adversário compatível.'
                  if suggested else ' Selecione menos adversários.')
        st.warning(f'Limite do modo por adversário: {MAX_TOTAL_GAMES} partidas. '
                   f'Esta configuração pede {count}.' + detail + ' Ou escolha Total da série.')
    if st.button('▶ Simular apenas os confrontos compatíveis', use_container_width=True,
                 disabled=not can_run_gauntlet, key='run_gauntlet_v093'):
        if use_long_series and not LONG_SERIES_LOCK.acquire(blocking=False):
            st.info('Já tem uma série longa rodando neste servidor. Tente novamente quando ela terminar.')
        else:
            try:
                st.session_state.pop('gauntlet_report_v093', None)
                bar = st.progress(0, text='Preparando confrontos auditados…')
                last_shown = [0]
                series_started = monotonic()
                def update_gauntlet(done, expected):
                    if expected and (not use_long_series or done == expected or done-last_shown[0] >= 100):
                        last_shown[0] = done
                        msg = f'{done:,}/{expected:,} partidas processadas'.replace(',', '.')
                        if use_long_series and 0 < done < expected and done >= 1000:
                            left_seconds = round((monotonic()-series_started) * (expected-done)/done)
                            if left_seconds >= 60:
                                msg += f' · faltam cerca de {(left_seconds+30)//60} min'
                            elif left_seconds > 0:
                                msg += f' · faltam cerca de {left_seconds} s'
                        bar.progress(min(1.0, done/expected), text=msg)
                options = dict(seed=int(gauntlet_seed), agent_mode=agent_mode,
                               include_mirror=bool(include_mirror), progress=update_gauntlet)
                if use_long_series:
                    output = run_long_gauntlet(
                        gauntlet_player, gauntlet_field, cards, gauntlet_data,
                        total_games=total_requested, **options)
                else:
                    output = run_meta_gauntlet(
                        gauntlet_player, gauntlet_field, cards, gauntlet_data,
                        games_per_opponent=int(gauntlet_games), **options)
                st.session_state['gauntlet_report_v093'] = {
                    'request': gauntlet_request, 'report': output}
                completed_count = output['completed']
                bar.progress(min(1.0, completed_count/count),
                             text=f'{completed_count:,}/{count:,} concluídas'.replace(',', '.'))
            except (RuleError, UnsupportedEffect, ValueError, IndexError,
                    TypeError, KeyError, AttributeError, RuntimeError) as exc:
                st.error(f'Não foi possível concluir a série: {type(exc).__name__}: {exc}')
                st.session_state['gauntlet_failure_v0933'] = {
                    'kind': 'technical_gauntlet_failure',
                    'version': VERSION,
                    'agent_mode': agent_mode,
                    'request': gauntlet_request,
                    'error_type': type(exc).__name__,
                    'error_message': str(exc)[:500],
                }
            else:
                st.session_state.pop('gauntlet_failure_v0933', None)
            finally:
                if use_long_series:
                    LONG_SERIES_LOCK.release()
    last_failure = st.session_state.get('gauntlet_failure_v0933')
    if last_failure and last_failure['request'] == gauntlet_request:
        st.download_button('⬇️ Baixar diagnóstico de falha da simulação',
            data=json.dumps(last_failure, ensure_ascii=False, indent=2),
            file_name='diagnostico_erro_simulacao_v0933.json',
            mime='application/json', key='gauntlet_failure_download_v0933',
            use_container_width=True)
    saved_gauntlet = st.session_state.get('gauntlet_report_v093')
    if saved_gauntlet and saved_gauntlet['request'] == gauntlet_request:
        gauntlet_report = saved_gauntlet['report']
        st.markdown('#### Resultado por adversário')
        st.dataframe(series_rows(gauntlet_report),width='stretch',hide_index=True)
        g1,g2 = st.columns(2, gap='small')
        g1.metric('Partidas técnicas concluídas', gauntlet_report['completed'])
        g2.metric('Falhas', gauntlet_report['failed'])
        k1,k2=st.columns(2,gap='small')
        k1.metric('Partidas tentadas',gauntlet_report.get('attempted',gauntlet_report['completed']))
        k2.metric('Previstas e não executadas',gauntlet_report.get('not_attempted',0))
        if gauntlet_report.get('engine_error_pairs'):
            st.warning(f'{gauntlet_report["engine_error_pairs"]} confronto(s) não puderam iniciar por erro do motor.')
        if gauntlet_report['overall_win_rate'] is not None:
            st.metric('Vitórias nos confrontos executados',
                      f'{gauntlet_report["overall_win_rate"]:.1f}%')
        if gauntlet_report.get('format') == 'long_aggregate':
            planned = gauntlet_report['configured']
            remaining = gauntlet_report['not_attempted']
            if remaining or gauntlet_report['failed']:
                st.warning(f'Série parcial: {planned:,} previstas, {remaining:,} não executadas e '
                           f'{gauntlet_report["failed"]:,} falhas.'.replace(',', '.'))
            st.caption('O relatório da série longa guarda resultados, sementes e falhas por adversário, '
                       'não o replay individual de cada partida.')
        st.caption(gauntlet_report['overall_rate_note'])
        render_comparison_metrics(gauntlet_report,heading='📊 Ritmo da série, quem começou e uso de cartas',expanded=True)
        valid_rows={row['slug']:row for row in gauntlet_report['results'] if row.get('completed',0)}
        if valid_rows:
            selected_stats=st.selectbox('Detalhar confronto',list(valid_rows),
                format_func=lambda slug:valid_rows[slug]['name'],key='gauntlet_matchup_detail')
            render_comparison_metrics(valid_rows[selected_stats],heading='Indicadores deste adversário')

        st.download_button('⬇️ Baixar relatório da série (JSON)',
            data=json.dumps(gauntlet_report, ensure_ascii=False, indent=2),
            file_name='meu_deck_vs_meta_v093.json', mime='application/json',
            use_container_width=True, key='download_gauntlet_v093')
    elif saved_gauntlet:
        st.info('A configuração mudou desde o último teste. Execute novamente para atualizar os resultados.')



if current_view == 'Duelo':
    st.markdown(section('Duelo contra um adversário',
        'Use seu deck editado contra uma lista rival.',
        'SIMULAR · UM ADVERSÁRIO'), unsafe_allow_html=True)
    player_payload = payload()
    st.subheader('Seu deck no duelo')
    st.text(f'{player_payload["name"].strip() or "Meu deck"} · {total()}/20 cartas'
            f' · Energia: {", ".join(player_payload["energy_types"]) or "não selecionada"}')
    st.caption('Esta é a lista atual de Meu deck, com todas as alterações, mesmo sem salvar. '
               'Escolher um deck do meta abaixo altera somente o adversário.')
    st.button('Voltar para editar Meu deck', key='duel_open_builder', on_click=go_to,
              args=('Meu deck',))
    with st.expander('Conferir as cartas do meu deck antes de rodar'):
        if player_payload['cards']:
            st.dataframe([{'Qtd.': n, 'Carta': by_id.get(cid, {}).get('name', cid), 'ID': cid}
                          for cid, n in player_payload['cards'].items()], hide_index=True)
        else:
            st.info('Nenhuma carta adicionada.')
    if total() != 20 or not player_payload['energy_types']:
        st.info('Para testar, complete as 20 cartas e selecione ao menos um tipo de energia em Meu deck.')
        st.stop()
    agent_mode = simulation_policy()
    st.subheader('Adversário')
    opponent_mode = st.radio('Deck adversário',
        ['Deck do meta','Importar JSON','Deck salvo na sessão','Espelhar meu deck (depuração)'],
        horizontal=False, key='opponent_mode')
    opponent_payload = None
    if opponent_mode == 'Deck do meta':
        selected_slug = st.selectbox('Escolha o adversário', list(DECKS),
                                     format_func=lambda slug: DECKS[slug]['name'],
                                     key='preset_opponent')
        opponent_payload = get_preset(selected_slug)
        st.markdown(library_summary(opponent_payload['name'], opponent_payload['energy_types'],
                                    opponent_payload.get('release_stage','catalog_only'),
                                    sum(opponent_payload['cards'].values())),
                    unsafe_allow_html=True)
        with st.expander('Ver cartas, fonte e opções da lista', expanded=False):
            audit_preset = verify_presets(cards)[selected_slug]
            if not audit_preset['ready_to_inspect']:
                st.error('IDs ausentes do catálogo: ' + ', '.join(audit_preset['missing_ids']))
            st.caption(opponent_payload['description'])
            st.markdown(f'[Consultar lista de origem]({opponent_payload["source"]}) '
                        f'· cartas verificadas até {opponent_payload["sample_through"]}.')
            st.dataframe([{'Qtd.': n, 'Carta': by_id[cid]['name'] if cid in by_id else cid,
                           'Expansão': cid.split('-')[0].upper(), 'ID': cid}
                          for cid,n in opponent_payload['cards'].items()],
                         use_container_width=True, hide_index=True)
            st.download_button('⬇️ Baixar lista do adversário',
                               json.dumps(opponent_payload,ensure_ascii=False,indent=2),
                               file_name=f'{selected_slug}.json',mime='application/json',
                               use_container_width=True)
            if st.button('🧩 Copiar este deck para Meu deck', use_container_width=True):
                try:
                    load_payload(opponent_payload)
                    open_route_after_rerun('Meu deck')
                except ValueError as exc:
                    st.error(f'Não foi possível copiar a lista: {exc}')
    elif opponent_mode == 'Importar JSON':
        opponent_file = st.file_uploader('Deck adversário exportado do TCG Pocket Lab (.json)',
                                         type=['json'], key='opponent_deck_json')
        if opponent_file is not None:
            if opponent_file.size > 100_000:
                st.error('Arquivo muito grande para ser um deck de 20 cartas.')
            else:
                try:
                    opponent_payload = parse_payload(json.loads(opponent_file.getvalue().decode('utf-8')))
                except (ValueError, UnicodeError, json.JSONDecodeError) as exc:
                    st.error(f'Deck adversário inválido: {exc}')
    elif opponent_mode == 'Deck salvo na sessão':
        names = list(st.session_state.saved_decks)
        if names:
            selected_name = st.selectbox('Escolher deck adversário',names)
            try:
                opponent_payload = parse_payload(st.session_state.saved_decks[selected_name])
            except ValueError as exc:
                st.error(f'Deck salvo inválido: {exc}')
        else:
            st.info('Nenhum deck foi salvo nesta sessão. Salve um na aba Meu deck ou importe JSON.')
    else:
        opponent_payload = parse_payload(player_payload)
        st.caption('Usa sua própria lista como adversária para depuração, não como previsão do metagame.')

    if opponent_payload is not None:
        try:
            with st.spinner('Verificando as cartas no catálogo de batalha...'):
                game_cards = fetch_gameplay_catalog()
            match_report = inspect_matchup(player_payload,opponent_payload,cards,game_cards)
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            st.error(f'Não foi possível conferir os dois decks: {exc}')
        else:
            left_r = match_report['player']
            right_r = match_report['opponent']
            preview_left = describe_selection(player_payload, 'Meu deck')
            preview_right = describe_selection(opponent_payload, 'Adversário')
            preview_comparison = compare_decks(preview_left, preview_right)
            st.markdown(matchup_preview(preview_left, preview_right),
                        unsafe_allow_html=True)
            if preview_comparison['warning']:
                st.warning(preview_comparison['warning'])
            c1,c2 = st.columns(2, gap='small')
            c1.metric('Meu deck — efeitos suportados',f'{left_r["supported"]}/{left_r["total"]}')
            c2.metric('Adversário — efeitos suportados',f'{right_r["supported"]}/{right_r["total"]}')
            for label, report in [('Meu deck',left_r),('Adversário',right_r)]:
                with st.expander(f'🔎 {label} — {report["unsupported"]} carta(s) sem suporte',
                                 expanded=report['unsupported']>0 or bool(report['issues'])):
                    st.caption(f'Energia: {", ".join(report["energy_types"])}; '
                               f'{report["total"]} cartas na lista.')
                    for issue in report['issues']:
                        st.warning(issue)
                    if report['cards']:
                        st.dataframe([{'Qtd.':x['quantity'],'Carta':x['name'],
                                       'Situação':x['status'], 'Motivo':x['reason']}
                                      for x in report['cards']],
                                     use_container_width=True, hide_index=True)
                        details = [
                            {'ID':x['id'], 'Carta':x['name'],
                             'Dados originais':json.dumps(x.get('source_details'),ensure_ascii=False,indent=2)}
                            for x in report['cards'] if x['reason'] and x.get('source_details')
                        ]
                        if details:
                            with st.expander('🧾 Conferir textos originais das cartas bloqueadas'):
                                st.caption('Registro do catálogo recebido pelo aplicativo; '
                                           'permite identificar diferenças de texto e versão.')
                                st.dataframe(details,use_container_width=True,hide_index=True)
                        for note in report.get('notes', []):
                            if note.startswith('A energia escolhida'):
                                st.warning(note)
                    else:
                        st.info('Adicione cartas na aba Meu deck.')
            st.download_button('⬇️ Exportar relatório de compatibilidade',
                               data=json.dumps(match_report,ensure_ascii=False,indent=2),
                               file_name='compatibilidade_decks_v08.json',
                               mime='application/json', use_container_width=True)
            st.divider()
            st.subheader('Simule uma partida e veja o histórico')
            st.caption('Execução apenas para depuração. A IA é básica, certas regras ainda '
                       'não estão modeladas e resultados não representam win rates reais.')
            player_id=describe_selection(player_payload,'Meu deck').get('recognized_preset')
            player_pending=DECKS.get(player_id,{}).get('simulation_blocked_reason','')
            opponent_id=describe_selection(opponent_payload,'Adversário').get('recognized_preset')
            opponent_pending=(opponent_payload.get('simulation_blocked_reason') or
                              DECKS.get(opponent_id,{}).get('simulation_blocked_reason',''))
            if match_report['technical_demo_ready'] and not (player_pending or opponent_pending):
                technical_seed = st.number_input('Semente do duelo',min_value=0,
                                                  value=20261116,key='technical_seed')
                if st.button('▶ Simular a lista atual e ver o replay', key='run_current_duel_replay',
                             type='primary', use_container_width=True):
                    try:
                        compiled_left = load_compiled_deck(player_payload,game_cards)
                        describe_compiled(compiled_left, player_payload['energy_types'], player_payload)
                        demo=play_fixture_match(
                            compiled_left,
                            load_compiled_deck(opponent_payload,game_cards),
                            seed=int(technical_seed),
                            energy_left=tuple(player_payload['energy_types']),
                            energy_right=tuple(opponent_payload['energy_types']),
                            line_map=evolution_line_map(game_cards),
                            agent_cls=MODE_AGENTS[agent_mode])
                        st.session_state['debug_trace']={
                            'agent_mode': agent_mode,
                            'seed':int(technical_seed), 'turns':demo.turn,
                            'winner':demo.winner,
                            'first_player':demo.first,
                            'energy_left':list(player_payload['energy_types']),
                            'energy_right':list(opponent_payload['energy_types']),
                            'events':demo.log, 'points':[p.points for p in demo.players],
                            'pilot_decisions':getattr(demo,'pilot_notes',[]),
                            'left':player_payload,'right':opponent_payload}
                    except (RuleError, UnsupportedEffect, ValueError, IndexError) as exc:
                        st.error(f'Partida técnica interrompida: {exc}')
                trace=st.session_state.get('debug_trace')
                if (trace and trace['left']==player_payload and trace['right']==opponent_payload
                        and trace.get('agent_mode')==agent_mode and trace['seed']==int(technical_seed)):
                    st.info(f'Depuração concluída: {trace["turns"]} meios-turnos; '
                            'veja o histórico abaixo. O resultado não estima competitividade.')
                    if trace.get('points') is not None:
                        p0,p1=trace['points']
                        winner_label='Empate' if trace['winner'] is None else ('Meu deck' if trace['winner']==0 else 'Adversário')
                        a,b,c=st.columns(3)
                        a.metric('Resultado',winner_label)
                        b.metric('Pontos (meu deck × rival)',f'{p0} × {p1}')
                        c.metric('Meios-turnos',trace['turns'])
                        one=ComparisonMetrics()
                        one.record(trace['events'],trace['turns'],False)
                        render_comparison_metrics({'completed':1,'comparison_metrics':one.report()},
                                                  heading='Ritmo e cartas usadas nesta partida')
                    render_pilot_notes(trace)
                    with st.expander('Histórico da partida',expanded=True):
                        st.caption(f'P0 (Meu deck): {", ".join(trace.get("energy_left", []))} · '
                                   f'P1 (Adversário): {", ".join(trace.get("energy_right", []))} · '
                                   f'Começou: P{trace.get("first_player", "?")}')
                        st.code('\n'.join(trace['events'][-250:]),language=None)
                    st.download_button('⬇️ Baixar replay JSON',
                                       json.dumps(trace,ensure_ascii=False,indent=2),
                                       file_name='duelo_debug.json',mime='application/json')
                elif trace:
                    st.info('A lista rival, seu deck, a IA ou a semente mudou. Rode uma nova partida para ver o replay da seleção atual.')
                from ismcts_trial_ui import render_ismcts_trial
                render_ismcts_trial(player_payload, opponent_payload, game_cards, int(technical_seed))
                st.divider()
                with st.expander('Comparar IAs · Recuo preditivo'):
                    from paired_comparison import render as render_comparison
                    render_comparison(st,player_payload,opponent_payload,game_cards,
                                      int(technical_seed),load_compiled_deck)
                with st.expander('Comparar Piloto de Ritmo com a Estratégica'):
                    st.caption('Só muda quem pilota Meu deck. As listas, o piloto rival, as sementes e a ordem inicial são iguais.')
                    pilot_runs=st.select_slider('Partidas por piloto',options=[32,64,128,256],value=128,key='pilot_ab_count')
                    pilot_spec=(player_payload,opponent_payload,int(technical_seed),int(pilot_runs))
                    if st.button('Rodar teste A/B do piloto',key='pilot_ab_run'):
                        try:
                            with st.spinner('Testando as duas políticas nas mesmas sementes…'):
                                report=compare_tempo_pilot(
                                    load_compiled_deck(player_payload,game_cards),load_compiled_deck(opponent_payload,game_cards),
                                    energy_left=tuple(player_payload['energy_types']),energy_right=tuple(opponent_payload['energy_types']),
                                    line_map=evolution_line_map(game_cards),games=int(pilot_runs),seed=int(technical_seed),
                                    left_payload=player_payload,right_payload=opponent_payload)
                                st.session_state['pilot_ab_result']=(pilot_spec,report)
                        except (RuleError,UnsupportedEffect,ValueError,IndexError,TypeError) as exc:
                            st.error(f'Teste A/B interrompido: {exc}')
                    saved_pilot=st.session_state.get('pilot_ab_result')
                    if saved_pilot and saved_pilot[0]==pilot_spec:
                        result_ab=saved_pilot[1]
                        st.dataframe([{'IA':title,'Concluídas':part['completed'],'Vitórias':part['outcomes']['left'],
                                       'Empates':part['outcomes']['draw'],'Falhas':part['failed'],
                                       'Vitórias começando':part['first_player_splits']['left_first']['left'],
                                       'Vitórias em segundo':part['first_player_splits']['right_first']['left']}
                                  for title,part in [('Estratégica',result_ab['control']),('Piloto de Ritmo',result_ab['pilot'])]],
                                     width='stretch',hide_index=True)
                        st.caption(f'{result_ab["paired"]} sementes válidas nos dois testes: '
                                   f'{result_ab["better"]} melhoraram, {result_ab["worse"]} pioraram e '
                                   f'{result_ab["equal"]} tiveram o mesmo resultado. O simulador não mede jogadas humanas.')
                        # Display without a nested expander for older versions of Streamlit.
                        st.download_button('Baixar A/B e replay (JSON)',json.dumps(result_ab,ensure_ascii=False),
                                           'piloto_ab.json',mime='application/json',key='pilot_ab_export')
                st.divider()
                st.subheader('🧪 Lotes auditados · v0.9')
                st.warning('Estes resultados medem o comportamento de uma IA experimental num '
                           'motor ainda incompleto. NÃO são probabilidades confiáveis de vitória no meta.')
                st.caption('A cada quatro partidas o teste alterna a posição dos decks e quem começa. '
                           'Cada ação é verificada; falhas são contabilizadas separadamente.')
                try:
                    verify_engine_compatibility()
                except RuleError as incompatibility:
                    st.error(str(incompatibility))
                    st.info('O lote fica bloqueado até os módulos do motor serem sincronizados.')
                batch_n = st.select_slider('Quantidade de partidas técnicas',
                      options=[25, 100, 250, 500, 1000], value=1000, key='batch_n_v09')
                batch_seed = st.number_input('Semente inicial do lote', min_value=0,
                      value=20261116, key='batch_seed_v09')
                if st.button('▶ Executar lote técnico com auditoria', key='run_batch_v09',
                             use_container_width=True):
                    bar = st.progress(0, text='Verificando as partidas...')
                    def update_batch_progress(done, expected):
                        bar.progress(min(done / expected, 1.0),
                                     text=f'{done}/{expected} partidas processadas')
                    try:
                        selected_left = player_payload
                        selected_right = opponent_payload
                        report_batch = run_technical_batch(
                            load_compiled_deck(selected_left, game_cards),
                            load_compiled_deck(selected_right, game_cards),
                            energy_left=tuple(selected_left['energy_types']),
                            energy_right=tuple(selected_right['energy_types']),
                            left_payload=selected_left, right_payload=selected_right,
                            line_map=evolution_line_map(game_cards),
                            games=int(batch_n), seed=int(batch_seed),
                            agent_mode=agent_mode,
                            progress=update_batch_progress)
                        st.session_state['technical_batch_v09'] = {
                            'left': selected_left, 'right': selected_right,
                            'agent_mode': agent_mode, 'report': report_batch}
                    except (RuleError, UnsupportedEffect, ValueError, IndexError, TypeError) as exc:
                        st.error(f'O lote foi interrompido (verifique a versão do motor): {exc}')
                    finally:
                        bar.empty()
                stored = st.session_state.get('technical_batch_v09')
                if (stored and stored['left'] == player_payload and stored['right'] == opponent_payload
                        and stored.get('agent_mode')==agent_mode
                        and stored['report']['configured']==int(batch_n)
                        and stored['report']['seed']==int(batch_seed)):
                    result = stored['report']
                    report_left, report_right = result['decks']['left'], result['decks']['right']
                    st.markdown('**Decks confirmados no lote**')
                    st.caption(f'Política usada nos dois lados: {result["agent_mode"]}')
                    st.caption(f'Esquerdo: {report_left["recognized_name"] or report_left["name"]} '
                               f'· {report_left["card_count"]} cartas · '
                               f'{", ".join(report_left["energy_types"])} · '
                               f'ID {report_left["signature"][:12]}')
                    st.caption(f'Direito: {report_right["recognized_name"] or report_right["name"]} '
                               f'· {report_right["card_count"]} cartas · '
                               f'{", ".join(report_right["energy_types"])} · '
                               f'ID {report_right["signature"][:12]}')
                    if result['matchup']['warning']:
                        st.warning(result['matchup']['warning'])
                    r1,r2,r3 = st.columns(3)
                    r1.metric('Partidas processadas',result['attempted'])
                    r2.metric('Sem falhas de estado',result['completed'])
                    r3.metric('Falhas detectadas',result['failed'])
                    if result['failed']:
                        st.error('Foram detectadas inconsistências. Não use os resultados até corrigi-las.')
                        with st.expander('Falhas e sementes para reprodução',expanded=True):
                            st.json(result['errors'])
                    elif result['completed'] == result['configured']:
                        st.success('As partidas completaram as verificações internas do motor. '
                                   'Ainda não foi validada a fidelidade às regras nem a força da IA.')
                    st.caption(f'Ações verificadas: {result["checked_actions"]:,} · '
                               f'Média: {result["average_half_turns"]} meios-turnos · '
                               f'Primeira semente: {result["seed"]}'.replace(',', '.'))
                    if result['completed']:
                        st.markdown(result_bars(
                            report_left['recognized_name'] or report_left['name'],
                            report_right['recognized_name'] or report_right['name'],
                            result['outcomes'], result['completed']),
                            unsafe_allow_html=True)
                    render_comparison_metrics(result,heading='Ritmo das partidas do duelo')
                    telemetry = result.get('telemetry', {})
                    if telemetry:
                        with st.expander('📊 Decisões e uso de cartas por deck', expanded=True):
                            indicators = [('turns','Turnos jogados'),('turns_without_attack','Turnos sem ataque'),
                                          ('attacks','Ataques executados'),('energy_attached','Energias anexadas'),
                                          ('evolutions','Evoluções'),('rare_candy','Doce Raro'),
                                          ('water_shuriken','Water Shuriken'),('nightmare_aura','Nightmare Aura'),
                                          ('deceptive_needle','Deceptive Needle'),('retreats','Recuos'),
                                          ('knockouts','Nocautes'),('switch_effects','Trocas por efeito')]
                            st.dataframe([{'Indicador':label,
                                           'Meu deck':telemetry['left']['counts'].get(metric,0),
                                           'Adversário':telemetry['right']['counts'].get(metric,0)}
                                          for metric,label in indicators],
                                         use_container_width=True,hide_index=True)
                            for side,label in [('left','Meu deck'),('right','Adversário')]:
                                attacks = telemetry[side].get('attacks_by_name',{})
                                st.caption(label + ' · ataques mais usados')
                                st.dataframe([{'Ataque':move,'Usos':n}
                                              for move,n in sorted(attacks.items(),key=lambda kv:(-kv[1],kv[0]))[:8]],
                                             use_container_width=True,hide_index=True)
                                trainers = telemetry[side].get('trainers_by_name', {})
                                st.caption(label + ' · Treinadores jogados')
                                st.dataframe([{'Treinador': name, 'Usos': n}
                                              for name, n in sorted(trainers.items(), key=lambda kv: (-kv[1], kv[0]))],
                                             use_container_width=True, hide_index=True)
                        st.caption('Um Treinador na lista pode não ser jogado: depende da compra, das condições do efeito e das decisões da IA.')
                    if result.get('duration_distribution'):
                        with st.expander('⏱️ Duração das partidas'):
                            st.dataframe([{'Meios-turnos':intervalo,'Partidas':qtde}
                                          for intervalo,qtde in result['duration_distribution'].items()],
                                         use_container_width=True,hide_index=True)
                    with st.expander('Contagem técnica de saídas da IA (não é win rate)',expanded=False):
                        st.dataframe([
                            {'Saída técnica':report_left['recognized_name'] or report_left['name'], 'Partidas':result['outcomes']['left']},
                            {'Saída técnica':report_right['recognized_name'] or report_right['name'], 'Partidas':result['outcomes']['right']},
                            {'Saída técnica':'Empate', 'Partidas':result['outcomes']['draw']}
                        ],use_container_width=True,hide_index=True)
                        st.write('Distribuição por quem começou:')
                        st.json(result['first_player_splits'])
                        st.write('Distribuição por posição P0/P1:')
                        st.json(result['seating_splits'])
                        st.caption('Não interprete essas contagens como chances de ganhar partidas reais.')
                    with st.expander('Identidade verificada em cada partida'):
                        st.caption('P0/P1 são posições; os IDs identificam a composição das cartas e os tipos de energia.')
                        st.dataframe([{
                            'Partida':r['round'], 'Semente':r['seed'],
                            'P0': ('Esquerdo' if r['p0_deck']==report_left['signature'] else 'Direito') if not result['matchup']['is_mirror'] else 'Espelhado',
                            'P1': ('Esquerdo' if r['p1_deck']==report_left['signature'] else 'Direito') if not result['matchup']['is_mirror'] else 'Espelhado',
                            'Começou':f'P{r["first_player"]}',
                            'Resultado':r['outcome'],
                            'Meios-turnos':r['half_turns'],
                        } for r in result['rounds']], use_container_width=True, hide_index=True)
                    if result.get('sample_replay'):
                        render_pilot_notes(result['sample_replay'])
                        with st.expander('Replay auditado — primeira partida'):
                            st.caption('Contém estados após cada ação: HP, dano, energias, Banco e pontos.')
                            sample = result['sample_replay']
                            st.caption(f'P0: {sample["p0_deck"]["recognized_name"] or sample["p0_deck"]["name"]} · '
                                       f'P1: {sample["p1_deck"]["recognized_name"] or sample["p1_deck"]["name"]}')
                            st.code('\n'.join(sample['events'][-250:]), language=None)
                            st.download_button('⬇ Baixar replay e estados (JSON)',
                                json.dumps(sample, ensure_ascii=False, indent=2),
                                file_name='replay_auditado_v09.json', mime='application/json',
                                use_container_width=True)
                    st.download_button('⬇ Baixar relatório do lote (JSON)',
                        json.dumps(result,ensure_ascii=False,indent=2),
                        file_name='lote_tecnico_v09.json', mime='application/json',
                        use_container_width=True)
                elif stored:
                    st.info('A configuração mudou. Execute um novo lote para testar a seleção atual.')
            else:
                st.warning('Duelo técnico bloqueado: ainda há cartas ou efeitos aguardando auditoria.')
                if player_pending:
                    st.info('Seu deck: '+player_pending)
                if opponent_pending:
                    st.info('Adversário: '+opponent_pending)
    else:
        st.info('Importe ou selecione um deck adversário para iniciar o diagnóstico.')


if current_view == 'Diagnóstico':
    st.subheader('Motor de regras e cobertura de cartas')
    st.caption('Pacote Refinar pelo Diagnóstico · Compare uma nova versão no Montador sem perder a original.')
    st.caption('Motor executável em testes técnicos; não é um simulador competitivo validado. A v1.0 ficará reservada para fidelidade e interface aprimoradas.')
    st.markdown('**Implementado:** mão inicial com Pokémon Básico, 20 cartas, banco de 3, compra, Zona com até três tipos de Energia, evolução, Doce Raro, recuo, ataques de dano fixo, fraqueza, nocaute, pontuação, IA Estratégica e Planejadora v0.9.15, lote auditado até 1.000 partidas, alternância de jogador inicial e replay por semente.')
    st.markdown('**Efeitos técnicos implementados:** Mega Altaria, Greninja, Hoopa ex, Mega Absol ex, Entei/Suicune (Legendary Pulse), Baxcalibur (Ice Maker), Magneton (Volt Charge), Charmeleon (Ignition), ataques Crystal Waltz, Blazing Beatdown, Crimson Dive e Diving Icicles (Chien-Pao ex), Stiffen (Frigibax), Hiking Trail, Mega Burning (Mega Blaziken ex), Tongue Whip (Heatmor), Sunny Scorching (Castform Forma Solar), Queimadura, Sudden Duplication (Frogadier), Shifting Stream (Greninja ex), Splash of Darkness (Mega Greninja ex), Soothing Shore, Slicing Snipe (Grovyle), Terminating Tail (Mega Sceptile ex), Jump Blues (Pheromosa), Double Headbutt (Furfrou), Serena’s Choice, Eviolite, Giant Cape, Inflatable Boat, Chingling, Darkrai ex, Swablu (Sono), Copycat, Cyrus, Mars, X Speed, Lucky Ice Pop, Lucky Egg, Deceptive Needle, Field Blower, Repel e Pokémon Center Lady. A correspondência é feita pelo texto registrado no catálogo.')
    st.warning('Ainda não são universais: ferramentas, estádios e ataques ainda não auditados; estratégia avançada e validação independente de fidelidade. Nocautes simultâneos de ataques agora são resolvidos em grupo e testados. Não trate os lotes técnicos como win rates reais.')
    st.divider()
    st.subheader('Auditoria do catálogo')
    audit=audit_core_cards(cards)
    a,b,c=st.columns(3)
    a.metric('Registros core',audit['records'])
    b.metric('Expansões',audit['expansions'])
    c.metric('IDs duplicados',audit['duplicates'])
    if audit['issues']:
        st.error(' | '.join(audit['issues']))
    else:
        st.success('Catálogo core passou nas verificações estruturais implementadas.')
    st.caption(f'Imagens ausentes: {audit["missing_images"]}. Core não inclui todas as artes alternativas.')
    if st.button('🔍 Baixar e comparar dados gameplay',use_container_width=True):
        try:
            with st.spinner('Consultando a base de combate PocketDecks...'):
                st.session_state.gameplay_data=fetch_gameplay_catalog()
        except Exception as exc:
            st.error(f'Não foi possível carregar a base gameplay: {exc}')
    gp=st.session_state.get('gameplay_data')
    if gp is not None:
        report=audit_gameplay_records(gp,cards)
        st.caption(f'Gameplay: {report["records"]} registros; {report["pokemon"]} Pokémon; {report["trainers"]} treinadores; {report["missing_from_gameplay"]} IDs do core ausentes.')
        if report['issues']:
            st.warning(' | '.join(report['issues']))
        else:
            st.success('Gameplay passou nas verificações estruturais e de IDs implementadas.')
        support = build_support_index(cards,gp)
        accepted = sum(item['status'] == 'supported' for item in support.values())
        ready = 0
        for slug in DECKS:
            preset = get_preset(slug)
            if not preset.get('simulation_blocked_reason'):
                ready += bool(inspect_deck(preset,cards,gp)['technical_demo_ready'])
        known, playable = st.columns(2)
        known.metric('Cartas reconhecidas pelo motor', f'{accepted}/{len(support)}')
        playable.metric('Decks liberados para teste', f'{ready}/{len(DECKS)}')
        st.caption('Cada ID cadastrado conta separadamente. Cobertura técnica não mede fidelidade competitiva.')
        st.subheader('Compatibilidade do seu deck')
        compiled, blocked=compile_deck(st.session_state.counts,gp)
        if not blocked:
            st.success('Todas as cartas selecionadas têm handlers cadastrados. Isso ainda não valida uma partida contra o meta.')
        else:
            st.info(f'{len(blocked)} pendência(s) impedem a simulação competitiva.')
            with st.expander('Ver cartas e regras pendentes'):
                for reason in blocked[:40]:
                    st.write('• '+reason)
                if len(blocked)>40: st.caption('Outras pendências omitidas para economizar espaço.')
    else:
        st.caption('Use o botão acima para baixar o catálogo de combate e conferir seu deck. A análise não é feita automaticamente para não tornar a tela inicial lenta.')
    st.divider()
    st.subheader('Teste técnico de execução')
    st.caption('Usa cartas fictícias de teste, sem relação com probabilidades de decks reais.')
    if st.button('▶️ Executar 100 partidas técnicas',use_container_width=True):
        with st.spinner('Testando o motor...'):
            diagnostic=run_smoke_checks(100)
        if diagnostic['errors']:
            st.error(f'{diagnostic["completed"]}/{diagnostic["attempted"]} partidas técnicas concluídas; falhas: {diagnostic["errors"]}')
        else:
            st.success(f'{diagnostic["completed"]}/{diagnostic["attempted"]} partidas técnicas concluídas sem exceções. Não representa win rate contra o meta.')

if current_view == 'Controle IA':
    from lab11 import render
    render(st)

if current_view == 'Sobre':
    st.markdown('**Fonte:** [PocketDecks v5](https://github.com/PocketDecks/pokemon-tcg-pocket-cards) — comunitária, não oficial; baseada em dados do Limitless.')
    st.markdown('**Versões da base:** `core` contém cartas distintas jogáveis (sem todas as variantes de arte); `gameplay` acrescenta dados de ataques, habilidades e treinadores. [Documentação de esquema](https://github.com/PocketDecks/pokemon-tcg-pocket-cards/blob/main/docs/payloads.md).')
    st.markdown('**Limitação central:** a leitura de texto de carta não executa automaticamente sua habilidade. Apenas handlers explicitamente auditados entram na simulação.')
    st.markdown('**Licença da base:** AGPL-3.0-or-later. Consulte a licença e os avisos de terceiros no repositório do PocketDecks antes de redistribuir os dados.')
    st.caption('URL do catálogo core:')
    st.code(URL)
    st.caption('URL do catálogo de batalha:')
    st.code(GAMEPLAY_URL)


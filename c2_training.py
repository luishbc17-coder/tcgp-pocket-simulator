"""Explicit C2 split for one run. Previous use is reported by the training UI."""
from training_center import signature

TRAIN = (
    'c2_lugia_ex_piplup_ex_c2',
    'c2_miraidon_ex_b3a_magnezone_b1a',
    'c2_hoopa_ex_b4_mega_absol_ex_b1',
    'c2_mega_delphox_ex_c2_greninja_a1',
    'c2_mega_kangaskhan_ex_b2_togekiss_c2',
    'c2_mega_lucario_ex_b3_lucario_a2',
)
CHECK = (
    'c2_milotic_ex_b3b_eevee_ex_a3b',
    'c2_mega_eelektross_ex_c2_eelektross_b4',
    'c2_mega_altaria_ex_b1_espeon_b3a',
    'c2_mega_charizard_y_ex_b1a_entei_ex_a4a',
)


def c2_groups(presets):
    return [presets[k] for k in TRAIN], [presets[k] for k in CHECK]


def prepare_c2(st, presets, pool, train_key, check_key):
    if not all(k in presets for k in TRAIN + CHECK):
        return
    train, check = ([signature(d) for d in group] for group in c2_groups(presets))
    if len(set(train + check)) != 10 or not set(train + check).issubset(pool):
        return
    if st.button('Preparar treino C2', key=train_key + '_c2',
                 help='Seleciona 6 decks para treinar e 4 para conferir o resultado. Você decide quando iniciar.'):
        st.session_state[train_key] = train
        st.session_state[check_key] = check

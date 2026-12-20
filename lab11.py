"""Isolated, opt-in paired evaluation for Streamlit."""
import gzip
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

import snapshot64

ROOT = Path(__file__).resolve().parent
SIZES = (8, 16, 32, 64, 128)


def read_snapshot(raw):
    if len(raw) > 32*1024**2:
        raise ValueError('Arquivo grande demais')
    spec = json.loads((ROOT/'manifest_ciclo62.json').read_text())
    data = snapshot64.verify(BytesIO(raw), spec)
    # Verified, frozen format. Only the initial list is needed, not the
    # hundreds of MB of historical training observations that follow it.
    with gzip.open(BytesIO(data[snapshot64.FILES['memory']])) as src:
        prefix = src.read(65536).decode('utf-8', errors='ignore')
    decks, _ = json.JSONDecoder().raw_decode(prefix.partition('"decks":')[2].lstrip())
    if len(decks) != 42:
        raise ValueError('Snapshot incompatível')
    return data, decks


def initialize_worker(raw):
    import reply_search as rs
    data, decks = read_snapshot(raw)
    with TemporaryDirectory() as folder:
        paths = []
        for name, content in data.items():
            path = Path(folder)/name
            path.write_bytes(content)
            paths.append(str(path))
        rs.preflight(ROOT, paths)
        compact = Path(folder)/'decks.json'
        compact.write_text(json.dumps(dict(decks=decks)))
        rs.init(str(compact), *paths[1:])
    return data, decks


def run(raw, deck, rival, count, seed):
    import reply_search as rs
    from control101 import ControlPilot
    if (count not in SIZES or not 0 <= seed <= 10**10 or
            not 0 <= deck < 42 or not 0 <= rival < 42 or deck == rival):
        raise ValueError('Invalid settings')
    _, decks = initialize_worker(raw)
    rows = []
    for offset in range(count):
        log = []
        def play(factory):
            return rs.common.run(deck, rival, seed, offset, 1, factory)[0][0]
        before = play(rs.Search)
        after = play(lambda line: ControlPilot(line, log))
        if len(log) > 1 or (not log and before != after):
            raise ValueError('Unexpected divergence')
        rows.append(dict(seed=seed, offset=offset, reference=before, candidate=after, decisions=log))
    result = rs.paired_summary(rows)
    result['ci_pp'] = [100*x for x in rs.paired_interval(result['up'], result['down'], count)]
    return dict(deck=decks[deck]['name'], rival=decks[rival]['name'], seed=seed,
                reference='6.6', candidate='10.1', summary=result, rows=rows)


def isolated(raw, settings):
    command = [sys.executable, str(Path(__file__).resolve()), *map(str, settings)]
    result = subprocess.run(command, input=raw, capture_output=True, timeout=180, check=True)
    return json.loads(result.stdout)


def render(st):
    st.subheader('Controle de adversário · Beta')
    st.caption('Compare a IA 10.1 com a 6.6 contra o mesmo rival estratégico. Cada par usa a mesma semente e a mesma posição inicial.')
    upload = st.file_uploader('Backup privado do ciclo 6.4 (.zip)', type=['zip'], key='snapshot11')
    if upload is None:
        st.session_state.pop('result11', None)
        st.info('Use o arquivo Backup_IA_v0101_Ciclo64.zip somente em uma instalação de confiança. Ele será enviado ao servidor do aplicativo para validação.')
        return
    raw = upload.getvalue()
    try:
        _, decks = read_snapshot(raw)
    except (ValueError, BadZipFile, OSError, RuntimeError, EOFError):
        st.error('O arquivo não corresponde ao backup validado do ciclo 6.4.')
        return
    names = [d['name'] for d in decks]
    deck = st.selectbox('Seu deck', range(len(names)), format_func=names.__getitem__, index=7)
    rival = st.selectbox('Rival', [i for i in range(len(names)) if i != deck], format_func=names.__getitem__)
    count = st.selectbox('Pares de partidas', SIZES, index=1)
    seed = st.number_input('Semente inicial', min_value=0, max_value=10**10, value=5600000000, step=1)
    key = (deck, rival, count, seed)
    if st.button('Comparar as duas IAs', type='primary'):
        st.session_state.pop('result11', None)
        try:
            with st.spinner(f'Simulando {2*count} partidas…'):
                st.session_state['result11'] = (key, isolated(raw, key))
        except (subprocess.SubprocessError, OSError, ValueError):
            st.error('A simulação não terminou. Tente uma amostra menor ou confira o motor instalado.')
    saved = st.session_state.get('result11')
    if saved and saved[0] == key:
        result = saved[1]
        s = result['summary']
        st.metric('Diferença de vitórias', f"{s['delta_pp']:+.2f} p.p.")
        st.write(f"10.1 ganhou {s['candidate_wins']} de {count}. A 6.6 ganhou {s['reference_wins']} de {count}.")
        lo, hi = s['ci_pp']
        st.caption(f'Intervalo aproximado de 95% de {lo:+.2f} a {hi:+.2f} p.p. Empates contam como não vitória. Amostra exploratória.')
        st.download_button('Baixar resultados por partida', json.dumps(result, ensure_ascii=False, indent=2),
                           'controle11.json', 'application/json')


if __name__ == '__main__':
    print(json.dumps(run(sys.stdin.buffer.read(), *map(int, sys.argv[1:]))))

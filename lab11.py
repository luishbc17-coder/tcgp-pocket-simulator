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



BUNDLE_SHA = '0c5ce9519fc507a25a5a93d80e2b786ca63f075dc8dc050f6d3981e64bf10929'


def unpack(raw):
    from hashlib import sha256
    from zipfile import ZipFile
    if sha256(raw).hexdigest() != BUNDLE_SHA:
        return raw, None
    with ZipFile(BytesIO(raw)) as archive:
        return archive.read('backup.zip'), json.loads(archive.read('energia.json'))


def pilot102(model):
    """Build a worker-local policy with no shared weights between sessions."""
    import numpy as np
    import development_model as dm
    from control101 import ControlPilot
    from action_learning import legal
    from energy_search8 import mc, rs, TRIGGERS, FEATURES, vector, challenger

    class Energy(ControlPilot):
        energy_done = False

        def select_energy_target(self, p):
            prior = super().select_energy_target(p)
            if self.energy_done:
                return prior
            b = self._context_battle
            opts = dm.choices(self, b, p, prior)
            if not opts:
                return prior
            self.energy_done = True
            value, selected = max(((float(np.dot(model['weights'], v)), m) for m, v in opts if legal(b, p, 'energy', m)), key=lambda x: x[0], default=(-99, prior))
            return selected if value >= model['cutoff'] else prior

    class Planner(Energy):
        limit = 3

        def _coordinate_action(self, b, kind, proposed):
            history = self.log_search
            if kind != 'retreat' or not history or len(history) >= self.limit or (b.turn <= history[-1]['turn']):
                return super()._coordinate_action(b, kind, proposed)
            self.log_search = []
            try:
                return super()._coordinate_action(b, kind, proposed)
            finally:
                history.extend(self.log_search)
                self.log_search = history

    class Reserve(Planner):

        def __init__(self, line):
            super().__init__(line)
            self.audit = []

        def _coordinate_action(self, b, kind, proposed):
            m = super()._coordinate_action(b, kind, proposed)
            if kind != 'energy' or m is None or self.audit or b.finished:
                return m
            side = b.current
            p, o = (b.players[side], b.players[1 - side])
            if m is p.active or len(p.bench) < 2 or (not p.selected_energy) or (not rs.legal(b, p, kind, m)):
                return m
            board = p.all_in_play()
            if any((a.ability in TRIGGERS for a in board)):
                return m
            a = p.active
            if not a.damage and self._threat(b, a, o) < a.max_hp:
                return m
            old = rs.index_of(p, m)
            routes = {k: dict(zip(FEATURES, vector(self, b, p, kind, x), strict=True)) for k, x in enumerate(board) if (k or k == old) and rs.legal(b, p, kind, x)}
            other = challenger(routes, old)
            if other is None:
                return m
            ctx, belief = mc._hypotheses(b, side, rs.pool)
            if not belief:
                return m
            seed = mc._seed(b, side) ^ 8705
            values = {old: [], other: []}
            for n in range(rs.SAMPLES):
                for k in values:
                    sim = mc.sampled_battle(b, side, ctx, belief, seed + n * 104729)
                    values[k].append(mc.continuation(sim, side, kind, k, self.line_map, rs.weights, 2))
            new = rs.choose(values, old)
            if min(old, new, other) <= 0:
                raise ValueError('Invalid reserve')
            self.audit.append([b.turn, old, new, other, values])
            return board[new]

    return Reserve


def run(raw, deck, rival, count, seed):
    import reply_search as rs
    from control101 import ControlPilot
    if (count not in SIZES or not 0 <= seed <= 10**10 or
            not 0 <= deck < 42 or not 0 <= rival < 42 or deck == rival):
        raise ValueError('Invalid settings')
    backup, model = unpack(raw)
    _, decks = initialize_worker(backup)
    candidate = pilot102(model) if model is not None else None
    rows = []
    for offset in range(count):
        log = []
        def play(factory):
            return rs.common.run(deck, rival, seed, offset, 1, factory)[0][0]
        if candidate is None:
            before = play(rs.Search)
            after = play(lambda line: ControlPilot(line, log))
            if len(log) > 1 or (not log and before != after):
                raise ValueError('Unexpected divergence')
        else:
            before = play(ControlPilot)
            def factory(line):
                pilot = candidate(line)
                pilot.audit = log
                return pilot
            after = play(factory)
        rows.append(dict(seed=seed, offset=offset, reference=before, candidate=after, decisions=[] if candidate else log, reserve_checks=len(log) if candidate else 0))
    result = rs.paired_summary(rows)
    result['ci_pp'] = [100*x for x in rs.paired_interval(result['up'], result['down'], count)]
    return dict(deck=decks[deck]['name'], rival=decks[rival]['name'], seed=seed,
                reference='v0.10.1' if candidate else '6.6', candidate='v0.10.2' if candidate else '10.1', summary=result, rows=rows)


def isolated(raw, settings):
    command = [sys.executable, str(Path(__file__).resolve()), *map(str, settings)]
    result = subprocess.run(command, input=raw, capture_output=True, timeout=180, check=True)
    return json.loads(result.stdout)


def render(st):
    st.subheader('Controle IA · v0.10.2')
    st.caption('Compare a v0.10.2 com a v0.10.1 usando a mesma semente e posição inicial. A nova IA planeja recuos e distribui energia entre reservas.')
    st.info('Envie IA_Privada_v0102.zip sem descompactar. O backup antigo do ciclo 6.4 mantém a comparação 10.1 × 6.6. Use apenas um servidor de confiança, pois o arquivo será enviado para processamento.')
    upload = st.file_uploader('Pacote privado da IA (.zip)', type=['zip'], key='snapshot11')
    if upload is None:
        st.session_state.pop('result11', None)
        return
    raw = upload.getvalue()
    try:
        backup, model = unpack(raw)
        _, decks = read_snapshot(backup)
    except (ValueError, BadZipFile, OSError, RuntimeError, EOFError, KeyError):
        st.session_state.pop('result11', None)
        st.error('Arquivo incompatível. Use o pacote original da v0.10.2 ou o backup do ciclo 6.4.')
        return
    modern = model is not None
    st.success('v0.10.2 × v0.10.1' if modern else 'Comparação anterior · 10.1 × 6.6')
    names = [d['name'] for d in decks]
    deck = st.selectbox('Seu deck', range(len(names)), format_func=names.__getitem__, index=7)
    rival = st.selectbox('Rival', [i for i in range(len(names)) if i != deck], format_func=names.__getitem__)
    count = st.selectbox('Pares de partidas', SIZES, index=1)
    seed = st.number_input('Semente inicial', min_value=0, max_value=10**10, value=5600000000, step=1)
    key = (deck, rival, count, seed, modern)
    if st.button('Comparar as duas IAs', type='primary'):
        st.session_state.pop('result11', None)
        try:
            with st.spinner(f'Simulando {2*count} partidas…'):
                st.session_state['result11'] = (key, isolated(raw, key[:4]))
        except (subprocess.SubprocessError, OSError, ValueError):
            st.error('A simulação não terminou. Tente uma amostra menor ou confira o motor instalado.')
    saved = st.session_state.get('result11')
    if saved and saved[0] == key:
        result = saved[1]
        s = result['summary']
        st.metric('Diferença de vitórias', f"{s['delta_pp']:+.2f} p.p.")
        st.write(f"{result['candidate']} ganhou {s['candidate_wins']} de {count}. A {result['reference']} ganhou {s['reference_wins']} de {count}.")
        lo, hi = s['ci_pp']
        st.caption(f'Intervalo aproximado de 95% de {lo:+.2f} a {hi:+.2f} p.p. Empates contam como não vitória. Amostra exploratória.')
        st.download_button('Baixar resultados por partida', json.dumps(result, ensure_ascii=False, indent=2),
                           'controle102.json' if modern else 'controle11.json', 'application/json')


if __name__ == '__main__':
    print(json.dumps(run(sys.stdin.buffer.read(), *map(int, sys.argv[1:]))))

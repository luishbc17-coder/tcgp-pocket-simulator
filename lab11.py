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
            target = selected if value >= model['cutoff'] else prior
            if target is not prior:
                self.events.append((b.turn, 'Energia', prior.card.name, target.card.name))
            return target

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
            self.events = []

        def _coordinate_action(self, b, kind, proposed):
            size = len(self.log_search)
            m = super()._coordinate_action(b, kind, proposed)
            if len(self.log_search) > size:
                event = self.log_search[-1]
                if event['prior'] != event['chosen']:
                    board = b.players[b.current].all_in_play()
                    self.events.append((b.turn, 'Recuo', board[event['prior']].card.name,
                                        board[event['chosen']].card.name))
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
            if old != new:
                self.events.append((b.turn, 'Energia no banco', m.card.name, board[new].card.name))
            return board[new]

    return Reserve


def protection(base):
    """One extra two-turn search when a valuable attacker is in danger."""
    import reply_search as rs

    class Guard(base):
        def __init__(self, line):
            super().__init__(line)
            self.guard = []

        def _coordinate_action(self, b, kind, proposed):
            prior = super()._coordinate_action(b, kind, proposed)
            if kind != 'retreat' or self.guard or b.finished or prior is not None:
                return prior
            p, foe = b.players[b.current], b.players[1-b.current]
            if not p.bench or not rs.legal(b, p, kind, p.bench[0]):
                return prior
            a = p.active
            if a.card.points < 2 and foe.points + a.card.points < 3 and len(a.energy) < 2:
                return prior
            if not p.item_locked and any(c.effect == 'x_speed' for c in p.playable_hand()):
                return prior
            routes = self._routes(b, p, foe, cards=False)
            current = routes[0]
            if current['ko'] or not current['danger']:
                return prior
            safe = [r['index'] for r in routes[1:] if not r['danger'] or r['finish']]
            if not safe:
                return prior
            side = b.current
            context, belief = rs._hypotheses(b, side, rs.pool)
            if not belief:
                return prior
            seed = rs._seed(b, side) ^ 0x2401
            values = {k: [] for k in [0, *safe]}
            for n in range(rs.SAMPLES):
                for k in values:
                    sim = rs.sampled_battle(b, side, context, belief, seed+n*104729)
                    values[k].append(rs.continuation(sim, side, kind, k or None, self.line_map, rs.weights, 2))
            chosen = rs.choose(values, 0)
            self.guard.append(dict(turn=b.turn, active=a.card.name, points=a.card.points,
                                   opponent=foe.points, chosen=chosen, hp=current['hp'],
                                   threat=current['threat'], target=routes[chosen]['name']))
            return rs.resolve_target(p, tuple(p.all_in_play()), chosen)
    return Guard


def run(raw, deck, rival, count, seed, guard=0):
    import reply_search as rs
    from control101 import ControlPilot
    if (count not in SIZES or not 0 <= seed <= 10**10 or
            not 0 <= deck < 42 or not 0 <= rival < 42 or deck == rival):
        raise ValueError('Invalid settings')
    backup, model = unpack(raw)
    _, decks = initialize_worker(backup)
    candidate = pilot102(model) if model is not None else None
    if guard not in (0, 1) or (guard and candidate is None):
        raise ValueError('Invalid comparison')
    baseline = candidate if guard else ControlPilot
    if guard:
        candidate = protection(candidate)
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
            before = play(baseline)
            pilots = []
            def factory(line):
                pilot = candidate(line)
                pilots.append(pilot)
                pilot.audit = log
                return pilot
            after = play(factory)
        row = dict(seed=seed, offset=offset, reference=before, candidate=after,
                   decisions=[] if candidate else log, reserve_checks=len(log) if candidate else 0)
        if candidate:
            pilot = pilots[0]
            row['changes'] = pilot.events
            row['protection'] = getattr(pilot, 'guard', [])
            if guard and not any(e['chosen'] for e in pilot.guard) and before != after:
                raise ValueError('Unexpected divergence')
        rows.append(row)
    result = rs.paired_summary(rows)
    result['ci_pp'] = [100*x for x in rs.paired_interval(result['up'], result['down'], count)]
    return dict(deck=decks[deck]['name'], rival=decks[rival]['name'], seed=seed,
                reference='v0.10.2' if guard else ('v0.10.1' if candidate else '6.6'),
                candidate='Proteção beta' if guard else ('v0.10.2' if candidate else '10.1'), summary=result, rows=rows)


def isolated(raw, settings):
    command = [sys.executable, str(Path(__file__).resolve()), *map(str, settings)]
    result = subprocess.run(command, input=raw, capture_output=True, timeout=180, check=True)
    return json.loads(result.stdout)


def render(st):
    st.subheader('Controle IA · v0.10.5')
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
    guard = modern and st.checkbox('Testar proteção de atacantes contra a v0.10.2', value=False)
    if guard:
        st.warning('Experimento opcional. A IA reavalia uma vez se vale salvar um atacante em perigo. Em 6.888 pares, recuperou 4 vitórias e perdeu 7. Sem ganho confirmado.')
    else:
        st.caption('v0.10.2 × v0.10.1' if modern else 'Comparação anterior · 10.1 × 6.6')
    names = [d['name'] for d in decks]
    deck = st.selectbox('Seu deck', range(len(names)), format_func=names.__getitem__, index=7)
    options = [i for i in range(len(names)) if i != deck]
    rivals = st.multiselect('Rivais', options, default=options[:1],
                            format_func=names.__getitem__, max_selections=5)
    count = st.selectbox('Pares por rival', SIZES, index=1)
    seed = st.number_input('Semente inicial', min_value=0, max_value=10**10, value=5600000000, step=1)
    total = count * len(rivals)
    key = (deck, tuple(rivals), count, seed, modern, guard)
    if not rivals or total > 128:
        st.warning('Selecione de 1 a 5 rivais e até 128 pares no total.')
        return
    st.caption(f'{total} pares · {2*total} partidas. Cada rival usa as mesmas sementes nas duas IAs.')
    if st.button('Comparar as duas IAs', type='primary'):
        st.session_state.pop('result11', None)
        results = []
        bar = st.progress(0)
        try:
            for i, rival in enumerate(rivals):
                with st.spinner(f'{i+1}/{len(rivals)} · {names[rival]}'):
                    results.append(isolated(raw, (deck, rival, count, seed, int(guard))))
                bar.progress((i+1)/len(rivals))
        except (subprocess.SubprocessError, OSError, ValueError):
            st.error('A comparação não terminou. Tente menos pares por rival.')
            return
        finally:
            bar.empty()
        st.session_state['result11'] = (key, results)
    saved = st.session_state.get('result11')
    if not saved or saved[0] != key:
        return
    results = saved[1]
    first = results[0]
    st.subheader(f"{first['deck']} · {first['candidate']} × {first['reference']}")
    up = sum(r['summary']['up'] for r in results)
    down = sum(r['summary']['down'] for r in results)
    st.metric('Diferença na taxa de vitória', f'{100*(up-down)/total:+.2f} p.p.')
    st.write(f'{up} vitórias recuperadas · {down} perdidas · {total-up-down} pares sem mudança no indicador de vitória.')
    table = []
    for result in results:
        s = result['summary']
        lo, hi = s['ci_pp']
        table.append({'Rival': result['rival'], result['reference']: s['reference_wins'],
                      result['candidate']: s['candidate_wins'], 'Saldo': s['up']-s['down'],
                      'Diferença (p.p.)': round(s['delta_pp'], 2),
                      'IC 95% (p.p.)': f'{lo:+.2f} a {hi:+.2f}'})
    st.dataframe(table, hide_index=True)
    st.caption(f'Vitórias em {count} pares por rival. Empate conta como não vitória. Intervalos aproximados por rival, sem ajuste para várias comparações. Amostra exploratória.')
    if modern:
        details(st, results)
    st.download_button('Baixar resultados por partida', json.dumps(results if len(results)>1 else first,
                       ensure_ascii=False, indent=2), 'controle105.json', 'application/json')


def details(st, results):
    st.subheader('Decisões por partida')
    st.caption('As mudanças mostram a proposta inicial e a escolha da candidata. Uma vitória pode depender de várias decisões.')
    filtered = st.checkbox('Somente partidas com vitória recuperada ou perdida', value=False)
    labels = {'left': 'Vitória', 'right': 'Derrota', 'draw': 'Empate'}
    entries = []
    for result in results:
        for row in result['rows']:
            a, b = row['reference'], row['candidate']
            changed = (a == 'left') != (b == 'left')
            if filtered and not changed:
                continue
            events = [f'T{turn} · {kind} · {src} → {dst}' for turn, kind, src, dst in row['changes']]
            for g in row['protection']:
                action = 'recuou para ' + g['target'] if g['chosen'] else 'ficou em campo'
                events.append(f"T{g['turn']} · {g['active']} {action} · {g['hp']} PV, ameaça estimada de {g['threat']}, {g['points']} ponto(s) em risco, adversário com {g['opponent']}")
            if events or changed:
                entries.append({'Rival': result['rival'], 'Semente': row['seed']+row['offset'],
                                'Referência': labels[a], 'Candidata': labels[b],
                                'Decisões': ' | '.join(events) or 'Sem alteração registrada nessas etapas'})
    if entries:
        for e in entries:
            with st.expander(f"{e['Rival']} · {e['Semente']} · {e['Referência']} → {e['Candidata']}"):
                st.write(e['Decisões'])
    else:
        st.caption('Nenhuma decisão ou mudança de vitória para o filtro atual.')


if __name__ == '__main__':
    print(json.dumps(run(sys.stdin.buffer.read(), *map(int, sys.argv[1:]))))

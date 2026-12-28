"""Session-local paired comparison. Only the user's agent changes."""
import hashlib
import json
from time import perf_counter
from batch_runner import MODE_AGENTS, run_technical_batch
from gameplay_catalog import evolution_line_map
from visual_theme import VERSION


def identity(left, right, catalog, seed, mode):
    raw = json.dumps([VERSION, left, right, catalog, seed, mode],
                     ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def compare(left, right, catalog, seed, mode, games, compile_list, previous=None):
    from tools.transfer108 import Mobility
    if mode not in ("strategic", "planning") or games not in (32, 64, 128, 256):
        raise ValueError("Configuração inválida")
    key = identity(left, right, catalog, seed, mode)
    reuse = previous if previous and previous["key"] == key else None
    n = min(games, len(reuse["pairs"])) if reuse else 0
    pairs = reuse["pairs"][:n] if reuse else []
    reference = MODE_AGENTS[mode]

    class Candidate(Mobility, reference):
        pass

    times = []
    if games > n:
        a, b = compile_list(left, catalog), compile_list(right, catalog)
        lines = evolution_line_map(catalog)
        arms = []
        for factory in (reference, Candidate):
            records = {}

            def record(s, i, outcome, notes):
                records[s] = (outcome, sum(str(x.get("choice","")).startswith("retreat:")
                                            for x in notes))

            start = perf_counter()
            report = run_technical_batch(a, b, energy_left=tuple(left["energy_types"]),
                energy_right=tuple(right["energy_types"]), left_payload=left, right_payload=right,
                games=games-n, seed=seed, round_offset=n, line_map=lines,
                agent_modes=(mode,mode), agent_factories=(factory,reference),
                policy_ids=(mode if factory is reference else mode+"_predictive",mode),
                keep_replay=False, collect_details=False, experience_sink=record)
            times.append(1000*(perf_counter()-start)/(games-n))
            if (report["failed"] or report["completed"] != games-n or
                    set(records) != set(range(seed+n, seed+games))):
                raise ValueError("Lote incompleto. O resultado anterior foi preservado.")
            arms.append(records)
        for k in range(seed+n, seed+games):
            pairs.append(dict(seed=k, base=arms[0][k][0], candidate=arms[1][k][0],
                              retreats=arms[1][k][1]))
    gained = [p["seed"] for p in pairs if p["candidate"]=="left" and p["base"]!="left"]
    lost = [p["seed"] for p in pairs if p["candidate"]!="left" and p["base"]=="left"]
    return dict(key=key, version=VERSION, mode=mode, reference=reference.__name__,
                candidate="transfer108.Mobility", seed=seed, games=games, reused=n,
                left=left, right=right, pairs=pairs, gained=gained, lost=lost,
                delta_pp=100*(len(gained)-len(lost))/games, new_ms_per_game=times)


def render(st, left, right, catalog, seed, compile_list):
    st.subheader("Comparar IAs")
    st.caption("Apenas Meu deck muda de piloto. O rival mantém a referência. "
               "As duas versões usam as mesmas sementes e alternam quem começa.")
    modes = {"strategic":"Estratégica", "planning":"Planejadora v0.9.14"}
    mode = st.radio("IA de referência", list(modes), format_func=modes.get,
                    horizontal=True, key="ab11_mode")
    st.caption("A candidata combina a referência com recuo preditivo experimental. "
               "O teste é independente da IA do duelo e não altera o padrão.")
    games = st.select_slider("Partidas por IA", [32,64,128,256], value=64, key="ab11_n")
    st.caption(f"Semente inicial {seed}. Aumente a amostra para aproveitar os pares já calculados.")
    state = st.session_state
    if st.button("Comparar com recuo preditivo", key="ab11_go", type="primary"):
        try:
            with st.spinner("Comparando partidas…"):
                result = compare(left,right,catalog,seed,mode,games,compile_list,state.get("ab11_pool"))
                if result["reused"] < games:
                    state["ab11_pool"] = result
                state["ab11_report"] = result
        except (ValueError, RuntimeError, IndexError, TypeError, KeyError) as exc:
            st.error(f"Comparação interrompida. {exc}")
            return
    r = state.get("ab11_report")
    if not r:
        return
    if r["games"] != games or r["key"] != identity(left,right,catalog,seed,mode):
        st.info("A seleção mudou. Execute a comparação para atualizar os resultados.")
        return
    a,b,c = st.columns(3)
    a.metric("Diferença de vitórias", f"{r['delta_pp']:+.2f} p.p.")
    b.metric("Vitórias recuperadas",len(r["gained"]))
    c.metric("Vitórias perdidas",len(r["lost"]))
    rows = []
    for i, (arm,label) in enumerate([("base",modes[mode]),("candidate","Com recuo preditivo")]):
        outcomes = [p[arm] for p in r["pairs"]]
        rows.append({"IA":label,"Vitórias":outcomes.count("left"),"Empates":outcomes.count("draw"),
                     "Derrotas":outcomes.count("right"),"Taxa de vitória":f"{100*outcomes.count('left')/games:.2f}%",
                     "ms por partida nova":round(r["new_ms_per_game"][i],2) if r["new_ms_per_game"] else None})
    st.dataframe(rows,hide_index=True,width="stretch")
    interventions = sum(p["retreats"] for p in r["pairs"])
    st.caption(f"{r['reused']} pares reutilizados de {games}. {interventions} recuos experimentais. "
               "Resultado deste confronto no motor parcial. A amostra não garante ganho em outros decks.")
    st.download_button("Baixar comparação por semente",json.dumps(r,ensure_ascii=False,indent=2),
                       "comparacao_ias.json",mime="application/json",key="ab11_json")

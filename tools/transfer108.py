"""Isolated transfer test. No changes to UI defaults or reference classes."""
import json
import sys
import hashlib
from pathlib import Path
from time import perf_counter
from gameplay_catalog import evolution_line_map, compile_deck
from batch_runner import MODE_AGENTS, run_technical_batch
from tools.prospective68 import PredictiveBeam, schedule
from tools.registered_deck_policy_comparison import paired


class Mobility:
    def __init__(self, lines=None):
        super().__init__(lines or {})
        self.probe = PredictiveBeam(lines or {}, protect=True, conserve=False)
        self.training_records = self.probe.training_records

    def _after_setup(self, battle):
        p = battle.players[battle.current]
        if (not battle.finished and p.active and p.bench and not p.retreated
                and p.active.can_retreat and battle.players[1-battle.current].active):
            self.probe.consider(battle)
        return super()._after_setup(battle)


def run(path, mode, group):
    raw = Path(path).read_bytes()
    json_catalog = json.loads(raw)
    lines = evolution_line_map(json_catalog)
    pairs = schedule(json_catalog)[:30]
    assert len(pairs) == 30
    reference = MODE_AGENTS[mode]
    class Candidate(Mobility, reference):
        pass
    rows = []
    games = 140
    for i, pair in enumerate(pairs):
        for side in range(2):
            a, b = pair[side], pair[1-side]
            left, ea = compile_deck(a["cards"], json_catalog)
            right, eb = compile_deck(b["cards"], json_catalog)
            if ea or eb:
                raise ValueError("Compilation changed")
            seed = 108000000 + group*100000 + i*1000 + side*200
            samples, times = {}, {}
            for arm in (("base","probe") if (i+side+group)%2 else ("probe","base")):
                data = samples[arm] = {}
                start = perf_counter()
                result = run_technical_batch(left, right,
                    energy_left=tuple(a["energy_types"]), energy_right=tuple(b["energy_types"]),
                    left_payload=a, right_payload=b, games=games, seed=seed, line_map=lines,
                    keep_replay=False, collect_details=False, agent_modes=(mode, mode),
                    agent_factories=(Candidate if arm=="probe" else reference, reference),
                    policy_ids=(mode+"_"+arm, mode),
                    experience_sink=lambda s,j,o,n: data.update({s:(o,n)}))
                times[arm] = perf_counter()-start
                if result["failed"] or result["completed"] != games:
                    raise RuntimeError((mode,i,side,result["errors"][:2]))
            stats = paired(samples["base"], samples["probe"], games, seed)
            stats.update(left=a["slug"], right=b["slug"], seed=seed, seconds=times,
                wins={k:sum(o=="left" for o,_ in v.values()) for k,v in samples.items()},
                beam=sum(any(d.get("choice")=="retreat:beam" for d in notes) for _,notes in samples["probe"].values()),
                interventions=sum(any(d.get("choice","").startswith("retreat:")
                                      for d in notes) for _,notes in samples["probe"].values()))
            rows.append(stats)
    summary = dict(mode=mode, group=group, reference=reference.__name__,
        snapshot=hashlib.sha256(raw).hexdigest(), per_arm=len(rows)*games,
        gains=sum(len(r["gains"]) for r in rows), losses=sum(len(r["losses"]) for r in rows),
        beam=sum(r["beam"] for r in rows),
        interventions=sum(r["interventions"] for r in rows),
        wins=[sum(r["wins"][k] for r in rows) for k in ("base","probe")],
        ms=[1000*sum(r["seconds"][k] for r in rows)/(len(rows)*games) for k in ("base","probe")])
    print("TRANSFER108", json.dumps(summary))
    print("NET108", [len(r["gains"])-len(r["losses"]) for r in rows])
    Path("transfer.json").write_text(json.dumps(dict(summary=summary,rows=rows,promoted=False)))


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2], int(sys.argv[3]))

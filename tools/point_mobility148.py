"""Opt-in direct mobility using a strictly better public point trade.

No learned weights, no hidden cards or RNG look-ahead, and no registration
in MODE_AGENTS. Compare legal destinations at the actual retreat boundary.
"""
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path
from time import perf_counter
import hashlib
import json
import sys


@dataclass(frozen=True)
class Choice:
    action_id: str
    slot: int | None
    cost: int
    risk: float
    exposed: bool
    proof: object


def improves(default, candidate):
    """Only strict deterministic wins or conservative immediate point gains."""
    if default == candidate or default.proof is None or candidate.proof is None:
        return False
    before, after = default.proof, candidate.proof
    if before.result == "win":
        return False
    if after.result == "win":
        return True
    return (before.result == after.result == "ongoing"
            and after.own_points > before.own_points
            and after.enemy_points <= before.enemy_points
            and candidate.cost <= default.cost + 1
            and candidate.risk <= default.risk + 1e-9
            and (not candidate.exposed or default.exposed))


def choose(default, options):
    better = [option for option in options if improves(default, option)]
    return max(better, key=lambda c: (c.proof.rank(), -c.cost, -c.risk,
                                     c.action_id == "stay"), default=default)


def policy(reference, enabled):
    from legal_mobility_actions import enumerate_direct_mobility
    from experimental_mobility_policy import mobility_candidates
    from tactical_finish import _choices, _one

    class PointMobility(reference):
        def __init__(self, lines):
            super().__init__(lines)
            self._point_events = []
            self._point_pending = False
            self._point_battle = None
            self._point_seat = None

        @property
        def training_records(self):
            b, i = self._point_battle, self._point_seat
            if b is None:
                return None
            return dict(events=self._point_events, points=b.players[i].points,
                        opponent_points=b.players[1-i].points, turns=b.turn)

        def play_turn(self, b):
            self._point_battle, self._point_seat = b, b.current
            self._point_pending = False
            return super().play_turn(b)

        def _coordinate_action(self, b, kind, proposed):
            proposed = super()._coordinate_action(b, kind, proposed)
            if not enabled or kind != "retreat" or b.finished or not b._in_turn:
                return proposed
            p, foe = b.players[b.current], b.players[1-b.current]
            # Preserve subsequent supporter combinations and item-assisted
            # fallback. The experiment handles direct mobility only.
            if (not p.active or not foe.active or not p.supporter_used
                    or (proposed is None and not p.item_locked and
                        any(c.effect == "x_speed" for c in p.playable_hand()))):
                return proposed
            actions = enumerate_direct_mobility(b)
            if len(actions) < 2:
                return proposed
            if proposed is None:
                default_id = "stay"
            else:
                index = next((i for i, m in enumerate(p.bench) if m is proposed), None)
                if index is None:
                    return proposed
                default_id = f"retreat:{index}"
            risks = {c.action_id: c.knockout_risk for c in mobility_candidates(b)}
            options = []
            for a in actions:
                slot = None if a.bench_index is None else a.bench_index + 1
                mon = p.active if slot is None else p.all_in_play()[slot]
                proofs = list(_choices(b, b.available_attacks(mon, p.all_in_play()),
                                       retreat=slot, include_default=True))
                best = max(proofs, key=lambda proof: proof.rank(), default=None)
                options.append(Choice(a.action_id, slot, a.energy_cost,
                                      risks[a.action_id], foe.points + mon.card.points >= 3, best))
            default = next((c for c in options if c.action_id == default_id), None)
            if default is None:
                return proposed
            selected = choose(default, options)
            if selected == default:
                return proposed
            self._point_events.append(dict(turn=b.turn, before=default.action_id,
                after=selected.action_id, before_rank=default.proof.rank(),
                after_rank=selected.proof.rank(), cost=selected.cost))
            self._point_pending = True
            return None if selected.slot is None else p.all_in_play()[selected.slot]

        def _execute_attack(self, b, viable):
            # Re-prove the advantage after all real intervening actions. No
            # speculative target, attack or RNG result is executed from a copy.
            if not self._point_pending or not b.players[b.current].supporter_used:
                return super()._execute_attack(b, viable)
            fallback = self._choose_attack(b, viable)
            default = _one(b, fallback)
            if default is None or default.result == "win":
                return super()._execute_attack(b, viable)
            proofs = list(_choices(b, viable, include_default=True))
            best = max(proofs, key=lambda proof: proof.rank(), default=None)
            if best is None or not (best.result == "win" or
                    default.result == best.result == "ongoing"
                    and best.own_points > default.own_points
                    and best.enemy_points <= default.enemy_points):
                return super()._execute_attack(b, viable)
            self._point_events[-1]["attack_reproved"] = True
            if best.target_slot is None:
                return self._execute_selected(b, best.attack)
            foe = b.players[1-b.current]
            return b.attack(best.attack, target=foe.all_in_play()[best.target_slot])

    PointMobility.__name__ = "PointTrade148" if enabled else "PointReference148"
    return PointMobility


def select_cohort(keys):
    """Never reuse the 64 signatures assigned by experiments 123–143."""
    keys = sorted(set(keys), key=lambda s: hashlib.sha256(s.encode()).digest())
    if len(keys) < 72:
        raise ValueError("Need eight new validated signatures beyond index 63")
    return keys[64:72]


def outcome_delta(before, after):
    if before.keys() != after.keys() or not before:
        raise ValueError("Missing paired seeds")
    gains, losses, points, duration, changed, unexplained = [], [], 0, 0, 0, []
    for seed, (bo, b) in before.items():
        ao, a = after[seed]
        if b is None or a is None:
            raise ValueError("Missing final point record")
        change = int(ao == "left") - int(bo == "left")
        if change > 0:
            gains.append(seed)
        elif change < 0:
            losses.append(seed)
        points += ((a["points"]-a["opponent_points"]) -
                   (b["points"]-b["opponent_points"]))
        duration += a["turns"] - b["turns"]
        changed += bool(a["events"])
        if not a["events"] and (ao, a) != (bo, b):
            unexplained.append(seed)
    if unexplained:
        raise ValueError(f"Unexplained divergence without intervention: {unexplained[:5]}")
    return dict(gains=gains, losses=losses, point_delta=points, turn_delta=duration,
                changed_games=changed, interventions=sum(len(a["events"]) for _, a in after.values()),
                attack_reproved=sum(e.get("attack_reproved", False) for _, a in after.values()
                                    for e in a["events"]),
                delta=len(gains)-len(losses))


def run(path, mode, games=100):
    from batch_runner import MODE_AGENTS, run_technical_batch
    from gameplay_catalog import compile_deck, evolution_line_map
    from tools.prospective68 import eligible_decks, audit_registered_decks
    from tools.preference143 import paired_metrics

    raw = Path(path).read_bytes()
    catalog = json.loads(raw)
    registered = eligible_decks()
    pool = {}
    for name, info in audit_registered_decks(catalog, 12, diverse=True)["decks"].items():
        if info["eligible"]:
            pool.setdefault(info["signature"], registered[name])
    cohort = select_cohort(pool)
    reference = MODE_AGENTS[mode]
    arms = [policy(reference, False), policy(reference, True)]
    lines = evolution_line_map(catalog)

    def play(a, b, seed, agent):
        left, ea = compile_deck(a["cards"], catalog)
        right, eb = compile_deck(b["cards"], catalog)
        if ea or eb:
            raise ValueError("Invalid lists")
        data = {}
        start = perf_counter()
        result = run_technical_batch(left, right, energy_left=tuple(a["energy_types"]),
            energy_right=tuple(b["energy_types"]), left_payload=a, right_payload=b,
            games=games, seed=seed, line_map=lines, keep_replay=False, collect_details=False,
            agent_modes=(mode, mode), agent_factories=(agent, reference),
            policy_ids=(agent.__name__, mode),
            experience_sink=lambda s, i, o, r: data.update({s:(o,r)}))
        if result["failed"] or result["completed"] != games or set(data) != set(range(seed, seed+games)):
            raise RuntimeError(result["errors"][:2])
        return data, perf_counter()-start

    rows = []
    for i, (x, y) in enumerate(combinations(cohort, 2)):
        for side in range(2):
            a,b = (pool[x],pool[y]) if side == 0 else (pool[y],pool[x])
            seed = 148000000 + i*1000 + side*200
            order = arms if (i+side)%2 == 0 else arms[::-1]
            data = {agent:play(a,b,seed,agent) for agent in order}
            base,t0 = data[arms[0]]
            trial,t1 = data[arms[1]]
            stats = outcome_delta(base,trial)
            rows.append(dict(left=a["slug"],right=b["slug"], seed=seed,
                baseline_wins=sum(o=="left" for o,_ in base.values()),
                trial_wins=sum(o=="left" for o,_ in trial.values()),
                seconds=[t0,t1], **stats,
                changed=[dict(seed=s,outcome=o,record=r,baseline=base[s])
                         for s,(o,r) in trial.items() if r["events"]]))
        print("MATCH148", i, [row["delta"] for row in rows[-2:]], flush=True)
    n = len(rows)*games
    summary = dict(mode=mode, games_per_arm=n, cohort=cohort,
        catalog_sha256=hashlib.sha256(raw).hexdigest(), promoted=False,
        gains=sum(len(r["gains"]) for r in rows), losses=sum(len(r["losses"]) for r in rows),
        baseline_wins=sum(r["baseline_wins"] for r in rows),
        trial_wins=sum(r["trial_wins"] for r in rows),
        point_margin_delta=sum(r["point_delta"] for r in rows)/n,
        half_turn_delta=sum(r["turn_delta"] for r in rows)/n,
        changed_games=sum(r["changed_games"] for r in rows),
        interventions=sum(r["interventions"] for r in rows),
        attack_reproved=sum(r["attack_reproved"] for r in rows),
        regressions=sum(rows[i]["delta"]+rows[i+1]["delta"]<0 for i in range(0,len(rows),2)),
        timing_ratio=sum(r["seconds"][1] for r in rows)/sum(r["seconds"][0] for r in rows))
    summary.update(paired_metrics(summary["gains"],summary["losses"],n))
    print("RESULT148",json.dumps(summary),flush=True)
    Path("point_mobility148.json").write_text(json.dumps(dict(summary=summary, rows=rows)))


if __name__ == "__main__":
    run(*sys.argv[1:])

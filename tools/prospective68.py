"""Prospective mobility validation, independent of the production agent."""
import json
import sys
from copy import copy
from functools import partial
from pathlib import Path
from statistics import mean, stdev
from time import perf_counter

from tools.registered_deck_policy_comparison import (
    Probe, RuleAgent, paired, run_technical_batch, eligible_decks,
    audit_registered_decks, compile_deck)
from experimental_mobility_policy import _attack_readiness
from tools.registered_deck_cohorts import matchup_manifest


def power(battle, mon, defender, player, extra):
    preview = copy(mon)
    preview.energy = [*mon.energy, *extra]
    board = [preview] + [x for x in player.all_in_play() if x is not mon]
    return _attack_readiness(battle, preview, defender, board)


class Planner(Probe):
    def __init__(self, lines, *, threat, horizon):
        super().__init__(lines, risk=0, energy=.15, mode="project")
        self.threat = threat
        self.horizon = horizon

    def play_turn(self, battle, *, already_started=False):
        self.battle = battle
        try:
            return super().play_turn(battle, already_started=already_started)
        finally:
            self.battle = None

    def select_energy_target(self, player):
        original = RuleAgent.select_energy_target(player)
        if not player.bench or len(player.energy_types) != 1 or not player.active:
            return original
        b = self.battle
        foe = b.players[1-b.current]
        if not foe.active:
            return original
        active = player.active
        energy = [player.selected_energy]
        def value(mon, n):
            return power(b, mon, foe.active, player, energy*n)
        now = value(active, 0)
        if value(active, 1) > now:
            return original
        threatened = False
        if self.threat:
            threatened = any(power(b, foe.active, active, foe, [e]) >= 1
                             for e in foe.energy_types)
        depth = 2 if self.horizon else 1
        if not threatened and (depth == 1 or value(active, 2) > now):
            return original
        def benefit(mon):
            first = value(mon, 1)
            return first - value(mon, 0) + (.5*(value(mon, 2)-first) if depth == 2 else 0)
        best = max(player.bench, key=benefit)
        if best is not original and benefit(best) > 0:
            self.training_records.append(dict(proposed="default_energy", choice="bench",
                                              threat=threatened, depth=depth))
            return best
        return original


def schedule(gameplay):
    decks = eligible_decks()
    audit = audit_registered_decks(gameplay, 12, diverse=True)
    seen = {m[k] for m in matchup_manifest(12, diverse=True)["matchups"]
            for k in ("left_signature", "right_signature")}
    pool = {}
    for slug, info in audit["decks"].items():
        if info["eligible"] and info["signature"] not in seen:
            pool.setdefault(info["signature"], slug)
    names = list(pool.values())
    pairs = []
    used = set()
    for gap in range(1, len(names)):
        for i, left in enumerate(names):
            right = names[(i+gap) % len(names)]
            key = frozenset((left, right))
            if key not in used:
                pairs.append((decks[left], decks[right]))
                used.add(key)
            if len(pairs) == 30:
                return pairs
    raise ValueError("Insufficient unseen legal matchups")


def run(gameplay):
    games = 224
    variants = dict(baseline=RuleAgent, project=partial(Probe, risk=0, energy=.15, mode="project"),
                    threat=partial(Planner, threat=True, horizon=False),
                    horizon=partial(Planner, threat=False, horizon=True),
                    both=partial(Planner, threat=True, horizon=True))
    rows = []
    for i, (a, b) in enumerate(schedule(gameplay)):
        left, ea = compile_deck(a["cards"], gameplay)
        right, eb = compile_deck(b["cards"], gameplay)
        if ea or eb:
            raise ValueError("Deck compilation changed")
        for group in range(3):
            seed = 68000000 + group*100000 + i*1000
            row = dict(left=a["slug"], right=b["slug"], seed=seed, group=group, variants={})
            samples = {}
            times = {}
            names = list(variants)
            offset = (i+group) % len(names)
            for name in names[offset:] + names[:offset]:
                data = samples[name] = {}
                start = perf_counter()
                result = run_technical_batch(left, right, energy_left=tuple(a["energy_types"]),
                    energy_right=tuple(b["energy_types"]), left_payload=a, right_payload=b,
                    games=games, seed=seed, keep_replay=False, collect_details=False,
                    agent_factories=(variants[name], RuleAgent), policy_ids=(name, "baseline"),
                    experience_sink=lambda s, j, outcome, notes: data.update({s:(outcome, notes)}))
                times[name] = (perf_counter()-start)*1000/games
                if result["failed"] or result["completed"] != games:
                    raise RuntimeError((i, group, name, result["errors"][:2]))
            for name, data in samples.items():
                stats = paired(samples["baseline"], data, games, seed)
                stats.update(ms=times[name], wins=sum(o=="left" for o,_ in data.values()),
                             changed_energy=sum(any(d.get("choice")=="bench" for d in notes)
                                                for _, notes in data.values()))
                row["variants"][name] = stats
            rows.append(row)
        print("MATCH68", i, a["slug"], b["slug"], [sum(r["variants"][k]["wins"] -
              r["variants"]["baseline"]["wins"] for r in rows[-3:]) for k in variants], flush=True)
    summary = {}
    for name in variants:
        data = [r["variants"][name] for r in rows]
        grouped = [mean(d["delta"] for d in data[j::3]) for j in range(3)]
        effects = [mean(d["delta"] for d in data[i:i+3]) for i in range(0,90,3)]
        margin = 2.045*stdev(effects)/30**.5
        summary[name] = dict(wins=sum(x["wins"] for x in data), groups=grouped,
            delta=mean(effects), matchup_ci95=[mean(effects)-margin,mean(effects)+margin],
            regressions=sum(x<0 for x in effects), worst=min(effects),
            changed_energy=sum(x["changed_energy"] for x in data), ms=mean(x["ms"] for x in data))
        print("RESULT68", name, json.dumps(summary[name]), flush=True)
    return dict(summary=summary, rows=rows, games_per_arm=games, total=games*len(rows)*len(variants),
                promoted=False, limitations=["Partial engine", "Shared decks can correlate matchup effects",
                "Static attack utility projections, no full future turn simulation"])


if __name__ == "__main__":
    result = run(json.loads(Path(sys.argv[1]).read_text()))
    Path("reports/prospective68.json").write_text(json.dumps(result))

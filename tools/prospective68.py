"""Prospective mobility validation, independent of the production agent."""
from experimental_mobility.settings import CONFIG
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
        super().__init__(lines, risk=0, energy=CONFIG.extra_energy, mode="project")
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


from tools.registered_deck_policy_comparison import select_action, preview_attachment
from experimental_mobility_policy import mobility_candidates
from legal_mobility_actions import apply_direct_mobility, enumerate_direct_mobility


def veto(stay, incoming, cost, projected, protect, conserve):
    if projected >= 1 or (protect and incoming.knockout_risk > stay.knockout_risk):
        return True
    return conserve and (cost >= 2 or (cost and projected > 0))


def defer_switch(mode, player, foe, incoming, keep, attack, cost):
    """Defer the opening intervention to RuleAgent, never force a stay."""
    active = player.active
    if keep <= 0:
        return False
    # A low-point attacker can shield a more valuable bench finisher.
    shield = active.card.points < incoming.card.points
    invested = (active.card.stage >= 2 or
                (active.card.stage >= 1 and len(active.energy) >= 2))
    if mode == "shield":
        return shield
    if mode == "invested":
        return invested and (cost > 0 or attack < 1)
    if mode != "context":
        raise ValueError(mode)
    closing = attack >= 1 and (player.points + foe.active.card.points >= 3 or not foe.bench)
    if closing:
        return False
    exposed = shield and foe.points + incoming.card.points >= 3
    margin = .15 * cost + .25 * invested + .20 * shield
    return exposed or attack - keep <= margin


class Guard(RuleAgent):
    def __init__(self, lines, *, protect, conserve, strategy="reference"):
        super().__init__(lines)
        self.strategy = strategy
        self.protect, self.conserve = protect, conserve
        self.training_records = []

    def play_turn(self, battle, *, already_started=False):
        if not already_started:
            battle.begin_turn()
        if battle.finished:
            return
        p = battle.players[battle.current]
        if p.bench and not p.retreated and p.active and p.active.can_retreat:
            self.consider(battle)
        return super().play_turn(battle, already_started=True)

    def consider(self, battle):
        options = mobility_candidates(battle)
        if len(options) < 2:
            return
        chosen = select_action(options, 0, CONFIG.extra_energy)
        stay = options[0]
        if chosen == stay:
            return
        actions = enumerate_direct_mobility(battle)
        move = next(a for a in actions if a.action_id == chosen.action_id)
        if veto(stay, chosen, move.energy_cost, stay.offensive_readiness,
                self.protect, self.conserve):
            return
        # Only compare the two finalists. Saturated readiness cannot improve.
        keep = preview_attachment(battle, actions[:1], [stay])["stay"]
        if keep >= 1 or (self.conserve and move.energy_cost and keep > 0):
            return
        attack = chosen.offensive_readiness
        if attack <= keep:
            attack = preview_attachment(battle, [move], [chosen])[chosen.action_id]
        if attack > keep and self.strategy != "reference":
            p = battle.players[battle.current]
            incoming = p.bench[move.bench_index]
            if defer_switch(self.strategy, p, battle.players[1-battle.current],
                            incoming, keep, attack, move.energy_cost):
                self.training_records.append(dict(choice="defer", proposed=move.action_id,
                    stage=p.active.card.stage, energy=len(p.active.energy),
                    cost=move.energy_cost, stay=keep, incoming=attack))
                return
        if attack > keep:
            self.training_records.append(dict(choice=move.action_id, cost=move.energy_cost,
                                              stay=keep, incoming=attack, risk=chosen.knockout_risk))
            apply_direct_mobility(battle, move)


from copy import deepcopy
from battle_engine import RuleError
from experimental_mobility_policy import _ko_risk


def moves(b):
    p = b.players[b.current]
    for j, m in enumerate(p.all_in_play()):
        for k, c in enumerate(p.hand):
            if (c.kind == "pokemon" and c.stage == m.card.stage+1
                    and c.evolves_from.casefold() == m.hand_parent()):
                yield ("evolve", j, k)
        if not p.energy_used and p.selected_energy and (b.turn or b.current != b.first):
            yield ("attach", j, 0)
    for action in enumerate_direct_mobility(b)[1:]:
        yield ("retreat", action.bench_index, 0)


def enact(b, move):
    kind, j, k = move
    p = b.players[b.current]
    if kind == "retreat":
        b.retreat(p.bench[j])
    elif kind == "attach":
        b.attach(p.all_in_play()[j])
    elif kind == "evolve":
        b.evolve(p.all_in_play()[j], p.hand[k])
    else:
        raise ValueError(kind)


def board_value(b):
    p = b.players[b.current]
    enemy = b.players[1-b.current].active
    return (_attack_readiness(b, p.active, enemy, p.all_in_play())
            - .55*_ko_risk(b, p.active, enemy)
            + .04*sum(m.card.stage for m in p.all_in_play())
            + .025*sum(len(m.energy) for m in p.all_in_play()))


def fork_position(state):
    # Card definitions are frozen. Mutable containers, actors and RNG stay private.
    memo = {}
    for p in state.players:
        for card in (*p.deck, *p.hand, *(m.card for m in p.all_in_play())):
            memo[id(card)] = card
    return deepcopy(state, memo)


def distinct_moves(state):
    seen = []
    for move in moves(state):
        kind, j, k = move
        if kind == "evolve":
            key = (j, state.players[state.current].hand[k])
            if key in seen:
                continue
            seen.append(key)
        yield move


def tactical_value(b):
    p, foe = b.players[b.current], b.players[1-b.current]
    risk = _ko_risk(b, p.active, foe.active)
    exposure = .10*(p.active.card.points-1) + .25*(foe.points+p.active.card.points >= 3)
    return board_value(b) - risk*exposure


def forecast(b):
    """Worst public attack readiness after one possible opponent attachment."""
    p, foe = b.players[b.current], b.players[1-b.current]
    current = _ko_risk(b, p.active, foe.active)
    if current >= 1:
        return current
    return max([current] + [power(b, foe.active, p.active, foe, [e])
                            for e in foe.energy_types])


def future_value(b):
    p, foe = b.players[b.current], b.players[1-b.current]
    attack = _attack_readiness(b, p.active, foe.active, p.all_in_play())
    risk = forecast(b)
    closing = p.points + foe.active.card.points >= 3 or not foe.bench
    exposed = foe.points + p.active.card.points >= 3
    return (attack + .45*(closing and attack >= 1)
            - risk*(.55 + .35*exposed + .08*(p.active.card.points-1))
            + .04*sum(m.card.stage for m in p.all_in_play())
            + .025*sum(len(m.energy) for m in p.all_in_play()))


def search_depth(b):
    kinds = {m[0] for m in distinct_moves(b)}
    return max(1, min(CONFIG.depth, len(kinds)))


def search_turn(root, width=CONFIG.width, depth=CONFIG.depth, *, fast=False, predictive=False, lean=False):
    evaluate = tactical_value if fast else board_value
    if predictive:
        evaluate = future_value
    generate = distinct_moves if fast else moves
    initial = evaluate(root)
    best = (initial, ())
    frontier = [(initial, (), root)]
    for _ in range(depth):
        children = []
        for _, path, state in frontier:
            for move in generate(state):
                if any(step[0] == move[0] for step in path):
                    continue
                # At the final ply, only expand lines that can trigger a retreat.
                if lean and len(path)+1 == depth and move[0] != "retreat" and not any(
                        a[0] == "retreat" for a in path):
                    continue
                branch = fork_position(state) if fast else deepcopy(state)
                try:
                    enact(branch, move)
                except RuleError:
                    continue
                if (branch.finished or not branch._in_turn or branch.current != root.current
                        or branch.rng.getstate() != root.rng.getstate()):
                    continue
                score = evaluate(branch)
                line = path + (move,)
                children.append((score, line, branch))
                if score > best[0]:
                    best = score, line
        frontier = sorted(children, key=lambda x: (-x[0], x[1]))[:width]
        if not frontier:
            break
    return best[1] if best[0] > initial + (CONFIG.lean_margin if lean else CONFIG.margin) else ()


class Beam(Guard):
    lean = False
    predictive = False
    fast = False
    searched = False

    def consider(self, battle):
        if self.searched or len(enumerate_direct_mobility(battle)) < 2:
            return super().consider(battle)
        if self.fast:
            p, foe = battle.players[battle.current], battle.players[1-battle.current]
            if (foe.points + p.active.card.points < 3 or
                    (forecast(battle) if self.predictive else _ko_risk(battle, p.active, foe.active)) < CONFIG.threat):
                return super().consider(battle)
        self.searched = True
        depth = search_depth(battle) if self.predictive else CONFIG.depth
        line = search_turn(battle, fast=self.fast, predictive=self.predictive, depth=depth,
                           width=1 if self.lean else CONFIG.width, lean=self.lean)
        self.training_records.append(dict(choice="search", line=line, depth=depth))
        if not line or not any(step[0] == "retreat" for step in line):
            return super().consider(battle)
        for move in line:
            enact(battle, move)
        self.training_records.append(dict(choice="retreat:beam", length=len(line)))


class SelectiveBeam(Beam):
    fast = True


class PredictiveBeam(SelectiveBeam):
    predictive = True


class LeanBeam(PredictiveBeam):
    lean = True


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
            if len(pairs) == 60:
                return pairs[30:] + [pairs[17]]
    raise ValueError("Insufficient unseen legal matchups")


def run(gameplay):
    games = 280
    variants = dict(baseline=RuleAgent, protect=partial(Guard, protect=True, conserve=False))
    variants["lean"] = partial(LeanBeam, protect=True, conserve=False)
    variants["predict"] = partial(PredictiveBeam, protect=True, conserve=False)
    rows = []
    for i, (a, b) in enumerate(schedule(gameplay)):
        left, ea = compile_deck(a["cards"], gameplay)
        right, eb = compile_deck(b["cards"], gameplay)
        if ea or eb:
            raise ValueError("Deck compilation changed")
        for group in range(3):
            seed = 103000000 + group*100000 + i*1000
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
                flips = paired(samples["protect"], data, games, seed)
                stats.update(vs_protect={k: flips[k] for k in ("gains","losses")},
                             depths=[d["depth"] for _, notes in data.values() for d in notes if d["choice"]=="search"],
                             lines=[d["line"] for _, notes in data.values() for d in notes if d["choice"]=="search"],
                             deferred=sum(any(d.get("choice")=="defer" for d in notes)
                                          for _, notes in data.values()), ms=times[name], wins=sum(o=="left" for o,_ in data.values()),
                             retreat_games=sum(any(d.get("choice","").startswith("retreat:") for d in notes)
                                                for _, notes in data.values()))
                row["variants"][name] = stats
            rows.append(row)
        print("MATCH103", i, a["slug"], b["slug"], [sum(r["variants"][k]["wins"] -
              r["variants"]["baseline"]["wins"] for r in rows[-3:]) for k in variants], flush=True)
    # Keep the original Kangaskhan pairing outside the prospective summary.
    retest = rows[90:]
    rows = rows[:90]
    assert len(rows) == 90 and len(retest) == 3
    assert "kangaskhan" in retest[0]["left"] and "lucario" in retest[0]["right"]
    summary = {}
    for name in variants:
        data = [r["variants"][name] for r in rows]
        grouped = [mean(d["delta"] for d in data[j::3]) for j in range(3)]
        effects = [mean(d["delta"] for d in data[i:i+3]) for i in range(0,90,3)]
        margin = 2.045*stdev(effects)/30**.5
        lines = [line for x in data for line in x["lines"]]
        summary[name] = dict(vs_protect=[sum(len(x["vs_protect"][k]) for x in data)
                                         for k in ("gains","losses")],
            depths=[sum(x["depths"].count(i) for x in data) for i in (1,2,3)], searches=len(lines), multi=sum(len(line)>1 and any(
            step[0]=="retreat" for step in line) for line in lines), deferred=sum(x["deferred"] for x in data), wins=sum(x["wins"] for x in data), groups=grouped,
            delta=mean(effects), matchup_ci95=[mean(effects)-margin,mean(effects)+margin],
            regressions=sum(x<0 for x in effects), worst=min(effects),
            retreat_games=sum(x["retreat_games"] for x in data), ms=mean(x["ms"] for x in data))
        print("RESULT103", name, json.dumps(summary[name]), flush=True)
    return dict(retest=retest, retest_total=3*games*len(variants), summary=summary, rows=rows, games_per_arm=games, total=games*len(rows)*len(variants),
                promoted=False, limitations=["Partial engine", "Shared decks can correlate matchup effects",
                "Static attack utility projections, no full future turn simulation"])


if __name__ == "__main__":
    result = run(json.loads(Path(sys.argv[1]).read_text()))
    Path("reports/prospective68.json").write_text(json.dumps(result))

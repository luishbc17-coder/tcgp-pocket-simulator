"""Training-only direct finishes with public deterministic proof."""
import json
import sys
from collections import Counter
from pathlib import Path
from tools.point_mobility148 import policy, outcome_delta


def blocked(player, proposed):
    hand = player.playable_hand()
    if not player.supporter_used and any(c.kind == "supporter" for c in hand):
        return "supporter_available"
    if proposed is None and not player.item_locked and any(c.effect == "x_speed" for c in hand):
        return "item_route"
    return None


def trial_class(reference, counts):
    from tactical_finish import _choices
    from legal_mobility_actions import enumerate_direct_mobility
    from experimental_mobility_policy import mobility_candidates

    def wins(b, mon, slot=None, available=None, points=False):
        own = b.players[b.current]
        attacks = b.available_attacks(mon, own.all_in_play()) if available is None else available
        return next((proof for proof in _choices(b, attacks, retreat=slot, include_default=True)
                     if proof.result == "win" or (points and proof.result == "ongoing" and
                     proof.own_points > 0 and proof.enemy_points == 0)), None)

    class Finish152(policy(reference, False)):
        def play_turn(self, b):
            self.verify_finish = False
            self.point_trade = False
            return super().play_turn(b)

        def _coordinate_action(self, b, kind, proposed):
            proposed = super()._coordinate_action(b, kind, proposed)
            if kind != "retreat" or b.finished or not b._in_turn:
                return proposed
            p = b.players[b.current]
            if not p.active or not b.players[1-b.current].active:
                return proposed
            counts["boundaries"] += 1
            if not p.supporter_used:
                counts["unused_supporter"] += 1
            reason = blocked(p, proposed)
            if reason:
                counts[reason] += 1
                return proposed
            actions = enumerate_direct_mobility(b)
            if len(actions) < 2:
                counts["no_alternative"] += 1
                return proposed
            counts["multiple_legal"] += 1
            board = p.all_in_play()
            options = [(a, None if a.bench_index is None else a.bench_index+1) for a in actions]
            def target(slot):
                return None if slot is None else board[slot]
            default = next(((a,s) for a,s in options if target(s) is proposed), None)
            if default is None:
                return proposed
            if wins(b, proposed if proposed is not None else p.active, default[1]):
                counts["default_win"] += 1
                return proposed
            for a, slot in sorted(options, key=lambda v:v[0].energy_cost):
                if target(slot) is proposed:
                    continue
                if wins(b, p.active if slot is None else board[slot], slot):
                    counts["alternative_win"] += 1
                    self._point_events.append(dict(turn=b.turn, before=default[0].action_id,
                        after=a.action_id, cost=a.energy_cost, unused=not p.supporter_used))
                    self.verify_finish = True
                    return target(slot)
            # Isolate attacks available now, after spending this turn's energy.
            if proposed is not None or not p.energy_used or any(
                    b.can_pay_energy(p.active, atk, b.players[1-b.current].active,
                                     attack_supporter=p.active_damage_supporter)
                    for atk in b.available_attacks(p.active, board)):
                return proposed
            counts["stranded"] += 1
            risks = {m.action_id: m.knockout_risk for m in mobility_candidates(b)}
            for a, slot in sorted(options, key=lambda v:v[0].energy_cost):
                if slot is None or a.energy_cost > 1:
                    continue
                if risks[a.action_id] > risks[default[0].action_id] or board[slot].card.points > p.active.card.points:
                    continue
                if wins(b, board[slot], slot, points=True):
                    counts["point_escape"] += 1
                    self._point_events.append(dict(turn=b.turn, before="stay", after=a.action_id,
                        cost=a.energy_cost, unused=not p.supporter_used))
                    self.verify_finish = self.point_trade = True
                    return board[slot]
            for a, slot in options:
                if slot is None or a.energy_cost != 0:
                    continue
                counts["free_options"] += 1
                mon = board[slot]
                if risks[a.action_id] > risks[default[0].action_id] or mon.card.points > p.active.card.points:
                    continue
                counts["safe_free_options"] += 1
                attacks = [atk for atk in b.available_attacks(mon, board)
                           if atk.damage >= 30 and not atk.effect]
                if any(proof.result == "ongoing" and proof.enemy_points == 0
                       for proof in _choices(b, attacks, retreat=slot, include_default=True)):
                    counts["damage_escape"] += 1
                    self._point_events.append(dict(turn=b.turn, before="stay", after=a.action_id,
                        cost=0, unused=not p.supporter_used, reason="damage"))
                    return mon
            return proposed

        def _execute_attack(self, b, viable):
            if getattr(self, "verify_finish", False):
                viable = list(viable)
                proof = wins(b, b.players[b.current].active, available=viable)
                if proof is None and self.point_trade:
                    proof = wins(b, b.players[b.current].active, available=viable, points=True)
                if proof is not None:
                    self._point_events[-1]["attack_reproved"] = True
                    if proof.target_slot is None:
                        return self._execute_selected(b, proof.attack)
                    return b.attack(proof.attack, target=b.players[1-b.current].all_in_play()[proof.target_slot])
            return super()._execute_attack(b, viable)
    return Finish152


def attack_class(reference, counts, allow_points):
    from tactical_finish import _choices, _one, _TARGETED

    class AttackTrial(policy(reference, False)):
        def _execute_attack(self, b, viable):
            viable = list(viable)
            counts["attacks"] += 1
            if len(viable) < 2 and not any(a.effect in _TARGETED for a in viable):
                return super()._execute_attack(b, viable)
            counts["choices"] += 1
            p = b.players[b.current]
            if not p.supporter_used and any(c.kind == "supporter" for c in p.playable_hand()):
                return super()._execute_attack(b, viable)
            default = self._choose_attack(b, viable)
            base = _one(b, default)
            options = list(_choices(b, viable, include_default=True))
            best = max(options, key=lambda proof: proof.rank(), default=None)
            if not better_attack(base, best, allow_points):
                return super()._execute_attack(b, viable)
            self._point_events.append(dict(turn=b.turn, before=default.name, after=best.attack.name,
                slot=best.target_slot, attack_reproved=True, result=best.result))
            if best.target_slot is None:
                return self._execute_selected(b, best.attack)
            return b.attack(best.attack, target=b.players[1-b.current].all_in_play()[best.target_slot])
    return AttackTrial


def better_attack(base, best, allow_points):
    if best is None or (base is not None and base.result == "win"):
        return False
    if best.result == "win":
        return True
    return (allow_points and base is not None and base.result == best.result == "ongoing"
            and best.own_points > base.own_points and best.enemy_points <= base.enemy_points)


def run(path, mode):
    from tools.preference143 import split, paired_metrics
    from batch_runner import MODE_AGENTS, run_technical_batch
    from gameplay_catalog import compile_deck, evolution_line_map
    catalog = json.loads(Path(path).read_bytes())
    train, _, _ = split(catalog)
    assert len(train) == 16
    lines = evolution_line_map(catalog)
    reference = MODE_AGENTS[mode]
    counts = Counter()
    point_counts = Counter()
    arms = (policy(reference, False), attack_class(reference, counts, False), attack_class(reference, point_counts, True))
    panels = ([], [])
    games = 20
    for i, a in enumerate(train):
        b = train[(i+1) % len(train)]
        for side, (x,y) in enumerate(((a,b),(b,a))):
            start = 151000000 + i*1000 + side*200
            records = []
            for agent in arms:
                left, el = compile_deck(x["cards"],catalog)
                right, er = compile_deck(y["cards"],catalog)
                if el or er:
                    raise ValueError("Invalid deck")
                data = {}
                result = run_technical_batch(left,right,energy_left=tuple(x["energy_types"]),
                    energy_right=tuple(y["energy_types"]),left_payload=x,right_payload=y,
                    games=games,seed=start,line_map=lines,keep_replay=False,collect_details=False,
                    agent_modes=(mode,mode),agent_factories=(agent,reference),
                    policy_ids=(agent.__name__,mode),
                    experience_sink=lambda s,i,o,r: data.update({s:(o,r)}))
                if result["failed"] or set(data) != set(range(start,start+games)):
                    raise RuntimeError(result["errors"][:2])
                records.append(data)
            for rows, arm in zip(panels, records[1:]):
                rows.append(dict(seed=start, **outcome_delta(records[0], arm)))
    for stage, rows in enumerate(panels,154):
        gains = sum(len(r["gains"]) for r in rows)
        losses = sum(len(r["losses"]) for r in rows)
        n = games*len(rows)
        summary = dict(pairs=n, gains=gains, losses=losses, counts=dict(counts if stage == 154 else point_counts),
            changed=sum(r["changed_games"] for r in rows), reproved=sum(r["attack_reproved"] for r in rows),
            training_only=True, promoted=False, **paired_metrics(gains,losses,n))
        print(f"RESULT{stage}",json.dumps(summary),flush=True)
        Path(f"finish{stage}.json").write_text(json.dumps(dict(summary=summary,rows=rows)))


if __name__ == "__main__":
    run(*sys.argv[1:])

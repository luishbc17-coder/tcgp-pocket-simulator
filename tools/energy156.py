"""Training-only energy allocation comparison. No registration in MODE_AGENTS."""
from collections import Counter
from pathlib import Path
import json
import sys
from tools.point_mobility148 import policy, outcome_delta


def select_reserve(options, ready_only):
    # Prefer newly enabled attacks, then higher printed damage and earlier slot.
    candidates = [(missing == 1, damage, -slot) for slot, missing, damage in options
                  if damage > 0 and (missing == 1 or (not ready_only and missing == 2))]
    return -max(candidates)[2] if candidates else None


def energy_class(reference, counts, ready_only):
    class ReserveEnergy(policy(reference, False)):
        def select_energy_target(self, player):
            default = super().select_energy_target(player)
            b = self._context_battle
            if b is None or not player.active or player.energy_used or len(player.energy_types)!=1:
                return default
            if b.turn == 0 and b.current == b.first:
                return default
            counts["decisions"] += 1
            if not player.bench:
                return default
            counts["multiple_destinations"] += 1
            active = player.active
            if default is not None and default is not active:
                return default
            board = player.all_in_play()
            foe = b.players[1-b.current].active
            if not foe:
                return default
            if default is active:
                attacks = list(b.available_attacks(active,board))
                if not attacks or any(a.effect or not b.can_pay_energy(active,a,foe,
                        attack_supporter=player.active_damage_supporter) for a in attacks):
                    return default
                if len(active.energy) < b.retreat_cost(active,player.bench,player.retreat_discount,b.stadium):
                    return default
            counts["spare_candidates"] += 1
            options = []
            for slot, mon in enumerate(board[1:],1):
                copy = self._clone(mon)
                for attack in b.available_attacks(mon,board):
                    if not attack.damage or b.can_pay_energy(mon,attack,foe):
                        continue
                    copy.energy = list(mon.energy)
                    for missing in (1,2):
                        copy.energy.append(player.energy_types[0])
                        if b.can_pay_energy(copy,attack,foe):
                            options.append((slot,missing,attack.damage))
                            break
            slot = select_reserve(options,ready_only)
            if slot is None:
                return default
            counts["redirected"] += 1
            self._point_events.append(dict(turn=b.turn,before="active" if default is active else "skip",
                                           after=slot, ready=any(i==slot and m==1 for i,m,d in options)))
            return board[slot]
    return ReserveEnergy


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
    arms = (policy(reference, False), energy_class(reference, counts, True), energy_class(reference, point_counts, False))
    panels = ([], [])
    games = 20
    for i, a in enumerate(train):
        b = train[(i+1) % len(train)]
        for side, (x,y) in enumerate(((a,b),(b,a))):
            start = 156000000 + i*1000 + side*200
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
    for stage, rows in enumerate(panels,159):
        gains = sum(len(r["gains"]) for r in rows)
        losses = sum(len(r["losses"]) for r in rows)
        n = games*len(rows)
        summary = dict(pairs=n, gains=gains, losses=losses, counts=dict(counts if stage == 159 else point_counts),
            changed=sum(r["changed_games"] for r in rows), regressions=sum(rows[i]["delta"]+rows[i+1]["delta"]<0 for i in range(0,len(rows),2)),
            training_only=True, promoted=False, **paired_metrics(gains,losses,n))
        if not summary["discordant"]:
            summary["ci95_pp"] = None
        print(f"RESULT{stage}",json.dumps(summary),flush=True)
        Path(f"energy{stage}.json").write_text(json.dumps(dict(summary=summary,rows=rows)))


if __name__ == "__main__":
    run(*sys.argv[1:])

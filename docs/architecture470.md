# Hybrid neural-guided ISMCTS roadmap (470 onward)

The released standard strategy stays frozen. Four-root ISMCTS is opt-in;
its checkpoint backend passed 64 archived exact replays and the 469
speed replication, and main post-release Beta validation 52944110472 passed.
The old experimental hybrid *selector* is NOT the target neural-guided
hybrid and has not passed its quality gate.

470–474: current checkpoint profile and independent-match CPU scaling.
Two four-case blocks from the exact eight 469 performance matchups;
not new training data. Each block tests 1, 2 and 4 spawned processes on
the same runner, reversing order in the second block. Compare all visible
trace fields (legal alternatives, selection samples, decisions, suffix
statistics, end state, rollout count), excluding elapsed time only. Capture
wall, worker CPU and RSS plus separate cProfile hot functions. Report all
measurements, even negative speedups. No production change; no cloud spend.
This measures throughput of independent matches, NOT latency of a single
ISMCTS decision. Avoid assuming linear scaling or claiming gain in strength.

Next: reproduce throughput and profile across platforms; optimize independent
rollouts within one match (frozen-tree screening/evaluation before dependent
training); preserve ordered world IDs and exact result parity. Prototype a
native Rust kernel selected by measured hotspots, keeping Python reference,
then differential checks on legal actions, state transitions, RNG inputs,
observations, trajectories and terminal outcome. Only after parity and speed
replication introduce an optional backend. Cloud batch runner: idempotent
shards, immutable input/seed identity, checkpoints, merge validation, explicit
budget approvals before paid resources. Avoid oversubscription.

Search expansion: each actionable choice or equivalent sequence, measured
coverage of legal decisions, no hidden-information leakage, paired worlds,
independent confirmation and regret, calibration, point/energy/board outcomes.
Archive only training-roster states for neural policy/value fitting; reserve
opponent/deck/seed holdouts and never fit on validation cases. A neural-guided
ISMCTS uses learned priors/value to prioritize search, not replace it. Compare
at equal time and equal simulation budgets against frozen heuristic, pure
ISMCTS, and student alone; track per-decision harm, actual performance,
calibration and generalization. No default promotion until all quality and
regression gates pass. Deck-builder follows validated pilot integration.

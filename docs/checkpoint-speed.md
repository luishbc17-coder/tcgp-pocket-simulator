# Optional four-root ISMCTS — checkpoint integration candidate

Previous evidence: 449 ordinary prototype 720/720 exact, 31.46% time
saved; 454 full hybrid 83,448 exact paired rollouts and 41.76% time
saved (hybrid strategic-quality gate remains NO_GO).
459/464 optional four-root replication: eight exact cases, 12,600
paired branches and 29 roots, all cases faster, 1.2656x speed / 20.99%
less time; four panel/opponent strata positive. Approved for integration
by run 52921356740, not approved for production yet.

465–469 adds a separate unrouted backend on clean main
0df3d484a322f59badb228d5ffe78eb854a5fa1b. No global patch or shared
controller state. Full battle/agent graph copied at own-turn boundaries,
only the skipped verified prefix removed. The original target snapshot
and world resampling checks are kept. Frozen Rolling.evaluate body
must remain byte-equivalent except its per-instance replay call; unit
tests include simultaneous matches and audited carry. The existing
public result schema, strategy, legal actions, budget and default policy
are unchanged. Eight fresh fixed seeds from 789000000, across both
held-out panels, two opponents and seat/first-player assignments; compare
exact complete visible decisions including selection outcomes, suffix
statistics, and result against released adapter; net timing includes
capture and restore. Require 1.15x pooled speed, no slower aggregate
stratum, later-turn and suffix coverage. No hybrid work in this gate.
A successful report permits the subsequent opt-in release wiring/UI
checks; it does not itself activate the backend.

469 run 52932505212: eight new cases, 15,624 paired branches, 30
roots and nine actual suffix changes identical; 609.044s vs 444.596s,
1.370x speed / 27.00% less time. All eight cases faster and all four
strata positive. Candidate integration gate passed. Full regression
reported only an import error because historical test fixture modules
were not on clean main. Replace that dependency with the same standalone
synthetic fixtures and verify the optional entry point routes to the
validated backend. The release gate keeps every original engine/policy
identity check and permits the exact two-line adapter substitution only,
additionally pinning both candidate source hashes and approved 469
artifact. It replays the 64 archived decisions using the routed adapter,
and tests the real manually activated UI and unchanged strategic default.
No merge until all checks, including clean-main regression, succeed.
Hybrid recovery independently replicated speed (156,760 paired
branches, 33.50% less time); quality promotion remains blocked.

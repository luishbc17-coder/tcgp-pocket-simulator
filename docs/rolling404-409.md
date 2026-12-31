# Rolling ISMCTS: frozen evidence and opt-in integration

Validated run: 52676668163, PR #142, commit 5730aff22f2532b382462ac4aa1cc608c2e03a88.
320 paired matches, 1,783,237 simulations across all policies and audits,
1,051 searched states; 742 later states from 286 games.
At matched 168 rollout/action and a four-root cap: +1.236 pp mean later-state
expected game score (game-clustered descriptive 95% interval +0.670 to +1.802 pp).
Both deck panels positive (+1.411, +1.053 pp). On 626 later states where both
policies had the same terminal result: +0.534 pp. Critical improvements 48,
critical regressions 17 (10 pp threshold). Later attachment +1.731 pp,
evolution +2.581 pp, support +1.076 pp; no later retreat or attack roots.
Actual wins: 204 rolling, 191 matched flat, 186 single-root (320 each).
Draws count as half a win in estimated scores. This is a conditional estimate
under the assumed hidden-card distribution and continuation policies, not a
proof of globally optimal decisions. Wall-clock budgets are not matched.

Gate: READY_FOR_ROLLING_OPT_IN_TRIAL. No main or default promotion.

405–409: expose the unchanged frozen 399 rolling controller manually in the
existing experimental panel. No confirmation-world rollouts at runtime.
Maximum 5,377 simulations per game; four eligible own-turn roots, one per
turn, with up to two frozen suffix decisions at each root. Preserve the
single-root option. Verify 64 identical archived trajectories from 404
across both panels and opponents; exact terminal, root selection, legal
options, confidence-screening bounds, suffix counts and rollout accounting.
This is integration parity, not a new out-of-sample strength claim.
UI selection/reset behavior is tested with Streamlit AppTest in CI.
No changes to production policy or game engine.

Next: expand eligible root coverage, specifically later attack and retreat,
before considering a complete-turn decision policy. Measure paired decision
quality and regressions at the same state, alongside game outcomes and cost.

Integration result (run 52693425387): 64/64 exact parity, 60 multi-root
games, 216 roots, 67 suffix changes, 99,184 runtime simulations vs 140,656
in the original audited path, average 55.58 s, max 250.20 s. Beta passed;
UI manual activation/mode switching passed in CI. No browser verification
or production deployment. First attempt failed only because a serialized
panel list was compared directly with a Python tuple; strict ordered
identity comparison fixed and regression-tested.

410–414: expand frozen search scheduling to the first eligible hook for
each of three categories in every own turn (general, retreat, attack),
up to 16 roots total. Measure coverage of eligible hooks/turns, reasons
for unsearched hooks, and cost. Pair 128 starting configurations against
the validated four-root version. At candidate states independently compare
the frozen plan, carried continuation, and equal-rollout ordinary
continuation using 64 common confirmation worlds. Gate on later-state
quality, coverage, tactical sample size and detectable harms; require
replication before opt-in. Different trajectories imply different
coverage denominators and unequal full-match budgets. No claim of all
actions or perfect play.

414 exploration passed: run 52696539110, 128 paired games, 1,843,440
simulations, 1,472 roots, 94.83% eligible hooks evaluated (50.71% four-root),
95.55% eligible turns searched (63.28% four-root). Later roots +0.862pp
vs matched ordinary continuation (CI +0.357 to +1.366), +1.768pp vs carried
plan (CI +1.176 to +2.360); after fourth root +0.740pp matched; same
actual outcome +0.833pp. 88 vs 81 wins/128, paired score CI crosses zero.
Retreat/attack isolated matched effects inconclusive. 21/128 games hit cap.
684,224 runtime rollouts vs 196,016 (~3.49x). This is not full action coverage.

The separate production opt-in release (PR #145) was merged to main at
0df3d484a322f59badb228d5ffe78eb854a5fa1b after all four checks passed (run
52714050733, 64/64). Actual Streamlit verification 2026-12-30: panel visible,
four-turn mode selected, one live match completed in 23.0s, 841 simulations,
2 roots, player deck won. No main/default or expanded policy promotion.

420–424 replicates frozen 414 on 160 paired new seeds and complementary
schedule. Require positive game-clustered paired action estimates, both
coverage rates >=90% in each panel and total, no detected harm. No change
to the published four-root policy or evaluator.

424 replication: 160 paired games, 2,386,720 simulations, 1,943 roots, 663
suffix visits. Eligible hooks 94.97%, turns 95.14%; four-root 47.62%, 59.19%.
Later +0.307pp vs matched control (CI +0.070 to +0.543), +1.473pp vs carry;
111 vs 104 wins, paired score CI crosses zero. Runtime 893,920 vs 229,312.
No-go: frozen minimum +0.5pp not met; no detected harm, coverage passed.
424 archived traces now development data: a fixed one-sided 95% paired
selection-world screening rule favoring ordinary continuation over the
chosen planned continuation would switch at 46 later roots; independent
confirmation shows retrospective +0.237pp vs frozen plan, +0.544pp vs
ordinary. Not a live policy or independent replication. 425–429 freezes
that rule on 160 fresh paired games, evaluates same-state shadow quality
without modifying the actual trajectory, and requires +0.15pp incremental
and +0.5pp vs ordinary with positive intervals and both panels nonnegative.
Total compute includes both search arms; no claim of equal hybrid budget.

429 prospective shadow passed: 160 fresh paired games, 2,455,944 simulations,
1,999 roots (1,839 later). 40 later switches, 11 changed root action, 13
>=10pp improvements vs original planned continuation and zero >=10pp
worsenings. Incremental +0.154pp (CI +0.091 to +0.217); +0.633pp vs
ordinary (CI +0.391 to +0.876); +1.487pp vs carrying the prior plan.
Both panels positive, coverage gate passed, no detected harm. Shadow only.
430–434 implements the exact frozen selector in the actual trajectory:
ordinary continuation disables the learned suffix until the next eligible
root. Compare live hybrid with frozen 16-root and published 4-root
controllers on 160 new paired seeds. Additional ordinary selection worlds
provide a 312-rollout/action equal-total-budget control at each hybrid
checkpoint. Require original shadow gain thresholds and coverage plus
nonnegative full-budget point estimate with lower 95% bound >-0.5pp (not
superiority if crosses zero), no detected harm; no production promotion.
80 jobs of 2 games, max 40 concurrent, to reduce straggler risk.

434 run 52856059782 cancelled two jobs (8 and 41), 78/80 worker artifacts
saved; worker 8 log shows cancellation at ~90 minutes, matching job timeout.
Recover exactly four scheduled games individually, 180-minute limit, same
frozen harness and policy, no seed substitution. Reuse the 78 artifacts
byte-for-byte; run unchanged analysis434.report() with all 160 rows.
After the complete report, prioritize profiling and structural speedups.

Recovered 434 report (run 52888822382): 160 paired games, 4,300,608
rollouts; 117 hybrid, 116 expanded, 102 four-root wins. Later +0.194pp vs
frozen planned continuation (CI +0.115 to +0.274), +0.429pp vs original
ordinary (below +0.5 threshold), +0.349pp vs equal total-budget ordinary
(CI +0.177 to +0.520). 48 later switches, 16 >=10pp improvements and zero
>=10pp regressions vs original plan; no detected harm. Overall 90.93%
eligible hooks covered, one panel 89.93% (below 90% gate). NO_GO, no promotion.
Performance audit: 47.46 aggregate elapsed runner-hours (not CPU hours),
17.80min mean, 16.60min median, 36.82min p95, 61.43min max; 25.17 audited
rollouts/sec aggregate. Actual hybrid rollout budget 1,706,488; frozen
915,928; four 247,456. Exact identical ordinary confirmation duplicates
261,824/4,300,608 rollouts (6.09%), verified on every archived result;
benchmark-only savings, not a production speedup estimate. 440–444
profiles ten cost-stratified archived matchups including cancelled-worker
cases; ordinary reference trajectory legal checkpoints, repeated seeded
rollouts, separate prefix/world/suffix timing and cProfile hot functions.
No model fitting, no policy modifications; prioritize structural parity.

444 completed (run 52897772912): 360 ordinary rollouts from ten diagnostic
matchups, 46.12% elapsed in replay prefix + setup, 0.10% world resampling,
53.77% continuation. By root turn: <=4 prefix 11.59%, 5–10 62.14%, >10
89.93%; late replay is the primary structural target. cProfile also
shows frequent planning sequence exploration, copying and energy checks.
445–449 implements an isolated turn-start checkpoint prototype: deep-copy
battle and both agents together, rebind audited instrumented classes,
replay only the current turn up to the exact existing target/RNG check.
Test reference and deliberately intervened trajectories, both alternatives,
six worlds; require exact final state/RNG and result/horizon equality,
reference run_game parity, no missing trials, and >15% aggregate speedup
including capture cost. No production changes; planned suffix and carry
parity are subsequent requirements if this prototype passes.

449 completed (run 52899081848): 720/720 exact full-result and state
pairs, 240 after prior interventions and 492 within-turn replays.
Measured 32.607s from game start versus 22.349s restored including capture:
1.459x speed, 31.46% less time. Early 1.017x, middle 1.602x, late 4.345x
(excluding capture by segment); all ten cases speed up net. The ordinary
prototype clears its gate, not a claim of end-to-end hybrid acceleration.

450–454 runs four diagnostic cases with the full 16-root live Hybrid,
unchanged worlds and controller budget, both full and restored. Every
branch compares ordered outcome/horizon, visited paths, hit/change
counts, target/root and terminal ordinal via digest; every root tree,
actual choice and hook, prefix and final state also compare exactly.
Capture only at real own-turn boundaries; skipped prior records must
match the saved prefix and the existing exact checkpoint verification
is preserved. Require carry, frozen and training branch coverage,
within-turn prefix and later-turn coverage, hits, and 1.15x net speed.
No production change or independent quality claim; archived diagnostic
inputs, four separate workers, no manual trigger needed.

454 completed (run 52900542847): all four diagnostic full live hybrid
games exact, 83,448 paired branches, 57 roots, 20,323 frozen hits and
6,454 simulated suffix changes reproduced. Full 2871.413s vs restored
1672.296s including capture, 1.717x / 41.76% saved. All cases faster.
No quality or production promotion.

455–459 repeats exact branch, tree, decision and terminal parity on
eight new fixed seeds 777000000–777000007, independently balanced
across both held-out deck panels, two opponents and first-player/seat
assignments. Within each panel eight distinct deck indices, no fitting.
Also check the currently deployed opt-in four-root mode independently:
its released adapter must match the full instrumented baseline, which
must match the restored trajectory and branch trace. Separate verdicts
require >=1.15x net pooled speed and no slower aggregate stratum, with
nonzero planned and later-turn coverage. Eight parallel workers; do
not enable faster production mode until its integration passes. Hybrid
quality gate remains NO_GO despite speed improvements.

459 run 52905169813: six of eight cases completed, two Planning
cases (indices 2 and 3) cancelled at the 120-minute job limit.
Both terminated at approximately 07:00 UTC after simulation started
at 05:00 UTC, without an emitted parity error or partial artifact.
Six archived cases: hybrid 94,536 paired branches, 1.657x/39.65% less
time; four-root 9,240 paired branches, 1.387x/27.90% less time.
These are incomplete results and do not clear either final gate.

460–464 recovers only the two missing seeds, preserving the six
archived results. Separate four-root and hybrid workflows with their
own reports and the unchanged 459 gate for each mode. Emit start/end
of each root and full/restored phase to the job log, including elapsed
time. The four-root workflow is independent of the much more expensive
hybrid and can qualify for integration first. Hybrid timeout increased
to 240 minutes solely for these stragglers; no guarantee of completion.
No threshold change or production enablement.

464 initial workflows 52921031858 and 52921031870 failed before
simulation because gh run download refuses to overwrite existing
candidate195.json in the checkout. Extract the same inputs459 artifact
to a fresh temporary directory and install only its four verified input
files, then compare bytes. No evaluation or methodology changes.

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

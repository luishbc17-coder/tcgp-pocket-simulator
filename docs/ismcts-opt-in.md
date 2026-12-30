# ISMCTS experimental — first production candidate (415–419)

The current default, all existing policies and batch routes remain unchanged.
This release candidate adds only the frozen manually activated single-root and
four-root panel to the technical duel screen. It uses the user's existing
audited engine, assumes known deck rosters and an approximate posterior over
hidden cards. Maximum 5,377 runtime simulated games per four-root duel. Cost
varies; archived 64-match replay averaged 55.6s and reached 250.2s once.
No API calls are required for the search.

Evidence: run 52676668163, 320 paired initial configurations, 1,783,237
simulations across arms and audits. Later-state expected game score +1.236pp
over matched-rollout plain Monte Carlo (descriptive 95% interval +0.670 to
+1.802pp). 204/320 wins vs 191/320 and single root 186/320.
Run 52693425387: 64/64 exact runtime parity, 216 roots. Not exact optimal
probabilities, no proof of superiority to every production policy.

The expanded 16-root candidate (run 52696539110, PR #144) is deliberately
excluded. It searched 95.55% of eligible turns and evaluated 94.83% of
eligible decision hooks (including tree suffix consultations), vs 63.28%
and 50.71% for four roots. 1,843,440 simulations, 1,472 roots, 88/128 vs
81/128 wins; later-state +0.862pp vs matched simple search, +1.768pp vs
carrying previous plan. Win difference uncertain; attack/retreat isolated
effects inconclusive. Different trajectory denominators and 3.49x runtime
rollout cost. Requires independent replication before integration.

Release gate: byte-identical runtime source to approved 409; main engine and
checkpoint identity; main app smoke with manual mode switch and unchanged
Strategic default; 64 exact archived-game reproductions using release
runtime. Passing this gate permits a separately reviewed opt-in merge;
does not establish that the branch is deployed, that real browser
verification passed, or that the default should change.

# 480–484 independent latency replication

479 completed (52957174859): all eight prospective games exactly matched
serial raw trace at 2 and 4 workers, 30 roots, 14,792 rollouts per level,
nine suffix changes; 324.545s serial, 213.986s two workers (1.517x,
34.07% less time), 194.065s four workers (1.672x, 40.20% less time).
All eight faster and all four strata >1 for both modes. All checks passed.
Not production-approved: isolated Linux fork cannot be used directly in a
multi-threaded server. No claim of stronger play or calibrated probabilities.

This stacked PR pins 479 head and changes only replication harness/tests/docs.
Twelve new seeds 793000000–793000011 and independently selected matchups
from the two reserved panels; balanced opponents and starts, each of six
execution orders twice. Compare same match in each level including full
ordered visible selection samples, actions, suffix changes, final result,
rollout count; phase budgets, worker timing and CPU user/system seconds
(including reaped children) for economic tradeoff. Require 12/12 full
trace parity, >=1.10 pooled speed, >=9/12 faster, every stratum >=1, >=16
roots, nonzero suffix changes, >=1000 rollouts. No training, no paid API,
no engine/policy/runtime changes. If replicated, design a portable isolated
process entry point that does not fork the web server; independently validate
IPC, resource/timeout/cancellation, defaults, batch and UI before promotion.
If CPU-cost increase and/or speed saturation dominate, prioritize measured
copying/representation hotspots and prototype Rust separately; do not trade
quality for speed. Neither this PR nor #157 changes production routing.

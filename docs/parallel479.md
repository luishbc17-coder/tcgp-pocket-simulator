# 475–479: intra-match latency pilot after measured CPU throughput

474 completed on run 52954371061: 8/8 exact matched traces, 30 roots,
15,632 rollouts per level. Total end-to-end times 403.124s (1),
273.591s (2), 255.175s (4). 2 workers 1.473x, 4 workers 1.580x;
parallel efficiency 73.67% / 39.49%. Four-worker CPU seconds 551.277
vs 402.778 sequential. Both blocks faster, workload-dependent; not a
single-match latency result. Both cProfile samples rank deepcopy first
by exclusive time; dict access, deep-copy dictionaries, planning and
energy checks also hot. Native kernel target must be informed by new profile.

475–479 is a separate experimental Linux fork backend. Parallelize only
24 discovery and 96 frozen-selection simulations per legal option; keep
48 dependent training worlds in original order. Two pools per root,
created after the relevant checkpoint/tree exists; child context inherited
without pickling dynamic game/agent classes. No APIs, paid resources,
production routing or rule/policy changes. Frozen worker tree checked;
ordered IDs and exact raw result/anchors including every selection outcome,
rollout count and suffix change must match serial. Eight fresh fixed seeds
791000000 onward, paired same decks/seats/first player/opponent, three
counterbalanced versions per case; report wall time including pool startup.
Require >=1.10x pooled speed, 6/8 faster and every stratum >=1 to qualify
for independent replication; no automatic promotion. Fork is exploratory
only, never used inside Streamlit or a multithreaded service. If efficient,
replicate and design portable worker isolation/serialization; if not,
profile object graph copying and explore native payload representation.

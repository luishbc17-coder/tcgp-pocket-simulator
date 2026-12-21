"""python benchmark_counterattack.py cards.json (frozen gameplay catalog)."""
import json
from pathlib import Path
import sys

from benchmark_ko import benchmark
from offensive_plan import CounterattackPlan


def evaluate(cards):
    class MeasuredPlan(CounterattackPlan):
        changes = 0

        def _note(self, decision, *args, **kwargs):
            if decision == 'counterattack':
                type(self).changes += 1
            return super()._note(decision, *args, **kwargs)

    for row in benchmark(cards, seed=61340000, policy=MeasuredPlan):
        yield dict(row, policy=MeasuredPlan.policy_name, changes=MeasuredPlan.changes)
        MeasuredPlan.changes = 0


if __name__ == '__main__':
    for row in evaluate(json.loads(Path(sys.argv[1]).read_text(encoding='utf8'))):
        print(json.dumps(row), flush=True)

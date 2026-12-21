"""Replay individual choices on C2. Run python loss_choices_c2.py cards.json."""
import json
from pathlib import Path
import sys

from batch_runner import run_technical_batch
from loss_learning_c2 import evaluate
from pilot_ablation import _state
from strategic_agent import StrategicAgentV097


class ChoiceProbe(StrategicAgentV097):
    def __init__(self, line, decide):
        super().__init__(line)
        self.decide = decide

    def _researcher_and_puppies_when_useful(self, battle):
        p = battle.players[battle.current]
        if not p.supporter_used and not p.trainer_locked and p.deck and len(p.hand) <= 5:
            research = next((c for c in p.playable_hand() if c.effect == 'research'), None)
            if research and self.decide('early_research', battle, research.id):
                battle.play_trainer(research)
        return super()._researcher_and_puppies_when_useful(battle)

    def _allow_default_evolution(self, battle, kind, mon):
        if not super()._allow_default_evolution(battle, kind, mon):
            return False
        p = battle.players[battle.current]
        slot = next(i for i, m in enumerate(p.all_in_play()) if m is mon)
        return not self.decide('skip_evolution', battle, (kind, slot))

    def _choose_attack(self, battle, viable):
        chosen = super()._choose_attack(battle, viable)
        other = next((a for a in viable if a != chosen), None)
        if other and self.decide('other_attack', battle, (chosen, other)):
            return other
        return chosen


def run_choice(args, seed, offset, mode, saved=None, allowed=()):
    events = {}

    def decide(name, battle, detail):
        if mode == 'collect':
            if name not in events:
                events[name] = (battle.turn, detail, _state(battle))
            return False
        if events or name not in allowed:
            return False
        if mode == 'replay' and saved != (battle.turn, detail, _state(battle)):
            raise ValueError('Replay state, decision or RNG mismatch')
        events[name] = battle.turn
        return True

    factory = None if mode == 'control' else lambda line: ChoiceProbe(line, decide)
    report = run_technical_batch(*args, games=1, seed=seed, round_offset=offset,
        keep_replay=False, collect_details=False, collect_outcomes=True,
        agent_modes=('strategic', 'strategic'), agent_factories=(factory, None),
        policy_ids=('choices_' + mode, 'strategic'))
    if report['completed'] != 1 or (mode == 'replay' and len(events) != 1):
        raise RuntimeError((seed, offset, report['errors']))
    return report['round_outcomes'][0], events


def experiment(cards):
    return evaluate(cards, runner=run_choice, train_seed=78140000, check_seed=78250000)


if __name__ == '__main__':
    for row in experiment(json.loads(Path(sys.argv[1]).read_text(encoding='utf8'))):
        print(json.dumps(row), flush=True)

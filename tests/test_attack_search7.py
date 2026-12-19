from types import SimpleNamespace as Obj
from unittest import TestCase
from unittest.mock import Mock, patch

import attack_search7 as attack


class AttackTests(TestCase):
    def setUp(self):
        self.b = Obj(current=0, turn=4, finished=False)
        self.options = [Obj(effect='first'), Obj(effect='second')]
        self.agent = object.__new__(attack.AttackSearch)
        self.agent.audit = dict(search=[], fallback=0)
        self.agent.line_map = {}
        for obj, name, value in [
            (attack.rs, 'pool', []),
            (attack.mc, '_hypotheses', Mock(return_value=(None, [1]))),
            (attack.mc, '_seed', Mock(return_value=17)),
            (attack.mc, 'sampled_battle', Mock()),
        ]:
            p = patch.object(obj, name, value, create=True)
            p.start()
            self.addCleanup(p.stop)

    def choose(self, samples):
        with patch.object(attack, 'score', side_effect=samples):
            return self.agent.compare(self.b, self.options, 0)

    def test_paired_seeds_and_strong_advantage(self):
        self.assertIs(self.choose([(0.2, False), (0.7, False)]*3), self.options[1])
        seeds = [c.args[-1] for c in attack.mc.sampled_battle.call_args_list]
        self.assertEqual(seeds[::2], seeds[1::2])
        self.assertEqual(len(set(seeds)), 3)

    def test_protect_sampled_immediate_win(self):
        scores = [(1, True), (1, False)] + [(0, False), (1, False)]*2
        self.assertIs(self.choose(scores), self.options[0])

    def test_small_gain(self):
        self.assertIs(self.choose([(0.5, False), (0.53, False)]*3), self.options[0])

    def test_no_belief(self):
        attack.mc._hypotheses.return_value = None, []
        self.assertIs(self.choose([]), self.options[0])
        self.assertEqual(self.agent.audit, dict(search=[], fallback=1))

    def test_budget(self):
        self.agent.audit['search'].append({})
        with patch.object(attack.rs.Search, '_execute_selected') as execute:
            self.agent._execute_selected(self.b, self.options[0])
            execute.assert_called_once_with(self.b, self.options[0])

    def test_cost_resources_and_entry_turn(self):
        active = Obj(entered_active_at=3)
        p = Obj(active=active, active_damage_supporter=None, all_in_play=lambda: [active])
        self.b.players = [p, Obj(active=Obj())]
        flight = Obj(effect='hexing_flight')
        self.b.available_attacks = lambda *_: self.options + [flight]
        self.b.can_pay_energy = lambda _, a, *args, **kwargs: a != self.options[0]
        self.b.has_attack_resources = lambda _, a: a != self.options[1]
        self.assertEqual(attack.options_for(self.b), [])
        active.entered_active_at = 4
        self.assertEqual(attack.options_for(self.b), [flight])

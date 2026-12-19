from types import SimpleNamespace as Obj
from unittest import TestCase
from unittest.mock import Mock, patch

import energy_search8 as es
from bench_energy81 import BenchSearch


def route(**changes):
    data = dict.fromkeys(es.FEATURES, 0)
    data.update(changes)
    return data


class EnergyTests(TestCase):
    def test_preserves_knockout_and_finish(self):
        for key in ('ko', 'finish'):
            self.assertIsNone(es.challenger({0: route(**{key: 1}), 1: route()}, 0))

    def test_preserves_damage_readiness_and_safety(self):
        routes = {0: route(damage=.5, ready=1), 1: route(damage=.4, ready=1),
                  2: route(damage=.6), 3: route(damage=.7, ready=1, danger=1)}
        self.assertIsNone(es.challenger(routes, 0))

    def test_rank_and_tie(self):
        routes = {0: route(), 1: route(next_value=.5), 2: route(next_value=.5)}
        self.assertEqual(es.challenger(routes, 0), 1)
        routes[2]['ko'] = 1
        self.assertEqual(es.challenger(routes, 0), 2)

    def setUp(self):
        self.active = Obj(energy=['water'], damage=20, ability='')
        self.bench = Obj(ability='')
        p = Obj(active=self.active, bench=[self.bench], energy_used=False,
                selected_energy='water', all_in_play=lambda: [self.active, self.bench])
        self.b = Obj(players=[p, Obj()], current=0, turn=4, finished=False)
        self.agent = object.__new__(es.EnergySearch)
        self.agent.audit = dict(search=[], fallback=0)
        self.agent.line_map = {}
        for owner, name, value in [
            (es.rs.Search, '_coordinate_action', lambda agent, b, kind, prior: prior),
            (es, 'vector', Mock(return_value=list(route().values()))),
            (es.rs, 'pool', []), (es.rs, 'weights', []),
            (es.mc, '_hypotheses', Mock(return_value=(None, [1]))),
            (es.mc, '_seed', Mock(return_value=42)),
            (es.mc, 'sampled_battle', Mock()),
            (es.mc, 'continuation', Mock(side_effect=[.2, .6]*3)),
        ]:
            context = patch.object(owner, name, value, create=True)
            context.start()
            self.addCleanup(context.stop)

    def decide(self, prior):
        return self.agent._coordinate_action(self.b, 'energy', prior)

    def test_paired_scenarios_and_once_per_match(self):
        self.assertIs(self.decide(self.active), self.bench)
        self.assertIs(self.decide(self.active), self.active)
        seeds = [c.args[-1] for c in es.mc.sampled_battle.call_args_list]
        self.assertEqual(seeds[::2], seeds[1::2])
        self.assertEqual(len(set(seeds)), 3)
        self.assertEqual([c.args[3] for c in es.mc.continuation.call_args_list], [0, 1]*3)

    def test_active_is_valid_alternative(self):
        self.assertIs(self.decide(self.bench), self.active)

    def test_no_hypotheses(self):
        es.mc._hypotheses.return_value = None, []
        self.assertIs(self.decide(self.active), self.active)
        self.assertEqual(self.agent.audit, dict(search=[], fallback=1))

    def test_ability_damage_and_skip(self):
        self.assertIsNone(self.decide(None))
        self.bench.ability = 'nightmare_aura'
        self.assertIs(self.decide(self.active), self.active)
        self.bench.ability = ''
        self.active.damage = 0
        self.assertIs(self.decide(self.bench), self.bench)
        es.mc.sampled_battle.assert_not_called()

    def use_bench_search(self):
        self.agent = object.__new__(BenchSearch)
        self.agent.audit = dict(search=[], fallback=0)
        self.agent.line_map = {}
        p = self.b.players[0]
        p.all_in_play = lambda: [p.active, *p.bench]
        return p

    def test_bench_search_skips_single_target_before_projection(self):
        self.use_bench_search()
        self.assertIs(self.decide(self.bench), self.bench)
        es.vector.assert_not_called()

    def test_bench_search_preserves_active_before_projection(self):
        p = self.use_bench_search()
        p.bench.append(Obj(ability=''))
        self.assertIs(self.decide(self.active), self.active)
        es.vector.assert_not_called()

    def test_bench_search_preserves_indices_for_identical_cards(self):
        p = self.use_bench_search()
        p.bench.append(Obj(ability=''))
        self.assertIs(self.decide(self.bench), p.bench[1])
        self.assertEqual([c.args[3] for c in es.mc.continuation.call_args_list], [1, 2]*3)
        self.assertEqual(es.vector.call_count, 2)
        self.assertIs(self.decide(self.bench), self.bench)
        self.assertEqual(es.vector.call_count, 2)

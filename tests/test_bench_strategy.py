from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch
from battle_engine import Attack, Card
from deck_plans import role_plan_options
from deck_lab import completion_options
import bench_strategy as bench


class BenchTests(TestCase):
    def setUp(self):
        def mon(cid, damage, cost, effect=''):
            return Card(cid, cid, 'pokemon', retreat=3 if cid == 'heavy' else 1, hp=110, points=2, element='water',
                        attacks=(Attack(cid, cost, damage, effect),))
        self.catalog = {c.id:c for c in [
            mon('opener', 40, ('water',), 'zone_water_one_bench'),
            mon('filler', 50, ('colorless',)*2),
            mon('base', 20, ('water',)),
            replace(mon('heavy', 150, ('colorless',)*3),stage=1,evolves_from='base'),
            mon('wrong', 150, ('fire',)*3),
            mon('small', 20, ('water',)*2, 'both_benches_times_20')]}
        for effect in ('research','pokeball','giant_cape','lucky_ice_pop','misty','leaf','x_speed',
                       'irida','potion','pokemon_communication','copycat','sabrina','cyrus'):
            kind = 'supporter' if effect in ('research','misty','leaf','irida','copycat','sabrina','cyrus') else 'item'
            self.catalog[effect] = Card(effect,effect,kind,effect=effect)
        self.get = lambda cid: (self.catalog.get(cid), '')
        self.fixed = {'opener':2}
        self.zone = ('water',)
        self.sources = bench.sources(self.fixed, self.zone, self.get)

    def test_no_empty_acceleration_or_weak_pivots(self):
        self.assertEqual(self.sources, ('opener',))
        for other in ({}, {'filler':1}, {'small':1}, {'wrong':2},
                      {'heavy':2, 'pokemon_communication':2}, {'heavy':2, 'misty':2}):
            self.assertFalse(bench.valid({**self.fixed, **other}, self.fixed,
                                         self.zone, self.get, self.sources))
        self.assertTrue(bench.valid(dict(opener=2,heavy=2), self.fixed,
                                    self.zone, self.get, self.sources))

    def test_both_builders_preserve_choices(self):
        core = [dict(id=c.id, name=c.name) for c in self.catalog.values()]
        with patch('deck_plans._compiler',return_value=self.get), patch('deck_lab._compiler',return_value=self.get):
            options = role_plan_options(dict(opener=2,heavy=2),self.zone,core,core,trials=64,seed=42)
            self.assertTrue(options)
            self.assertGreaterEqual(options[0]['plan_evidence']['extra3'], .08)
            self.assertIn('heavy',options[0]['rationale'])
            for row in options:
                self.assertEqual(sum(row['cards'].values()), 20)
                self.assertEqual(row['cards']['opener'], 2)
                self.assertEqual(row['cards']['heavy'], 2)
            near = dict(options[0]['cards'])
            near.pop(next(cid for cid in near if cid not in ('opener','heavy')))
            for build in (role_plan_options, completion_options):
                rows = build(near,self.zone,core,core,trials=64,seed=42)
                self.assertTrue(rows)
                for row in rows:
                    self.assertTrue(all(row['cards'].get(k,0)>=n for k,n in near.items()))

    def test_discovery_does_not_read_recipes_or_saved_lists(self):
        from deck_plans import distinct_core
        core = [dict(id=c.id, name=c.name) for c in self.catalog.values()]
        with patch('deck_plans._compiler', return_value=self.get), \
             patch('deck_memory.proposals', side_effect=AssertionError), \
             patch('deck_plans._water_seeds', side_effect=AssertionError), \
             patch('deck_lab._compatible_reference', side_effect=AssertionError):
            rows = role_plan_options(self.fixed, self.zone, core, core, trials=64, seed=42,
                                     discover=True, deck_memory={'records':[{}]})
        self.assertTrue(rows)
        self.assertTrue(all(o['cards']['opener'] == 2 for o in rows))
        self.assertTrue(all('heavy' in o['cards'] and 'base' in o['cards'] for o in rows))
        for i, row in enumerate(rows):
            for earlier in rows[:i]:
                self.assertTrue(distinct_core(row['cards'], earlier['cards'], self.get))

    def test_different_trainers_or_art_do_not_make_an_alternative(self):
        from deck_plans import distinct_core
        self.catalog['alt'] = replace(self.catalog['heavy'], id='alt')
        start = dict(opener=2,heavy=2,potion=2)
        self.assertFalse(distinct_core(start,dict(opener=2,alt=2,leaf=2),self.get))
        self.assertFalse(distinct_core(start,dict(opener=2,base=2,potion=2),self.get))
        self.assertTrue(distinct_core(start,dict(opener=2,base=2,leaf=2),self.get))

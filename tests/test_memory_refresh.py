import unittest
from deck_memory import empty, next_evolution_seed


class RefreshTests(unittest.TestCase):
    def test_no_history_keeps_seed(self):
        self.assertEqual(next_evolution_seed(empty(), 7), 7)

    def test_avoids_old_phases_and_imported_seeds(self):
        history = {'records':[{'stage':'evolution_validation','seed':80_000_020},
                              {'seed':40_110_020}, {'seed':None}]}
        seed = next_evolution_seed(history, 15)
        self.assertEqual(seed, 220_020)
        self.assertEqual(next_evolution_seed(history, seed), seed)
        self.assertGreater(next_evolution_seed(history, 20_000_020), 20_000_020)


class HistoricalEvidenceTests(unittest.TestCase):
    def record(self, label, wins, games, seed, *, stage='evolution_validation',
               policy='current', selected=False, rival='rival'):
        cards = {str(i): 2 for i in range(9)}
        cards[label] = 2
        return dict(cards=cards, energy_types=['water'], focus_ids=['0'],
                    plan='comparison', role=[], stage=stage, seed=seed,
                    policy=policy, context='test', wins=wins, games=games,
                    rivals=[dict(name=rival, wins=wins, played=games)],
                    selected=selected)

    def choose(self, rows, limit=4):
        from deck_memory import contextual_seeds, merge
        return contextual_seeds(merge(empty(), rows), {'0': 2}, ['water'], ['0'],
                                rivals=['rival'], priority='rival', policy='current',
                                seeds=[99_000_000], limit=limit)

    def test_confirmation_supersedes_lucky_early_result(self):
        lucky = self.record('a', 20, 20, 100_000, selected=True)
        failed = self.record('a', 400, 1000, 500_000,
                             stage='evolution_confirmation')
        robust = self.record('b', 620, 1000, 700_000,
                             stage='evolution_confirmation', selected=True)
        chosen = self.choose([lucky, failed, robust])
        self.assertEqual([r['cards'] for r in chosen], [robust['cards'], failed['cards']])
        self.assertEqual(chosen[1]['wins'], 400)

    def test_larger_sample_beats_lucky_small_sample(self):
        lucky = self.record('a', 8, 8, 100_000)
        robust = self.record('b', 700, 1000, 500_000)
        self.assertEqual(self.choose([lucky, robust], 1)[0]['cards'], robust['cards'])

    def test_relevance_precedes_confirmation_stage(self):
        current = self.record('a', 10, 20, 100_000)
        outdated = self.record('a', 1000, 1000, 500_000,
                               stage='evolution_confirmation', policy='old')
        different = self.record('a', 999, 1000, 700_000,
                                stage='evolution_confirmation', rival='other')
        self.assertEqual(self.choose([current, outdated, different])[0]['seed'], current['seed'])
        self.assertEqual(self.choose([different, outdated, current])[0]['seed'], current['seed'])

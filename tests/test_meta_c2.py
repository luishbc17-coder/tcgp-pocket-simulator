from unittest import TestCase

from comparison_fields import default_top50_snapshot, resolve_comparison_field
from meta_decks import C2_SLUGS, DECKS, get_preset


class C2MetaTests(TestCase):
    def test_all_positions_are_accounted_for(self):
        snap = default_top50_snapshot()
        self.assertIn("set=C2", snap["source_url"])
        rows = snap["archetypes"]
        self.assertEqual(len(rows), 50)
        self.assertEqual(len({r["key"] for r in rows}), 50)
        self.assertEqual([r["count"] for r in rows], sorted((r["count"] for r in rows), reverse=True))
        for row in rows:
            self.assertEqual(row["share_pct"], round(100*row["count"]/snap["population"]["players"], 2))
        scope = resolve_comparison_field("top50", DECKS)
        self.assertFalse(scope["unmatched"])
        self.assertEqual(set(scope["slugs"]), set(C2_SLUGS))
        self.assertEqual([(r["rank"], r["duplicate_of"]) for r in scope["duplicate_ranks"]],
                         [(6, 1), (35, 29), (48, 7)])
        self.assertEqual(len(scope["slugs"]), 47)
        self.assertEqual(len(scope["runnable_slugs"]) + len(scope["blocked"]), 47)
        self.assertGreaterEqual(len(scope["runnable_slugs"]), 41)
        for blocked in scope["blocked"]:
            self.assertTrue(blocked["reason"])
            self.assertNotIn(blocked["slug"], scope["runnable_slugs"])

    def test_deck_sources_and_quantities(self):
        for slug in C2_SLUGS:
            deck = get_preset(slug)
            self.assertEqual(sum(deck["cards"].values()), 20)
            self.assertTrue(deck["source"].startswith("https://play.limitlesstcg.com/tournament/"))
            self.assertTrue(deck["source"].endswith("/decklist"))
            self.assertIn(deck["source_list"], (1, 2))
            self.assertTrue(deck["energy_types"])

from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
import json
import reply_search as rs
from battle_engine import Player


class Integrity62(TestCase):
    def test_slot_identity(self):
        player = SimpleNamespace(active=object(), bench=[object(), object(), object()])
        player.all_in_play = lambda: Player.all_in_play(player)
        board = tuple(player.all_in_play())
        self.assertIsNone(rs.resolve_target(player, board, 0))
        for slot in (1, 2, 3):
            self.assertIs(rs.resolve_target(player, board, slot), player.bench[slot-1])
        for slot in (-1, 4, None, True):
            with self.assertRaises(ValueError):
                rs.resolve_target(player, board, slot)
        player.bench.reverse()
        with self.assertRaises(ValueError):
            rs.resolve_target(player, board, 1)

    def test_logs_are_isolated(self):
        with patch.object(rs.Reference, '__init__', return_value=None):
            a, b = rs.Search({}), rs.Search({})
            a.log_search.append(1)
            self.assertEqual(b.log_search, [])

    def test_frozen_sources_and_wrong_input(self):
        root = Path(rs.__file__).resolve().parent
        # A frozen benchmark must reject a checkout whose source has changed.
        # Do not overwrite the historical manifest to make this test pass.
        with self.assertRaisesRegex(ValueError, 'Source mismatch:'):
            rs.preflight(root, [__file__]*4)

    def test_frozen_manifest(self):
        root = Path(rs.__file__).resolve().parent
        spec = json.loads((root/'manifest_ciclo62.json').read_text())
        self.assertEqual(len(spec['sources']), 40)
        # Verify the immutable reference manifest on its original commit, not
        # against the evolving main branch. On main, source drift is expected.
        self.assertTrue(all(len(value) == 64 for value in spec['sources'].values()))
        with self.assertRaisesRegex(ValueError, 'Source mismatch:'):
            rs.verify_manifest(root, spec['sources'])

import ast
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
import meta_decks


class WebCatalogTests(TestCase):
    def test_web_import_during_catalog_refresh(self):
        tree = ast.parse(Path(meta_decks.__file__).with_name('web_app.py').read_text(encoding='utf8'))
        nodes = [n for n in tree.body if
                 (isinstance(n, ast.ImportFrom) and n.module == 'meta_decks') or
                 (isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', '') == 'C2_SLUGS')]
        code = compile(ast.Module(nodes, type_ignores=[]), 'web_app.py', 'exec')
        for decks, expected in [(meta_decks.DECKS, meta_decks.C2_SLUGS), ({'legacy': {}}, ())]:
            with patch.object(meta_decks, 'DECKS', decks), patch.object(meta_decks, 'C2_SLUGS'):
                del meta_decks.C2_SLUGS
                namespace = {}
                exec(code, namespace)
                self.assertEqual(namespace['C2_SLUGS'], expected)

import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import champion_runtime as runtime
from deck_pilot import describe, factories, versus
from deck_search import SearchRunner


class ChampionTests(unittest.TestCase):
    def test_unavailable_does_not_substitute_old_pilot(self):
        with patch.object(runtime,'_factory',None):
            with self.assertRaises(ValueError):
                runtime.factory({})
            with self.assertRaises(ValueError):
                runtime.activate(b'unverified')
            self.assertEqual(describe(None)['id'],'strategic')
            self.assertEqual(describe(runtime.MARKER)['id'],runtime.ID)
            self.assertFalse(runtime.available())

    def test_exact_bundle_activates_once_without_serializing_weights(self):
        raw=b'fixture'
        sha=hashlib.sha256(raw).hexdigest()
        factory=lambda line:object()
        with patch.object(runtime,'BUNDLE_SHA',sha),patch.object(runtime,'_factory',None), \
             patch('lab11.unpack',return_value=(b'backup',{'private':'fixture'})), \
             patch('lab11.initialize_worker') as init,patch('lab11.pilot102',return_value=factory):
            token=runtime.activate(raw)
            self.assertEqual(token,runtime.MARKER)
            self.assertEqual(runtime.activate(raw),token)
            init.assert_called_once_with(b'backup')
            a,b=factories(versus(token,None))
            self.assertIs(a,runtime.factory)
            self.assertIsNone(b)
            self.assertIsNot(a({}),a({}))
            self.assertNotIn('private',token)
            # Without explicit operator configuration, other sessions don't
            # implicitly receive the private policy just because it is loaded.
            with patch.dict('os.environ',{},clear=True):
                self.assertIsNone(runtime.server_entry())
            with tempfile.TemporaryDirectory() as d:
                path=Path(d)/'test.zip';path.write_bytes(raw)
                with patch.dict('os.environ',{'TCG_PRIVATE_PILOT_BUNDLE':str(path)}):
                    self.assertEqual(runtime.server_entry(),token)
            with self.assertRaises(ValueError):
                runtime.activate(b'other')

    def test_local_worker_only_for_private_policy(self):
        for policy in (runtime.MARKER,versus(None,runtime.MARKER)):
            with patch('deck_search.resources',return_value={'worker_cap':2}):
                runner=SearchRunner(['water'],[],{},lambda cid:(None,''),(),policy,workers=2)
                self.assertEqual(runner.workers,1)
                self.assertEqual(runner.pool,[])


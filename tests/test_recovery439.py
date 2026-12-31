import unittest,copy
from unittest.mock import patch
from tools.recovery439 import MISSING,expected,pack
from tools.analysis434 import jobs
class RecoveryTest(unittest.TestCase):
    def test_frozen_jobs(self):
        for w in MISSING:self.assertEqual([expected(w,p) for p in (0,1)],list(jobs(w)))
        with self.assertRaises(ValueError):expected(9,0)
        with self.assertRaises(ValueError):expected(8,2)
    def test_pack(self):
        parts=[dict(reference='a',panels=[['x'],['y']],rows=[dict(schedule=list(expected(8,p)),seed=expected(8,p)[4])]) for p in (0,1)]
        with patch('tools.analysis434.validate'):
            self.assertEqual(pack(8,parts)['rows'],[d['rows'][0] for d in parts])
            bad=copy.deepcopy(parts);bad[1]['reference']='b'
            with self.assertRaisesRegex(ValueError,'provenance'):pack(8,bad)
            bad=copy.deepcopy(parts);bad[1]['rows'][0]['seed']+=1
            with self.assertRaisesRegex(ValueError,'schedule'):pack(8,bad)
            with self.assertRaisesRegex(ValueError,'schedule'):pack(8,parts[::-1])
if __name__=='__main__':unittest.main()

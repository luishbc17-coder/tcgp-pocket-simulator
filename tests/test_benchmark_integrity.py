import tempfile
from pathlib import Path
import unittest
from benchmark_integrity import source_manifest,verify_manifest,paired_summary

class IntegrityTests(unittest.TestCase):
    def test_changed_source_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/'example.py'
            p.write_text('answer=1')
            m=source_manifest(temp,['example.py'])
            verify_manifest(temp,m)
            p.write_text('answer=2')
            with self.assertRaisesRegex(ValueError,'Source mismatch'):
                verify_manifest(temp,m)

    def test_duplicate_effective_seed_rejected(self):
        rows=[dict(seed=10,offset=1,reference='left',candidate='draw'),
              dict(seed=11,offset=0,reference='right',candidate='left')]
        with self.assertRaisesRegex(ValueError,'Duplicate'):
            paired_summary(rows)
        rows[1]['seed']=100
        result=paired_summary(rows)
        self.assertEqual((result['up'],result['down'],result['delta_pp']),(1,1,0))

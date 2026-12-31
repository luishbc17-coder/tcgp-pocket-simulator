import unittest,io
from contextlib import redirect_stdout
from test_teacher350 import TestEngine
from test_tactics330 import Prior,snapshot
from test_rolling399 import ThreeTurns
from tools.recovery464 import compare,MISSING
from tools.replicate459 import schedule,four

class RecoveryTest(unittest.TestCase):
    def test_split_four(self):
        a=(Prior,ThreeTurns,([],[]),((),()),{},schedule()[2][4],0,TestEngine,snapshot)
        out=io.StringIO()
        with redirect_stdout(out):r=compare(a,'four')
        self.assertIn('ROOT_DONE',out.getvalue());self.assertIn('PHASE_DONE',out.getvalue())
        self.assertEqual(set(r),{'seed','four'});self.assertTrue(r['four']['exact'])
        self.assertEqual(r['four']['digest'],four(a)['digest'])
        self.assertEqual(MISSING,(2,3))
    def test_split_hybrid(self):
        a=(Prior,ThreeTurns,([],[]),((),()),{},schedule()[3][4],0,TestEngine,snapshot)
        out=io.StringIO()
        with redirect_stdout(out):r=compare(a,'hybrid')
        self.assertTrue(r['hybrid']['exact']);self.assertGreater(r['hybrid']['counts']['carry'],0)
        self.assertNotIn('four',r)
if __name__=='__main__':unittest.main()

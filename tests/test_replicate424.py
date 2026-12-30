import unittest
from collections import Counter
from tools.analysis414 import jobs as prior_jobs,WORKERS as PRIOR
from tools.analysis424 import jobs,WORKERS,N,START,MAX_BUDGET
from tools.analysis414 import MAX_BUDGET as B414,N as N414

class ReplicationSchedule(unittest.TestCase):
    def test_complementary_and_fresh(self):
        rows=[r for w in range(WORKERS) for r in jobs(w)]
        self.assertEqual([r[4] for r in rows],list(range(START,START+N)))
        self.assertEqual(Counter((p,o) for p,o,*_ in rows),{(0,0):40,(0,1):40,(1,0):40,(1,1):40})
        for w in range(PRIOR):
            self.assertFalse(set(x[-1] for x in jobs(w))&set(x[-1] for x in prior_jobs(w)))
        self.assertEqual(MAX_BUDGET,N*B414//N414)
if __name__=="__main__":unittest.main()

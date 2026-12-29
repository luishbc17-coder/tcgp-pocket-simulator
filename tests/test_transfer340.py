import unittest
from test_repeat320 import TwoTurns
from test_support315 import Engine,Prior,Rival,snapshot
from tools.transfer340 import paired
from tools.repeat320 import audit_later
from tools.analysis340 import START,N,WORKERS,jobs,roster,valid,validate_audits,aggregate_full


def args(opp=TwoTurns):
    return (Prior,opp,([],[]),((),()),{"stage1":"basic"},START,0,Engine,snapshot)


class TransferTest(unittest.TestCase):
    def test_schedule(self):
        seeds=[s for w in range(WORKERS) for *_,ss in jobs(w) for s in ss]
        self.assertEqual(seeds,list(range(START,START+N)))
        self.assertEqual(N,48000)

    def test_roster(self):
        keys=list(range(328));learn=keys[:16]+keys[144:192]+keys[248:280]
        old=keys[:16]+keys[144:192]
        panels=roster(keys,learn,old)
        self.assertEqual(len(set(sum(panels,[]))),120)
        with self.assertRaises(ValueError):roster(keys,learn,old+[46])

    def test_matched_first_and_later(self):
        row,rr=paired(*args())
        valid(row);self.assertEqual(len(rr),2)
        self.assertEqual(row["old"],row["new"])
        a,b=[audit_later(*args(),rec) for rec in rr]
        validate_audits(dict(rows=[row],audit=dict(first=[a],later=[b])))
        result=aggregate_full([(0,0,0,1,row)])
        self.assertEqual(result["delta_pp"],0)
        self.assertEqual(result["quality"]["delta"]["evolved"],1)
        self.assertEqual(result["first_decision_same_outcome"],1)
        with self.assertRaises(ValueError):validate_audits(dict(rows=[row],audit=dict(first=[b],later=[a])))

    def test_no_later(self):
        row,rr=paired(*args(Rival));valid(row)
        self.assertEqual(len(rr),1)
        self.assertEqual(len(row["actions"]),1)

if __name__=="__main__":unittest.main()

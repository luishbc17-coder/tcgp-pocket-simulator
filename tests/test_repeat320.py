import unittest
from test_support315 import Engine,Prior,Rival,snapshot
from test_turn310 import Player
from tools.repeat320 import triple,audit_later,simulate
from tools.analysis320 import START,N,jobs,roster,valid_row,aggregate
from tools.analysis310 import validate_state


class TwoTurns:
    def __init__(self,lines):self.count=0
    def play_turn(self,b):
        self.count+=1
        if self.count==2:
            b.finished=True;b.winner=0
        else:
            b.players[0]=Player()
            b.current=0;b.turn+=1


def args(opp=TwoTurns,engine=Engine):
    return (Prior,opp,([],[]),((),()),{"stage1":"basic"},START,0,engine,snapshot)


class RepeatTest(unittest.TestCase):
    def test_later_intervention_replay(self):
        row,later=triple(*args())
        valid_row(row)
        self.assertEqual(len(later),1)
        self.assertEqual(row["actions"],["serena_mega_search"]*2)
        self.assertEqual(row["turns"],[4,6])
        audit=audit_later(*args(),later[0])
        validate_state(audit)
        self.assertEqual(audit["context"]["turn"],6)
        for w in audit["worlds"]:
            self.assertEqual(w["results"]["serena_mega_search"]["evolved"],1)
            self.assertEqual(w["results"]["delegate"]["evolved"],0)
        wrong=dict(later[0],state=None)
        with self.assertRaisesRegex(ValueError,"Exact"):
            simulate(*args(),"repeat",target=wrong,action="delegate",world=0)

    def test_no_repeat(self):
        row,later=triple(*args(Rival))
        valid_row(row)
        self.assertEqual(len(row["actions"]),1)
        self.assertEqual(row["new"],row["repeat"])
        self.assertEqual(later,[])

    def test_no_change(self):
        class Locked(Engine):
            def __init__(self,*a,**kw):
                super().__init__(*a,**kw);self.players[0].trainer_locked=True
        row,later=triple(*args(Rival,Locked))
        valid_row(row)
        self.assertEqual(row["actions"],[])
        self.assertEqual(row["old"],row["repeat"])
        self.assertEqual(later,[])

    def test_aggregate_separate_marginal(self):
        row,_=triple(*args())
        r=aggregate([(0,0,0,1,row)])
        self.assertEqual(r["repeat_vs_first"]["delta_pp"],0)
        self.assertEqual(r["repeated_games"],1)
        self.assertEqual(r["total_interventions"],2)
        self.assertEqual(r["first_vs_reference"]["quality"]["delta"]["evolved"],1)

    def test_schedule(self):
        seeds=[s for w in range(20) for *_,ss in jobs(w) for s in ss]
        self.assertEqual(seeds,list(range(START,START+N)))

    def test_roster(self):
        keys=list(range(328));learn=keys[:16]+keys[144:192]+keys[248:280]
        panels=roster(keys,learn)
        self.assertEqual(len(set(panels[0]+panels[1])),60)
        with self.assertRaises(ValueError):roster(keys,learn+[76])

if __name__=="__main__":unittest.main()

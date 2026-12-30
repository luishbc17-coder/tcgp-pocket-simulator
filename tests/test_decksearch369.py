import unittest
from tools.decksearch369 import candidates
from tools.deckrank369 import peer_variants,shortlist,select,schedule,key,OPENING

class RecombinationTests(unittest.TestCase):
    def test_atomic_line(self):
        rows=candidates({"a":2,"b":1},[{"x":2,"y":1}],lambda d:d=={"x":2,"y":1})
        self.assertEqual(len(rows),1)
        self.assertEqual(len(rows[0]["changes"]),3)
    def test_dedup_and_limit(self):
        rows=candidates({"a":2,"b":1},[{"x":2,"y":1}]*2,lambda d:True,limit=2)
        self.assertEqual(len(rows),2)
        self.assertEqual(len({tuple(sorted(r["counts"].items())) for r in rows}),2)
        self.assertTrue(all(sum(r["counts"].values())==3 for r in rows))
    def test_reject_illegal(self):
        self.assertEqual(candidates({"a":2},[{"x":2}],lambda d:False),[])
    def test_depth_budget_and_slot_order(self):
        rows=candidates({"a":2,"b":1},[{"x":2,"y":1}],lambda d:True,depths=(3,))
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["order"],["x","x","y"])
        self.assertEqual(candidates({"a":2},[{"x":2}],lambda d:False,max_examined=1),[])
    def test_peer_selection(self):
        d={"p":2,"a":2,"b":2}
        donors=[("train",{"q":2,"x":2,"y":2},("e",))]
        pool,final=peer_variants(d,("e",),donors,lambda v:True,lambda c:c in ("p","q"),lambda v:{k:.5 for k in OPENING})
        self.assertTrue(any(v["creature_change"] for v in final))
        self.assertTrue(any(not v["creature_change"] for v in final))
        self.assertEqual(final,shortlist(pool))
        self.assertLessEqual(len(final),6)
    def test_fresh_seeds(self):
        from tools.deckrank365 import schedule as prior
        a={s+i for _,_,s,n in schedule(0,"screen") for i in range(n)}
        b={s+i for _,_,s,n in prior(0,"screen") for i in range(n)}
        self.assertFalse(a&b)
    def test_screen_gate(self):
        base={key(*x):["draw"]*x[-1] for x in schedule(0,"screen")}
        worse={k:["right"]*len(v) for k,v in base.items()}
        self.assertEqual(select([base,worse],0),{"legacy":0,"robust":0,"explore_peer":1})

if __name__=="__main__":unittest.main()

import unittest
from tools.deckrank365 import *

def cells(w=0,stage="screen",value="right"):
    return {key(*x):[value]*x[-1] for x in schedule(w,stage)}

class RankTests(unittest.TestCase):
    def test_git_blob(self):
        self.assertEqual(git_blob(b"hello\n"),"ce013625030ba8dba906f756967f9e9ca394464a")
    def test_disjoint_panels_and_seeds(self):
        for w in range(WORKERS):
            a,b=schedule(w,"screen"),schedule(w,"confirm")
            self.assertFalse({r for _,r,_,_ in a}&{r for _,r,_,_ in b})
        all_seeds=[s+i for w in range(WORKERS) for stage in ("screen","confirm")
                   for _,_,s,n in schedule(w,stage) for i in range(n)]
        self.assertEqual(len(all_seeds),len(set(all_seeds)))
    def test_same_unchanged(self):
        base=cells()
        self.assertEqual(select([base,base])["robust"],0)
        self.assertEqual(select([base,base])["old"],0)
        self.assertEqual(compare(base,base)["mean"],0)
    def test_good_both(self):
        q=select([cells(),cells(value="left")])
        self.assertEqual((q["old"],q["robust"]),(1,1))
    def test_policy_dependence(self):
        base=cells(value="draw")
        new={k:["left" if k.startswith("strategic:") else "right"]*len(v) for k,v in base.items()}
        q=select([base,new])
        self.assertEqual((q["old"],q["robust"]),(1,0))
    def test_no_weak_cells(self):
        base=cells(value="draw");new=cells(value="left")
        new[next(iter(new))]=["right"]*SCREEN_GAMES
        self.assertEqual(select([base,new])["robust"],0)
    def test_missing_outcomes(self):
        base=cells();new=dict(base);new.pop(next(iter(new)))
        with self.assertRaises(ValueError):compare(base,new)
        new=cells();new[next(iter(new))]=[]
        with self.assertRaises(ValueError):compare(base,new)

if __name__=="__main__":unittest.main()

import unittest
from deck_package_search import combined,propose_packages,recovery_set
from deck_evolution import optimize_deck
import test_evolution_v0919 as fixture
from unittest.mock import patch
from deck_memory import merge,empty


class PackageTests(unittest.TestCase):
    def test_combine_and_conflicts(self):
        base={'a':2,'b':1,'c':1}
        self.assertEqual(combined(base,{'a':1,'b':1,'c':1,'x':1},{'a':2,'c':1,'y':1}),{'a':1,'c':1,'x':1,'y':1})
        self.assertIsNone(combined(base,{'a':2,'c':1,'x':1},{'a':2,'c':1,'y':1}))
        self.assertIsNone(combined(base,{'a':1,'b':2,'c':1},{'a':2,'c':2}))

    def test_complementary_recoveries_and_legal_dedup(self):
        def row(cards,score,outcomes,seed=7):
            return dict(cards=cards,score=score,screen=dict(games=4,rivals=[dict(name='R',round_seed=seed,round_outcomes=outcomes)]))
        base=row({'a':1,'b':1},.25,['right','right','right','left'])
        a=row({'x':1,'b':1},.5,['left','right','right','left'])
        b=row({'a':1,'y':1},.5,['right','left','right','left'])
        c=row({'a':1,'z':1},.5,['left','right','right','left'])
        self.assertEqual(recovery_set(base,a),{(0,0)})
        self.assertEqual(recovery_set(base,row(a['cards'],.5,['left']*4,8)),set())
        out=propose_packages(base,[a,b,c,a],lambda _:True,lambda _:False)
        self.assertEqual(out[0][0],{'x':1,'y':1})
        self.assertEqual(propose_packages(base,[a,b],lambda _:False,lambda _:False),[])
        self.assertEqual(propose_packages(base,[a,b],lambda _:True,lambda _:True),[])

    def test_integration_and_memory(self):
        get,core,base,opt,rivals=fixture.EvolutionTests().setup_data()
        # Same scenario outcomes for every candidate, enough budget to build siblings.
        def screen(cards,energy,rivals,line,get,seed,*,games_per_rival,focus_ids,**kwargs):
            n=games_per_rival; wins=n//2
            return dict(games=n,wins=wins,rate=.5,rivals=[dict(name='rival',played=n,wins=wins,first_wins=wins//2,second_wins=wins-wins//2,round_outcomes=['left','right']*(n//2),round_seed=seed)])
        with patch('deck_evolution._compiler',return_value=get),patch('deck_evolution._screen',side_effect=screen):
            r=optimize_deck([opt],{'focus':2},core,core,opponents=rivals,objective='competitive',budget=1800,seed=20,package_search=True)
            old=optimize_deck([opt],{'focus':2},core,core,opponents=rivals,objective='competitive',budget=1800,seed=20,package_search=False)
            archive=merge(empty(),r['records'])
            again=optimize_deck([opt],{'focus':2},core,core,opponents=rivals,objective='competitive',budget=1800,seed=20,memory=archive)
            fresh=optimize_deck([opt],{'focus':2},core,core,opponents=rivals,objective='competitive',budget=1800,seed=900000000,memory=archive)
        self.assertGreater(len(r['packages']),0)
        self.assertEqual(old['packages'],[])
        self.assertLessEqual(r['charged_games'],1800)
        self.assertTrue(all(p['combined']['focus']==2 for p in r['packages']))
        self.assertEqual(again['historical_seeds'],0)
        self.assertGreater(fresh['historical_seeds'],0)
        self.assertFalse(r['recommended'])
        self.assertEqual(len(archive['records']),len(r['finalists']))

if __name__=='__main__':unittest.main()

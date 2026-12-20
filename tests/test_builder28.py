from unittest import TestCase
from unittest.mock import patch, MagicMock
from builder28 import candidates, optimize
from builder13_ui import render_optimizer


class OptimizationTests(TestCase):
    def setUp(self):
        self.cat = {k:dict(name=k, type='Trainer') for k in 'abcdefghijkl'}
        self.cat['a']['type']='Pokémon'
        self.base=dict(name='base', cards=dict.fromkeys('abcdefghij',2), energy_types=['water'])
        self.alt=dict(name='alt', cards=dict(self.base['cards'],a=1,b=1,c=1,k=2,l=1), energy_types=['water'])
        self.panel=dict(options=[self.base,self.alt], overall=dict(wins=[9,4]),
                        matchups=[dict(name='r',wins=[9,4])], rivals=[1], seed=10**10,
                        count=16,policy='test')

    def test_limits(self):
        def variants(fixed):
            return candidates(self.base,[self.alt],fixed,self.cat,set(),2)
        self.assertTrue(variants({'b':1}))
        for o in variants({'b':1}):
            self.assertEqual(sum(o['cards'].values()),20)
            self.assertEqual(o['cards']['a'],2)
            self.assertGreaterEqual(o['cards']['b'],1)
        self.assertFalse(variants({'b':2}))
        self.cat['k']['name']='d'
        self.cat['l']['name']='e'
        self.assertFalse(variants({}))

    def test_validation(self):
        for confirm in [False,True]:
            seeds=[]
            def simulate(raw,req):
                seeds.append(req['seed'])
                scores=[5]+[6]*(len(req['options'])-1)
                pair=dict(delta_pp=-4,ci_pp=[-8,-1 if confirm else 1])
                return dict(options=req['options'],matchups=[dict(name='r',wins=scores)],
                            overall=dict(games=16,wins=scores,comparisons=[pair]))
            with patch('builder12.isolated', side_effect=simulate):
                r=optimize(b'', self.panel, {}, self.cat)
            self.assertEqual(r['recommended'],confirm)
            self.assertEqual(r['selected']==self.base,not confirm)
            self.assertEqual(len(set(seeds)),len(seeds))
            self.assertTrue(all(0<=s<10**10 for s in seeds))
            st=MagicMock()
            st.session_state={}
            st.button.side_effect=lambda *a,**kw: kw['key']=='optimize28'
            with patch('builder28.optimize',return_value=r):
                render_optimizer(st,b'',self.panel,{},self.cat)
            self.assertNotIn('deck_lab_draft',st.session_state)
            self.assertEqual(st.download_button.call_count,2)

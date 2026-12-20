import unittest
from unittest.mock import patch
import decision_selector as ds

class TestSelector(unittest.TestCase):
    def test_new_balanced_cases(self):
        tasks=ds.tasks()
        self.assertEqual(len(tasks),1640)
        self.assertEqual(len({s+r for i,j,s,r in tasks}),1640)
        self.assertTrue(all(i!=j and s>=ds.BASE for i,j,s,r in tasks))
        self.assertEqual(sum(r%2 for i,j,s,r in tasks),820)

    def test_reject_holdout(self):
        data=dict(reference_id=ds.REFERENCE,rows=[dict(seed=ds.BASE,offset=0,branches=[])])
        with self.assertRaisesRegex(ValueError,'overlapping'):
            ds.fit(data)

    def test_visible_features(self):
        e=dict(own=[[60,0,0]],opponent=[[50,1,1]],turn=4,kind='attack',before=0,points=[1,2])
        self.assertEqual(ds.features(e),ds.features(dict(e,delta=1,outcome='left',seed=3)))
        n=len(ds.features(e))
        model=dict(mean=[0]*n,scale=[1]*n,weights=[[0]*(n+1),[0]*(n+1)])
        with patch.object(ds.events,'init'):
            ds.setup(None,None,None,model)
            self.assertFalse(ds.select(e))
            model['weights'][0][0]=1
            ds.setup(None,None,None,model)
            self.assertTrue(ds.select(e))

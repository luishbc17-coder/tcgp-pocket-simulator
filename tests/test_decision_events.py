import unittest
from unittest.mock import patch
from types import SimpleNamespace
import decision_events as d

class TestEvents(unittest.TestCase):
    def test_reject_wrong_reference(self):
        with patch.object(d.common, 'init'), patch.object(d.common, 'base', {}, create=True), patch.object(d.common,'policy_id',return_value='different'):
            with self.assertRaises(ValueError):
                d.init('memory','catalog','artifact')

    def run_replay(self,offset,drift=False):
        def run(i,j,seed,off,n,agent):
            if agent.__name__=='Reference':
                return (['right'],{})
            pilot=object.__new__(agent)
            board=SimpleNamespace(points=0,all_in_play=lambda:[])
            battle=SimpleNamespace(current=0,players=[board,board])
            for turn in [3,9]:
                battle.turn=turn
                if pilot.switch(battle,'retreat',1,0):
                    return (['left'],{})
            return (['right'],{})
        with patch.object(d.common,'run',side_effect=run), patch.object(d,'_state',side_effect=[3,9,0 if drift else (3 if offset<2 else 9)]):
            return d.collect((1,2,3200012000,offset))

    def test_first_and_last(self):
        for offset,turn in enumerate([3,3,9,9]):
            row=self.run_replay(offset)
            self.assertEqual(row['events'],2)
            self.assertEqual(len(row['branches']),1)
            branch=row['branches'][0]
            self.assertEqual((branch['turn'],branch['delta']),(turn,1))

    def test_reject_prefix_drift(self):
        with self.assertRaisesRegex(ValueError,'mismatch'):
            self.run_replay(0,True)

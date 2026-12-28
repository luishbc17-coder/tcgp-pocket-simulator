import unittest
import numpy as np
from tools.scale195 import schedule, fine_tune


class Scale(unittest.TestCase):
    def test_all_seeds(self):
        starts = []
        for worker in range(35):
            for a,b,start in schedule(worker):
                self.assertNotEqual(a,b)
                self.assertTrue(0<=a<64 and 0<=b<64)
                starts.append(start)
        self.assertEqual(starts,list(range(192000000,192700000,200)))

    def test_fit(self):
        net = (np.ones((66,32))*.01,np.zeros(32),np.zeros(32),np.zeros(1))
        x = np.ones((64,66),dtype=np.float32)
        trained = fine_tune(x,np.ones(64),net)
        self.assertGreater(trained[-1][0],0)
        self.assertEqual(net[-1][0],0)
        with self.assertRaises(ValueError):
            fine_tune(x,np.ones(64)*2,net)

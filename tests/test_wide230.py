import unittest
import numpy as np
from tools.wide230 import expand,predict,panel,fine_tune


class TestWide(unittest.TestCase):
    def test_initial_predictions(self):
        rng=np.random.default_rng(230)
        old=tuple(rng.normal(size=s) for s in ((66,32),32,32,1))
        x=rng.normal(size=(20,93))
        model=expand(old)
        self.assertEqual(model[0].shape,(93,64))
        np.testing.assert_allclose(predict(x,model),predict(x[:,:66],old),atol=1e-12)
        fitted=fine_tune(x,np.arange(20)%2,model)
        self.assertTrue(np.any(fitted[2][32:]!=0))
        self.assertTrue(np.any(fitted[0][66:,:32]!=0))

    def test_disjoint(self):
        keys=list(range(337))
        test=panel(keys,"fresh")+panel(keys,"replica")
        self.assertEqual(len(set(test)),8)
        self.assertFalse(set(test)&set(keys[:328]))
        self.assertFalse(set(test)&set(panel(keys,"mirror")))
        with self.assertRaises(ValueError):
            panel(keys[:335],"fresh")

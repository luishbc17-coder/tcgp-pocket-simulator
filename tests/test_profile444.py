import unittest
from test_teacher350 import TestEngine,Rival
from test_tactics330 import Prior,snapshot
from tools.profile444 import profile_case,SEEDS,WORLDS
from tools.analysis444 import summarize
class ProfileTest(unittest.TestCase):
    def test_real_replay_timing(self):
        args=(Prior,Rival,([],[]),((),()),{},SEEDS[0],0,TestEngine,snapshot)
        d=profile_case(args);self.assertGreater(d['eligible'],0);self.assertGreaterEqual(d['timed_rollouts'],2*len(WORLDS));self.assertGreater(len(d['profile']),0)
        q=summarize(d['rows']);self.assertAlmostEqual(q['prefix_share']+q['world_share']+q['suffix_share'],1.)
    def test_invalid_partition(self):
        with self.assertRaises(ValueError):summarize([dict(prefix=1,world=1,suffix=1,total=4,turn=1,terminal_turn=2)])
if __name__=='__main__':unittest.main()

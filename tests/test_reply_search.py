import unittest
import reply_search as rs

class ReplyTests(unittest.TestCase):
    def test_stay_if_tied(self):
        self.assertEqual(rs.choose({0:[.4]*3,1:[.4]*3},1),1)

    def test_ignore_isolated_win(self):
        self.assertEqual(rs.choose({0:[.1]*3,1:[.1,.1,1.]},0),0)

    def test_veto_bad_scenario(self):
        self.assertEqual(rs.choose({0:[.4]*3,1:[1.,1.,.1]},0),0)

    def test_stay_or_switch(self):
        self.assertEqual(rs.choose({0:[.7]*3,1:[.2]*3},1),0)
        self.assertEqual(rs.choose({0:[.1]*3,1:[.4]*3,2:[.6]*3},0),2)

    def test_seeds_and_seats(self):
        tasks=rs.tasks()
        self.assertEqual(len(tasks),1640)
        self.assertEqual(len({s+r for i,j,s,r in tasks}),1640)
        self.assertTrue(all(i!=j and s>=3400000000 for i,j,s,r in tasks))
        for p in range(4):
            self.assertEqual(sum(r%4==p for i,j,s,r in tasks),410)

    def test_draw_is_nonwin(self):
        rows=[dict(reference=a,candidate=b,search=[],reference_cpu=1,candidate_cpu=1)
              for a,b in [('draw','left'),('left','draw'),('right','draw')]]
        m=rs.summary(rows)
        self.assertEqual((m['up'],m['down'],m['delta_pp']),(1,1,0))

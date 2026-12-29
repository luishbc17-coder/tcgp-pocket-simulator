import unittest
from tools.gate285 import allow,policy
from tools.analysis285 import jobs,summarize,MODES,N
from test_boundary280 import Old,New,battle,opt


class Prior(Old):
    def select_energy_target(self,p):
        options=[opt(None),opt(0),opt(1)]
        selected=self.pick(p,p,options,options[0],"attach")
        return p.all_in_play()[selected["attach"]] if selected["attach"] is not None else None


class GateTests(unittest.TestCase):
    def test_allowed_transitions(self):
        for mode in ("energy_gate","both_gate"):
            for target in (0,1,2,3):
                self.assertTrue(allow("attach",None,target,mode))
            self.assertFalse(allow("attach",0,1,mode))
            self.assertFalse(allow("attach",0,None,mode))
        self.assertTrue(allow("retreat",None,1,"retreat_gate"))
        self.assertFalse(allow("retreat",None,0,"retreat_gate"))
        self.assertFalse(allow("retreat",1,None,"both_gate"))
        self.assertFalse(allow("attach",None,1,"retreat_gate"))
        self.assertFalse(allow("retreat",None,1,"energy_gate"))

    def test_gate_at_final_boundary_only(self):
        b=battle()
        agent=policy(Prior,New,"both_gate")({})
        p=b.players[0]
        old=agent.select_energy_target(p)
        self.assertIsNone(old)
        self.assertEqual(agent.final_training_record(b,0),{})
        new=agent._coordinate_action(b,"energy",old)
        self.assertIs(new,p.bench[0])
        self.assertEqual(agent.final_training_record(b,0),{"attach":1})
        old=agent._retreat_option(b)
        self.assertIsNone(old)
        self.assertIs(agent._coordinate_action(b,"retreat",old),p.bench[0])
        self.assertEqual(agent.final_training_record(b,0),{"attach":1,"retreat":1})

    def test_gates_do_not_leak(self):
        b=battle()
        p=b.players[0]
        energy=policy(Prior,New,"energy_gate")({})
        self.assertIsNone(energy._coordinate_action(b,"retreat",energy._retreat_option(b)))
        retreat=policy(Prior,New,"retreat_gate")({})
        self.assertIsNone(retreat._coordinate_action(b,"energy",retreat.select_energy_target(p)))

    def test_ambiguous_planning_not_used(self):
        b=battle()
        agent=policy(Prior,New,"energy_gate")({})
        agent.pending=("attach",[(None,0),(None,1)])
        self.assertIsNone(agent._coordinate_action(b,"energy",None))
        self.assertFalse(agent.final_training_record(b,0))

    def test_schedule_and_budget(self):
        seeded=set()
        for w in range(20):
            for i,j,group in jobs(w):
                self.assertTrue(0<=i<96 and 0<=j<96)
                self.assertFalse(seeded.intersection(group))
                seeded.update(group)
        self.assertEqual(len(seeded),N)
        self.assertEqual(N*len(MODES),80000)
        self.assertGreater(min(seeded),432020000)

    def test_paired_points(self):
        rows=[
            (0,1,[1,["draw","right","left","draw","left"],[{"attach":1},{},{"attach":1}]]),
            (2,3,[2,["left","left","left","draw","draw"],[{},{"retreat":1},{"retreat":1}]])
        ]
        got=summarize(rows)
        self.assertEqual(got["delta_pp"],[-25,25,-25,0])
        self.assertEqual(got["interventions"]["both_gate"],{"attach":1,"retreat":1})
        self.assertEqual(got["clusters"],2)

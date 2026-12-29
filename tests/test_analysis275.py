import unittest
from types import SimpleNamespace as NS
from tools.analysis275 import seeds, summarize, MODES, PER_GROUP
from tools.analysis270 import seeds as old_seeds
from tools.trace275 import trace_policy, check_replay, FIELDS


def opt(slot):
    return dict(attach=slot,retreat=slot,**{k:0 for k in FIELDS})


class Old:
    def __init__(self, lines):
        pass

    def pick(self,p,foe,opts,default,kind):
        return default


class New:
    def pick(self,p,foe,opts,default,kind):
        return opts[-1]


def player():
    return NS(points=0,energy_used=False,all_in_play=lambda:[])


class TraceTests(unittest.TestCase):
    def test_exactly_one_change_and_prefix(self):
        p, foe = player(),player()
        a,b=opt(0),opt(1)
        prior,once = trace_policy(Old,New,False)({}),trace_policy(Old,New,True)({})
        for agent in (prior,once):
            self.assertIs(agent.pick(p,foe,[a],a,"attach"),a)
        self.assertIs(prior.pick(p,foe,[a,b],a,"retreat"),a)
        self.assertIs(once.pick(p,foe,[a,b],a,"retreat"),b)
        self.assertIs(once.pick(p,foe,[a,b],a,"attach"),a)
        battle=NS(players=[p,foe],turn=5)
        record=prior.final_training_record(battle,0)
        event,delta=check_replay(record,once.final_training_record(battle,0),["left"]*5)
        self.assertEqual(event["kind"],"retreat")
        self.assertEqual(delta,[0,0,0,0])
        with self.assertRaises(ValueError):
            check_replay(record,dict(record,prefix="wrong"),["left"]*5)

    def test_no_divergence_must_not_change_outcome(self):
        p,foe=player(),player()
        a=opt(None)
        old=trace_policy(Old,New,False)({})
        old.pick(p,foe,[a],a,"retreat")
        record=old.final_training_record(NS(players=[p,foe],turn=3),0)
        self.assertIsNone(check_replay(record,record,["draw"]*5)[0])
        with self.assertRaises(ValueError):
            check_replay(record,record,["draw"]*4+["left"])

    def test_seed_budget_and_disjoint(self):
        new={s for g in range(500) for s in seeds(g)}
        old={s for g in range(500) for s in old_seeds(g)}
        self.assertEqual(len(new),500*PER_GROUP)
        self.assertFalse(new&old)
        self.assertEqual(len(new)*len(MODES),80000)

    def test_paired_score(self):
        rows=[(0,1,[1,["draw","left","right","left","right"],None,[0,0,0,0]]),
              (1,0,[2,["right","left","right","draw","left"],None,[2,0,2,2]])]
        a=summarize(rows)
        self.assertEqual(a["delta_pp"],[75,-25,50,25])
        self.assertEqual(a["interaction_pp"],0)
        self.assertEqual(a["changes"][-1],dict(better=1,worse=1))
        self.assertEqual(a["once_terminal_mean_delta"],[1,0,1,1])
        self.assertEqual(a["clusters"],1)
        self.assertIsNone(a["ci95_exploratory_pp"][0])

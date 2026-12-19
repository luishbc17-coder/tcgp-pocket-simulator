import unittest
from battle_engine import Card, Attack
from deck_objectives import energy_review, focus_summary, focus_cautions, objective_bonus
from strategic_cards import diagnostic_priorities

class ObjectivesTests(unittest.TestCase):
    def test_energy(self):
        a=Card('u','Umbreon fixture','pokemon',attacks=(Attack('hit',('darkness','colorless'),60),))
        b=Card('g','Glaceon fixture','pokemon',attacks=(Attack('hit',('water',),60),))
        self.assertEqual(energy_review([a],['grass'])['suggested'],['darkness'])
        self.assertEqual(energy_review([a],['grass'])['blocked'],['Umbreon fixture'])
        self.assertFalse(energy_review([a],['darkness'])['blocked'])
        self.assertEqual(set(energy_review([a,b],['grass'])['suggested']),{'darkness','water'})
    def test_zero_wins(self):
        weights,evidence=diagnostic_priorities({'rivals':[{'name':'r','played':128,'wins':0,'losses':128,'match_diagnostics':{'issues':[
            {'key':'energy_block','loss_rate':1,'excess_loss_rate':None,'sufficient_groups':False},
            {'key':'empty_board','loss_rate':1,'excess_loss_rate':None,'sufficient_groups':False}]}}]},'r')
        self.assertGreater(weights['energy_team'],0)
        self.assertEqual(evidence[0]['basis'],'loss_frequency')
        self.assertEqual(len(evidence),1)
    def test_umbreon_regression(self):
        # Aggregates transcribed from uploaded experiment (5), not new games.
        def screen(g): return {'rivals':[{'match_diagnostics':{'focus_ids':['a4-112'],'groups':{'all':g}}}]}
        before=focus_summary(screen({'games':384,'focus_absent':101,'focus_no_attack':2,'attacks':1470,'focus_attacks':869}))
        after=focus_summary(screen({'games':384,'focus_absent':102,'focus_no_attack':144,'attacks':1314,'focus_attacks':358}))
        a={'focus_play':.740234375,'focus_damage':.740234375}; b={'focus_play':.734375,'focus_damage':.421875}
        self.assertAlmostEqual(before['attack_share'],869/1470)
        self.assertAlmostEqual(after['attack_presence'],138/384)
        self.assertTrue(focus_cautions('protagonist',before,after,a,b))
        self.assertTrue(focus_cautions('shared',before,after,a,b))
        self.assertFalse(focus_cautions('competitive',before,after,a,b))
        self.assertFalse(focus_cautions('support',before,after,a,b))
    def test_missing_telemetry(self):
        self.assertIsNone(focus_summary(None)['attack_presence'])
        self.assertEqual(objective_bonus('competitive',None),0)

if __name__=='__main__': unittest.main()

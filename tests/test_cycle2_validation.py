import unittest
from copy import deepcopy
from unittest.mock import patch
from collections import Counter

from battle_engine import Battle,RuleError
from battle_audit import StateInvariantError
from turn_combo import CombinedPilot,CandidateRejected,_advance,_public_preview
from batch_runner import run_technical_batch
from batch_gate_adapter import batch_to_rows
from paired_gate import paired_report
from evolution_statistics import compare
from validation_cache import position_key,model_key
from test_ablation_v09211 import varied
from test_match_diagnostics import deck


class Cycle2Validation(unittest.TestCase):
    def test_content_cache_mutation(self):
        m={'situations':[{'x':[1]}],'decks':[{'cards':{'a':2}}],'action_labels':[]}
        g=[{'id':'a','damage':20}]
        obs=position_key(m['situations'])
        old=model_key(m,g,'ref',obs)
        self.assertEqual(old,model_key(deepcopy(m),deepcopy(g),'ref',obs))
        m['situations'][0]['x'].append(3)
        self.assertNotEqual(obs,position_key(m['situations']))
        g[0]['damage']=40
        self.assertNotEqual(old,model_key(m,g,'ref',obs))
        self.assertNotEqual(model_key(m,g,'ref',obs),model_key(m,g,'new',obs))
        before=model_key(m,g,'ref',obs)
        m['decks'][0]['cards']['a']=1
        self.assertNotEqual(before,model_key(m,g,'ref',obs))

    def test_preview_failure_classification(self):
        game=Battle(varied(),deck('rival'),seed=10,force_first=0)
        game.begin_turn()
        preview=_public_preview(game)
        for exc in (TypeError('bug'),StateInvariantError('corrupt'),IndexError('bad slot')):
            with patch('turn_combo._apply',side_effect=exc),self.assertRaises(type(exc)):
                _advance(preview,('energy','',0))
        with patch('turn_combo._apply',side_effect=RuleError('illegal')):
            self.assertIsNone(_advance(preview,('energy','',0)))

    def test_combined_reference_and_candidate_errors(self):
        game=Battle(varied(),deck('rival'),seed=10,force_first=0)
        game.begin_turn()
        pilot=CombinedPilot.__new__(CombinedPilot)
        pilot.combo_searches=0;pilot.pilot_counts=Counter();pilot.pool=[]
        action=(('trainer','research',None),)
        with patch('turn_combo.draw_candidate',return_value=action),patch('turn_combo.tactical_candidate',return_value=None),patch('turn_combo._hypotheses',return_value=((),[1])),patch('turn_combo.sampled_battle',return_value=game),patch('sequence_pilot.SequencePilot._after_setup',return_value='fallback'):
            for exc in (RuleError('broken ref'),TypeError('bug'),StateInvariantError('corrupt')):
                pilot.combo_searches=0
                with patch.object(pilot,'_branch',side_effect=exc),self.assertRaises(type(exc)):
                    pilot._after_setup(game)
            pilot.combo_searches=0
            with patch.object(pilot,'_branch',side_effect=[0,CandidateRejected('illegal')]):
                self.assertEqual(pilot._after_setup(game),'fallback')
            self.assertEqual(pilot.pilot_counts['combo_invalid'],1)
            pilot.combo_searches=0
            with patch.object(pilot,'_branch',side_effect=[0,RuleError('suffix broken')]),self.assertRaises(RuleError):
                pilot._after_setup(game)

    def test_actual_batches_pairing_and_draws(self):
        a,b=varied(),deck('rival')
        kw=dict(games=8,seed=200,keep_replay=False,collect_details=False,collect_outcomes=True,agent_mode='strategic',round_offset=4)
        x=run_technical_batch(a,b,('water',),('water',),**kw)
        self.assertEqual(x['failed'],0,x['errors'])
        rows=batch_to_rows(x,deepcopy(x),'A',seed=200,round_offset=4)
        r=paired_report(rows,min_pairs=8)
        self.assertEqual(r['overall']['delta'],0)
        self.assertLess(r['overall']['ci_low'],0)
        self.assertTrue(r['balanced_order'])
        for change in ('round_offset','policy_ids','decks'):
            bad=deepcopy(x)
            if change=='round_offset':bad[change]=0
            elif change=='policy_ids':bad[change][1]='wrong'
            else:bad[change]['right']['signature']='wrong'
            with self.assertRaises(ValueError):
                batch_to_rows(x,bad,'A',seed=200,round_offset=4)

    def test_draw_estimand_and_duplicate_seed(self):
        rows=[dict(matchup='A',seed=i,side=(i//2)%2,first=i%2,baseline=0,candidate=.5) for i in range(128)]
        r=paired_report(rows)
        self.assertEqual(r['overall']['delta'],0)
        self.assertLess(r['overall']['ci_low'],0)
        self.assertFalse(r['accepted'])
        with self.assertRaises(ValueError):
            paired_report([rows[0],dict(rows[0],side=1)])
        unbalanced=[dict(x,first=0,candidate=1) for x in rows]
        self.assertFalse(paired_report(unbalanced)['accepted'])
        a=dict(rivals=[dict(name='A',played=128,wins=0,round_seed=1,round_outcomes=['draw']*128)])
        b=dict(rivals=[dict(name='A',played=128,wins=0,round_seed=1,round_outcomes=['right']*128)])
        stat=compare(a,b,comparisons=2)
        self.assertEqual(stat['lower'],r['overall']['ci_low'])


if __name__=='__main__':unittest.main()

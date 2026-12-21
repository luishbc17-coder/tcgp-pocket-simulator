import unittest
from unittest.mock import patch
from dataclasses import replace
from battle_engine import Card
from battle_audit import AuditedBattle
from match_diagnostics import MatchObserver, MatchDiagnostics
from batch_runner import run_technical_batch
from evolution_statistics import compare, wilson
from deck_evolution import optimize_deck
from deck_lab import _screen
import test_evolution_v0919 as old_tests
from test_match_diagnostics import deck


def screen(outcomes, seed=100):
    n=len(outcomes); w=outcomes.count('left')
    return {'wins':w,'games':n,'rate':w/n,'rivals':[{'name':'r','played':n,'wins':w,'round_seed':seed,'round_outcomes':outcomes}]}

class StatisticsTests(unittest.TestCase):
    def test_pair_counts_and_draws(self):
        a=screen(['left','left','right','draw']*100); b=screen(['left','right','left','draw']*100)
        d=compare(a,b,comparisons=3)
        self.assertTrue(d['paired']); self.assertEqual(d['improved_pairs'],100); self.assertEqual(d['worsened_pairs'],100)
        self.assertEqual(d['delta'],0); self.assertLess(d['lower'],0); self.assertGreater(d['upper'],0)
    def test_clear_gain_and_multiple_comparisons(self):
        a=screen(['left']*600); b=screen(['right']*200+['left']*400)
        d=compare(a,b,comparisons=3)
        self.assertGreater(d['lower'],0); self.assertAlmostEqual(d['delta'],1/3)
        self.assertLess(d['lower'],compare(a,b)['lower'])
        self.assertGreater(wilson(0,20)[1],0)
    def test_different_seeds_and_legacy_are_not_paired(self):
        a=screen(['left']*50+['right']*50); b=screen(['left']*50+['right']*50,seed=101)
        self.assertFalse(compare(a,b)['paired']); del b['rivals'][0]['round_outcomes']; self.assertFalse(compare(a,b)['paired'])
    def test_pairing_rejects_offset_and_opponent_mismatch(self):
        a=screen(['left','right']*10); b=screen(['right','left']*10)
        a['rivals'][0]['round_offset']=0
        b['rivals'][0]['round_offset']=100
        self.assertFalse(compare(a,b)['paired'])
        b['rivals'][0]['round_offset']=0
        for x,label in ((a,'candidate'),(b,'reference')):
            x['rivals'][0].update(deck_signatures={'left':label,'right':'fixed'},
                                  policy_ids=[label,'fixed_pilot'])
        self.assertTrue(compare(a,b)['paired'])
        b['rivals'][0]['policy_ids'][1]='other'
        with self.assertRaises(ValueError): compare(a,b)
        b['rivals'][0]['policy_ids'][1]='fixed_pilot'
        b['rivals'][0]['deck_signatures']['right']='other'
        with self.assertRaises(ValueError): compare(a,b)

    def test_observer_immediate_heal_and_mobility(self):
        a=[replace(c,retreat=2) if c.kind=='pokemon' else c for c in deck('a')]
        leaf=Card('leaf','Leaf','supporter',effect='leaf'); potion=Card('potion','Potion','item',effect='potion')
        a[-4:]=[leaf,leaf,potion,potion]
        b=deck('b')
        # Choose an actual opening that contains a Leaf, Potion and a Bench.
        for seed in range(100):
            game=AuditedBattle(a,b,seed=seed,force_first=0); game.begin_turn(); p=game.players[0]
            if leaf in p.hand and potion in p.hand and p.bench: break
        else: self.fail('No test opening')
        obs=game.match_observer=MatchObserver(game,0)
        self.assertIn('leaf',obs.retreat_unlocks)
        p.active.damage=30
        game.play_trainer(potion,p.active)
        self.assertEqual(obs.contributions['potion']['immediate_heal_hp'],20)
        diag=MatchDiagnostics(); diag.record(obs.finish(game),'right'); d=diag.report()
        self.assertEqual(d['trainers']['leaf']['groups']['loss']['retreat_opportunity_unused_games'],1)
        self.assertEqual(d['contributions']['potion']['groups']['loss']['immediate_heal_hp'],20)
    def test_outcomes_collection_does_not_change_game(self):
        args=dict(games=12,seed=90,keep_replay=False,collect_details=False,agent_mode='strategic',diagnose=True)
        a,b=deck('a'),deck('b')
        x=run_technical_batch(a,b,('water',),('water',),**args)
        y=run_technical_batch(a,b,('water',),('water',),collect_outcomes=True,**args)
        self.assertEqual(x['outcomes'],y['outcomes']); self.assertEqual(x['match_diagnostics'],y['match_diagnostics'])
        self.assertEqual(len(y['round_outcomes']),12); self.assertEqual(y['round_outcomes'].count('left'),y['outcomes']['left'])
    def test_failed_screen_keeps_exact_error(self):
        get,core,base,opt,rivals=old_tests.EvolutionTests().setup_data(); details=[]
        fake={'completed':1,'failed':1,'not_attempted':0,'seed':123,'errors':[{'round':2,'seed':124,'message':'test error','events':['test event']}]}
        with patch('batch_runner.run_technical_batch',return_value=fake):
            r=_screen(base,('water',),[('rival',rivals[0]['cards'],('water',))],{},get,23,games_per_rival=2,paired=True,failure_details=details)
        self.assertIsNone(r); self.assertEqual(details[0]['errors'][0]['seed'],124); self.assertEqual(details[0]['completed'],1)
    def test_controlled_swaps_budget_and_failure_record(self):
        get,core,base,opt,rivals=old_tests.EvolutionTests().setup_data(); calls=[]
        # Three distinct valid rival lists; all results intentionally equivalent.
        for i,cid in enumerate(('g','child')):
            if cid=='child': cid='g' # second distinct roster changes different card count
            other=dict(rivals[0]['cards']); old=('e','f')[i]; del other[old]; other[cid]=2
            rivals.append(dict(name=f'r{i}',cards=other,energy_types=['water']))
        def sim(cards,energy,rivals,line,get,seed,*,games_per_rival,focus_ids,**kwargs):
            n=games_per_rival; calls.append((cards.copy(),seed,n)); rows=[]
            if len(calls)==2:
                kwargs['failure_details'].append({'rival':'rival','seed':seed,'completed':0,'errors':[{'message':'mock failure'}]}); return None
            for i,(name,_,_) in enumerate(rivals):
                outcomes=['left','right']*(n//2); wins=outcomes.count('left')
                rows.append({'name':name,'played':n,'wins':wins,'losses':n-wins,'first_wins':wins//2,'second_wins':wins-wins//2,'round_seed':seed+i*1000,'round_outcomes':outcomes,'match_diagnostics':{'focus_ids':focus_ids,'groups':{'win':{'games':wins,'attacks':wins*2,'focus_attacks':wins},'loss':{'games':n-wins,'attacks':n-wins,'focus_attacks':0}},'trainers':{'speed':{'groups':{'win':{'seen':wins,'used':0},'loss':{'seen':n-wins,'used':0}}}}}})
            return {'games':n*len(rows),'wins':sum(r['wins'] for r in rows),'rate':.5,'rivals':rows}
        with patch('deck_evolution._compiler',return_value=get),patch('deck_evolution._screen',side_effect=sim):
            r=optimize_deck([opt],{'focus':2},core,core,opponents=rivals,budget=5000,seed=12,objective='competitive')
        self.assertLessEqual(r['charged_games'],5000); self.assertEqual(r['validation_games_per_rival'],192)
        self.assertEqual(r['failed_screens'],1); self.assertEqual(r['failure_log'][0]['details'][0]['errors'][0]['message'],'mock failure')
        self.assertTrue(any(x['method']=='controlled_swap' and x['removed']=={'speed':1} for x in r['interventions']))
        self.assertTrue(r['learning']['cards']); self.assertTrue(all(x['comparison']['paired'] for x in r['finalists']))
        self.assertFalse(r['recommended']); self.assertEqual(r['preferred_cards'],base)
        self.assertTrue(all(sum(x['cards'].values())==20 and x['cards']['focus']==2 for x in r['search_results']))
        self.assertEqual(len(calls),len({(tuple(sorted(c.items())),s,n) for c,s,n in calls}))

if __name__=='__main__': unittest.main()

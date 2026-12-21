import unittest
import json
from pathlib import Path
from unittest.mock import patch
from battle_engine import Card, Attack
from deck_evolution import optimize_deck, pareto, distance, confirm_evolution
from deck_objectives import objective_eligible
from deck_lab import _structure


def mon(cid,damage=40,stage=0,parent=''):
    return Card(cid,cid,'pokemon',stage=stage,evolves_from=parent,hp=100,points=1,element='water',attacks=(Attack('Hit',('water',),damage),))

class EvolutionTests(unittest.TestCase):
    def setup_data(self):
        cards=[mon('focus'),mon('b'),mon('c'),mon('d'),mon('e'),mon('f'),mon('g',80),mon('rival',60),mon('child',80,1,'b')]
        cards += [Card(cid,cid,kind,effect=effect) for cid,kind,effect in [('ball','item','pokeball'),('draw','supporter','research'),('cape','tool','giant_cape'),('speed','item','x_speed'),('misty','supporter','misty'),('iono','supporter','iono')]]
        by={c.id:c for c in cards}; get=lambda cid:(by.get(cid),'')
        core=[{'id':c.id,'name':c.name} for c in cards]
        base={cid:2 for cid in ('focus','b','c','d','e','f','ball','draw','cape','speed')}
        other={cid:2 for cid in ('rival','b','c','d','e','f','ball','draw','cape','speed')}
        opt={'cards':base,'energy_types':['water'],'diagnosis':{'focus_ids':['focus']}}
        rivals=[{'name':'rival','cards':other,'energy_types':['water']}]
        return get,core,base,opt,rivals
    def test_confirmation_uses_fresh_paired_games_and_preserves_pins(self):
        get, core, base, opt, rivals = self.setup_data()
        candidate = dict(base)
        candidate['g'] = candidate.pop('f')
        with patch('deck_evolution._compiler', return_value=get):
            result = confirm_evolution(
                opt, candidate, {'focus': 2}, core, core, opponents=rivals,
                objective='competitive', seed=99_000_000, games_per_rival=20)
            with self.assertRaises(ValueError):
                confirm_evolution(opt, candidate, {'f': 2}, core, core,
                    opponents=rivals, objective='competitive', seed=99_000_000,
                    games_per_rival=20)
        self.assertTrue(result['comparison']['paired'])
        self.assertEqual(result['comparison']['games'], 20)
        self.assertEqual([r['games'] for r in result['records']], [20, 20])
        self.assertTrue(all(r['seed'] == 99_000_000 for r in result['records']))

    def test_confirmation_approves_only_measured_gain(self):
        get, core, base, opt, rivals = self.setup_data()
        candidate = dict(base)
        candidate['g'] = candidate.pop('f')
        def screen(cards, zone, rivals, line, get, seed, **kwargs):
            n = kwargs['games_per_rival']
            wins = 900 if cards == candidate else 100
            return dict(wins=wins, games=n, rate=wins/n, rivals=[
                dict(name='rival', played=n, wins=wins, round_seed=seed,
                     round_outcomes=['left']*wins+['right']*(n-wins))])
        with patch('deck_evolution._compiler', return_value=get), patch(
                'deck_evolution._screen', side_effect=screen):
            result = confirm_evolution(opt, candidate, {}, core, core,
                opponents=rivals, objective='competitive', seed=12)
        self.assertTrue(result['approved'])
        self.assertGreater(result['comparison']['lower'], 0)
        self.assertEqual([r['selected'] for r in result['records']], [False, True])
        with patch('deck_evolution._compiler', return_value=get), patch(
                'deck_evolution._screen', return_value=None):
            with self.assertRaises(ValueError):
                confirm_evolution(opt, candidate, {}, core, core,
                    opponents=rivals, objective='competitive', seed=12)

    def test_package_ranking_combines_complementary_changes(self):
        from deck_package_search import propose_packages, paired_changes
        base = {'a': 1, 'b': 1, 'c': 1}
        def row(cards, outcomes, seed=123):
            return dict(cards=cards, score=.5, screen=dict(games=4, rivals=[
                dict(name='rival', round_seed=seed, round_outcomes=outcomes)]))
        parent = row(base, ['left','left','right','right'])
        first = row({'x':1,'b':1,'c':1}, ['right','left','left','right'])
        repeated = row({'a':1,'y':1,'c':1}, ['right','left','left','right'])
        complementary = row({'a':1,'b':1,'z':1}, ['left','right','right','left'])
        ranked = propose_packages(parent, [first, repeated, complementary],
                                  lambda c: True, lambda s: False, limit=3)
        self.assertIn('z', ranked[0][0])
        self.assertNotIn('z', ranked[-1][0])
        self.assertEqual(paired_changes(parent, dict(first, screen=dict(
            games=4, rivals=first['screen']['rivals']*2))), (set(),set()))
        blocked = propose_packages(parent, [first, complementary],
                                   lambda c: 'a' in c, lambda s: False)
        self.assertEqual(blocked, [])

    def test_evolve_team_preserves_pins_and_checks_parent(self):
        get, core, base, opt, rivals = self.setup_data()
        def swap(old, new):
            cards = dict(base)
            cards[new] = cards.pop(old)
            return dict(opt, cards=cards)
        candidates = [opt, swap('c', 'child'), swap('b', 'child'),
                      swap('focus', 'g'), swap('cape', 'g')]
        with patch('deck_evolution._compiler', return_value=get):
            report = optimize_deck(candidates, {'focus':2, 'cape':2}, core, core,
                                   opponents=rivals, objective='competitive',
                                   budget=800, seed=12, evolve_team=True, package_search=True)
        self.assertEqual(report['initial_seeds'], 2)
        self.assertGreater(report['team_variants'], 0)
        self.assertTrue(report['packages'])
        for package in report['packages']:
            self.assertGreater(package['games'], 0)
            self.assertEqual(package['combined']['focus'], 2)
            self.assertEqual(package['combined']['cape'], 2)
        self.assertEqual(report['finalists'][0]['cards'], base)
        self.assertLessEqual(report['charged_games'], 800)
        for row in report['search_results'] + report['finalists']:
            cards = row['cards']
            self.assertEqual(sum(cards.values()), 20)
            self.assertEqual(cards['focus'], 2)
            self.assertEqual(cards['cape'], 2)
            if 'child' in cards:
                self.assertIn('b', cards)

    def test_preserve_team_only_swaps_unpinned_trainers(self):
        get, core, base, opt, rivals = self.setup_data()
        with patch('deck_evolution._compiler', return_value=get):
            result = optimize_deck([opt], {'focus': 2, 'cape': 2}, core, core,
                                   opponents=rivals, objective='competitive',
                                   budget=800, seed=12, preserve_team=True)
        def team(cards):
            return {k: v for k, v in cards.items() if get(k)[0].kind == 'pokemon'}
        self.assertGreater(result['candidates'], 1)
        for row in result['search_results'] + result['finalists']:
            self.assertEqual(team(base), team(row['cards']))
            self.assertEqual(row['cards']['cape'], 2)
            self.assertEqual(sum(row['cards'].values()), 20)
        if not result['recommended']:
            self.assertEqual(result['preferred_cards'], base)

    def test_real_engine_budget_pin_and_holdout(self):
        get,core,base,opt,rivals=self.setup_data()
        with patch('deck_evolution._compiler',return_value=get):
            r=optimize_deck([opt],{'focus':2},core,core,opponents=rivals,priority='rival',objective='competitive',budget=320,seed=12)
        self.assertLessEqual(r['charged_games'],320)
        self.assertEqual(r['completed_games'],r['charged_games'])
        self.assertGreater(r['candidates'],1)
        self.assertGreater(len(r['history']),0)
        self.assertEqual(r['finalists'][0]['cards'],base)
        self.assertNotEqual(r['search_seed'],r['validation_seed'])
        self.assertTrue(all(_structure(x['cards'],('water',),get,{}, {'focus':2}) for x in r['finalists']+r['search_results']))
        self.assertTrue(all(x['screen']['games']==r['validation_games_per_rival'] for x in r['finalists']))
        json.dumps(r)
        print('Evolution real engine:',r['candidates'],'lists;',r['charged_games'],'games;',len(r['finalists']),'holdout lists')
    def test_budget_and_reproducibility_mock(self):
        get,core,base,opt,rivals=self.setup_data(); calls=[]
        def screen(cards,energy,rivals,line,get,seed,*,games_per_rival,focus_ids,**kwargs):
            n=games_per_rival; calls.append((tuple(sorted(cards.items())),seed,n)); wins=n//2
            return {'games':n,'wins':wins,'rate':wins/n,'rivals':[{'name':'rival','played':n,'wins':wins,'losses':n-wins,'first_wins':wins//2,'second_wins':wins-wins//2,'match_diagnostics':{'focus_ids':focus_ids,'groups':{'win':{'games':wins,'attacks':wins*2,'focus_attacks':wins},'loss':{'games':n-wins,'attacks':n-wins,'focus_attacks':0}}}}]}
        with patch('deck_evolution._compiler',return_value=get),patch('deck_evolution._screen',side_effect=screen):
            a=optimize_deck([opt],{'focus':2},core,core,opponents=rivals,budget=1000,seed=123,objective='competitive'); first=calls[:]; calls.clear()
            b=optimize_deck([opt],{'focus':2},core,core,opponents=rivals,budget=1000,seed=123,objective='competitive')
        self.assertEqual(a,b); self.assertEqual(first,calls); self.assertEqual(len(calls),len(set(calls))); self.assertLessEqual(sum(x[2] for x in calls),1000)
        self.assertFalse(a['recommended']); self.assertEqual(a['preferred_cards'],base); self.assertTrue(a['intermediate_results'])
    def test_umbreon_objectives(self):
        s={'rivals':[{'match_diagnostics':{'focus_ids':['a4-112'],'groups':{'all':{'games':384,'focus_absent':108,'focus_no_attack':143,'attacks':1196,'focus_attacks':373}}}}]}
        self.assertFalse(objective_eligible('protagonist',s,['a4-112']))
        self.assertTrue(objective_eligible('competitive',s,['a4-112']))
        self.assertTrue(objective_eligible('shared',s,['a4-112']))
    def test_pareto_and_distance(self):
        def r(w,a): return {'metrics':{'win':w,'priority':w,'first':w,'second':w,'worst':w,'focus':{'attack_share':a,'attack_presence':a,'presence':a}}}
        a,b,c=r(.6,.3),r(.4,.7),r(.3,.2)
        self.assertEqual(pareto([a,b,c],'protagonist'),[a,b]); self.assertEqual(distance({'a':2,'b':1},{'a':1,'b':2}),1)

if __name__=='__main__': unittest.main()

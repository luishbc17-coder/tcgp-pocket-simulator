import json
from pathlib import Path
import unittest
from unittest.mock import patch
from battle_engine import Card, Attack
from strategic_cards import profile, diagnostic_priorities
from deck_refinement import refine_option
from deck_lab import _structure


def mon(cid,name=None,stage=0,parent='',ability='',damage=40,cost=('water',)):
    return Card(cid,name or cid,'pokemon',stage=stage,evolves_from=parent,hp=100,points=1,
                element='water',attacks=(Attack('Hit',cost,damage),),ability=ability)

def trainer(cid,effect,kind='item'):
    return Card(cid,cid,kind,effect=effect)

class StrategicTests(unittest.TestCase):
    def test_roles_respect_targets(self):
        basic=mon('b'); focus=mon('f',stage=1,parent='b'); auto=mon('a',ability='aqua_charge'); team=mon('t',ability='ice_maker')
        self.assertIn('energy_self',profile(auto,['water'],[focus],[focus])['roles'])
        self.assertNotIn('energy_team',profile(auto,['water'],[focus],[focus])['roles'])
        self.assertIn('energy_team',profile(team,['water'],[focus],[focus])['roles'])
        self.assertNotIn('energy_team',profile(team,['fire'],[focus],[focus])['roles'])
        self.assertIn('survival',profile(trainer('e','elegant_cape','tool'),['water'],[focus])['roles'])
        self.assertFalse(profile(trainer('e','elegant_cape','tool'),['water'],[basic])['roles'])
        self.assertFalse(profile(trainer('v','eviolite','tool'),['water'],[focus])['roles'])
        self.assertEqual(profile(trainer('d','dawn_move_energy','supporter'),['water'],[basic,focus])['roles'],('transfer',))
    def test_diagnostic_terminal_excluded(self):
        d={'rivals':[{'name':'r','played':64,'losses':34,'match_diagnostics':{'issues':[
            {'key':'empty_board','excess_loss_rate':1,'sufficient_groups':True},
            {'key':'energy_block','excess_loss_rate':.34,'sufficient_groups':True}]}}]}
        weights,evidence=diagnostic_priorities(d,'r')
        self.assertIn('energy_team',weights)
        self.assertNotIn('survival',weights)
        self.assertEqual([x['issue'] for x in evidence],['energy_block'])
    def test_refiner_integration_and_pin(self):
        cards=[mon('f'),mon('b'),mon('pivot',damage=60),mon('p'),mon('q'),mon('r'),mon('s'),mon('t'),
            trainer('ball','pokeball'),trainer('draw','research','supporter'),trainer('cape','giant_cape','tool'),
            trainer('speed','x_speed'),trainer('misty','misty','supporter'),mon('new',damage=75),
            mon('child',stage=1,parent='new',ability='ice_maker'),mon('enemy',damage=60)]
        catalog={c.id:c for c in cards}; get=lambda cid:(catalog.get(cid),'')
        base={cid:2 for cid in ('f','b','pivot','p','q','r','ball','draw','cape','speed')}
        other={cid:2 for cid in ('enemy','b','p','q','r','s','t','ball','draw','cape')}
        core=[{'id':c.id,'name':c.name} for c in cards]
        metrics={'completed':64,'opening_only_one_basic':.6,'damage_by_turn_2':.3,'attack_by_turn_2':.5,
                 'focus_play_by_turn_3':.8,'focus_attack_damage_by_turn_3':.3,
                 'first':{'damage_by_turn_2':.2},'second':{'damage_by_turn_2':.6}}
        row={'name':'rival','played':64,'wins':20,'losses':44,'match_diagnostics':{'issues':[{'key':'energy_block','excess_loss_rate':.4,'sufficient_groups':True}]}}
        option={'cards':base,'energy_types':['water'],'diagnosis':{'metrics':metrics,'focus_ids':['f']},'screen':{'rivals':[row]}}
        with patch('deck_refinement._compiler',return_value=get):
            result=refine_option(option,{'f':2},core,core,opponents=[{'name':'rival','cards':other,'energy_types':['water']}],priority='rival',trials=64,battle_games=64,seed=12)
        self.assertNotIn('reason',result,result)
        self.assertEqual(result['cards']['f'],2)
        self.assertEqual(sum(result['cards'].values()),20)
        self.assertTrue(_structure(result['cards'],('water',),get,{}, {'f':2}))
        self.assertEqual(result['screen_before']['games_per_rival'],64)
        self.assertEqual(result['screen_after']['games_per_rival'],64)
        self.assertNotEqual(result['search_seed'],result['validation_seed'])
        self.assertTrue(result['experiments'])
        self.assertTrue(any(x['single_swap'] for x in result['experiments']))
        self.assertEqual(result['preferred_cards'],result['cards'] if result['recommended'] else base)
        print('Integration:',result['evaluated'],'opening candidates;',result['screened'],'battle candidates;',result['recommended'])

if __name__=='__main__': unittest.main()

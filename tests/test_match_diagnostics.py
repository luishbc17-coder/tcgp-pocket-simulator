import unittest
from battle_engine import Card, Attack
from batch_runner import run_technical_batch
from match_diagnostics import MatchDiagnostics, MatchObserver
from battle_audit import AuditedBattle


def deck(prefix, cost=('water',), damage=40):
    cards = [Card(id=f'{prefix}{i}', name=f'{prefix}{i}', kind='pokemon', hp=80, points=1,
                  element='water', attacks=(Attack('Hit',cost,damage),)) for i in range(8) for _ in range(2)]
    return cards + [Card(id=f'{prefix}research',name='Research',kind='supporter',effect='research')]*2 + [Card(id=f'{prefix}ball',name='Ball',kind='item',effect='pokeball')]*2

class DiagnosticsTests(unittest.TestCase):
    def batch(self, a, b, **extra):
        return run_technical_batch(a,b,energy_left=('water',),energy_right=('water',),games=32,
            seed=123,keep_replay=False,agent_mode='strategic',**extra)

    def test_no_policy_change_and_valid_groups(self):
        a,b=deck('A'),deck('B')
        control=self.batch(a,b,collect_details=False)
        report=self.batch(a,b,collect_details=False,diagnose=True,focus_ids=('A0',))
        detailed=self.batch(a,b,collect_details=True,diagnose=True,focus_ids=('A0',))
        self.assertEqual(report['failed'],0,report['errors'])
        self.assertEqual(control['outcomes'],report['outcomes'])
        self.assertEqual(control['first_player_splits'],report['first_player_splits'])
        d=report['match_diagnostics']; self.assertEqual(d,detailed['match_diagnostics'])
        for key,outcome in [('win','left'),('loss','right'),('draw','draw')]:
            n=d['groups'][key].get('games',0)
            self.assertEqual(n,report['outcomes'][outcome])
            self.assertEqual(n,sum(d['first_attack_own_turn'][key].values()))
            for card in d['trainers'].values():
                g=card['groups'][key]
                self.assertEqual(g.get('games',0),n)
                self.assertEqual(g.get('seen',0),g.get('used',0)+g.get('seen_unused',0))
                self.assertLessEqual(g.get('seen',0),n)
        self.assertGreater(sum(c['groups']['win'].get('used',0)+c['groups']['loss'].get('used',0) for c in d['trainers'].values()),0)

    def test_energy_and_no_attack_observed(self):
        a,b=deck('A',('water',)*6,40),deck('B',(),80)
        r=self.batch(a,b,collect_details=False,diagnose=True)
        self.assertEqual(r['failed'],0,r['errors'])
        self.assertGreater(r['outcomes']['right'],0)
        loss=r['match_diagnostics']['groups']['loss']
        self.assertGreater(loss.get('energy_block',0),0)
        self.assertGreater(loss.get('no_attack',0),0)
        self.assertFalse(any(x['key'].startswith('focus_') for x in r['match_diagnostics']['issues']))

    def test_no_attempt_when_paid_vs_attack(self):
        a,b=deck('A',(),20),deck('B',(),20)
        game=AuditedBattle(a,b,seed=5,force_first=0)
        obs=game.match_observer=MatchObserver(game,0)
        game.begin_turn(); game.end_turn()
        self.assertIn('payable_no_attempt',obs.flags)
        game.begin_turn(); game.end_turn()
        game.begin_turn(); game.attack(game.players[0].active.card.attacks[0])
        self.assertEqual(obs.attack_count,1)
        self.assertEqual(obs.turn_counts['payable_no_attempt'],1)

if __name__=='__main__': unittest.main()

"""Public synthetic fixtures. No learned artifacts needed in CI."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

import reply_search as rs
from battle_engine import Attack, Card, InPlay
from battle_audit import AuditedBattle
from strategic_agent import StrategicAgentV097
from training_agent import TrainingPilot, Profile


def roster(prefix):
    return [Card(id=f'{prefix}{i}', name=f'{prefix}{i}', kind='pokemon',
                 hp=60+20*(i%3), points=1, element='water', retreat=1,
                 attacks=(Attack('Pulse', ('water',), 30+10*(i%4)),))
            for i in range(10) for _ in range(2)]


def complete(seed, first):
    battle=AuditedBattle(roster('a'),roster('b'),seed=seed,force_first=first)
    agents=[StrategicAgentV097({}),StrategicAgentV097({})]
    for _ in range(100):
        if battle.finished:
            return (battle.winner,battle.turn,*(p.points for p in battle.players))
        agents[battle.current].play_turn(battle)
    raise AssertionError('No terminal result')


class Regression63(TestCase):
    def test_complete(self):
        expected = {(0, 0): (1, 14, 2, 3),
         (0, 1): (0, 12, 3, 2),
         (1, 0): (1, 12, 2, 3),
         (1, 1): (0, 12, 3, 2),
         (2, 0): (1, 12, 1, 3),
         (2, 1): (0, 14, 3, 1),
         (3, 0): (1, 10, 2, 3),
         (3, 1): (0, 10, 3, 2),
         (4, 0): (0, 9, 3, 2),
         (4, 1): (0, 10, 3, 1),
         (5, 0): (1, 12, 2, 3),
         (5, 1): (0, 12, 3, 2)}
        self.assertEqual(len(expected), 12)
        for args,result in expected.items():
            with self.subTest(args=args):
                self.assertEqual(complete(*args),result)

    def test_hidden_information(self):
        for seed in range(63, 73):
            with self.subTest(seed=seed):
                self.check_hidden(seed)

    def check_hidden(self, seed):
        enemy=roster('b')
        b=AuditedBattle(roster('a'),enemy,seed=seed,force_first=0)
        b.begin_turn()
        p=b.players[0]
        if not p.bench:
            p.bench.append(InPlay(p.hand.pop()))
        p.active.energy=['water']
        p.active.damage=p.active.max_hp-10
        def decide(board):
            # Use public profile for route scoring and real search/continuations.
            agent=object.__new__(rs.Search)
            TrainingPilot.__init__(agent,{},Profile(),record=False)
            agent.log_search=[]
            state=board.rng.getstate()
            with patch.object(rs,'pool',[(enemy,('water',))],create=True), patch.object(
                    rs,'weights',[0.01]*len(rs.FEATURES),create=True):
                target=agent._coordinate_action(board,'retreat',board.players[0].bench[0])
            self.assertEqual(state,board.rng.getstate())
            self.assertEqual(len(agent.log_search),1)
            self.assertGreaterEqual(len(agent.log_search[0]['values']),2)
            return rs.index_of(board.players[0],target),agent.log_search
        baseline=decide(b)
        for change in ('hand','own_order','opponent_order','rng'):
            with self.subTest(change=change):
                other=deepcopy(b)
                a,f=other.players
                if change=='hand':
                    j=next(i for i,c in enumerate(f.deck) if c.id!=f.hand[0].id)
                    f.deck[j],f.hand[0]=f.hand[0],f.deck[j]
                elif change=='rng':
                    other.rng.seed(800)
                else:
                    deck=a.deck if change=='own_order' else f.deck
                    self.assertNotEqual(deck,deck[::-1])
                    deck.reverse()
                self.assertEqual(baseline,decide(other))

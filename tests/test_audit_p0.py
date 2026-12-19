"""Blocking regression checks. Synthetic cards; no external data/network."""
import ast
import inspect
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from action_lab import read_memory
from action_learning import VERSION
from memory_versions import SUPPORTED_TRAINING_MEMORY_VERSIONS
from training_center import parse_imports
from training_memory import compressed,read_json
from training_agent import Profile
from battle_engine import Battle,Card,Attack,InPlay,RuleError
from battle_audit import AuditedBattle,StateInvariantError
from match_diagnostics import MatchObserver
from opening_model import opening_policy
from winning_turn import WinProofPilot,proof_policy,PROOF_SCHEMA
from turn_combo import FastDrawPilot
from action_adaptive import fit_adaptive
from deck_pilot import planner_from_adaptive
from self_play import entry,make_agent

def roster(prefix):
    # 10 distinct cards, two copies each; no external fixtures.
    return [Card(f'{prefix}{i}',f'{prefix}{i}','pokemon',hp=100,points=1,element='water',
                 attacks=(Attack('Hit',('water',),20),)) for i in range(10) for _ in range(2)]

class P0Tests(unittest.TestCase):
    def test_training_memory_versions(self):
        for v in SUPPORTED_TRAINING_MEMORY_VERSIONS:
            m=dict(kind='pilot_training_memory',version=v,profile=Profile(energy=True).export(),
                   decks=[],situations=[],used_seed_blocks=[[1,2]],action_labels=[])
            with self.subTest(version=v):
                self.assertEqual(read_memory(read_json(compressed(m))),m)
                imp=parse_imports([m])
                self.assertEqual(imp['seed_blocks'],[(1,2)])
        self.assertIn(VERSION,SUPPORTED_TRAINING_MEMORY_VERSIONS)
        with self.assertRaises(ValueError):read_memory(dict(m,version='unknown'))
        with self.assertRaises(ValueError):read_memory(dict(m,profile=None))

    def test_specialist_path_builds(self):
        from archetype_policy import specialist_policy,SpecialistPilot
        p=planner_from_adaptive(entry('base',Profile(energy=True).export(),fit_adaptive([])))
        self.assertIsInstance(make_agent({},specialist_policy(p,dict(schema=1,families={}))),SpecialistPilot)

    def test_energy_signature_and_typed_cost(self):
        # Both historical estimates (two args) and contextual checks are legal.
        a=InPlay(Card('sn','Snorlax','pokemon',hp=100,points=1,element='water'),energy=['water'])
        d=InPlay(Card('d','Defender','pokemon',hp=100,points=1,ability='sticky_membrane'))
        atk=Attack('Hit',('water','colorless'),20)
        self.assertFalse(Battle.can_pay_energy(a,atk))
        self.assertTrue(Battle.can_pay_energy(a,atk,attack_supporter='barry'))
        self.assertFalse(Battle.can_pay_energy(a,atk,d))
        self.assertTrue(Battle.can_pay_energy(a,atk,d,attack_supporter='barry'))
        a.energy=['fire','fire','fire']
        self.assertFalse(Battle.can_pay_energy(a,atk,d,attack_supporter='barry'))
        sig=inspect.signature(Battle.can_pay_energy)
        for f in Path(__file__).resolve().parents[1].glob('*.py'):
            for node in ast.walk(ast.parse(f.read_text(encoding='utf-8'))):
                if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute) and node.func.attr=='can_pay_energy':
                    if any(isinstance(x,ast.Starred) for x in node.args) or any(x.arg is None for x in node.keywords):continue
                    with self.subTest(file=f.name,line=node.lineno):
                        sig.bind(*([None]*len(node.args)),**{k.arg:None for k in node.keywords})

    def setup_battle(self):
        b=AuditedBattle(roster('a'),roster('b'),seed=51,force_first=0,collect_trace=True)
        b.begin_turn()
        b.turn=4;b.players[0].zone_energy='water'
        b.players[0].energy_used=False
        b.match_observer=MatchObserver(b,0)
        pilot=WinProofPilot({},Profile(energy=True),fit_adaptive([]))
        return b,pilot

    def check_fallback(self,proof):
        b,pilot=self.setup_battle()
        state=deepcopy(vars(b));seen=[]
        def fallback(agent,game):
            seen.append(True)
            for k in state:
                if k=='rng':self.assertEqual(game.rng.getstate(),state[k].getstate())
                elif k=='match_observer':self.assertEqual(vars(game.match_observer),vars(state[k]))
                else:self.assertEqual(vars(game)[k],state[k],k)
        with patch('winning_turn.find_win',return_value=proof),patch.object(FastDrawPilot,'_after_setup',fallback):
            pilot._after_setup(b)
        self.assertEqual(seen,[True])
        self.assertEqual(pilot.pilot_counts['win_proof_divergences'],1)
        self.assertEqual(pilot.pilot_counts['win_proofs'],0)

    def test_failed_proof_restores_prefix(self):
        self.check_fallback(((('energy','',0),),Attack('not legal',('water',),90),None))

    def test_nonterminal_proof_restores_turn_and_rng(self):
        self.check_fallback(((('energy','',0),),Attack('Hit',('water',),20),None))

    def test_successful_proof_commits_and_updates_diagnostics(self):
        b,pilot=self.setup_battle();p,f=b.players
        p.points=2;f.active.damage=90
        p.active.energy=['water']
        pilot._after_setup(b)
        self.assertTrue(b.finished);self.assertEqual(b.winner,0)
        self.assertEqual(pilot.pilot_counts['win_proofs'],1)
        self.assertEqual(pilot.pilot_counts['win_proof_divergences'],0)
        self.assertGreater(b.checked_actions,2)
        self.assertEqual(b.match_observer.attack_count,1)

    def test_invariant_error_not_hidden(self):
        b,pilot=self.setup_battle();before=deepcopy(b.players)
        with patch('winning_turn.find_win',return_value=((),None,None)),patch('winning_turn._apply',side_effect=StateInvariantError('bad')):
            with self.assertRaises(StateInvariantError):pilot._after_setup(b)
        self.assertEqual(b.players,before)

    def test_proof_schema_changed(self):
        p=planner_from_adaptive(entry('base',Profile().export(),fit_adaptive([])))
        self.assertEqual(proof_policy(p)['win_proof']['schema'],PROOF_SCHEMA)
        old=proof_policy(p);old['win_proof']['schema']=1
        with self.assertRaises(ValueError):make_agent({},old)

if __name__=='__main__':unittest.main()

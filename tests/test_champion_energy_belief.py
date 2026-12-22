import unittest
from dataclasses import replace

from battle_engine import Card, Attack, validate_deck
from battle_audit import AuditedBattle
import champion_energy_belief as belief
import monte_carlo as mc


def pokemon(prefix):
    return [Card(f'{prefix}{i}',f'{prefix}{i}','pokemon',hp=100,points=1,
                  element='water',attacks=(Attack('Hit',('water',),40),))
            for i in range(9) for _ in range(2)]


def item(name):
    return Card(name,name,'item',effect='pokeball')


ZONE=('water',)


class BeliefTests(unittest.TestCase):
    def test_bounded_repair_and_name_limit(self):
        a,b,c,d=map(item,('A','B','C','D'))
        roster=pokemon('R')+[a,b]
        pool=belief.merge_pool((),[(roster,ZONE),(roster,ZONE)])
        self.assertEqual(len(pool),1)
        models=belief.repaired_templates(pool,[c,d],ZONE,18)
        self.assertEqual(len(models),1)
        self.assertEqual(set(x.id for x in models[0][0] if x.kind=='item'),{'C','D'})
        self.assertIsNotNone(mc._remaining(models[0][0],[c,d],18))
        self.assertFalse(belief.repaired_templates(pool,[c,d,item('E')],ZONE,17))
        self.assertFalse(belief.repaired_templates(pool,[pokemon('X')[0]],ZONE,19))

    def test_repair_does_not_read_hidden_roster(self):
        a,b,c=map(item,('A','B','C'))
        left=pokemon('L')+[a,b]
        right=pokemon('R')+[c,b]
        public=pokemon('R')+[a,b]
        battle=AuditedBattle(left,right,ZONE,ZONE,seed=21,force_first=0)
        foe=battle.players[1]
        # Reveal one trainer by moving it from a hidden zone to public discard.
        for field in (foe.hand,foe.deck):
            if c in field:
                field.remove(c)
                foe.discarded_items.append(c)
                break
        pool=belief.merge_pool((),[(public,ZONE)])
        x,mode=belief.compatible_pool(battle,0,pool)
        self.assertEqual(mode,'repaired')
        foe.hand=[replace(v,id=f'hiddenH{i}') for i,v in enumerate(foe.hand)]
        foe.deck=[replace(v,id=f'hiddenD{i}') for i,v in enumerate(foe.deck)]
        foe.starting_roster=()
        battle.rng.seed(9999)
        y,mode2=belief.compatible_pool(battle,0,pool)
        self.assertEqual(mode2,mode)
        self.assertEqual(x,y)

    def test_private_test_variant_not_in_public_pool(self):
        a,b,c,d=map(item,('A','B','C','D'))
        roster=pokemon('R')+[a,b]
        pool=belief.merge_pool((),[(roster,ZONE)])
        v=belief.heldout_variant(roster,ZONE,pool,[a,b,c,d],0)
        validate_deck(v,ZONE)
        self.assertNotEqual(belief.signature(v,ZONE),belief.signature(roster,ZONE))
        self.assertEqual(len(pool),1)
        self.assertEqual(set(x.id for x in v if x.kind=='pokemon'),
                         set(x.id for x in roster if x.kind=='pokemon'))

    def test_exact_template_preferred(self):
        a,b=map(item,('A','B'))
        left=pokemon('L')+[a,b]
        right=pokemon('R')+[a,b]
        game=AuditedBattle(left,right,ZONE,ZONE,seed=22,force_first=0)
        pool=belief.merge_pool((),[(right,ZONE)])
        self.assertEqual(belief.compatible_pool(game,0,pool),(pool,'exact'))

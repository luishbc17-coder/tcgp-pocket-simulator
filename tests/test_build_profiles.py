from types import SimpleNamespace
from unittest import TestCase
from deck_plans import select_finalist, role_plan_options


def row(name, rate, eligible=True):
    return (eligible, rate, 0, None, {name: 2, name+'-item':2, 'common':16},
            (), dict(rate=rate))


def choose(entries, style='Alternativo'):
    def get(cid):
        name = cid.replace('print', 'a')
        return SimpleNamespace(name=name, kind='item' if name.endswith('-item') else 'pokemon'), ''
    return select_finalist(entries, lambda r:r[:2], get, style)


class BuildProfiles(TestCase):
    def test_competitive_and_target_keep_highest(self):
        leader, second = row('a',.6), row('b',.58)
        for style in ('Competitivo','Contra-meta'):
            self.assertEqual(choose([second,leader],style), (leader, False))

    def test_alternative_requires_new_partner_and_respects_limit(self):
        leader, challenger = row('a',.6), row('b',.5)
        entries = [leader, row('print',.59), row('c',.55,False), row('d',.49)]
        self.assertEqual(choose(entries), (leader,False))
        self.assertEqual(choose(entries+[challenger]), (challenger,True))

    def test_requires_target(self):
        with self.assertRaisesRegex(ValueError,'adversário'):
            role_plan_options({},[],[],[],discover=True,style='Contra-meta')

    def test_invalid_profile(self):
        with self.assertRaisesRegex(ValueError,'Perfil'):
            role_plan_options({},[],[],[],discover=True,style='Outro')

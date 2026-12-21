import unittest
from deck_memory import contextual_seeds,empty,merge


def cards(extra):
    return {'focus':2,**{f'base{i}':2 for i in range(8)},extra:2}


def row(extra,*,seed=1230000,rival='Meta',wins=60,games=100,selected=False,policy='strategic'):
    return dict(cards=cards(extra),energy_types=['water'],focus_ids=['focus'],role=[],
                plan='comparison',stage='finalistas',seed=seed,policy=policy,context='test',
                wins=wins,games=games,rivals=[dict(name=rival,wins=wins,played=games)],selected=selected)


def select(rows,**overrides):
    args=dict(rivals=['Meta'],priority='Meta',policy='strategic',seeds=(900000000,),limit=4)
    args.update(overrides)
    return contextual_seeds(merge(empty(),rows),{'focus':2},['water'],['focus'],**args)


class ContextualSeedsTests(unittest.TestCase):
    def test_keeps_older_record_when_latest_overlaps(self):
        rows=[row('a',seed=900000000,selected=True,games=200,wins=180),
              row('a',seed=1230000,wins=50),row('b',seed=None,selected=True)]
        result=select(rows)
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]['seed'],1230000)

    def test_context_and_small_sample(self):
        rows=[row('champ',selected=True,wins=70),
              row('relevant',wins=66,games=100),
              row('easy',rival='Other',wins=74),
              row('tiny',wins=2,games=2)]
        result=select(rows,limit=2)
        self.assertEqual([r['cards'] for r in result],[cards('champ'),cards('relevant')])

    def test_unrelated_champion_is_exploration_only(self):
        rows=[row('unrelated',rival='Other',selected=True,wins=100),
              row('relevant',wins=50),
              row('other_relevant',wins=48)]
        result=select(rows,limit=3)
        self.assertEqual([r['cards'] for r in result],
                         [cards('relevant'),cards('other_relevant'),cards('unrelated')])

    def test_pilot_and_deduplicated_legal_limit(self):
        rows=[row('champ',selected=True),row('old',policy='old'),
              row('matching'),row('matching',seed=2400000),
              row('illegal',wins=98),row('excluded',wins=99)]
        result=select(rows,limit=2,valid=lambda c:'illegal' not in c,
                      exclude=[tuple(sorted(cards('excluded').items()))])
        self.assertEqual([r['cards'] for r in result],[cards('champ'),cards('matching')])
        self.assertEqual(select(rows,limit=0),[])

    def test_diversity_soft_preference(self):
        start=row('champ',selected=True)
        near=row('neighbor')
        far=row('far')
        far['cards']={k:v for k,v in far['cards'].items() if k not in ('base0','base1')}
        far['cards'].update({'new0':2,'new1':2})
        result=select([start,near,far],limit=2)
        self.assertEqual(result[1]['cards'],far['cards'])


if __name__=='__main__':unittest.main()

import unittest
from random import Random
from test_turn310 import fixture
from tools.support315 import pair
from tools.analysis315 import jobs,roster,valid_row,aggregate,assert_frozen,START,N
from tools.turn310 import evaluate,WORLDS
from tools.analysis310 import validate_state


class Engine:
    def __init__(self,*args,seed,force_first,collect_trace,**kwargs):
        self.__dict__.update(fixture().__dict__)
        self.current=self.first=force_first;self.rng=Random(seed);self.winner=None
    def play_trainer(self,card):
        p=self.players[self.current];p.hand.remove(card);p.supporter_used=True
        if card.effect=="serena_mega_search":
            c=next(c for c in p.deck if c.is_mega_ex);p.deck.remove(c);p.hand.append(c)
        elif card.effect=="research":
            p.hand.extend(p.deck.pop() for _ in range(2))
        elif card.effect=="serenas_choice":
            seen=[p.deck.pop() for _ in range(3)];best=max(seen,key=lambda c:(c.stage,c.hp))
            seen.remove(best);p.hand.append(best);p.deck.extend(seen)
        else:
            p.deck.extend(p.hand);p.hand=[];self.rng.shuffle(p.deck)
            p.hand.extend(p.deck.pop() for _ in range(6))


class Prior:
    def __init__(self,lines):pass
    def _targeted_search_supporter_when_useful(self,b):pass
    def play_turn(self,b):
        self._targeted_search_supporter_when_useful(b)
        p=b.players[b.current]
        evo=next((c for c in p.hand if c.stage==2),None)
        candy=next((c for c in p.hand if c.effect=="rare_candy"),None)
        if evo is not None and candy is not None:
            p.active.card=evo;p.hand.remove(evo);p.hand.remove(candy)
        b.current=1-b.current;b.turn+=1


class Rival:
    def __init__(self,lines):pass
    def play_turn(self,b):b.finished=True;b.winner=0


def snapshot(b):
    return (b.current,b.turn,b.rng.getstate(),tuple(tuple(c.id for c in p.deck) for p in b.players))


def args(engine=Engine):
    return (Prior,Rival,([],[]),((),()),{"stage1":"basic"},START,0,engine,snapshot)


class TestSupport315(unittest.TestCase):
    def test_frozen(self):assert_frozen()

    def test_reserved_roster(self):
        keys=list(range(328));train=keys[:16]+keys[144:192]+keys[248:280]
        panels=roster(keys,train)
        self.assertEqual(len(set(panels[0]+panels[1])),60)
        with self.assertRaises(ValueError):roster(keys,train+[46])

    def test_schedule(self):
        seeds=[s for w in range(20) for *_,ss in jobs(w) for s in ss]
        self.assertEqual(seeds,list(range(START,START+N)))
        self.assertEqual(len(seeds),20000)

    def test_same_win_better_turn(self):
        row,record=pair(*args())
        valid_row(row)
        self.assertEqual(row["action"],"serena_mega_search")
        self.assertEqual(row["old"],row["new"])
        self.assertEqual([q["evolved"] for q in row["quality"]],[0,1])
        self.assertEqual([q["goal_complete"] for q in row["quality"]],[0,1])
        r=aggregate([(0,0,0,1,row)])
        self.assertEqual(r["delta_pp"],0)
        self.assertEqual(r["quality"]["delta"]["evolved"],1)
        audit=evaluate(*args(),record);validate_state(audit)
        self.assertEqual(len(audit["worlds"]),WORLDS)
        self.assertTrue(all(w["results"]["serena_mega_search"]["evolved"] for w in audit["worlds"]))

    def test_no_change(self):
        class Locked(Engine):
            def __init__(self,*a,**kw):
                super().__init__(*a,**kw)
                self.players[0].trainer_locked=True
        row,record=pair(*args(Locked))
        valid_row(row)
        self.assertIsNone(record)
        self.assertIsNone(row["action"])
        self.assertEqual(row["old"],row["new"])

    def test_reject_mismatched_no_action(self):
        with self.assertRaises(ValueError):
            valid_row(dict(seed=START,old="left",new="right",action=None,quality=None))

if __name__=="__main__":unittest.main()

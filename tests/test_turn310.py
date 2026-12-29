import unittest
import tempfile
import json
from pathlib import Path
from types import SimpleNamespace as NS
from random import Random
from collections import Counter
from tools.turn310 import (hit,joint,options,find_goal,probabilities,heuristic,public_context,
    perturb,order_safe,play,evaluate,DISCOVERY,CONFIRM,WORLDS,DELEGATE)
from tools.analysis310 import jobs,score_state,average,validate_state,START,REFERENCE
from tools.append310 import load_turn_memory,SCHEMA as TURN_SCHEMA
from tools.memory305 import add,write_manifest,SCHEMA,BRANCH


def card(id,kind="pokemon",stage=0,**kw):
    return NS(id=id,name=id,kind=kind,stage=stage,effect=kw.get("effect",""),
      hp=kw.get("hp",50),is_mega_ex=kw.get("mega",False),evolves_from=kw.get("parent",""),points=1)


class Player:
    def __init__(self):
        base=card("basic")
        self.active=NS(card=base,entered_at=0,evolved_at=-1,max_hp=50,damage=0,energy=[],
            hand_parent=lambda:"basic")
        self.bench=[]
        self.deck=[card("evo",stage=2,mega=True,parent="stage1",hp=200)]+[card(f"other-{i}") for i in range(9)]
        self.hand=[card("candy","item",effect="rare_candy"),card("prof","supporter",effect="research"),
            card("copy","supporter",effect="copycat"),card("serena","supporter",effect="serena_mega_search"),
            card("choice","supporter",effect="serenas_choice")]
        self.points=0;self.supporter_used=False;self.trainer_locked=False
        self.item_locked=False;self.turns_taken=2
    def all_in_play(self):return [self.active,*self.bench]
    def playable_hand(self):return self.hand


def fixture():
    p,f=Player(),Player()
    f.hand=[card(f"private-{i}") for i in range(6)]
    return NS(players=[p,f],turn=4,current=0,first=0,finished=False,_in_turn=True,
              log=[],rng=Random(42))


class TestTurn(unittest.TestCase):
    def test_probability_math_and_hidden_order(self):
        b=fixture();goal=find_goal(b,{"stage1":"basic"});opts=options(b)
        self.assertIsNotNone(goal)
        probs=probabilities(b,goal,opts)
        self.assertAlmostEqual(probs["research"],.2)
        self.assertAlmostEqual(probs["serena_mega_search"],1)
        self.assertAlmostEqual(probs["serenas_choice"],.3)
        self.assertAlmostEqual(probs["copycat"],6/14*5/13)
        self.assertEqual(heuristic(probs),"serena_mega_search")
        before=public_context(b,goal,opts,probs)
        b.players[0].deck.reverse()
        b.players[1].deck.clear()
        b.players[1].hand=[card("different") for _ in range(6)]
        self.assertEqual(before,public_context(b,goal,options(b),probabilities(b,goal,options(b))))
        self.assertAlmostEqual(hit(10,1,2),.2)
        self.assertAlmostEqual(joint(10,1,1,2),1/45)

    def test_world_perturbation(self):
        a,b=fixture(),fixture()
        p=Counter(c.id for c in a.players[0].deck)
        hand=[c.id for c in a.players[0].hand]
        perturb(a,123,0);perturb(b,123,0)
        self.assertEqual([c.id for c in a.players[0].deck],[c.id for c in b.players[0].deck])
        self.assertEqual(a.rng.getstate(),b.rng.getstate())
        self.assertEqual(Counter(c.id for c in a.players[0].deck),p)
        self.assertEqual([c.id for c in a.players[0].hand],hand)
        a.log.append("Player reorders 3 top cards")
        self.assertFalse(order_safe(a))

    def test_numerical_boundary_from_completed_run(self):
        b=fixture();g=find_goal(b,{"stage1":"basic"});o=options(b)
        ctx=public_context(b,g,o,probabilities(b,g,o))
        ctx["options"]=["delegate","copycat"]
        ctx["completion_probability"]={"copycat":-1.1102230246251565e-16}
        ctx["heuristic"]="delegate"
        result=dict(outcome="draw",goal_complete=0,evolved=0,point_diff=0,energy=0,own_stage2=0)
        row=dict(seed=START,context=ctx,worlds=[dict(world=w,results={a:result for a in ctx["options"]}) for w in range(WORLDS)])
        validate_state(row)
        ctx["completion_probability"]["copycat"]=-1e-6
        with self.assertRaises(ValueError):validate_state(row)
        for n in range(2,20):
            for d in range(n+1):
                self.assertGreaterEqual(joint(n,1,1,d),0.)
                self.assertLessEqual(joint(n,1,1,d),1.)

    def test_independent_confirmation_and_quality(self):
        b=fixture();g=find_goal(b,{"stage1":"basic"});o=options(b)
        ctx=public_context(b,g,o,probabilities(b,g,o))
        def outcome(win,goal):
            return dict(outcome="left" if win else "right",goal_complete=goal,evolved=0,point_diff=0,energy=1,own_stage2=0)
        row=dict(seed=START,context=ctx,worlds=[])
        for w in range(WORLDS):
            results={a:outcome(a=="research" if w<DISCOVERY else a==DELEGATE,a=="serena_mega_search") for a in ctx["options"]}
            row["worlds"].append(dict(world=w,results=results))
        validate_state(row)
        s=score_state(row)
        self.assertEqual(s["best"],"research")
        self.assertEqual(s["goal_best"],"serena_mega_search")
        metrics=average([(row,s)])
        self.assertEqual(metrics["score_opportunity"]["reference"],-1)
        self.assertEqual(metrics["metrics"]["heuristic"]["goal_complete"],1)
        self.assertEqual(metrics["metrics"]["heuristic"]["score"],0)
        self.assertFalse(s["critical_reference"])

    def test_memory_training_partition(self):
        b=fixture();g=find_goal(b,{"stage1":"basic"});o=options(b)
        ctx=public_context(b,g,o,probabilities(b,g,o))
        result=dict(outcome="draw",goal_complete=0,evolved=0,point_diff=0,energy=0,own_stage2=0)
        def row(seed):
            return dict(seed=seed,context=ctx,worlds=[dict(world=w,results={a:result for a in ctx["options"]}) for w in range(WORLDS)])
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/"archive";root.mkdir()
            p=Path(temp)/"turn-0.json"
            roster=[f"deck-{i}" for i in range(96)]
            p.write_text(json.dumps(dict(reference=REFERENCE,train=roster,rows=[row(START),row(START+1)])))
            m=dict(schema=SCHEMA,branch=BRANCH,promoted=False,files=[],paired_roster=roster,
                reserved_ranges=[],paired_runs=[],terminal_runs=[],turn_value_runs=[])
            x=add(root,m,p,"training/turn-value-v1/1/part-000.json.gz","train_turn_value",310,run=1,compress=True)
            m["turn_value_runs"]=[dict(schema=TURN_SCHEMA,reference=REFERENCE,run=1,states=2,files=[x["path"]])]
            write_manifest(root,m)
            a,c=load_turn_memory(root)
            self.assertEqual([r["seed"] for r in a],[START+1])
            self.assertEqual([r["seed"] for r in c],[START])
            m["files"][0]["role"]="evaluation_only"
            write_manifest(root,m)
            with self.assertRaisesRegex(ValueError,"Non-training"):load_turn_memory(root)

    def test_budget_and_schedules(self):
        seeds=[s for worker in range(20) for *_,ss in jobs(worker) for s in ss]
        self.assertEqual(set(seeds),set(range(START,START+4800)))
        self.assertEqual(len(seeds),4800)
        self.assertEqual(4800+20*24*24*5,62400)

    def test_actual_hook_replay(self):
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
                b.current=1-b.current;b.turn+=1
        class Rival:
            def __init__(self,lines):pass
            def play_turn(self,b):b.finished=True;b.winner=0
        def snapshot(b):
            return (b.current,b.turn,b.rng.getstate(),tuple(tuple(c.id for c in p.deck) for p in b.players))
        args=(Prior,Rival,([],[]),((),()),{"stage1":"basic"},START,0,Engine,snapshot)
        rec,_,n=play(*args)
        self.assertEqual(n,1)
        result=evaluate(*args,rec)
        validate_state(result)
        self.assertTrue(all(w["results"]["serena_mega_search"]["goal_complete"]==1 for w in result["worlds"]))
        wrong=dict(rec,state=None)
        with self.assertRaisesRegex(ValueError,"Exact"):
            play(*args,wrong,"research",0)

if __name__=="__main__":unittest.main()

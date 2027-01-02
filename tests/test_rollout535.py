import os
import unittest
import ctypes
from unittest.mock import patch
from collections import Counter
from random import Random
from battle_engine import Attack,Card,InPlay
from tools.rollout535 import fixture,reference,pack,preflight,NativeRollout,UnsupportedCheckpoint,digest,tape_for,rng_after,MAX_WORDS,CountedBattle,EFFECTS,HEAL_RULES,TOOL_RULES,CatalogCache,ABILITY_RULES,required_zone,validate_zone,player_row,best_attack,pilot_turn,SEARCH_ATTACKS,SEARCH_TRAINERS,MOBILITY_ATTACKS

class TestRollout535(unittest.TestCase):
    def test_coverage_priority_counts_complete_sets_without_double_counting(self):
        from tools.rollout_benchmark535 import coverage_priority
        def row(name,reasons,verified=False,route='python_reference_only'):
            return dict(deck=name,blockers=reasons,native_paired_verified=verified,route=route)
        a,b,c='attack:a','trainer:item:b','ability:c'
        rows=[row('verified',[],True,'native_candidate'),
              row('pair1',[a,b]),row('pair2',[a,b]),row('pair3',[a,b]),
              row('overlap',[a,c]),row('single',[c]),
              row('unknown',[a,'Unsupported card']),row('compile',[],False,'blocked_compile')]
        result=coverage_priority(rows,budget=3,limit=3)
        self.assertEqual(result,coverage_priority(list(reversed(rows)),budget=3,limit=3))
        self.assertEqual(result['verified'],1)
        self.assertEqual(result['blocked'],7)
        self.assertEqual(result['classified_blocked'],5)
        self.assertEqual(result['unclassified_blocked'],['compile','unknown'])
        self.assertEqual(result['steps'][0]['new_blockers'],[a,b])
        self.assertEqual(result['steps'][0]['incremental_candidates'],['pair1','pair2','pair3'])
        self.assertEqual(result['steps'][1]['incremental_candidates'],['overlap','single'])
        self.assertEqual(result['conditional_total'],6)
        self.assertEqual(coverage_priority(rows,budget=1)['conditional_additional'],1)
        self.assertEqual(coverage_priority(rows,budget=0)['conditional_additional'],0)
        with self.assertRaises(ValueError):coverage_priority(rows+[rows[0]])

    def test_budget_search_beats_greedy_and_respects_cap(self):
        from tools.rollout_benchmark535 import coverage_budget_search
        from itertools import combinations
        a,b,c,d=('attack:'+x for x in 'abcd')
        def row(name,reasons):
            return dict(deck=name,blockers=list(reasons),native_paired_verified=False,route='python_reference_only')
        entries=[row('single'+str(i),[a]) for i in range(4)]+[row('pair'+str(i),[b,c]) for i in range(7)]
        exact=coverage_budget_search(entries,budget=2)
        self.assertTrue(exact['search_complete'])
        self.assertEqual(exact['greedy_candidates'],4)
        self.assertEqual(exact['conditional_additional'],7)
        self.assertEqual(exact['selected_blockers'],[b,c])
        self.assertEqual(exact,coverage_budget_search(reversed(entries),budget=2))
        capped=coverage_budget_search(entries,budget=2,max_states=1)
        self.assertFalse(capped['search_complete'])
        self.assertEqual(capped['conditional_additional'],4)
        self.assertEqual(capped['states_visited'],1)
        self.assertEqual(coverage_budget_search(entries,budget=0)['conditional_additional'],0)
        self.assertEqual(coverage_budget_search(entries,limit=0)['conditional_additional'],0)
        rng=Random(805)
        for _ in range(40):
            rows=[row(str(i),rng.sample([a,b,c,d],rng.randint(1,3))) for i in range(16)]
            for limit in (1,2,3):
                groups={frozenset(r['blockers']) for r in rows}
                proposals={frozenset().union(*combo) for n in range(limit+1) for combo in combinations(groups,n)}
                expected=max(sum(set(r['blockers'])<=p for r in rows) for p in proposals if len(p)<=3)
                actual=coverage_budget_search(rows,budget=3,limit=limit)
                self.assertTrue(actual['search_complete'])
                self.assertEqual(actual['conditional_additional'],expected)

    def test_coverage_frontier_exact_and_capped(self):
        from tools.rollout_benchmark535 import coverage_budget_frontier,coverage_budget_search
        a,b,c=('attack:'+x for x in 'abc')
        def row(name,reasons,verified=False):
            return dict(deck=name,blockers=list(reasons),native_paired_verified=verified,route='python_reference_only')
        rows=[row('verified',[],True),row('a',[a]),row('b',[b]),row('ab',[a,b]),
              row('bc',[b,c]),row('abc',[a,b,c]),row('unknown',['unknown'])]
        budgets=(0,1,2,3)
        frontier=coverage_budget_frontier(rows,budgets=budgets)
        self.assertEqual(frontier,coverage_budget_frontier(reversed(rows),budgets=budgets))
        for cost,actual in zip(budgets,frontier['results']):
            self.assertEqual(actual,coverage_budget_search(rows,budget=cost))
        self.assertEqual([x['conditional_additional'] for x in frontier['results']],[0,1,3,5])
        capped=coverage_budget_frontier(rows,budgets=budgets,max_states=1)
        self.assertEqual(sorted(x['conditional_additional'] for x in capped['results']),
                         [x['conditional_additional'] for x in capped['results']])
        self.assertFalse(capped['results'][-1]['search_complete'])
        with self.assertRaises(ValueError):coverage_budget_frontier(rows,budgets=(2,1))

    def test_extended_resource_transport_keeps_legacy_abi(self):
        from tools.rollout535 import resource_width,frame
        native=NativeRollout(os.environ['ROLLOUT535_LIB']) if os.getenv('ROLLOUT535_LIB') else None
        for seed in range(16):
            b=fixture(887830000+seed,seed%5,multi=bool(seed%2))
            cat=preflight(b,prepared=True);offset=len(cat.prefix)+4
            original=pack(b)
            self.assertEqual(original[offset],8)
            legacy=original[:offset]+original[offset+1:];legacy[0]=820
            if native:
                arr=(ctypes.c_int32*len(legacy))(*legacy)
                old=native.lib.rollout_820;old.argtypes=native.fn.argtypes;old.restype=native.fn.restype
                n=old(arr,len(arr),native.out,len(native.out))
                self.assertGreater(n,0)
                output=list(native.out[:n]);expected=native(b)[0]
                self.assertEqual(output,[v for f in expected for v in (len(f),*f)])
            p=b.players[seed%2]
            p.active.energy.extend(['colorless','water','colorless'])
            p.energy_discard['colorless']=seed
            self.assertEqual(resource_width(b),9)
            data=pack(b)
            self.assertEqual(data[offset],9)
            if native:
                for bad in (7,10):
                    broken=data[:];broken[offset]=bad
                    arr=(ctypes.c_int32*len(broken))(*broken)
                    self.assertEqual(native.fn(arr,len(arr),native.out,len(native.out)),-1)
                arr=(ctypes.c_int32*len(data))(*data)
                self.assertEqual(old(arr,len(arr),native.out,len(native.out)),-1)
            self.assertEqual(data,list(pack(b,raw_array=True,fast_serialization=False)))
            self.assertEqual(player_row(p,cat.ids,width=9)[20],seed)
            self.assertEqual(player_row(p,cat.ids,width=9,fast=True),player_row(p,cat.ids,width=9))
            initial=b.rng.getstate()
            if native:actual=native(b);self.assertEqual(b.rng.getstate(),initial)
            expected=reference(b)
            if native:self.assertEqual(expected,actual)
        b=fixture(887830100,0);b.players[0].active.energy.append('unknown')
        with self.assertRaises(UnsupportedCheckpoint):pack(b)
        b=fixture(887830101,0);b.players[0].energy_discard['colorless']=513
        with self.assertRaises(UnsupportedCheckpoint):pack(b)

    def test_boundary_preparation_exact_across_mutations(self):
        from tools.rollout535 import FIELD_HP_FLAGS
        cache=CatalogCache()
        for i in range(48):
            b=fixture(887500000+i,i%5,multi=bool(i%2));state=b.rng.getstate()
            expected=pack(b,raw_array=True,cache=cache,fast_boundary=False)
            for dense in (False,True):
                self.assertEqual(expected,pack(b,raw_array=True,cache=cache,fast_boundary=True,fast_validation=dense))
            for flag in FIELD_HP_FLAGS:
                m=b.players[0].active;old=getattr(m,flag)
                for wrong in (not old,1 if old else 0):
                    setattr(m,flag,wrong)
                    errors=[]
                    for fast in (False,True):
                        with self.assertRaises(UnsupportedCheckpoint) as err:
                            pack(b,cache=cache,fast_boundary=fast)
                        errors.append(str(err.exception))
                    self.assertEqual(*errors)
                setattr(m,flag,old)
            self.assertEqual(expected,pack(b,raw_array=True,cache=cache))
            self.assertEqual(state,b.rng.getstate())

    def test_hybrid_projection_cache_bounded_and_immutable(self):
        from tools.projection525 import CachedProjection,python_projection
        calls=[]
        def backend(*args):
            calls.append(args);return python_projection(*args)
        cache=CachedProjection(backend,capacity=2,row_capacity=4)
        rows=[(0,(2,),0,-1)]
        args=(rows,2,False,False,1,0,0,1)
        result=cache(*args)
        self.assertEqual(result,(((0,(2,),0,-1),(0,(2,2),0,-1)),))
        self.assertIs(cache(*args),result)
        self.assertEqual(len(calls),1)
        with self.assertRaises(TypeError):result[0][0][0]=7
        for i in (1,2,3):
            cache(rows,2,False,False,1,0,i,1)
        self.assertLessEqual(len(cache.cache),2)
        self.assertLessEqual(cache.rows,4)
        self.assertEqual(cache.stats['calls'],cache.stats['hits']+cache.stats['backend_calls'])
        self.assertGreater(cache.stats['evictions'],0)
        other=CachedProjection(backend,capacity=1,row_capacity=1)
        other(*args);other(*args)
        self.assertEqual(other.stats['oversize'],2);self.assertFalse(other.cache)

    def test_hybrid_registry_pair_schedule_and_full_python_state(self):
        from tools.rollout_benchmark535 import hybrid_registry_pairs,hybrid_summary
        from tools.projection525 import python_projection
        specs={}
        for i in range(4):
            b=fixture(882800000+i,0);p=b.players[0]
            specs[str(i)]=(list(p.starting_roster),p.energy_types)
        rows,summary=hybrid_registry_pairs(specs,backend=python_projection)
        self.assertEqual(summary['passed'],8,rows)
        self.assertEqual(summary['failed'],0)
        self.assertEqual(set(summary['all_games_exact_decks']),set(specs))
        self.assertGreater(summary['exact_boundary_count'],8)
        self.assertGreater(summary['backend_calls'],0)
        self.assertGreater(summary['cache_hits'],0)
        self.assertFalse(summary['native_backend'])
        self.assertEqual(summary['verdict'],'PARITY_PILOT_ONLY_NOT_RELEASE')
        with self.assertRaises(ValueError):hybrid_summary(rows[:-1],specs,False)

    def test_registered_schedule_keeps_previous_seeds_and_edges(self):
        from tools.rollout_benchmark535 import registered_schedule
        prior=registered_schedule(['a','c'],[])
        old=[dict(left=a,right=b,seed=seed,first=first,digest='a'*64) for a,b,seed,first,_ in prior]
        expanded=registered_schedule(['a','b','c'],old)
        self.assertEqual(expanded[:len(old)],[(a,b,seed,first,'a'*64) for a,b,seed,first,_ in prior])
        self.assertEqual(len({r[2] for r in expanded}),len(expanded))
        self.assertEqual({(a,b) for a,b,*_ in expanded},{(a,b) for a in 'abc' for b in 'abc'})
        self.assertTrue(all(r[4] is None for r in expanded[len(old):]))
        with self.assertRaises(ValueError):registered_schedule(['a'],old)
        with self.assertRaises(ValueError):registered_schedule(['a','c'],old[:-1])
        with self.assertRaises(ValueError):registered_schedule(['a','c'],old+[old[0]])

    def test_hybrid_route_coverage_is_separate_from_full_native(self):
        from tools.rollout_benchmark535 import hybrid_coverage_routes,hybrid_registry_pairs
        from tools.projection525 import python_projection
        entries=[dict(deck='a',route='native_candidate',native_paired_verified=True),
                 dict(deck='b',route='python_reference_only',native_paired_verified=False),
                 dict(deck='c',route='python_reference_only',native_paired_verified=False),
                 dict(deck='d',route='blocked_compile',native_paired_verified=False)]
        summary=dict(scheduled_decks=3,games=6,passed=6,failed=0,all_games_exact_decks=['a','b','c'],
                     decks_observed_backend=['a','b'],decks_exact_and_observed_backend=['a','b'],native_backend=False)
        result=hybrid_coverage_routes(entries,summary,['b','c'])
        self.assertEqual(result['total']['requested'],3)
        self.assertEqual(result['total']['exact'],3)
        self.assertEqual(result['total']['observed_native'],0)
        self.assertEqual(result['full_rollout_verified'],1)
        # Mock explicit native evidence only for the pure partition function.
        result=hybrid_coverage_routes(entries,dict(summary,native_backend=True),['b','c'])
        self.assertEqual(result['total']['observed_native'],2)
        self.assertEqual(result['pending_full_rollout']['observed_native'],1)
        self.assertEqual(result['priority_candidates']['missing_native_decks'],['c'])
        self.assertEqual(result['full_rollout_verified'],1)
        with self.assertRaises(ValueError):hybrid_coverage_routes(entries,dict(summary,decks_exact_and_observed_backend=['a','b','c']),['b'])
        with self.assertRaises(ValueError):hybrid_coverage_routes(entries,summary,['a'])
        with self.assertRaises(ValueError):hybrid_registry_pairs({},backend=python_projection)
        with self.assertRaises(ValueError):hybrid_registry_pairs({'a':None},projection_lib='fake',backend=python_projection)

    def test_hybrid_summary_rejects_missing_successful_side(self):
        from tools.rollout_benchmark535 import hybrid_summary
        rows=[dict(left='a',right='a',seed=882700000+i,first=0,ok=True,compared_boundaries=1,sides=[]) for i in range(2)]
        with self.assertRaisesRegex(ValueError,'Incomplete successful hybrid evidence'):
            hybrid_summary(rows,['a'],True)

    def test_registry_smoke_keeps_all_rosters_and_seats(self):
        from tools.rollout_benchmark535 import python_registry_smoke
        from battle_engine import RuleAgent
        specs={}
        for j in range(3):
            b=fixture(873000000+j,0);p=b.players[0]
            specs[str(j)]=(list(p.starting_roster),p.energy_types)
        rows,summary=python_registry_smoke(specs,agent_type=RuleAgent)
        self.assertEqual(summary['requested_decks'],3)
        self.assertEqual(summary['games'],6)
        self.assertEqual(len({r['seed'] for r in rows}),6)
        self.assertEqual({r['left'] for r in rows},set(specs))
        self.assertEqual({r['right'] for r in rows},set(specs))
        self.assertEqual(summary['passed'],6,rows)
        class FailingAgent:
            def __init__(self,_):pass
            def play_turn(self,b):raise RuntimeError('intentional failure')
        rows,summary=python_registry_smoke(specs,agent_type=FailingAgent)
        self.assertEqual(summary['failed'],6)
        self.assertEqual(summary['decks_all_scheduled_games_passed'],0)

    def test_registry_smoke_uses_isolated_canonical_lineage(self):
        from tools.rollout_benchmark535 import python_registry_smoke
        from battle_engine import RuleAgent
        roster=fixture(874100000,0).players[0]
        specs={'a':(list(roster.starting_roster),roster.energy_types)}
        supplied={'fixture middle':'Fixture Base'}
        seen=[]
        class RecordingAgent(RuleAgent):
            def __init__(self,line_map):
                seen.append(line_map)
                super().__init__(line_map)
        rows,summary=python_registry_smoke(specs,agent_type=RecordingAgent,line_map=supplied)
        self.assertEqual(summary['passed'],2,rows)
        self.assertEqual(summary['lineage_entries'],1)
        self.assertEqual(len(seen),4)
        self.assertTrue(all(m==supplied for m in seen))
        self.assertEqual(len({id(m) for m in seen}),4)
        self.assertTrue(all(m is not supplied for m in seen))
        seen[0]['fixture middle']='changed'
        self.assertEqual(supplied['fixture middle'],'Fixture Base')
        self.assertEqual(seen[1],supplied)
        self.assertEqual(sum(r['observed_skip_events'] for r in rows),summary['observed_skip_events'])

    def test_lineage_audit_does_not_infer_missing_ancestors(self):
        from tools.rollout_benchmark535 import lineage_audit
        basic=Card('test-b','Fixture Base','pokemon',stage=0)
        middle=Card('test-m','Fixture Middle','pokemon',stage=1,evolves_from=basic.name)
        final=Card('test-f','Fixture Final','pokemon',stage=2,evolves_from=middle.name)
        item=Card('test-i','Fixture Item','item',effect='rare_candy')
        specs={'skip':([basic,final,item],('water',)),
               'full':([basic,middle,final,item],('water',)),
               'no_item':([basic,final],('water',)),
               'no_base':([middle,final,item],('water',))}
        rows,summary=lineage_audit(specs,{middle.name.casefold():basic.name})
        self.assertEqual(rows['skip']['reachable_without_intermediate'],1)
        self.assertEqual(rows['full']['reachable_without_intermediate'],0)
        self.assertEqual(rows['no_base']['reachable_stage2'],0)
        self.assertEqual(summary['decks_with_reachable_without_intermediate'],1)
        rows,summary=lineage_audit(specs,{})
        self.assertEqual(summary['decks_with_unresolved_stage2'],4)
        self.assertEqual(summary['decks_with_reachable_without_intermediate'],0)

    def test_ordered_multi_resource_zones_and_native_parity(self):
        native=NativeRollout(os.environ['ROLLOUT535_LIB']) if os.getenv('ROLLOUT535_LIB') else None
        for i in range(160):
            b=fixture(883100000+i,i%5,multi=True)
            self.assertTrue(all(2<=len(p.energy_types)<=3 for p in b.players))
            expected=pack(b,raw_array=True,fast_validation=False)
            self.assertEqual(expected,pack(b,raw_array=True))
            if native is not None:self.assertEqual(native(b),reference(b),i)
            else:reference(b)
        b=fixture(883101000,0,multi=True);p=b.players[0];existing=p.energy_types
        for invalid in ((),(existing[0],existing[0]),('invalid',),('colorless',),tuple(KINDS for KINDS in ('water','fire','metal','grass'))):
            p.energy_types=invalid
            with self.assertRaises(UnsupportedCheckpoint):pack(b)
        p.energy_types=existing;p.zone_next='invalid'
        with self.assertRaises(UnsupportedCheckpoint):pack(b)

    def test_bulk_rng_matches_wordwise(self):
        for seed in range(32):
            b=fixture(835000000+seed,seed%5)
            state=b.rng.getstate()
            for offset in (0,1,623,624,625,1250):
                r=Random();r.setstate(state);r.getrandbits(offset*32)
                b.rng.setstate(r.getstate())
                start=r.getstate()
                expected=[ctypes.c_int32(r.getrandbits(32)).value for _ in range(MAX_WORDS)]
                self.assertEqual(tape_for(b),expected)
                self.assertEqual(b.rng.getstate(),start)
                for count in (0,1,17,511,512):
                    rr=Random();rr.setstate(start)
                    for _ in range(count):rr.getrandbits(32)
                    self.assertEqual(rng_after(start,count),rr.getstate())
    def test_reference_checkpoints(self):
        turns=coins=draws=0
        events={e:0 for e in (" evolves "," plays Fixture 0-research"," plays Fixture 1-potion"," heals "," draws ","-pokeball","-serenas_choice","-copycat","-x_speed","-red_card","Super Potion","-sabrina","-cyrus","-repel","Max Repel","-leaf","Rabbit Jumping:","Psychic Blaster:","Slam:","Double Headbutt:","Triple Slap:","-abandoned_station:", "-arcade:", "Hiking Trail:", "Soothing Shore:")}
        for i in range(600):
            b=fixture(873100000+i,i%5);d=pack(b)
            turn=b.turn;start=len(b.log);trace,state=reference(b)
            for e in events:events[e]+=sum(e in line for line in b.log[start:])
            self.assertEqual(trace[0][0],turn)
            self.assertEqual(d[0],830)
            self.assertEqual(trace[-1][4],1)
            self.assertLessEqual(trace[-1][0],30)
            coins+=trace[-1][5];draws+=trace[-1][3]==-1
            turns+=len(trace)-1
        self.assertGreater(turns,200)
        self.assertGreater(coins,0)
        self.assertGreater(draws,0)
        for e,n in events.items():self.assertGreater(n,0,e)
    def test_expanded_rules_exercised_and_buffer_identical(self):
        attacks=Counter();trainers=Counter();tools=Counter();abilities=Counter()
        attack=CountedBattle.attack;trainer=CountedBattle.play_trainer;equip=CountedBattle.equip_tool;use=CountedBattle.use_ability
        def observe_attack(b,a,*args,**kwargs):
            attacks[a.effect]+=1
            return attack(b,a,*args,**kwargs)
        def observe_trainer(b,c,*args,**kwargs):
            result=trainer(b,c,*args,**kwargs);trainers[c.effect]+=1;return result
        def observe_tool(b,c,*args,**kwargs):
            result=equip(b,c,*args,**kwargs);tools[c.effect]+=1;return result
        def observe_ability(b,m,*args,**kwargs):
            result=use(b,m,*args,**kwargs);abilities[m.ability]+=1;return result
        with patch.object(CountedBattle,'attack',observe_attack),patch.object(CountedBattle,'play_trainer',observe_trainer),patch.object(CountedBattle,'equip_tool',observe_tool),patch.object(CountedBattle,'use_ability',observe_ability):
            for i in range(4096):
                b=fixture(873200000+i,i%5)
                self.assertEqual(list(pack(b,raw_array=True)),pack(b))
                self.assertEqual(pack(b,raw_array=True),pack(b,raw_array=True,fast_bridge=False,fast_validation=False,fast_serialization=False))
                reference(b)
            # New scoped profiles are exercised separately; old random fixtures remain frozen.
            from tools.rollout535 import BENCH_SHIELD
            for effect in BENCH_SHIELD:
                b=self.tool_duel(effect,'leftovers');p=b.players[0]
                p.hand.append(p.active.tool);p.active.tool=None
                pilot_turn(b)
                self.assertEqual(p.active.tool.effect,effect)
        from tools.rollout535 import FIXTURE_EFFECTS
        self.assertEqual(set(FIXTURE_EFFECTS)-attacks.keys(),set())
        self.assertEqual((set(HEAL_RULES)|{'poke_mart_guy','rising_star'})-trainers.keys(),set())
        self.assertEqual(set(TOOL_RULES)-tools.keys(),set())
        self.assertEqual((set(ABILITY_RULES)|{'energy_plunder','wash_out'})-abilities.keys(),set())
        # Full Heal is covered by a directed status fixture below.
    def tool_duel(self,left_effect,right_effect,left_ability='',right_ability='',damage=100,left_hp=70,right_hp=100,attacker_name='Fixture Lead',attack_effect='',left_second='',right_second='',weakness=''):
        left=Card('lead','Fixture Lead' if not attacker_name else attacker_name,'pokemon',hp=left_hp,points=1,element='water',second_type=left_second,attacks=(Attack('fixture-hit',(),damage,attack_effect),),ability=left_ability)
        right=Card('foe','Fixture Foe','pokemon',hp=right_hp,points=1,element='metal',second_type=right_second,weakness=weakness,retreat=3,attacks=(Attack('fixture-hit',(),20,''),),ability=right_ability)
        decks=[]
        for i,(lead,effect) in enumerate(((left,left_effect),(right,right_effect))):
            tool=Card(f'tool-{i}',f'Fixture Tool {i}','tool',effect=effect)
            fillers=[Card(f'filler-{i}-{j}',f'Fixture Filler {i}-{j}','pokemon',hp=60,points=1,element='water',attacks=(Attack('filler',(),10,''),)) for j in range(9)]
            decks.append([lead,lead,tool,tool,*[c for c in fillers[:8] for _ in range(2)]])
        b=CountedBattle(*decks,('water',),('metal',),seed=42,force_first=0)
        # Deterministic legal checkpoint with one active and a Tool on each board.
        for i,p in enumerate(b.players):
            lead,_,tool,*_=decks[i];p.active=InPlay(lead,tool=tool,entered_at=-1,entered_active_at=-1)
            p.bench=[];p.hand=[];p.deck=list(decks[i]);p.deck.remove(lead);p.deck.remove(tool)
        return b
    def test_metadata_contract_and_secondary_type_parity(self):
        from dataclasses import replace
        from tools.rollout535 import validate_card
        base=Card('x','Fixture Type','pokemon',hp=100,points=1,element='water',attacks=(Attack('a',(),10,''),))
        for tags in (('ancient',),('future',),('ultra_beasts',)):
            validate_card(replace(base,tags=tags))
        validate_card(replace(base,second_type='grass',tags=('dual_type',)))
        validate_card(replace(base,element='dragon'))
        for invalid in (replace(base,tags=('rental',)),replace(base,tags=('unknown',)),
            replace(base,tags=('dual_type',)),replace(base,second_type='water'),replace(base,second_type='unknown'),
            replace(base,tags=('ancient',),ability='unsupported'),replace(base,tags=('ancient',),attacks=(Attack('a',(),10,'unsupported'),))):
            with self.assertRaises(UnsupportedCheckpoint):validate_card(invalid)
        native=NativeRollout(os.environ['ROLLOUT535_LIB']) if os.getenv('ROLLOUT535_LIB') else None
        cases=[dict(left_effect='leftovers',right_effect='giant_cape',damage=100,left_second='grass',weakness='grass'),
               dict(left_effect='leftovers',right_effect='leaf_cape',damage=100,right_second='grass'),
               dict(left_effect='inflatable_boat',right_effect='steel_apron',damage=50,left_second='psychic',right_second='darkness')]
        for c in cases:
            expected=reference(self.tool_duel(**c))
            if native:self.assertEqual(native(self.tool_duel(**c)),expected,c)
        b=self.tool_duel(**cases[0]);pilot_turn(b)
        self.assertTrue(b.finished)
        self.assertEqual(b.winner,0)
        b=self.tool_duel(**cases[1]);self.assertEqual(b.players[1].active.max_hp,130)
        pilot_turn(b);self.assertEqual(b.players[1].active.damage,100)
    def sleep_duel(self,seed,attack_effect='soothing_lullaby',shield='',cure='',starting_sleep=0,equip=False):
        from dataclasses import replace
        a=Card('sleep-a','Fixture A','pokemon',hp=150,points=1,element='water',attacks=(Attack('a',(),10,attack_effect),))
        v=Card('sleep-v','Fixture V','pokemon',hp=150,points=1,element='metal',attacks=(Attack('v',(),0,''),),ability='immunity' if shield=='immunity' else '')
        tool=Card('tool','Fixture Tool','tool',effect=shield if shield in ('steel_apron','clear_veil') else 'giant_cape')
        kind='supporter' if cure=='center_lady' else 'item'
        trainer=Card('cure','Fixture Cure',kind,effect=cure) if cure else v
        d0=[a,*[replace(a,id=f'a-{i}',name=f'Fixture A{i}',attacks=(Attack('a',(),20,''),)) for i in range(19)]]
        d1=[v,tool,trainer,*[replace(v,id=f'v-{i}',name=f'Fixture V{i}',ability='') for i in range(17)]]
        b=CountedBattle(d0,d1,('water',),('metal',),seed=seed,force_first=0)
        for p,d in zip(b.players,(d0,d1)):
            p.deck=list(d);p.active=InPlay(p.deck.pop(0),entered_at=-1);p.hand=[];p.bench=[]
        p=b.players[1];p.deck.remove(tool)
        if equip:p.hand.append(tool)
        else:p.active.tool=tool
        if cure:p.deck.remove(trainer);p.hand.append(trainer)
        if starting_sleep:
            b.turn=1;b.current=1;p.active.set_special_status('asleep',sleep_coins=starting_sleep)
        return b
    def test_sleep_lifecycle_recovery_and_cures(self):
        native=NativeRollout(os.environ['ROLLOUT535_LIB']) if os.getenv('ROLLOUT535_LIB') else None
        seen=set()
        for effect,n in (('sleep_active',1),('soothing_lullaby',2)):
            for shield in ('','immunity','steel_apron','clear_veil'):
                for seed in range(8):
                    b=self.sleep_duel(seed,effect,shield);p=b.players[1]
                    rng=Random();rng.setstate(b.rng.getstate())
                    rolls=[rng.randrange(2)==0 for _ in range(n)] if not shield else []
                    pilot_turn(b)
                    self.assertEqual(b.rng.getstate(),rng.getstate())
                    self.assertEqual(b.coin_count,0)
                    self.assertEqual(p.active.status,'asleep' if rolls and not all(rolls) else '')
                    if not shield:seen.add((n,p.active.status))
                    if native:self.assertEqual(native(self.sleep_duel(seed,effect,shield)),reference(self.sleep_duel(seed,effect,shield)),(effect,shield,seed))
        self.assertEqual(seen,{(1,''),(1,'asleep'),(2,''),(2,'asleep')})
        for cure in ('full_heal','big_malasada','center_lady'):
            b=self.sleep_duel(0,cure=cure,starting_sleep=2);p=b.players[1];pilot_turn(b)
            self.assertFalse(p.active.status)
            if native:self.assertEqual(native(self.sleep_duel(0,cure=cure,starting_sleep=2)),reference(self.sleep_duel(0,cure=cure,starting_sleep=2)),cure)
        b=self.sleep_duel(1,shield='steel_apron',starting_sleep=2,equip=True);p=b.players[1]
        pilot_turn(b);self.assertFalse(p.active.status)
        if native:self.assertEqual(native(self.sleep_duel(1,shield='steel_apron',starting_sleep=2,equip=True)),reference(self.sleep_duel(1,shield='steel_apron',starting_sleep=2,equip=True)))
        b=self.sleep_duel(1,starting_sleep=2);self.assertIsNone(best_attack(b.players[1].active))
        self.assertTrue(pack(b))
        b.players[1].active.set_special_status('confused')
        with self.assertRaises(UnsupportedCheckpoint):pack(b)

    def aura_duel(self,aura,zone,damage,bench,points,tool,ignition=False):
        from dataclasses import replace
        lead=Card('aura','Fixture Aura','pokemon',hp=100,points=1,element='fire' if aura=='flame_aura' else 'darkness',
                  attacks=(Attack('fixture',(),0,''),),ability=aura)
        victim=Card('victim','Fixture Victim','pokemon',hp=100,points=1,element='metal',attacks=(Attack('fixture',(),0,''),),ability='fur_coat')
        base=Card('base','Fixture Base','pokemon',hp=80,points=1,element='fire',attacks=(Attack('fixture',(),0,''),))
        evo=replace(base,id='evo',name='Fixture Ignition',evolves_from=base.name,stage=1,ability='ignition')
        item=Card('tool','Fixture Tool','tool',effect=tool)
        d0=[lead,base,evo,*[replace(base,id=f'left-{j}',name=f'Fixture Left {j}') for j in range(17)]]
        d1=[victim,item,*[replace(victim,id=f'right-{j}',name=f'Fixture Right {j}',ability='') for j in range(18)]]
        b=CountedBattle(d0,d1,(zone,),('metal',),seed=73,force_first=1)
        b.turn=1;b.current=0
        for p,d in zip(b.players,(d0,d1)):
            p.deck=list(d);p.active=InPlay(p.deck.pop(0),entered_at=-1,entered_active_at=-1);p.hand=[];p.bench=[]
        p,foe=b.players;p.points=points;foe.active.damage=damage;foe.active.energy=['metal'];foe.active.tool=item;foe.deck.remove(item)
        if bench:
            for en in ([],['metal','metal']):
                foe.bench.append(InPlay(foe.deck.pop(0),energy=en,entered_at=-1))
        if ignition:
            p.turns_taken=1;p.bench.append(InPlay(base,entered_at=-1));p.deck.remove(base);p.hand.append(evo);p.deck.remove(evo)
        return b

    def test_attachment_damage_ko_promotion_and_no_attack_hooks(self):
        native=NativeRollout(os.environ['ROLLOUT535_LIB']) if os.getenv('ROLLOUT535_LIB') else None
        cases=[('flame_aura','fire',80,False,0,'lucky_egg',False),
               ('nightmare_aura','darkness',80,True,2,'rescue_scarf',False),
               ('flame_aura','fire',80,True,0,'rescue_scarf',False),
               ('flame_aura','water',80,True,0,'lucky_egg',False),
               ('nightmare_aura','darkness',30,True,0,'eviolite',False),
               ('flame_aura','fire',80,False,0,'lucky_egg',True),
               ('flame_aura','fire',80,True,0,'lucky_egg',True)]
        for case in cases:
            b=self.aura_duel(*case);p,foe=b.players;before=foe.active
            pilot_turn(b)
            aura,zone,damage,bench,points,tool,ignition=case
            matches=zone==('fire' if aura=='flame_aura' else 'darkness')
            amount=30 if aura=='flame_aura' else 20
            ko=matches and damage+amount>=100
            self.assertEqual(p.points,points+int(ko),case)
            self.assertEqual(b.finished,ko and (not bench or points==2),case)
            if ko:
                self.assertIn(before.card,foe.discarded_pokemon)
                self.assertEqual(foe.energy_discard['metal'],1)
                self.assertEqual(foe.discarded_tools,[before.tool] if before.tool else [foe.starting_roster[1]])
                self.assertFalse(foe.hand)
                if b.finished:self.assertIsNone(foe.active)
                else:self.assertEqual(foe.active.energy,['metal','metal'])
                if ignition and b.finished:self.assertFalse(p.energy_used)
            else:self.assertEqual(foe.active.damage,damage+(amount if matches else 0))
            if native:self.assertEqual(native(self.aura_duel(*case)),reference(self.aura_duel(*case)),case)

    def test_simultaneous_tool_ko_and_defensive_rules(self):
        cases=[
            ('giant_bomb','giant_bomb','','',130,70,100,'Fixture Lead',''),
            ('leftovers','eviolite','','',100,70,90,'Fixture Lead',''),
            ('light_ball','giant_cape','','',90,70,100,'Pikachu ex',''),
            ('lucky_mittens','rescue_scarf','','',120,70,100,'Fixture Lead',''),
            ('sitrus_berry','rocky_helmet','','reflexive_retaliation',90,40,90,'Fixture Lead',''),
            ('small_balloon','heavy_helmet','','fur_coat',100,70,100,'Fixture Lead',''),
            ('lucky_egg','steel_apron','legendary_pulse','safeguard_ex',120,70,100,'Fixture Lead ex',''),
            ('leaf_cape','metal_core_barrier','','body_trap',100,70,70,'Fixture Lead','recoil_50'),
        ]
        native=NativeRollout(os.environ['ROLLOUT535_LIB']) if os.getenv('ROLLOUT535_LIB') else None
        for case in cases:
            b=self.tool_duel(*case);result=reference(b)
            if native:self.assertEqual(native(self.tool_duel(*case)),result,case)
        # Both Actives knocked out on the same hit: tie, not arbitrary winner by processing order.
        trace,_=reference(self.tool_duel(*cases[0]))
        self.assertEqual(trace[1][3:5],[-1,1])
    def test_catalog_cache_is_bounded_and_state_validation_is_not_cached(self):
        cache=CatalogCache();b=fixture(852200038,2);original=pack(b,raw_array=True)
        self.assertEqual(original,pack(b,raw_array=True,cache=cache));entry=cache.entry
        scratch=Random(123);self.assertEqual(original,pack(b,raw_array=True,cache=cache,rng_scratch=scratch))
        scratch.getrandbits(123);self.assertEqual(original,pack(b,raw_array=True,cache=cache,rng_scratch=scratch))
        state=b.rng.getstate();self.assertEqual(rng_after(state,625,scratch),rng_after(state,625))
        self.assertEqual(original,pack(b,raw_array=True,cache=cache));self.assertIs(cache.entry,entry)
        b.players[0].active.poisoned=True
        with self.assertRaises(UnsupportedCheckpoint):pack(b,cache=cache)
        b.players[0].active.poisoned=False
        b.players[0].hand.append(b.players[0].starting_roster[0])
        with self.assertRaises(UnsupportedCheckpoint):pack(b,cache=cache)
        b.players[0].hand.pop()
        self.assertEqual(original,pack(b,raw_array=True,cache=cache))
        other=fixture(852200039,2)
        self.assertEqual(pack(other,raw_array=True),pack(other,raw_array=True,cache=cache))
        self.assertIsNot(cache.entry,entry)
    def test_fixed_grant_and_required_zone(self):
        c=Card('x','Fixture','pokemon',hp=60,points=1,element='grass',attacks=(Attack('a',(),10,'growth_spurt'),))
        self.assertEqual(required_zone(c),set())
        validate_zone([c],'fire')
        c=Card('x','Fixture','pokemon',hp=60,points=1,element='lightning',attacks=(Attack('a',(),10,'zone_lightning_to_self'),))
        self.assertEqual(required_zone(c),{'lightning'})
        with self.assertRaises(UnsupportedCheckpoint):validate_zone([c],'fire')
        validate_zone([c],'lightning')

    def mixed_duel(self,effect,cost=(),retreat=False,ability='',bench_energy=None):
        a=Card('lead','Fixture Mixed Lead','pokemon',hp=150,points=1,element='water',retreat=2,
               attacks=(Attack('fixture-hit',cost,10,effect),),ability=ability)
        b=Card('other','Fixture Mixed Foe','pokemon',hp=150,points=1,element='metal',retreat=2,
               attacks=(Attack('fixture-hit',(),10,''),))
        bench=Card('bench','Fixture Mixed Bench','pokemon',hp=120,points=1,element='water',
                   attacks=(Attack('fixture-hit',(),10,''),))
        decks=[[lead,lead,*[bench]*2,*[Card(f'fixture-{i}-{j}',f'Fixture {i}-{j}','pokemon',
                 hp=70,points=1,element='water',attacks=(Attack('filler',(),10,''),)) for j in range(8) for _ in range(2)]]
                 for i,lead in enumerate((a,b))]
        game=CountedBattle(*decks,('water',),('metal',),seed=73,force_first=0)
        for i,p in enumerate(game.players):
            p.active=InPlay(decks[i][0],entered_at=-1,entered_active_at=-1)
            p.bench=[];p.hand=[];p.deck=list(decks[i]);p.deck.remove(p.active.card)
        p=game.players[0];p.active.energy=['fire','water','grass','fire']
        p.energy_discard.update({'lightning':2,'grass':1})
        if retreat or bench_energy is not None:
            p.bench=[InPlay(bench,entered_at=-1,energy=list(bench_energy or []))];p.deck.remove(bench)
        return game

    def test_mixed_energy_order_cost_and_discard(self):
        native=NativeRollout(os.environ['ROLLOUT535_LIB']) if os.getenv('ROLLOUT535_LIB') else None
        cases=[('growth_spurt',('fire','water'),False),('discard_self_fire_2',('fire','fire'),False),
               ('discard_2_self_random',(),False),('discard_all_self_energy',(),False),
               ('',('metal',),True)]
        for effect,cost,retreat in cases:
            b=self.mixed_duel(effect,cost,retreat);p=b.players[0];m=p.active
            before=list(m.energy);state=b.rng.getstate()
            if retreat:self.assertIsNone(best_attack(m))
            else:self.assertIsNotNone(best_attack(m))
            rng=Random();rng.setstate(state)
            if effect=='discard_2_self_random':
                removed=[before.pop(rng.randrange(len(before))) for _ in range(2)]
            pilot_turn(b)
            if effect=='growth_spurt':self.assertEqual(m.energy,before+['grass'])
            elif effect=='discard_self_fire_2':
                self.assertEqual(m.energy,['water','grass']);self.assertEqual(p.energy_discard['fire'],2)
            elif effect=='discard_2_self_random':
                self.assertEqual(m.energy,before);self.assertEqual(p.energy_discard,Counter({'lightning':2,'grass':1})+Counter(removed))
                self.assertEqual(b.rng.getstate(),rng.getstate())
            elif effect=='discard_all_self_energy':
                self.assertEqual(m.energy,[]);self.assertEqual(p.energy_discard,Counter({'lightning':2,'grass':1})+Counter(before))
            elif retreat:
                self.assertIsNot(p.active,m);self.assertEqual(m.energy,['grass','fire'])
                self.assertEqual(p.energy_discard,Counter({'lightning':2,'grass':1,'fire':1,'water':1}))
            if native:self.assertEqual(native(self.mixed_duel(effect,cost,retreat)),reference(self.mixed_duel(effect,cost,retreat)),effect)
        b=self.mixed_duel('',('fire','fire','water'));p=b.players[0];m=p.active
        self.assertIsNotNone(best_attack(m));m.energy=['fire','water','water','grass']
        self.assertIsNone(best_attack(m))
        _,ids=preflight(b);row=player_row(p,ids);m.energy.reverse()
        self.assertNotEqual(row,player_row(p,ids))
        m.energy.append('bogus')
        with self.assertRaises(UnsupportedCheckpoint):pack(b)
        m.energy.pop();p.energy_discard['metal']=-1
        with self.assertRaises(UnsupportedCheckpoint):pack(b)
        del p.energy_discard['metal'];p.energy_types=('water','water')
        with self.assertRaises(UnsupportedCheckpoint):pack(b)

    def test_mixed_ability_transfers_and_fixed_grant(self):
        native=NativeRollout(os.environ['ROLLOUT535_LIB']) if os.getenv('ROLLOUT535_LIB') else None
        cases=[
            ('energy_plunder',['darkness','water','darkness','grass'],['fire','water','grass','fire','darkness','darkness'],['water','grass']),
            ('wash_out',['water','fire','water','grass'],['fire','water','grass','fire','water','water'],['fire','grass']),
            ('thunderclap_flash',[],['fire','water','grass','fire','lightning'],[]),
        ]
        for ability,units,active_after,bench_after in cases:
            args=('',(),False,ability,units)
            b=self.mixed_duel(*args);p=b.players[0];pilot_turn(b)
            self.assertEqual(p.active.energy,active_after,ability)
            self.assertEqual(p.bench[0].energy,bench_after,ability)
            if native:self.assertEqual(native(self.mixed_duel(*args)),reference(self.mixed_duel(*args)),ability)

    def search_duel(self,attack_effect='',trainer_effect='',hand_full=False,deck_empty=False,bench_full=False,dual_discard=False):
        lead=Card('fixture-search','Fixture Search','pokemon',hp=120,points=1,element='water',
                  attacks=(Attack('fixture-search',(),0,attack_effect),))
        base=Card('fixture-eevee','Eevee','pokemon',hp=80,points=1,element='colorless',attacks=(Attack('fixture',(),10,''),))
        evo=Card('fixture-evo','Fixture Evolution','pokemon',stage=1,evolves_from='Eevee',hp=100,points=1,element='psychic',attacks=(Attack('fixture',(),10,''),))
        rock=Card('fixture-rock','Fixture Rock Evolution','pokemon',stage=1,evolves_from='Rockruff',hp=100,points=1,element='water',attacks=(Attack('fixture',(),10,''),))
        null=Card('fixture-null','Type: Null','pokemon',hp=100,points=1,element='colorless' if dual_discard else 'water',second_type='water' if dual_discard else '',attacks=(Attack('fixture',(),10,''),))
        stage2=Card('fixture-s2','Fixture Stage Two','pokemon',stage=2,evolves_from='Fixture Evolution',hp=120,points=1,element='water',attacks=(Attack('fixture',(),10,''),))
        stadium=Card('fixture-stadium','Fixture Stadium','stadium',effect='hiking_trail')
        filler=Card('fixture-foe','Fixture Foe','pokemon',hp=150,points=1,element='water',attacks=(Attack('fixture',(),0,''),))
        kind='supporter' if trainer_effect in SEARCH_TRAINERS else 'item'
        trainer=Card('fixture-trainer','Fixture Trainer',kind,effect=trainer_effect) if trainer_effect else filler
        from dataclasses import replace
        fillers=[filler,*[replace(filler,id=f'fixture-filler-{i}',name=f'Fixture Filler {i}') for i in range(11)]]
        deck=[lead,base,evo,rock,null,stage2,stadium,trainer,*fillers]
        second=[replace(filler,id=f'fixture-other-{i}',name=f'Fixture Other {i}') for i in range(20)]
        b=CountedBattle(deck,second,('water',),('water',),seed=73,force_first=0)
        for i,p in enumerate(b.players):
            roster=list((deck,second)[i]);p.active=InPlay(roster.pop(0),entered_at=-1)
            p.hand=[];p.bench=[];p.deck=roster
        p,foe=b.players;foe.hand=[foe.deck.pop()]
        if trainer_effect:
            p.deck.remove(trainer);p.hand.append(trainer)
        if trainer_effect=='fishing_net':p.deck.remove(null);p.discarded_pokemon.append(null)
        if hand_full:
            for x in (evo,rock,stage2,stadium):p.deck.remove(x);p.hand.append(x)
            while len(p.hand)<10:p.hand.append(p.deck.pop())
        if bench_full:
            for x in (base,null,filler):
                p.deck.remove(x);p.bench.append(InPlay(x,entered_at=-1))
        if deck_empty:
            p.discarded_pokemon.extend(c for c in p.deck if c.kind=='pokemon')
            p.discarded_items.extend(c for c in p.deck if c.kind=='item')
            p.deck.clear()
        return b

    def allocation_duel(self,seed,layout):
        from dataclasses import replace
        from battle_engine import Battle
        lead=Card('lead','Fixture Allocation','pokemon',hp=100,points=1,element='water',
                  attacks=(Attack('fixture-allocate',(),0,'secret_guidance'),))
        unit=Card('unit','Fixture Unit','pokemon',hp=100,points=1,element='psychic',
                  attacks=(Attack('a',('psychic','psychic'),70,''),))
        # Multiple different readiness profiles, including secondary type.
        targets=[replace(unit,id='target-0',name='Fixture Target A',element='water',second_type='psychic'),
                 replace(unit,id='target-1',name='Fixture Target B',attacks=(Attack('a',('psychic',),40,''),)),
                 replace(unit,id='target-2',name='Fixture Target C',attacks=(Attack('a',('fire','psychic'),100,''),))]
        if layout=='empty':targets=[]
        elif layout=='none':targets=[replace(c,element='water',second_type='') for c in targets]
        elif layout=='single':targets=targets[:1]
        d0=[lead,*targets,*[replace(unit,id=f'left-{j}',name=f'Fixture Left {j}',element='water') for j in range(19-len(targets))]]
        d1=[replace(unit,id=f'right-{j}',name=f'Fixture Right {j}',element='water') for j in range(20)]
        b=CountedBattle(d0,d1,('water',),('water',),seed=seed,force_first=0)
        for p,d in zip(b.players,(d0,d1)):
            p.deck=list(d);p.active=InPlay(p.deck.pop(0),entered_at=-1);p.hand=[];p.bench=[]
        p=b.players[0]
        for t in targets:
            p.deck.remove(t);p.bench.append(InPlay(t,energy=['fire'] if t.id=='target-2' else [],entered_at=-1))
        return b
    def test_ranked_allocation_matches_reference_and_rng(self):
        from battle_engine import Battle
        native=NativeRollout(os.environ['ROLLOUT535_LIB']) if os.getenv('ROLLOUT535_LIB') else None
        observed=set()
        for layout in ('empty','none','single','mixed'):
            for seed in range(16):
                b=self.allocation_duel(seed,layout);p=b.players[0]
                # First-turn real reference priority and coin draws from identical state.
                targets=Battle.secret_guidance_priority(p.bench);before=[len(m.energy) for m in p.bench]
                expected_rng=Random();expected_rng.setstate(b.rng.getstate())
                heads=sum(expected_rng.randrange(2)==0 for _ in range(3));observed.add(heads)
                expected=Counter(id(m) for m in targets[:heads]);pilot_turn(b)
                self.assertEqual(b.coin_count,3)
                self.assertEqual(b.rng.getstate(),expected_rng.getstate())
                self.assertEqual([len(m.energy)-n for m,n in zip(p.bench,before)],[expected[id(m)] for m in p.bench],(layout,seed))
                if native:self.assertEqual(native(self.allocation_duel(seed,layout)),reference(self.allocation_duel(seed,layout)),(layout,seed))
        self.assertEqual(observed,{0,1,2,3})

    def test_search_families_and_information_only_items(self):
        native=NativeRollout(os.environ['ROLLOUT535_LIB']) if os.getenv('ROLLOUT535_LIB') else None
        cases=[(effect,'') for effect in SEARCH_ATTACKS]+[('',effect) for effect in (*SEARCH_TRAINERS,'hand_scope','pokedex','rotom_dex','mythical_slab','fishing_net')]
        for atk,tr in cases:
            b=self.search_duel(atk,tr);p=b.players[0];before=list(p.deck)
            pilot_turn(b)
            if atk in ('search_eevee_evolution','search_rockruff_evolution','find_friend_any','search_colorless_1'):
                self.assertEqual(len(p.deck),len(before)-1,atk)
            if atk=='call_family_basic':self.assertEqual(len(p.bench),1)
            if tr in ('hand_scope','pokedex','rotom_dex'):
                self.assertEqual(p.deck,before,tr);self.assertEqual(p.discarded_items[-1].effect,tr)
                self.assertEqual(b.rng.words,0,tr)
            if tr=='fishing_net':self.assertFalse(p.discarded_pokemon)
            if native:self.assertEqual(native(self.search_duel(atk,tr)),reference(self.search_duel(atk,tr)),(atk,tr))
        b=self.search_duel(trainer_effect='fishing_net',dual_discard=True);p=b.players[0]
        pilot_turn(b);self.assertFalse(p.discarded_pokemon)
        if native:self.assertEqual(native(self.search_duel(trainer_effect='fishing_net',dual_discard=True)),reference(self.search_duel(trainer_effect='fishing_net',dual_discard=True)))
        for atk in SEARCH_ATTACKS:
            b=self.search_duel(atk,deck_empty=True);pilot_turn(b)
            if native:self.assertEqual(native(self.search_duel(atk,deck_empty=True)),reference(self.search_duel(atk,deck_empty=True)),atk)
        b=self.search_duel('call_family_basic',bench_full=True);p=b.players[0];n=len(p.deck);pilot_turn(b)
        self.assertEqual(len(p.deck),n);self.assertEqual(b.rng.words,0)
        if native:self.assertEqual(native(self.search_duel('call_family_basic',bench_full=True)),reference(self.search_duel('call_family_basic',bench_full=True)))

    def mobility_duel(self,attack='',trainer='',lethal=False,no_bench=False):
        from dataclasses import replace
        lead=Card('fixture-lead',{'blues_provocation':'Venusaur','lana':'Araquanid'}.get(trainer,'Fixture Lead'),
                  'pokemon',hp=120,points=1,stage=int(trainer=='skyla'),evolves_from='Fixture Prior' if trainer=='skyla' else '',
                  element='water',attacks=(Attack('fixture',(),0 if attack=='teleport' else 150 if lethal else 20,attack),))
        prior=Card('fixture-prior','Fixture Prior','pokemon',hp=80,points=1,element='water',attacks=(Attack('fixture',(),0,''),))
        a=Card('fixture-a','Fixture A','pokemon',hp=90,points=1,element='lightning',attacks=(Attack('fixture',(),0,''),))
        z=Card('fixture-z','Fixture Z','pokemon',hp=110,points=1,element='water',attacks=(Attack('fixture',(),0,''),))
        f=Card('fixture-foe','Fixture Foe','pokemon',hp=100,points=1,element='water',attacks=(Attack('fixture',(),0,''),))
        x=replace(a,id='fixture-x',name='Fixture X');y=replace(z,id='fixture-y',name='Fixture Y')
        tr=Card('fixture-trainer','Fixture Trainer','item' if trainer=='pokemon_flute' else 'supporter',effect=trainer) if trainer else prior
        decks=[[lead,prior,a,z,tr,*[replace(f,id=f'fixture-left-{i}',name=f'Fixture Left {i}') for i in range(15)]],
               [f,x,y,*[replace(f,id=f'fixture-right-{i}',name=f'Fixture Right {i}') for i in range(17)]]]
        b=CountedBattle(*decks,('water',),('water',),seed=241,force_first=0)
        for player,roster in zip(b.players,decks):
            player.deck=list(roster);player.active=InPlay(player.deck.pop(0),entered_at=-1);player.hand=[];player.bench=[]
        p,foe=b.players
        if trainer:
            p.deck.remove(tr);p.hand.append(tr)
        if trainer=='skyla':
            p.deck.remove(prior);p.active.pre_evolutions=[prior]
        if trainer=='lyra':p.active.damage=20
        if not no_bench:
            for player,mons in ((p,(a,z)),(foe,(x,y))):
                for j,card in enumerate(mons):
                    player.deck.remove(card)
                    player.bench.append(InPlay(card,entered_at=-1,energy=['water']*(2-j)))
        if trainer=='pokemon_flute':foe.discarded_pokemon.append(foe.deck.pop())
        return b

    def test_mobility_families_and_bench_order(self):
        native=NativeRollout(os.environ['ROLLOUT535_LIB']) if os.getenv('ROLLOUT535_LIB') else None
        cases=[(atk,'',False,False) for atk in MOBILITY_ATTACKS]+[('',tr,False,False) for tr in ('blues_provocation','skyla','lyra','lana','pokemon_flute')]
        cases.extend([('push_down','',True,False),('volt_switch','',True,False),('teleport','',False,True)])
        for case in cases:
            atk,tr,lethal,empty=case;b=self.mobility_duel(*case);p,foe=b.players
            own,opp=p.active,foe.active;before_p=list(p.bench);before_o=list(foe.bench);pilot_turn(b)
            if atk=='teleport' and not empty or tr in ('skyla','lyra'):
                self.assertIs(p.active,before_p[0],case);self.assertEqual(p.bench,[before_p[1],own],case)
            if atk=='volt_switch':
                self.assertIs(p.active,before_p[0],case);self.assertEqual(p.bench,[own,before_p[1]],case)
            if atk=='push_down' and not lethal:
                self.assertIs(foe.active,before_o[0],case);self.assertEqual(foe.bench,[opp,before_o[1]],case)
            if atk=='push_down' and lethal:self.assertIn(opp.card,foe.discarded_pokemon)
            if tr in ('blues_provocation','lana'):
                self.assertIs(foe.active,before_o[0],case);self.assertEqual(foe.bench,[before_o[1],opp],case)
            if tr=='pokemon_flute':self.assertEqual(len(foe.bench),3);self.assertFalse(foe.discarded_pokemon)
            if native:self.assertEqual(native(self.mobility_duel(*case)),reference(self.mobility_duel(*case)),case)

    def test_compiled_reference_operations(self):
        import ast,inspect,textwrap
        from dataclasses import replace
        from tools.rollout535 import GRANT_PROFILES,GROUP_PROFILES,grant_mask,grant_target,group_deltas,KINDS
        native=NativeRollout(os.environ['ROLLOUT535_LIB']) if os.getenv('ROLLOUT535_LIB') else None
        self.assertTrue(GRANT_PROFILES);self.assertTrue(GROUP_PROFILES)
        def game():
            effect,(predicate,kind,n)=next(iter(GRANT_PROFILES.items()))
            group=next(iter(GROUP_PROFILES))
            names=next(x.comparators[0] for x in ast.walk(ast.parse(textwrap.dedent(inspect.getsource(predicate))))
                       if isinstance(x,ast.Compare) and isinstance(x.comparators[0],ast.Tuple))
            b=self.mobility_duel(attack=group,trainer=effect)
            p=b.players[0];old=p.active.card
            p.active.card=replace(old,name=names.elts[0].value)
            p.starting_roster=tuple(p.active.card if c is old else c for c in p.starting_roster)
            return b,effect,kind,n,group
        b,effect,kind,n,group=game();p=b.players[0]
        self.assertEqual(pack(b),list(pack(b,raw_array=True)))
        self.assertIs(grant_target(effect,p),p.active)
        self.assertTrue(grant_mask(p.active.card))
        before=list(p.bench);values=group_deltas(group,p.active.card,[m.card for m in before])
        self.assertTrue(any(values))
        self.assertEqual(values,tuple(GROUP_PROFILES[group](p.active,m,include_disguise=False) for m in before))
        pilot_turn(b)
        self.assertGreaterEqual(p.active.energy.count(KINDS[kind]),n)
        self.assertEqual([m.damage for m in before],list(values))
        if native:self.assertEqual(native(game()[0]),reference(game()[0]))

    def test_generated_inventory_and_hand_metric(self):
        from dataclasses import replace
        from tools.rollout535 import VIRTUAL_PROFILES,HAND_PROFILES,hand_mask,hand_metric
        native=NativeRollout(os.environ['ROLLOUT535_LIB']) if os.getenv('ROLLOUT535_LIB') else None
        self.assertTrue(VIRTUAL_PROFILES);self.assertTrue(HAND_PROFILES)
        effect,generated=next(iter(VIRTUAL_PROFILES.items()))
        metric=next(iter(HAND_PROFILES))
        def game():
            b=self.mobility_duel(attack=metric)
            p=b.players[0];old=p.active.card
            p.active.card=replace(old,ability=effect)
            p.starting_roster=tuple(p.active.card if c is old else c for c in p.starting_roster)
            return b
        b=game();p,foe=b.players
        self.assertTrue(hand_mask(generated));self.assertGreater(hand_metric(p.active.card.attacks[0])[1],0)
        p.hand.append(generated)
        with self.assertRaises(UnsupportedCheckpoint):pack(b)
        p.hand.pop()
        pilot_turn(b)
        self.assertIn(generated,p.hand);self.assertEqual(p.active.ability_used_turn,0)
        self.assertEqual(foe.active.damage,hand_metric(p.active.card.attacks[0])[1])
        self.assertEqual(pack(b),pack(b,fast_validation=False))
        self.assertEqual(pack(b),list(pack(b,raw_array=True)))
        if native:
            self.assertEqual(native(game()),reference(game()))
            left=game();right=game()
            pilot_turn(left);pilot_turn(right)
            self.assertEqual(native(left),reference(right))
        # Moving generated entries between permitted containers preserves their
        # distinct identity; invalid ownership/quantity still fails preflight.
        for container in ('deck','discarded_items'):
            b=game();pilot_turn(b);p=b.players[0];p.hand.remove(generated)
            getattr(p,container).append(generated)
            self.assertEqual(pack(b),pack(b,fast_validation=False))
            if native:
                other=game();pilot_turn(other);q=other.players[0];q.hand.remove(generated)
                getattr(q,container).append(generated)
                self.assertEqual(native(b),reference(other))
        b=game();pilot_turn(b);p=b.players[0];p.hand.extend([generated]*4)
        with self.assertRaises(UnsupportedCheckpoint):pack(b)
        b=game();pilot_turn(b);b.players[1].hand.append(generated)
        with self.assertRaises(UnsupportedCheckpoint):pack(b)
        b=game();p=b.players[0];printed=replace(generated,id='fixture-physical',tags=())
        old=p.deck.pop();p.hand.append(printed)
        p.starting_roster=tuple(printed if c is old else c for c in p.starting_roster)
        self.assertEqual(hand_mask(printed),hand_mask(generated))
        # Physical/generative identity remains distinct, even for equal predicates.
        cat=CatalogCache().prepare(b)
        self.assertNotEqual(cat.ids[printed],cat.ids[generated])
        self.assertEqual(pack(b),pack(b,fast_validation=False))

    def test_compiled_board_transition_families(self):
        from dataclasses import replace
        from tools.rollout535 import ENTRY_PROFILES,GIFT_PROFILES,TRANSFER_PROFILES,STRIP_PROFILES,KINDS
        native=NativeRollout(os.environ['ROLLOUT535_LIB']) if os.getenv('ROLLOUT535_LIB') else None
        self.assertTrue(ENTRY_PROFILES and GIFT_PROFILES and TRANSFER_PROFILES and STRIP_PROFILES)
        def swap_card(p,m,**changes):
            old=m.card;m.card=replace(old,**changes)
            p.starting_roster=tuple(m.card if c is old else c for c in p.starting_roster)
        def gift(effect):
            return self.mobility_duel(attack=effect)
        for effect,(slots,kind,required) in GIFT_PROFILES.items():
            b=gift(effect);self.assertEqual(pack(b),list(pack(b,raw_array=True)));p=b.players[0];before=[list(m.energy) for m in p.bench];pilot_turn(b)
            self.assertEqual([m.energy for m in p.bench],[v+[KINDS[kind]] for v in before])
            self.assertEqual(b.players[1].active.damage,0)
            if native:self.assertEqual(native(gift(effect)),reference(gift(effect)))
        effect=next(iter(ENTRY_PROFILES))
        def entry(promoted):
            b=self.mobility_duel(attack=effect)
            b.players[0].active.entered_active_at=0 if promoted else -1
            return b
        for promoted in (False,True):
            b=entry(promoted);self.assertEqual(pack(b),list(pack(b,raw_array=True)));pilot_turn(b);self.assertEqual(b.players[1].active.damage,20 if promoted else 0)
            if native:self.assertEqual(native(entry(promoted)),reference(entry(promoted)))
        effect,(predicate,name,kind)=next(iter(TRANSFER_PROFILES.items()))
        def transfer():
            b=self.mobility_duel(trainer=effect);p=b.players[0]
            tr=p.hand[0];p.hand[0]=replace(tr,kind='item')
            p.starting_roster=tuple(p.hand[0] if c is tr else c for c in p.starting_roster)
            swap_card(p,p.active,name=name)
            for k,m in enumerate(p.bench):
                swap_card(p,m,element=KINDS[kind]);m.energy=[KINDS[kind]]*(k+1)+['water']
            return b
        b=transfer();self.assertEqual(pack(b),list(pack(b,raw_array=True)));p=b.players[0];self.assertEqual(len(predicate(p)),2);pilot_turn(b)
        self.assertEqual(p.active.energy,[KINDS[kind]]*2);self.assertEqual(p.bench[1].energy,['water'])
        if native:self.assertEqual(native(transfer()),reference(transfer()))
        effect=next(iter(STRIP_PROFILES))
        def strip(lethal,bench=False,terminal=False):
            b=self.mobility_duel(trainer=effect);p,foe=b.players
            tr=p.hand[0];p.hand[0]=replace(tr,kind='item')
            p.starting_roster=tuple(p.hand[0] if c is tr else c for c in p.starting_roster)
            old=foe.deck.pop();tool=replace(old,kind='tool',effect='giant_cape',attacks=(),hp=0,points=0)
            foe.starting_roster=tuple(tool if c is old else c for c in foe.starting_roster)
            target=foe.bench[0] if bench else foe.active
            target.tool=tool;target.damage=target.card.hp if lethal else 0
            if terminal:p.points=2
            return b
        for lethal,bench,terminal in ((False,False,False),(True,False,False),(True,True,False),(True,False,True),(True,True,True)):
            args=(lethal,bench,terminal);b=strip(*args);self.assertEqual(pack(b),list(pack(b,raw_array=True)));p,foe=b.players;old=foe.bench[0] if bench else foe.active;pilot_turn(b)
            self.assertIsNone(old.tool);self.assertEqual(p.points,int(lethal)+2*int(terminal));self.assertEqual(len(foe.discarded_tools),1)
            self.assertEqual(b.finished,terminal)
            if native:self.assertEqual(native(strip(*args)),reference(strip(*args)))

    def test_strip_owner_equality_collision(self):
        from dataclasses import replace
        from tools.rollout535 import STRIP_PROFILES,safe_strip_target
        native=NativeRollout(os.environ['ROLLOUT535_LIB']) if os.getenv('ROLLOUT535_LIB') else None
        effect=next(iter(STRIP_PROFILES))
        def build(alt=False):
            b=self.mobility_duel(trainer=effect);p,foe=b.players
            tr=p.hand[0];p.hand[0]=replace(tr,kind='item')
            p.starting_roster=tuple(p.hand[0] if c is tr else c for c in p.starting_roster)
            old=p.active.card;p.active.card=foe.active.card
            p.starting_roster=tuple(p.active.card if c is old else c for c in p.starting_roster)
            template=foe.deck.pop();tool=replace(template,kind='tool',effect='giant_cape',attacks=(),hp=0,points=0)
            foe.starting_roster=tuple(tool if c is template else c for c in foe.starting_roster)
            template=p.deck.pop();p.starting_roster=tuple(tool if c is template else c for c in p.starting_roster)
            p.active.tool=tool;foe.active.tool=tool
            if alt:
                template=foe.deck.pop();foe.starting_roster=tuple(tool if c is template else c for c in foe.starting_roster)
                foe.bench[1].tool=tool
            return b
        for alternate in (False,True):
            b=build(alternate);p,foe=b.players
            self.assertIsNot(p.active,foe.active);self.assertEqual(p.active,foe.active)
            self.assertIs(safe_strip_target(b,p,foe),foe.bench[1] if alternate else None)
            b=build(alternate);p,foe=b.players
            self.assertEqual(pack(b),list(pack(b,raw_array=True)))
            pilot_turn(b)
            self.assertIsNotNone(p.active.tool);self.assertIsNotNone(foe.active.tool)
            self.assertEqual(len(p.discarded_tools),0);self.assertEqual(len(foe.discarded_tools),int(alternate))
            self.assertEqual(b.strip_ambiguous_targets,1);self.assertEqual(b.strip_ambiguous_actions,int(not alternate))
            self.assertEqual(pack(b),pack(b,fast_validation=False))
            if native:self.assertEqual(native(build(alternate)),reference(build(alternate)))

    def test_skipped_evolution_uses_only_canonical_lineage(self):
        from dataclasses import replace
        from tools.rollout535 import SKIP_OPERATION,roster_lineage
        self.assertTrue(SKIP_OPERATION)
        native=NativeRollout(os.environ['ROLLOUT535_LIB']) if os.getenv('ROLLOUT535_LIB') else None
        def build(mode):
            b=self.mobility_duel(trainer=SKIP_OPERATION);p=b.players[0]
            item=p.hand[0];new=replace(item,kind='item')
            p.hand[0]=new;p.starting_roster=tuple(new if c is item else c for c in p.starting_roster)
            old=p.deck.pop();evo=replace(old,name='Fixture Final',stage=2,evolves_from='Fixture Middle',hp=180)
            p.starting_roster=tuple(evo if c is old else c for c in p.starting_roster);p.hand.append(evo)
            b.lineage=roster_lineage((p.starting_roster,b.players[1].starting_roster),{'fixture middle':p.active.card.name} if mode!='wrong' else {'fixture middle':'Different Base'})
            if mode=='missing':b.lineage=None
            b.turn=2;p.turns_taken=1;b.players[1].turns_taken=1
            if mode=='too_new':p.active.entered_at=2
            return b
        with self.assertRaises(UnsupportedCheckpoint):pack(build('missing'))
        for mode in ('valid','wrong','too_new'):
            b=build(mode);p=b.players[0];old=p.active.card;cache=CatalogCache()
            pack(b,cache=cache);pilot_turn(b)
            if mode=='valid':
                self.assertEqual(p.active.card.stage,2)
                self.assertEqual(p.active.pre_evolutions,[old])
                self.assertEqual(sum(c.effect==SKIP_OPERATION for c in p.discarded_items),1)
                pack(b,cache=cache)
                original=b.lineage;b.lineage=()
                with self.assertRaises(UnsupportedCheckpoint):pack(b,cache=cache)
                b.lineage=original;pack(b,cache=cache)
                consumed=p.discarded_items.pop();p.hand.append(consumed)
                with self.assertRaises(UnsupportedCheckpoint):pack(b,cache=cache)
            else:self.assertEqual(p.active.card,old)
            if native:self.assertEqual(native(build(mode)),reference(build(mode)),mode)

    def test_filtered_search_and_rotation_profiles(self):
        from dataclasses import replace
        from tools.rollout535 import FILTERED_PROFILES,ROTATION_OPERATION,CountedRandom
        native=NativeRollout(os.environ['ROLLOUT535_LIB']) if os.getenv('ROLLOUT535_LIB') else None
        self.assertTrue(FILTERED_PROFILES and ROTATION_OPERATION)
        def search(effect,seed):
            b=self.mobility_duel(trainer=effect);p=b.players[0];descriptor=FILTERED_PROFILES[effect][0];kind,value=descriptor
            for j in (-1,-3):
                old=p.deck[j];c=old
                if kind=='basic_hp':c=replace(old,hp=value)
                elif kind=='basic_type':c=replace(old,element=value)
                elif kind=='names':c=replace(old,name=value[0])
                elif kind=='stage1':c=replace(old,stage=1,evolves_from='Absent Base')
                elif kind=='tools':c=replace(old,kind='tool',effect='leftovers',hp=0,points=0,attacks=())
                p.deck[j]=c;p.starting_roster=tuple(c if x is old else x for x in p.starting_roster)
            b.rng=CountedRandom();b.rng.setstate(Random(seed).getstate())
            return b
        for effect in FILTERED_PROFILES:
            for seed in range(3):
                b=search(effect,seed);p=b.players[0]
                pilot_turn(b);self.assertTrue(p.supporter_used)
                self.assertFalse(any(c.effect==effect for c in p.hand))
                if native:self.assertEqual(native(search(effect,seed)),reference(search(effect,seed)),(effect,seed))
        def rotate(multi):
            b=self.mobility_duel();p=b.players[0];old=p.deck.pop()
            field=replace(old,kind='stadium',name='Fixture Rotation',effect=ROTATION_OPERATION,hp=0,points=0,attacks=())
            p.starting_roster=tuple(field if c is old else c for c in p.starting_roster);p.hand.append(field)
            p.energy_types=('fire','water') if multi else ('water',)
            p.zone_next=p.energy_types[0];b.turn=2;p.turns_taken=1;b.players[1].turns_taken=1
            b.rng=CountedRandom();b.rng.setstate(Random(0).getstate())
            return b
        for multi in (False,True):
            b=rotate(multi);p=b.players[0];pilot_turn(b)
            self.assertEqual(p.stadium_action_used,multi)
            self.assertEqual(p.energy_discard['fire'],int(multi))
            self.assertIn('water',p.active.energy)
            pack(b)
            if native:self.assertEqual(native(rotate(multi)),reference(rotate(multi)),multi)

    def test_scoped_resource_operations(self):
        from dataclasses import replace
        from tools.rollout535 import RECOVER_RESOURCE,CHANCE_RESOURCE,KINDS,CountedRandom
        native=NativeRollout(os.environ['ROLLOUT535_LIB']) if os.getenv('ROLLOUT535_LIB') else None
        self.assertTrue(RECOVER_RESOURCE and CHANCE_RESOURCE)
        def build(effect,available,seed):
            b=self.mobility_duel(trainer=effect);p=b.players[0]
            original=p.hand[0];item=replace(original,kind='item')
            p.hand[0]=item;p.starting_roster=tuple(item if c is original else c for c in p.starting_roster)
            if effect in RECOVER_RESOURCE:
                old=p.active.card;kind=KINDS[RECOVER_RESOURCE[effect]]
                p.active.card=replace(old,element=kind)
                p.starting_roster=tuple(p.active.card if c is old else c for c in p.starting_roster)
                p.energy_discard[kind]=int(available)
            elif not available:
                for m in p.bench:
                    old=m.card;m.card=replace(old,element='water')
                    p.starting_roster=tuple(m.card if c is old else c for c in p.starting_roster)
            b.rng=CountedRandom();b.rng.setstate(Random(seed).getstate())
            return b
        for effect in RECOVER_RESOURCE:
            for available in (False,True):
                b=build(effect,available,1);p=b.players[0];before=list(p.active.energy)
                pilot_turn(b)
                self.assertEqual(len(p.active.energy)-len(before),int(available))
                self.assertEqual(p.energy_discard[KINDS[RECOVER_RESOURCE[effect]]],0)
                self.assertEqual(sum(c.effect==effect for c in p.discarded_items),int(available))
                if native:self.assertEqual(native(build(effect,available,1)),reference(build(effect,available,1)))
        for effect in CHANCE_RESOURCE:
            outcomes=set()
            for seed in range(8):
                for available in (False,True):
                    b=build(effect,available,seed);p=b.players[0];target=p.bench[0];before=len(target.energy)
                    pilot_turn(b)
                    self.assertEqual(b.coin_count,int(available))
                    self.assertEqual(sum(c.effect==effect for c in p.discarded_items),int(available))
                    gain=len(target.energy)-before
                    if available:outcomes.add(gain)
                    else:self.assertEqual(gain,0)
                    if native:self.assertEqual(native(build(effect,available,seed)),reference(build(effect,available,seed)))
            self.assertEqual(outcomes,{0,1})

    def test_scoped_hand_and_position_operations(self):
        from dataclasses import replace
        from tools.rollout535 import RESET_HAND,REMOVE_HAND,BENCH_SHIELD,RANDOM_BENCH_PROFILES
        native=NativeRollout(os.environ['ROLLOUT535_LIB']) if os.getenv('ROLLOUT535_LIB') else None
        self.assertTrue(RESET_HAND and REMOVE_HAND and BENCH_SHIELD)
        def reset(effect,points,size):
            b=self.mobility_duel(trainer=effect);foe=b.players[1];foe.points=points
            for _ in range(size):foe.hand.append(foe.deck.pop())
            return b
        for effect,cap in RESET_HAND.items():
            for points,size in ((0,5),(1,5),(2,5),(0,1)):
                b=reset(effect,points,size);foe=b.players[1]
                pilot_turn(b)
                self.assertEqual(len(foe.hand),min(size,cap-points))
                if native:self.assertEqual(native(reset(effect,points,size)),reference(reset(effect,points,size)))
        def remove(effect,eligible):
            b=self.mobility_duel(attack=effect);foe=b.players[1]
            for i in range(4):
                old=foe.deck.pop();c=replace(old,kind='supporter',effect='research',attacks=(),hp=0,points=0) if i in (1,3) and eligible else old
                foe.starting_roster=tuple(c if z is old else z for z in foe.starting_roster);foe.hand.append(c)
            return b
        for effect in REMOVE_HAND:
            for eligible in (False,True):
                b=remove(effect,eligible);foe=b.players[1];expected=list(foe.hand)
                if eligible:expected.pop(1)
                pilot_turn(b);self.assertEqual(foe.hand,expected)
                if native:self.assertEqual(native(remove(effect,eligible)),reference(remove(effect,eligible)))
        def shield(effect,bench):
            b=self.tool_duel('leftovers',effect,damage=20,left_hp=150,right_hp=140,attack_effect=next(iter(RANDOM_BENCH_PROFILES)))
            foe=b.players[1];c=next(x for x in foe.deck if x.kind=='pokemon' and x!=foe.active.card)
            foe.deck.remove(c);m=InPlay(c,entered_at=-1);foe.bench.append(m)
            if bench:m.tool=foe.active.tool;foe.active.tool=None
            return b
        for effect in BENCH_SHIELD:
            for bench in (False,True):
                b=shield(effect,bench);foe=b.players[1];m=foe.bench[0];pilot_turn(b)
                self.assertEqual(foe.active.damage,20)
                self.assertEqual(m.damage==0,bench)
                if native:self.assertEqual(native(shield(effect,bench)),reference(shield(effect,bench)))

    def test_continuous_field_and_simultaneous_removal(self):
        from dataclasses import replace
        from tools.rollout535 import FIELD_HP_PROFILES
        native=NativeRollout(os.environ['ROLLOUT535_LIB']) if os.getenv('ROLLOUT535_LIB') else None
        self.assertTrue(FIELD_HP_PROFILES)
        effect,(flag,stage,bonus)=next(iter(FIELD_HP_PROFILES.items()))
        def take_stadium(p,e,name):
            old=p.deck.pop();card=replace(old,kind='stadium',effect=e,name=name,attacks=(),hp=0,points=0)
            p.starting_roster=tuple(card if c is old else c for c in p.starting_roster)
            return card
        def game(mode):
            b=self.mobility_duel();p,foe=b.players
            stadium=take_stadium(p,effect,'Fixture Field')
            if mode=='install':p.hand.append(stadium)
            else:
                b._set_stadium(stadium);p.hand.append(take_stadium(p,'hiking_trail','Fixture Replacement'))
                for owner in (p,foe):
                    owner.active.damage=owner.active.card.hp
                    if mode=='terminal':owner.points=2
            return b
        for mode in ('install','replace','terminal'):
            b=game(mode);p,foe=b.players;old=(p.active,foe.active)
            self.assertEqual(pack(b),list(pack(b,raw_array=True)))
            for dense in (False,True):
                self.assertEqual(pack(b,fast_boundary=False,fast_validation=dense),pack(b,fast_boundary=True,fast_validation=dense))
            pilot_turn(b)
            if mode=='install':
                self.assertTrue(getattr(p.active,flag));self.assertEqual(p.active.max_hp,p.active.card.hp+bonus)
            else:
                self.assertEqual([p.points,foe.points],[3,3] if mode=='terminal' else [1,1])
                self.assertTrue(all(m.card in owner.discarded_pokemon for m,owner in zip(old,(p,foe))))
                self.assertEqual(b.finished,mode=='terminal')
            if native:self.assertEqual(native(game(mode)),reference(game(mode)))
        b=game('install');setattr(b.players[0].active,flag,True)
        with self.assertRaises(UnsupportedCheckpoint):pack(b)

    def test_compiled_random_target_groups(self):
        from tools.rollout535 import RANDOM_BOARD_PROFILES,RANDOM_BENCH_PROFILES
        native=NativeRollout(os.environ['ROLLOUT535_LIB']) if os.getenv('ROLLOUT535_LIB') else None
        self.assertTrue(RANDOM_BOARD_PROFILES and RANDOM_BENCH_PROFILES)
        def game(effect,seed,bench,lethal):
            b=self.tool_duel('lucky_mittens','rescue_scarf',damage=20,attack_effect=effect,left_hp=150,right_hp=140)
            from tools.rollout535 import CountedRandom
            from random import Random
            b.rng=CountedRandom();b.rng.setstate(Random(seed).getstate())
            foe=b.players[1]
            for k in range(bench):
                card=next(c for c in foe.deck if c.kind=='pokemon' and c!=foe.active.card and all(m.card!=c for m in foe.bench))
                foe.deck.remove(card);m=InPlay(card,entered_at=-1,damage=card.hp-10 if lethal else 0)
                if k==0:
                    tool=next(c for c in foe.deck if c.kind=='tool')
                    foe.deck.remove(tool);m.tool=tool
                foe.bench.append(m)
            return b
        for effect in (*RANDOM_BOARD_PROFILES,*RANDOM_BENCH_PROFILES):
            for seed,bench,lethal in ((43,0,False),(44,1,True),(45,3,True),(46,3,False)):
                b=game(effect,seed,bench,lethal);self.assertEqual(pack(b),list(pack(b,raw_array=True)))
                before=b.rng.words;pilot_turn(b)
                if effect in RANDOM_BOARD_PROFILES or bench:self.assertGreater(b.rng.words,before)
                if native:self.assertEqual(native(game(effect,seed,bench,lethal)),reference(game(effect,seed,bench,lethal)),(effect,seed,bench,lethal))

    def test_inventory_validation_exact_on_invalid_states(self):
        from dataclasses import replace
        cache=CatalogCache()
        for corruption in ('foreign','duplicate','missing','cancelled_counts','negative','status','stadium'):
            b=self.mobility_duel();p=b.players[0]
            preflight(b,cache)
            if corruption=='foreign':p.deck.append(replace(p.deck[0],id='foreign',name='Foreign'))
            elif corruption=='duplicate':p.hand.append(p.deck[0])
            elif corruption=='missing':p.deck.pop()
            elif corruption=='cancelled_counts':
                old=next(c for c in p.deck if c!=p.active.card);p.deck.remove(old);p.hand.append(p.active.card)
            elif corruption=='negative':p.energy_discard['water']=-1
            elif corruption=='status':p.active.poisoned=True
            elif corruption=='stadium':b.stadium=Card('foreign-stadium','Fixture Foreign Stadium','stadium',effect='arcade')
            outcomes=[]
            for fast,meta,inventory in ((False,False,False),(True,False,False),(True,True,False),(True,True,True)):
                with self.assertRaises(UnsupportedCheckpoint) as error:preflight(b,cache,fast_validation=fast,fast_metadata=meta,fast_inventory=inventory)
                outcomes.append(str(error.exception))
            self.assertEqual(outcomes,[outcomes[0]]*4,corruption)

    def test_inventory_identity_path_matches_value_fallback_and_old_bytes(self):
        from dataclasses import replace
        cache=CatalogCache()
        for i in range(128):
            b=fixture(881100000+i,i%5)
            before=b.rng.getstate()
            expected=pack(b,raw_array=True,cache=cache,fast_inventory=False)
            self.assertEqual(expected,pack(b,raw_array=True,cache=cache))
            # Equal but distinct frozen objects must use the exact value fallback.
            p=b.players[0]
            if p.deck:
                old=p.deck[0];p.deck[0]=replace(old)
                self.assertIsNot(old,p.deck[0])
                self.assertEqual(expected,pack(b,raw_array=True,cache=cache))
                self.assertEqual(expected,pack(b,raw_array=True,cache=cache,fast_inventory=False))
                p.deck[0]=old
            self.assertEqual(before,b.rng.getstate())
            self.assertEqual(expected,pack(b,raw_array=True,cache=cache))

    def test_metadata_fast_path_matches_dense_and_counter_on_fresh_checkpoints(self):
        for i in range(128):
            b=fixture(875100000+i,i%5);cache=CatalogCache()
            expected=pack(b,raw_array=True,cache=cache,fast_validation=False)
            self.assertEqual(expected,pack(b,raw_array=True,cache=cache,fast_metadata=False))
            self.assertEqual(expected,pack(b,raw_array=True,cache=cache))
            entry=cache.entry
            p=b.players[0];roster=p.starting_roster
            p.starting_roster=tuple(list(roster))
            self.assertIsNot(p.starting_roster,roster)
            self.assertEqual(expected,pack(b,raw_array=True,cache=cache))
            self.assertIs(cache.entry,entry)
            p.starting_roster=list(roster)
            with self.assertRaises(UnsupportedCheckpoint):
                pack(b,raw_array=True,cache=cache)
            p.starting_roster=roster
            self.assertEqual(expected,pack(b,raw_array=True,cache=cache))

    def test_serialization_matches_existing_format_and_does_not_alias(self):
        from array import array
        cache=CatalogCache()
        for i in range(128):
            b=fixture(876100000+i,i%5)
            before=b.rng.getstate()
            expected=pack(b,raw_array=True,cache=cache,fast_serialization=False)
            actual=pack(b,raw_array=True,cache=cache)
            self.assertEqual(actual.tobytes(),expected.tobytes())
            self.assertEqual(actual,array('i',pack(b,cache=cache,fast_serialization=False)))
            self.assertEqual(actual,array('i',pack(b,cache=cache)))
            self.assertEqual(b.rng.getstate(),before)
            _,ids=preflight(b,cache)
            for p in b.players:
                row=player_row(p,ids)
                out=[-123];self.assertIs(player_row(p,ids,out=out,fast=True),out)
                self.assertEqual(out,[-123,*row])
            actual[0]=-123
            self.assertEqual(pack(b,raw_array=True,cache=cache),expected)
            self.assertEqual(b.rng.getstate(),before)

    def test_projected_static_fields_reject_every_nondefault_and_extra_key(self):
        from tools.rollout535 import _PLAYER_OTHER,_MON_OTHER
        b=fixture(877100000,2);cache=CatalogCache()
        expected=pack(b,raw_array=True,cache=cache,fast_state_checks=False)
        self.assertEqual(expected,pack(b,raw_array=True,cache=cache))
        for target,fields in ((b.players[0],_PLAYER_OTHER),(b.players[0].active,_MON_OTHER)):
            for name,_ in fields:
                original=getattr(target,name)
                setattr(target,name,object())
                try:
                    messages=[]
                    for fast in (False,True):
                        with self.assertRaises(UnsupportedCheckpoint) as err:
                            preflight(b,cache,fast_state_checks=fast)
                        messages.append(str(err.exception))
                    self.assertEqual(*messages)
                finally:
                    setattr(target,name,original)
            target._unexpected_field=True
            try:
                for fast in (False,True):
                    with self.assertRaises(UnsupportedCheckpoint):
                        preflight(b,cache,fast_state_checks=fast)
            finally:
                del target._unexpected_field
        self.assertEqual(expected,pack(b,raw_array=True,cache=cache))
        for i in range(128):
            b=fixture(877100100+i,i%5)
            self.assertEqual(pack(b,raw_array=True,cache=cache,fast_state_checks=False,
                fast_metadata=False,fast_serialization=False),pack(b,raw_array=True,cache=cache))

    def test_reject_unsupported_effect_state(self):
        b=fixture(835000001)
        b.players[0].active.poisoned=True
        with self.assertRaises(UnsupportedCheckpoint):pack(b)
        b.players[0].active.poisoned=False
        self.assertTrue(pack(b))
    @unittest.skipUnless(os.getenv('ROLLOUT535_LIB'),'native library unavailable')
    def test_native_regression_seed_877000929(self):
        seed,prefix=877000929,3
        native=NativeRollout(os.environ['ROLLOUT535_LIB'])
        b=fixture(seed,prefix);before=b.rng.getstate()
        old=pack(b,raw_array=True,fast_validation=False,fast_metadata=False,
                 fast_serialization=False,fast_state_checks=False,fast_bridge=False)
        self.assertEqual(old,pack(b,raw_array=True))
        previous=native(b,use_cache=False,reuse_rng=False,fast_bridge=False,
                        fast_validation=False,fast_metadata=False,fast_serialization=False,
                        fast_state_checks=False)
        current=native(b)
        self.assertEqual(before,b.rng.getstate())
        self.assertEqual(previous,current,'Old/new native bridge differs on regression seed')
        expected=reference(fixture(seed,prefix))
        for i,(a,z) in enumerate(zip(current[0],expected[0])):
            if a!=z:
                self.fail(f'Seed {seed} prefix {prefix}: old/new native agree; first divergence frame {i}; native={a}; reference={z}')
        self.assertEqual(current,expected,'Regression seed trajectory or RNG mismatch')

    @unittest.skipUnless(os.getenv('ROLLOUT535_LIB'),'native library unavailable')
    def test_native_complete_trajectories(self):
        native=NativeRollout(os.environ['ROLLOUT535_LIB'])
        for i in range(1024):
            seed=873000000+i;prefix=i%5
            b=fixture(seed,prefix);before=pack(b)
            try:n=native(b)
            except ValueError as err:self.fail(f'seed={seed} prefix={prefix} native rejection: {err}')
            self.assertEqual(n,native(b,use_cache=False,reuse_rng=False,fast_bridge=False,fast_validation=False,fast_serialization=False))
            self.assertEqual(pack(b),before,'native modified checkpoint')
            ref=reference(fixture(seed,prefix))
            if n!=ref:
                for k,(actual,expected) in enumerate(zip(n[0],ref[0])):
                    if actual!=expected:self.fail(f'seed={seed} prefix={prefix} frame={k} Rust={actual} Python={expected}')
                self.fail(f'seed={seed} prefix={prefix} trajectory/RNG length mismatch')
            self.assertEqual(n,ref,i)



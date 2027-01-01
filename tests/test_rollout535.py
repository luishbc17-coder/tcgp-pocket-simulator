import os
import unittest
import ctypes
from unittest.mock import patch
from collections import Counter
from random import Random
from battle_engine import Attack,Card,InPlay
from tools.rollout535 import fixture,reference,pack,preflight,NativeRollout,UnsupportedCheckpoint,digest,tape_for,rng_after,MAX_WORDS,CountedBattle,EFFECTS,HEAL_RULES,TOOL_RULES,CatalogCache,ABILITY_RULES,required_zone,validate_zone,player_row,best_attack,pilot_turn,SEARCH_ATTACKS,SEARCH_TRAINERS

class TestRollout535(unittest.TestCase):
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
            b=fixture(861100000+i,i%5);d=pack(b)
            turn=b.turn;start=len(b.log);trace,state=reference(b)
            for e in events:events[e]+=sum(e in line for line in b.log[start:])
            self.assertEqual(trace[0][0],turn)
            self.assertEqual(d[0],645)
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
                b=fixture(861200000+i,i%5)
                self.assertEqual(list(pack(b,raw_array=True)),pack(b))
                self.assertEqual(pack(b,raw_array=True),pack(b,raw_array=True,fast_bridge=False))
                reference(b)
        self.assertEqual(set(EFFECTS)-attacks.keys(),set())
        self.assertEqual((set(HEAL_RULES)|{'poke_mart_guy','rising_star'})-trainers.keys(),set())
        self.assertEqual(set(TOOL_RULES)-tools.keys(),set())
        self.assertEqual((set(ABILITY_RULES)|{'energy_plunder','wash_out'})-abilities.keys(),set())
        self.assertEqual(trainers['full_heal'],0) # status-free contract only
    def tool_duel(self,left_effect,right_effect,left_ability='',right_ability='',damage=100,left_hp=70,right_hp=100,attacker_name='Fixture Lead',attack_effect=''):
        left=Card('lead','Fixture Lead' if not attacker_name else attacker_name,'pokemon',hp=left_hp,points=1,element='water',attacks=(Attack('fixture-hit',(),damage,attack_effect),),ability=left_ability)
        right=Card('foe','Fixture Foe','pokemon',hp=right_hp,points=1,element='metal',retreat=3,attacks=(Attack('fixture-hit',(),20,''),),ability=right_ability)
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
        del p.energy_discard['metal'];p.energy_types=('water','fire')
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

    def search_duel(self,attack_effect='',trainer_effect='',hand_full=False,deck_empty=False,bench_full=False):
        lead=Card('fixture-search','Fixture Search','pokemon',hp=120,points=1,element='water',
                  attacks=(Attack('fixture-search',(),0,attack_effect),))
        base=Card('fixture-eevee','Eevee','pokemon',hp=80,points=1,element='colorless',attacks=(Attack('fixture',(),10,''),))
        evo=Card('fixture-evo','Fixture Evolution','pokemon',stage=1,evolves_from='Eevee',hp=100,points=1,element='psychic',attacks=(Attack('fixture',(),10,''),))
        rock=Card('fixture-rock','Fixture Rock Evolution','pokemon',stage=1,evolves_from='Rockruff',hp=100,points=1,element='water',attacks=(Attack('fixture',(),10,''),))
        null=Card('fixture-null','Type: Null','pokemon',hp=100,points=1,element='water',attacks=(Attack('fixture',(),10,''),))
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
        for atk in SEARCH_ATTACKS:
            b=self.search_duel(atk,deck_empty=True);pilot_turn(b)
            if native:self.assertEqual(native(self.search_duel(atk,deck_empty=True)),reference(self.search_duel(atk,deck_empty=True)),atk)
        b=self.search_duel('call_family_basic',bench_full=True);p=b.players[0];n=len(p.deck);pilot_turn(b)
        self.assertEqual(len(p.deck),n);self.assertEqual(b.rng.words,0)
        if native:self.assertEqual(native(self.search_duel('call_family_basic',bench_full=True)),reference(self.search_duel('call_family_basic',bench_full=True)))

    def test_reject_unsupported_effect_state(self):
        b=fixture(835000001)
        b.players[0].active.poisoned=True
        with self.assertRaises(UnsupportedCheckpoint):pack(b)
        b.players[0].active.poisoned=False
        self.assertTrue(pack(b))
    @unittest.skipUnless(os.getenv('ROLLOUT535_LIB'),'native library unavailable')
    def test_native_complete_trajectories(self):
        native=NativeRollout(os.environ['ROLLOUT535_LIB'])
        for i in range(1024):
            seed=861000000+i;prefix=i%5
            b=fixture(seed,prefix);before=pack(b);n=native(b)
            self.assertEqual(n,native(b,use_cache=False,reuse_rng=False,fast_bridge=False))
            self.assertEqual(pack(b),before,'native modified checkpoint')
            ref=reference(fixture(seed,prefix))
            if n!=ref:
                for k,(actual,expected) in enumerate(zip(n[0],ref[0])):
                    if actual!=expected:self.fail(f'seed={seed} prefix={prefix} frame={k} Rust={actual} Python={expected}')
                self.fail(f'seed={seed} prefix={prefix} trajectory/RNG length mismatch')
            self.assertEqual(n,ref,i)



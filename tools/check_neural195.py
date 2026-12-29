"""Replay a fixed subset of run 52394986526 and compare on identical decks."""
from collections import Counter
import json
from pathlib import Path
import sys

from batch_runner import run_technical_batch
from gameplay_catalog import compile_deck, evolution_line_map
from tools.registered_deck_cohorts import eligible_decks
from policy_duel import duel_policies


def run(catalog, index):
    lines = evolution_line_map(catalog)
    names, rows = json.loads(Path('tests/neural195_cases.json').read_text())[index]
    # Preserve the canonical pre-shuffle order used in 214.
    pool = eligible_decks()
    payloads = [pool[name] for name in names]
    cards = []
    outcomes = Counter()
    for i,p in enumerate(payloads):
        deck, errors = compile_deck(p["cards"],catalog)
        assert not errors and len(deck)==20, (names[i],errors)
        cards.append(deck)
    from unittest.mock import patch
    from neural195 import Neural195Direct
    if index==0:
        focus=pool["c2_mega_mewtwo_x_ex_c1"]
        deck,errors=compile_deck(focus["cards"],catalog)
        assert not errors and len(deck)==20
        counts=Counter()
        choose=Neural195Direct._pick195
        def observed_choice(self,*args,**kwargs):
            assert len(self._own_deck_roster)==20
            counts["calls"]+=1
            return choose(self,*args,**kwargs)
        energy=tuple(focus["energy_types"])
        with patch.object(Neural195Direct,"_pick195",observed_choice):
            batch=run_technical_batch(deck,deck,energy,energy,lines,games=24,
                seed=291000000,agent_modes=("neural_195_direct","strategic"))
            assert not batch["failed"] and counts["calls"]>0
            counts.clear()
            check=duel_policies(deck,energy,lines,"neural_195_direct","strategic",
                                games=24,seed=291000100)
            assert not check["failed"] and counts["calls"]>0
    for x,y,seed,expected in rows:
        observed = []
        result = run_technical_batch(cards[x],cards[y],
            energy_left=tuple(payloads[x]["energy_types"]),energy_right=tuple(payloads[y]["energy_types"]),
            left_payload=payloads[x],right_payload=payloads[y],line_map=lines,
            games=len(expected),seed=seed,keep_replay=False,collect_details=False,
            agent_modes=("neural_195","planning"),
            experience_sink=lambda s,i,o,r:observed.append(o[0]))
        assert not result['failed'] and ''.join(observed)==expected, (seed,observed,expected,result.get('errors'))
        if any(c.kind=="pokemon" and c.stage>0 for c in cards[x]):
            current=[]
            result=run_technical_batch(cards[x],cards[y],
                energy_left=tuple(payloads[x]["energy_types"]),energy_right=tuple(payloads[y]["energy_types"]),
                left_payload=payloads[x],right_payload=payloads[y],line_map=lines,
                games=len(expected),seed=seed,keep_replay=False,collect_details=False,
                agent_modes=("neural_195_direct","planning"),
                experience_sink=lambda s,i,o,r:current.append(o[0]))
            assert not result["failed"] and current==observed
    for i,p in enumerate(payloads):
        report = duel_policies(cards[i],tuple(p["energy_types"]),lines,
            'neural_195_direct','strategic',games=100,seed=215000000+index*10000+i*100)
        assert report["completed"]==100 and not report["failed"], report["errors"]
        outcomes.update(report["outcomes"])
        print("DECK195",names[i],report["outcomes"])
    print("CHECK195",index,sum(len(row[3]) for row in rows),json.dumps(outcomes))


if __name__=='__main__':
    run(json.loads(Path(sys.argv[1]).read_text()),int(sys.argv[2]))

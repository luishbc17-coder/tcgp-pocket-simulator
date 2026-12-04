"""Command-line entrypoint for a custom-deck workflow."""
import argparse
import json
from pathlib import Path
from deckbuilder import Catalog, load_deck, make_experiment

p = argparse.ArgumentParser(description='TCG Pocket deck builder (simulation disabled)')
p.add_argument('--catalog', default='catalog.json')
sub = p.add_subparsers(dest='command', required=True)
s = sub.add_parser('search'); s.add_argument('query', nargs='?', default=''); s.add_argument('--kind')
v = sub.add_parser('validate'); v.add_argument('deck'); v.add_argument('--verified', action='store_true')
e = sub.add_parser('experiment'); e.add_argument('deck'); e.add_argument('--opponents', nargs='+', required=True); e.add_argument('--games', type=int, default=100000); e.add_argument('--out', default='experiment.json')
a = p.parse_args()
catalog = Catalog.from_json(a.catalog)
if a.command == 'search':
    for x in catalog.search(a.query, a.kind):
        print(f'{x.card.id}: {x.card.name} ({x.card.kind}) verified={x.verified}')
elif a.command == 'validate':
    deck = load_deck(a.deck, catalog, a.verified)
    print(f"Valid deck structure: {deck['name']} (20 cards). Verified effects: NOT guaranteed")
elif a.command == 'experiment':
    deck = load_deck(a.deck, catalog, require_verified=False)
    config = make_experiment(a.deck, a.opponents, a.games)
    Path(a.out).write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f"Saved {a.out}: {len(a.opponents) * a.games:,} planned games; execution BLOCKED pending rule validation")

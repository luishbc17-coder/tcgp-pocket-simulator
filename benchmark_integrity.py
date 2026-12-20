"""Generic paired-experiment provenance check. No simulator imports."""
from pathlib import Path
import hashlib
import json
import argparse
import gzip

def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def source_manifest(root, paths):
    root = Path(root).resolve()
    result = {}
    for name in sorted(set(paths)):
        source = (root / name).resolve()
        if not source.is_relative_to(root) or not source.is_file():
            raise ValueError(f'Missing or unsafe source path: {name}')
        result[name] = digest(source)
    return result

def verify_manifest(root, expected):
    if not expected:
        raise ValueError('Empty source manifest')
    actual = source_manifest(root, expected)
    differences = sorted(name for name in expected if expected[name] != actual[name])
    if differences:
        raise ValueError('Source mismatch: ' + ', '.join(differences))

def paired_summary(rows):
    keys = set()
    allowed = {'left', 'right', 'draw'}
    reference = candidate = up = down = 0
    for row in rows:
        key = row['seed'] + row['offset']
        if key in keys:
            raise ValueError(f'Duplicate effective seed: {key}')
        keys.add(key)
        if not {row['reference'], row['candidate']} <= allowed:
            raise ValueError('Unrecognized outcome')
        a, b = row['reference'] == 'left', row['candidate'] == 'left'
        reference += a
        candidate += b
        up += b and not a
        down += a and not b
    n = len(rows)
    if not n:
        raise ValueError('Empty experiment')
    return dict(pairs=n, reference_wins=reference, candidate_wins=candidate,
                up=up, down=down, delta_pp=100*(up-down)/n)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', default='.')
    parser.add_argument('--manifest', required=True)
    parser.add_argument('--benchmark')
    args = parser.parse_args()
    spec = json.loads(Path(args.manifest).read_text())
    verify_manifest(args.root, spec['sources'])
    print(f"Verified {len(spec['sources'])} source hashes")
    if args.benchmark:
        data = json.loads(gzip.decompress(Path(args.benchmark).read_bytes()))
        print(json.dumps(paired_summary(data['rows']), indent=2))

if __name__ == '__main__':
    main()

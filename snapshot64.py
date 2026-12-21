"""Private snapshot CLI. Keep archives outside the repository.
python snapshot64.py create ../private.zip --inputs ../private_inputs
python snapshot64.py restore ../private.zip --destination ../new_directory
"""
import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parent
FILES = dict(memory='Memoria_IA_v0100_Arquetipos.json.gz', catalog='cards.json',
             artifact='Aprendizado_Arquetipos_v0100.json',
             value='Aprendizado_Sequencias_v0100.json')
REVISION = '0b4af07f07c5d0e19444f75fe258c9b387c51d8a'


def checked(data, expected):
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError('Snapshot checksum mismatch')
    return data


def metadata(spec):
    return dict(schema=1, baseline=REVISION, files=FILES, inputs=spec['inputs'],
                sources=spec['sources'])


def create(path, folder, spec):
    data = {name: checked((folder/name).read_bytes(), spec['inputs'][role])
            for role, name in FILES.items()}
    with ZipFile(path, 'x', compression=ZIP_DEFLATED) as archive:
        archive.writestr('snapshot.json', json.dumps(metadata(spec), indent=2))
        for name, raw in data.items():
            archive.writestr(name, raw)


def verify(path, spec):
    with ZipFile(path) as archive:
        if sorted(archive.namelist()) != sorted(['snapshot.json', *FILES.values()]):
            raise ValueError('Unexpected archive contents')
        if any(item.file_size > 128*1024**2 for item in archive.infolist()):
            raise ValueError('Unsupported file size')
        valid = [metadata(spec)]
        # Preserve both previously published snapshot source pairs exactly.
        partial = {**spec['sources'], **spec.get('partial_c2', {})}
        if 'partial_c2' in spec:
            valid.append(metadata(dict(spec, sources=partial)))
        previous_meta = {**partial, **spec.get('before_c2_meta', {})}
        if 'before_c2_meta' in spec:
            valid.append(metadata(dict(spec, sources=previous_meta)))
        first_c2 = {**previous_meta, **spec.get('first_c2', {})}
        if 'first_c2' in spec:
            valid.append(metadata(dict(spec, sources=first_c2)))
        original = {**first_c2, **spec.get('before_c2', {})}
        if 'before_c2' in spec:
            valid.append(metadata(dict(spec, sources=original)))
        if 'previous_engine' in spec:
            previous = {**original, 'battle_engine.py': spec['previous_engine']}
            valid.append(metadata(dict(spec, sources=previous)))
        # The pairing validation changed only report statistics. Admit exact
        # historical metadata while still requiring current source verification.
        if 'pre_pairing' in spec:
            valid.extend(dict(m, sources={**m['sources'], **spec['pre_pairing']})
                         for m in list(valid))
        if json.loads(archive.read('snapshot.json')) not in valid:
            raise ValueError('Incompatible snapshot')
        return {name: checked(archive.read(name), spec['inputs'][role])
                for role, name in FILES.items()}


def restore(path, folder, spec):
    data = verify(path, spec)
    folder.mkdir(mode=0o700)
    for name, raw in data.items():
        with (folder/name).open('xb') as out:
            out.write(raw)
    for role, name in FILES.items():
        checked((folder/name).read_bytes(), spec['inputs'][role])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='operation', required=True)
    for op in ('create','verify','restore'):
        cmd = sub.add_parser(op)
        cmd.add_argument('archive', type=Path)
        if op == 'create':
            cmd.add_argument('--inputs', type=Path, required=True)
        if op == 'restore':
            cmd.add_argument('--destination', type=Path, required=True)
    args = parser.parse_args()
    spec = json.loads((ROOT/'manifest_ciclo62.json').read_text())
    if args.operation == 'create':
        create(args.archive, args.inputs, spec)
    elif args.operation == 'restore':
        restore(args.archive, args.destination, spec)
    verify(args.archive, spec)
    print('Verified four frozen inputs for', REVISION)


if __name__ == '__main__':
    main()

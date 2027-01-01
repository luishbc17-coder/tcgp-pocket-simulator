"""Reviewed content tuples for checkpoint adapter, UI and replay implementation.

This is a CI integrity gate, not a release authorization. Pair all three pins
so accidental mixing of historical and experimental files fails closed.
"""
from hashlib import sha256
from pathlib import Path

FILES=('tools/checkpoint469.py','checkpoint_trial_backend.py','ismcts_trial_ui.py')
ALLOWED={
    ('2f1846c236f680300a87943942072eb533aa8b7d45ce9c915089fe09987a8f33',
     '537e693f6d18372efd7623f9af06beca46c52e5c7e1ba6375410bc5aa0338a49',
     '044977fcc13008684c4dd0b16729e44354da2a627bcba4f5bfc038fcf8d47247'):'469',
    ('03978e8d56175511c1d022f65278b9cf3be506502cb4ab7b98bda6815304eb31',
     '6066669ba332301034d17fd488f7cc796e8059a0b13237a953cfefab89535158',
     '044977fcc13008684c4dd0b16729e44354da2a627bcba4f5bfc038fcf8d47247'):'504',
    ('03978e8d56175511c1d022f65278b9cf3be506502cb4ab7b98bda6815304eb31',
     '819179562798e048e1e89e190e2686811eab2b60e5d7c25453384d42d6efb230',
     'd6bf47839c5749201fccb8a54619e6d47f53f9475f93b9eee38a8ebc363fd6c7'):'509 candidate',
}

def verify(root=Path('.')):
    hashes=tuple(sha256((root/f).read_bytes()).hexdigest() for f in FILES)
    if hashes not in ALLOWED:raise ValueError(f'Unrecognized checkpoint source tuple: {hashes}')
    return ALLOWED[hashes]

if __name__=='__main__': print('CHECKPOINT_PIN',verify())

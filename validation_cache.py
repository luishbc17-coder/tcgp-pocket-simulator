"""Content-addressed session keys; no reliance on Python object identity.

Lists are hashed record by record to avoid a second full-size memory copy.
"""
import hashlib
import json


def content_key(*parts):
    h = hashlib.sha256()
    for part in parts:
        records = part if isinstance(part, list) else [part]
        h.update(('list:' if isinstance(part, list) else 'value:').encode())
        h.update(str(len(records)).encode() + b':')
        for record in records:
            data = json.dumps(record, sort_keys=True, separators=(',', ':'),
                              ensure_ascii=False, allow_nan=False).encode()
            h.update(str(len(data)).encode() + b':' + data)
    return h.hexdigest()


def position_key(observations):
    return content_key('positions-v1', observations)


def model_key(memory, gameplay, reference, observations_key):
    return content_key('models-v2', memory.get('decks', []),
                       memory.get('action_labels', []), observations_key,
                       gameplay, reference)

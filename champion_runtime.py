"""Private, single pinned pilot runtime. No weights in serialized policy entries.

Only the exact benchmarked v0.10.2 bundle can initialize the process. A session
must explicitly activate it, or an operator may configure a private server file.
Never serve weights or file contents in a policy descriptor or report.
"""
from hashlib import sha256
from pathlib import Path
from threading import Lock
import os

from lab11 import BUNDLE_SHA

NAME = 'IA v0.10.2 · padrão validada'
ID = '10.2:' + BUNDLE_SHA[:16]
MARKER = {'private_champion': ID}
MAX_BYTES = 32 * 1024**2
_lock = Lock()
_factory = None
_server_stamp = None


def is_champion(policy):
    return isinstance(policy, dict) and policy == MARKER


def uses_champion(policy):
    if is_champion(policy):
        return True
    if isinstance(policy, dict) and policy.get('versus'):
        return is_champion(policy.get('left')) or is_champion(policy.get('right'))
    return False


def activate(raw):
    """Validate before initializing. Do not accept arbitrary private packages."""
    global _factory
    if not isinstance(raw, bytes) or len(raw)>MAX_BYTES or sha256(raw).hexdigest()!=BUNDLE_SHA:
        raise ValueError('Pacote privado não corresponde à v0.10.2 validada.')
    with _lock:
        if _factory is None:
            from lab11 import unpack, initialize_worker, pilot102
            backup,model=unpack(raw)
            if model is None:
                raise ValueError('Pacote sem modelo v0.10.2.')
            # Verifies snapshot, input digests and exact source manifest.
            initialize_worker(backup)
            candidate=pilot102(model)
            if not callable(candidate):
                raise ValueError('Pilotagem privada indisponível.')
            _factory=candidate
    return dict(MARKER)


def available():
    return _factory is not None


def server_entry():
    """Optional private path configured by the operator, not a repository file."""
    global _server_stamp
    value=os.environ.get('TCG_PRIVATE_PILOT_BUNDLE')
    if not value:
        return None
    try:
        path=Path(value).resolve()
        info=path.stat()
        stamp=(str(path),info.st_mtime_ns,info.st_size)
        if not path.is_file() or info.st_size>MAX_BYTES:
            raise ValueError
        if _server_stamp!=stamp or not available():
            activate(path.read_bytes())
            _server_stamp=stamp
        return dict(MARKER)
    except (OSError,ValueError) as exc:
        # Do not surface any server path or private payload.
        raise ValueError('Pacote privado do servidor indisponível ou incompatível.') from exc


def factory(line):
    if _factory is None:
        raise ValueError('Ative o pacote privado v0.10.2 antes de executar partidas.')
    # Every game gets its own agent, event logs and counters.
    return _factory(line)

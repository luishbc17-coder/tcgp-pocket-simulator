"""Frozen configuration for the PR 72 benchmark family."""
from dataclasses import dataclass


@dataclass(frozen=True)
class MobilitySettings:
    version: str = "pr72-v1"
    survival: float = .45
    offense: float = .40
    energy: float = .15
    # Applied in addition to the candidate cost, not a replacement.
    extra_energy: float = .15
    width: int = 2
    depth: int = 3
    margin: float = .10
    lean_margin: float = .20
    threat: float = .80


CONFIG = MobilitySettings()

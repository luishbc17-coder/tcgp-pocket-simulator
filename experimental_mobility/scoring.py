"""Experimental, side-effect-free tactical mobility scoring.

Not wired into the production agent. Only compare legal actions supplied by
the battle engine. Values are normalized to [0, 1] by the caller.
"""
from .settings import CONFIG
from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class MobilityCandidate:
    action_id: str
    legal: bool
    knockout_risk: float
    offensive_readiness: float
    energy_cost: float


def score_candidate(candidate: MobilityCandidate) -> float:
    """Score survival, post-switch offense and energy opportunity cost."""
    for value in (candidate.knockout_risk, candidate.offensive_readiness, candidate.energy_cost):
        if not 0.0 <= value <= 1.0:
            raise ValueError("Tactical inputs must be normalized to [0, 1]")
    if not candidate.legal:
        raise ValueError("Cannot score an illegal action")
    return (CONFIG.survival * (1.0 - candidate.knockout_risk)
            + CONFIG.offense * candidate.offensive_readiness
            - CONFIG.energy * candidate.energy_cost)


def rank_legal_candidates(candidates: Iterable[MobilityCandidate]):
    """Deterministic ranking; tie-break on action_id, never hidden information."""
    eligible = [c for c in candidates if c.legal]
    if len({c.action_id for c in eligible}) != len(eligible):
        raise ValueError("Duplicate action IDs")
    return sorted(eligible, key=lambda c: (-score_candidate(c), c.action_id))

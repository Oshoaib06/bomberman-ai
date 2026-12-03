"""Maps enemy kind names to brain classes so the enemy mix is configurable."""

from __future__ import annotations

from ai.base import EnemyBrain
from ai.brains import AStarBrain, ExpectimaxBrain, GreedyBrain, MinimaxBrain, RandomBrain

BRAINS: dict[str, type[EnemyBrain]] = {
    "sprinter": GreedyBrain,
    "hunter": AStarBrain,
    "strategist": ExpectimaxBrain,
    "minimax": MinimaxBrain,
    "random": RandomBrain,
}

# Order used by F3 when cycling an enemy's algorithm live.
CYCLE_ORDER = ["sprinter", "hunter", "strategist", "minimax"]


def create_brain(kind: str, seed: int = 0) -> EnemyBrain:
    """New brain for `kind`; `seed` drives any randomness (e.g. wandering) reproducibly."""
    try:
        return BRAINS[kind](seed=seed)
    except KeyError:
        raise ValueError(f"unknown enemy kind {kind!r}; choose from {', '.join(BRAINS)}") from None


def next_kind(kind: str) -> str:
    if kind not in CYCLE_ORDER:
        return CYCLE_ORDER[0]
    return CYCLE_ORDER[(CYCLE_ORDER.index(kind) + 1) % len(CYCLE_ORDER)]

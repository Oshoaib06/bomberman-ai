"""Best score per campaign level, kept in the save file."""

from __future__ import annotations

from pathlib import Path

import savefile


class Progress:
    def __init__(self, best: dict[int, int] | None = None) -> None:
        self.best_scores: dict[int, int] = dict(best or {})

    @classmethod
    def load(cls, path: Path | None = None) -> Progress:
        best = {}
        for key, value in savefile.load_section("best_scores", path).items():
            try:
                best[int(key)] = int(value)
            except (TypeError, ValueError):
                continue
        return cls(best)

    def best(self, level: int) -> int | None:
        return self.best_scores.get(level)

    def record(self, level: int, score: int, path: Path | None = None) -> bool:
        """Store `score` for `level` if it beats the best so far. Returns True for a new best."""
        if score <= self.best_scores.get(level, -1):
            return False
        self.best_scores[level] = score
        savefile.save_section("best_scores", {str(k): v for k, v in self.best_scores.items()}, path)
        return True

"""Danger map: for every cell, *when* (in ticks from now) it will be covered by flames.

Times are counted in calls to `GameState.step()`: "step k" means "after k more ticks".
A bomb with fuse t explodes during step t and its flames stay for steps t .. t+FLAME_TICKS-1.
Chain reactions are handled like Dijkstra over bombs: a bomb caught in an earlier blast
explodes at that blast's time instead of its own. Soft walls destroyed by an earlier
explosion no longer stop later blasts.
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import config
from game.entities import Enemy
from game.grid import Pos
from game.rules import blast_cells, predict_slide
from game.tiles import Tile

if TYPE_CHECKING:
    from game.state import GameState

INFINITY = 10**9


@dataclass
class DangerMap:
    start: dict[Pos, int] = field(default_factory=dict)  # first step the cell is on fire
    end: dict[Pos, int] = field(default_factory=dict)    # last step the cell is on fire

    def mark(self, pos: Pos, first: int, last: int) -> None:
        """Merge a burning interval into the cell (conservatively: earliest start, latest end)."""
        if pos in self.start:
            self.start[pos] = min(self.start[pos], first)
            self.end[pos] = max(self.end[pos], last)
        else:
            self.start[pos] = first
            self.end[pos] = last

    def ticks_until(self, pos: Pos) -> int | None:
        """Ticks until a flame reaches `pos` (0 = burning now), or None if it is never threatened."""
        return self.start.get(pos)

    def is_deadly(self, pos: Pos, first: int, last: int = INFINITY) -> bool:
        """Will `pos` be on fire at any step in [first, last]?"""
        if pos not in self.start:
            return False
        return self.start[pos] <= last and self.end[pos] >= first

    def is_threatened(self, pos: Pos, horizon: int) -> bool:
        """Will `pos` catch fire within `horizon` ticks (or is it burning now)?"""
        return pos in self.start and self.start[pos] <= horizon

    def __contains__(self, pos: Pos) -> bool:
        return pos in self.start


@dataclass(frozen=True)
class BombSense:
    """How well an enemy perceives bombs (flames that are already burning are always seen).

    react:      it only notices a bomb that will explode within this many ticks
    sight:      ... and only if the bomb is within this Manhattan distance
    chains:     whether it foresees chain reactions
    range_bias: misjudges every blast range by this much (negative = underestimates)
    """

    react: int = INFINITY
    sight: int = INFINITY
    chains: bool = True
    range_bias: int = 0
    miss_chance: float = 0.0   # chance to misjudge a newly seen bomb's timer ...
    late_react: int = 2        # ... and only react this many ticks before it goes off

    def sees(self, viewer: Pos | None, bomb_pos: Pos) -> bool:
        if viewer is None:
            return True
        return abs(viewer[0] - bomb_pos[0]) + abs(viewer[1] - bomb_pos[1]) <= self.sight

    def perceived_range(self, true_range: int) -> int:
        return max(1, true_range + self.range_bias)


PERFECT_SENSE = BombSense()


def compute_danger_map(state: GameState, sense: BombSense = PERFECT_SENSE,
                       viewer: Pos | None = None, late: set[Pos] | None = None) -> DangerMap:
    """Predict every flame cell and its timing from current flames and bomb fuses (+ chains).

    With a sense (and the viewer's position) the map is what that enemy *believes*: only
    bombs in sight that go off within its reaction window, with its (mis)judged ranges and,
    if it cannot foresee them, without chain reactions. Bombs in `late` were misjudged and are
    only noticed `sense.late_react` ticks before they go off. The default is perfect knowledge."""
    danger = DangerMap()
    for pos, flame in state.flames.items():
        danger.mark(pos, 0, flame.timer - 1)

    # Effective explosion step of each bomb; a bomb sitting in a flame that survives
    # the next decay explodes on step 1.
    # Kicked bombs are tracked at the cell where they will be when their fuse runs out.
    explode_at: dict[Pos, int] = {}
    ranges: dict[Pos, int] = {}
    origin: dict[Pos, Pos] = {}
    for pos, bomb in state.bombs.items():
        if not sense.sees(viewer, pos):
            continue
        in_fire = pos in state.flames and state.flames[pos].timer >= 2
        explode_at[pos] = min(bomb.timer, 1) if in_fire else bomb.timer
        ranges[pos] = sense.perceived_range(bomb.range)
        origin[pos] = predict_slide(state, bomb, explode_at[pos])
    at_origin = {o: key for key, o in origin.items()}
    heap = [(t, pos) for pos, t in explode_at.items()]
    heapq.heapify(heap)
    done: set[Pos] = set()
    grid = state.grid                       # cloned lazily once a soft wall is destroyed
    destroyed: list[tuple[int, Pos]] = []   # (step, cell) of soft walls blown up so far
    while heap:
        t, pos = heapq.heappop(heap)
        if pos in done:
            continue
        done.add(pos)
        # Walls destroyed by *earlier* explosions no longer stop this blast.
        earlier = [cell for step, cell in destroyed if step < t]
        if earlier:
            if grid is state.grid:
                grid = state.grid.clone()
            for cell in earlier:
                grid.set(cell, Tile.EMPTY)
            destroyed = [(step, cell) for step, cell in destroyed if step >= t]
        # Bombs that already exploded earlier no longer stop this blast.
        present = {origin.get(p, p) for p in state.bombs if explode_at.get(p, INFINITY) >= t}
        cells = blast_cells(grid, origin[pos], ranges[pos], present)
        for cell in cells:
            if grid.get(cell) == Tile.SOFT_WALL:
                destroyed.append((t, cell))
            other = at_origin.get(cell)
            if sense.chains and other is not None and other not in done and t < explode_at[other]:
                explode_at[other] = t
                heapq.heappush(heap, (t, other))
        window = sense.late_react if late and pos in late else sense.react
        if t <= window:                     # beyond the reaction window it is not noticed yet
            for cell in cells:
                danger.mark(cell, t, t + config.FLAME_TICKS - 1)
    return danger


# --------------------------------------------------------------------------- enemy timing
def first_move_step(enemy: Enemy) -> int:
    """The step in which the enemy's next move will actually happen."""
    return max(enemy.move_cooldown, 1)


def arrival_step(enemy: Enemy, path_index: int) -> int:
    """Step after which the enemy stands on the `path_index`-th cell of a path (0 = now)."""
    if path_index == 0:
        return 0
    return first_move_step(enemy) + (path_index - 1) * enemy.move_ticks


def occupancy(enemy: Enemy, path_index: int) -> tuple[int, int]:
    """Steps [first, last] during which the enemy would stand on the `path_index`-th path cell."""
    first = arrival_step(enemy, path_index)
    last = arrival_step(enemy, path_index + 1) - 1
    return first, max(first, last)


def is_cell_deadly_for(enemy: Enemy, danger: DangerMap, pos: Pos, path_index: int) -> bool:
    first, last = occupancy(enemy, path_index)
    return danger.is_deadly(pos, first, last)

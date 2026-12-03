"""Heuristics, danger-aware step costs and the evaluation function for adversarial search."""

from __future__ import annotations

from collections import deque
from typing import TYPE_CHECKING

import config
from game.grid import DIRECTIONS, Pos
from game.tiles import Tile

if TYPE_CHECKING:
    from ai.danger import DangerMap
    from game.entities import Enemy
    from game.state import GameState


def manhattan(a: Pos, b: Pos) -> int:
    """|dx| + |dy|: admissible for 4-connected movement with step cost >= 1."""
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def danger_aware_cost(enemy: Enemy, danger: DangerMap):
    """Step cost for A*: 1 per move, plus a large penalty if the cell burns while we stand on it."""
    from ai.danger import is_cell_deadly_for

    def cost(pos: Pos, steps: int) -> float:
        penalty = config.DANGER_PENALTY if is_cell_deadly_for(enemy, danger, pos, steps) else 0
        return 1.0 + penalty

    return cost


# --------------------------------------------------------------------------- evaluation
class EvalCache:
    """Per-decision cache of BFS results, keyed by everything that changes walkability."""

    def __init__(self) -> None:
        self.distances: dict[tuple, dict[Pos, int]] = {}
        self.reach: dict[tuple, int] = {}
        self.hits = 0
        self.misses = 0


def _layout_key(state: GameState) -> tuple:
    return (state.grid.version, tuple(sorted(state.bombs)))


def _flood(state: GameState, start: Pos, blocked: Pos | None, max_depth: int | None) -> dict[Pos, int]:
    """BFS over passable cells (empty tile, no bomb), optionally treating `blocked` as a wall."""
    dist = {start: 0}
    frontier = deque([start])
    tiles, bombs = state.grid.tiles, state.bombs
    width, height = state.grid.width, state.grid.height
    empty = Tile.EMPTY
    while frontier:
        node = frontier.popleft()
        d = dist[node]
        if max_depth is not None and d >= max_depth:
            continue
        x, y = node
        for dx, dy in DIRECTIONS:
            nx, ny = x + dx, y + dy
            nxt = (nx, ny)
            # hot loop: tile lookup inlined instead of grid.is_walkable()
            if (nxt in dist or nxt == blocked or nxt in bombs or not (0 <= nx < width and 0 <= ny < height)
                    or tiles[ny][nx] != empty):
                continue
            dist[nxt] = d + 1
            frontier.append(nxt)
    return dist


def bfs_distance(state: GameState, source: Pos, target: Pos, cache: EvalCache) -> int | None:
    """Moves from `source` to `target` via BFS (cached per source + layout)."""
    key = (source, _layout_key(state))
    dist = cache.distances.get(key)
    if dist is None:
        cache.misses += 1
        dist = _flood(state, source, None, None)
        cache.distances[key] = dist
    else:
        cache.hits += 1
    return dist.get(target)


def player_reach(state: GameState, player_pos: Pos, enemy_pos: Pos, cache: EvalCache) -> int:
    """How many cells the player can reach within EVAL_TRAP_DEPTH moves if the enemy blocks its cell."""
    key = (player_pos, enemy_pos, _layout_key(state))
    reach = cache.reach.get(key)
    if reach is None:
        reach = len(_flood(state, player_pos, enemy_pos, config.EVAL_TRAP_DEPTH))
        cache.reach[key] = reach
    return reach


def evaluate(state: GameState, enemy_id: int, root_lives: int, root_tick: int,
             danger: DangerMap, cache: EvalCache, target: Pos | None = None,
             keep_distance: int | None = None, trap_weight: float = config.EVAL_TRAP_WEIGHT) -> float:
    """Score a simulated state from the enemy's point of view (higher = better for the enemy).

    = -(BFS distance to the goal) - danger penalty + trap bonus (fewer cells for the player),
    with large terminal scores for catching the player or dying. The goal is the player, or
    `target` (e.g. an intercept cell ahead of the player). With `keep_distance` the enemy is
    rewarded for staying that far away instead of closing in (ambush).
    """
    elapsed = state.tick - root_tick
    player = state.player
    if player.lives < root_lives or not player.alive:
        return config.EVAL_CATCH_SCORE - elapsed          # sooner catches are better
    enemy = state.enemies[enemy_id]
    if not enemy.alive:
        return config.EVAL_DEATH_SCORE

    goal = target if target is not None else player.pos
    dist = bfs_distance(state, goal, enemy.pos, cache)
    if dist is None:
        dist = manhattan(goal, enemy.pos) + config.EVAL_UNREACHABLE_PENALTY
    if keep_distance is not None:
        dist = abs(dist - keep_distance)
    score = -config.EVAL_DISTANCE_WEIGHT * dist

    burn = danger.ticks_until(enemy.pos)
    if burn is not None and burn - elapsed <= config.DANGER_ESCAPE_HORIZON \
            and danger.end[enemy.pos] >= elapsed:
        score -= config.EVAL_DANGER_PENALTY

    score -= trap_weight * player_reach(state, player.pos, enemy.pos, cache)
    return score

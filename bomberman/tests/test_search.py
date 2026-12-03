"""BFS, A* and Greedy Best-First, plus the path-following brains."""

from __future__ import annotations

import random

import pytest

from ai.base import passable_neighbors
from ai.brains import AStarBrain, GreedyBrain
from ai.controller import EnemyController
from ai.danger import compute_danger_map
from ai.heuristics import manhattan
from ai.search import SearchResult, a_star, bfs, bfs_distances, greedy_best_first
from game.grid import Grid, Pos
from game.state import Actions, GameState
from game.tiles import Tile

U_SHAPED = [
    "#############",
    "#...........#",
    "#.#########.#",
    "#.......G.#.#",
    "#.........#.#",
    "#.#########.#",
    "#.S.........#",
    "#############",
]


def find(rows: list[str], char: str) -> Pos:
    return next((x, y) for y, row in enumerate(rows) for x, c in enumerate(row) if c == char)


def grid_neighbors(grid: Grid):
    return lambda pos, steps: grid.neighbors(pos)


def random_maze(seed: int, width: int = 15, height: int = 13, density: float = 0.3) -> Grid:
    rng = random.Random(seed)
    grid = Grid.classic(width, height)
    for cell in grid.cells():
        if grid.get(cell) == Tile.EMPTY and rng.random() < density:
            grid.set(cell, Tile.SOFT_WALL)
    return grid


def assert_valid_path(grid: Grid, result: SearchResult, start: Pos, goal: Pos) -> None:
    assert result.path[0] == start and result.path[-1] == goal
    for a, b in zip(result.path, result.path[1:]):
        assert manhattan(a, b) == 1
        assert grid.is_walkable(b)


def maze_pairs(n: int):
    """(grid, start, goal) triples where goal is reachable from start."""
    produced = 0
    seed = 0
    while produced < n:
        seed += 1
        grid = random_maze(seed)
        rng = random.Random(seed * 7)
        free = [c for c in grid.cells() if grid.is_walkable(c)]
        start = rng.choice(free)
        reachable = bfs_distances(start, grid.neighbors)
        goals = [c for c in reachable if reachable[c] >= 3]
        if not goals:
            continue
        produced += 1
        yield grid, start, rng.choice(goals)


MAZES = list(maze_pairs(60))


# --------------------------------------------------------------------------- algorithms
@pytest.mark.parametrize("grid,start,goal", MAZES)
def test_bfs_and_astar_agree_on_length_and_astar_expands_less(grid: Grid, start: Pos, goal: Pos) -> None:
    b = bfs(start, lambda p, _: p == goal, grid_neighbors(grid))
    a = a_star(start, goal, grid_neighbors(grid))
    assert b.found and a.found
    assert a.length == b.length
    assert a.nodes_expanded <= b.nodes_expanded
    assert_valid_path(grid, a, start, goal)
    assert_valid_path(grid, b, start, goal)


@pytest.mark.parametrize("grid,start,goal", MAZES)
def test_greedy_returns_valid_path_never_shorter_than_optimal(grid: Grid, start: Pos, goal: Pos) -> None:
    g = greedy_best_first(start, goal, grid_neighbors(grid))
    a = a_star(start, goal, grid_neighbors(grid))
    assert g.found
    assert_valid_path(grid, g, start, goal)
    assert g.length >= a.length


def test_greedy_is_fooled_by_u_shaped_wall() -> None:
    grid = Grid.from_strings(U_SHAPED)
    start, goal = find(U_SHAPED, "S"), find(U_SHAPED, "G")
    g = greedy_best_first(start, goal, grid_neighbors(grid))
    a = a_star(start, goal, grid_neighbors(grid))
    assert_valid_path(grid, g, start, goal)
    assert a.length == 11
    assert g.length > a.length


def test_bfs_distances_matches_bfs() -> None:
    grid, start, goal = MAZES[0]
    dist = bfs_distances(start, grid.neighbors)
    assert dist[goal] == bfs(start, lambda p, _: p == goal, grid_neighbors(grid)).length
    assert dist[start] == 0


def test_unreachable_goal_returns_path_to_closest_cell() -> None:
    grid = Grid.from_strings([
        "#######",
        "#...#.#",
        "#######",
    ])
    for search in (a_star, greedy_best_first):
        result = search((1, 1), (5, 1), grid_neighbors(grid))
        assert not result.found
        assert result.path[-1] == (3, 1)


def test_astar_cost_function_avoids_expensive_cells() -> None:
    grid = Grid.from_strings([
        "#####",
        "#...#",
        "#.#.#",
        "#...#",
        "#####",
    ])
    expensive = {(2, 1)}
    cost = lambda pos, steps: 100.0 if pos in expensive else 1.0  # noqa: E731
    result = a_star((1, 1), (3, 1), grid_neighbors(grid), cost_fn=cost)
    assert result.path == [(1, 1), (1, 2), (1, 3), (2, 3), (3, 3), (3, 2), (3, 1)]


def test_max_nodes_caps_the_search() -> None:
    grid, start, goal = MAZES[1]
    result = bfs(start, lambda p, _: False, grid_neighbors(grid), max_nodes=5)
    assert result.nodes_expanded == 5 and not result.found


# --------------------------------------------------------------------------- brains
OPEN_ROOM = [
    "###########",
    "#.........#",
    "#.#.#.#.#.#",
    "#.........#",
    "###########",
]


@pytest.mark.parametrize("kind", ["sprinter", "hunter"])
def test_path_brains_catch_an_idle_player(kind: str) -> None:
    state = GameState(Grid.from_strings(OPEN_ROOM), (1, 1), [(9, 3)], [kind])
    controller = EnemyController(state)
    for _ in range(60):
        state.step(Actions(enemy_moves=controller.actions(state)))
        if state.player.lives < 3:
            break
    assert state.player.lives == 2


def test_hunter_records_stats_and_path() -> None:
    state = GameState(Grid.from_strings(OPEN_ROOM), (1, 1), [(9, 3)], ["hunter"])
    brain = AStarBrain()
    brain.decide(state, state.enemies[0])
    assert brain.last.path_length == 10
    assert brain.last.nodes_expanded > 0
    assert brain.last.time_ms >= 0
    assert brain.last_path[0] == (9, 3) and brain.last_path[-1] == (1, 1)
    assert brain.last_explored


def test_hunter_detours_around_cell_that_burns_on_arrival() -> None:
    state = GameState(Grid.from_strings([
        "#######",
        "#.....#",
        "#.###.#",
        "#.....#",
        "#######",
    ]), (1, 1), [(5, 1)], ["hunter"])
    # A bomb at (3,1) with range 1 burns (2..4, 1) while the hunter would walk through.
    state.add_bomb((3, 1), blast_range=1, timer=4)
    brain = AStarBrain()
    action = brain.decide(state, state.enemies[0])
    assert brain.last_path[1] == (5, 2)            # goes around through the bottom corridor
    assert action.apply((5, 1)) == (5, 2)


def test_greedy_brain_does_not_step_into_burning_cell() -> None:
    state = GameState(Grid.from_strings([
        "#######",
        "#.....#",
        "#######",
    ]), (1, 1), [(5, 1)], ["sprinter"])
    state.add_bomb((3, 1), blast_range=1, timer=2)   # (2..4, 1) burn from step 2
    brain = GreedyBrain()
    action = brain.decide(state, state.enemies[0])
    danger = compute_danger_map(state)
    target = action.apply((5, 1))
    assert not danger.is_deadly(target, 1, 3)


def test_replan_every_n_reduces_searches() -> None:
    def total_nodes(replan_every: int) -> int:
        state = GameState(Grid.from_strings(OPEN_ROOM), (1, 1), [(9, 3)], ["hunter"])
        brain = AStarBrain(replan_every=replan_every)
        for _ in range(12):
            enemy = state.enemies[0]
            moves = {0: brain.decide(state, enemy)} if enemy.move_cooldown <= 1 else {}
            state.step(Actions(enemy_moves=moves))
        return brain.totals.nodes_expanded

    assert total_nodes(4) < total_nodes(1)


def test_passable_neighbors_excludes_bombs() -> None:
    state = GameState(Grid.from_strings(OPEN_ROOM), (1, 1))
    state.add_bomb((2, 1), blast_range=1)
    assert list(passable_neighbors(state)((1, 1), 0)) == [(1, 2)]

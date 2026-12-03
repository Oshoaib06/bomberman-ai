"""Grid layout and procedural level generation."""

from __future__ import annotations

from collections import deque

import pytest

import config
from game.grid import Grid, Pos
from game.level_gen import generate_level, spawn_l_shape
from game.state import GameState
from game.tiles import Tile

SEEDS = range(50)


def reachable_ignoring_soft_walls(grid: Grid, start: Pos) -> set[Pos]:
    """Cells reachable from `start` if soft walls are bombed away (hard walls block)."""
    seen = {start}
    queue = deque([start])
    while queue:
        x, y = queue.popleft()
        for nxt in ((x, y - 1), (x, y + 1), (x - 1, y), (x + 1, y)):
            if grid.in_bounds(nxt) and grid.get(nxt) != Tile.HARD_WALL and nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    return seen


def test_classic_layout_border_and_pillars() -> None:
    grid = Grid.classic(config.GRID_WIDTH, config.GRID_HEIGHT)
    for x, y in grid.cells():
        border = x in (0, grid.width - 1) or y in (0, grid.height - 1)
        pillar = x % 2 == 0 and y % 2 == 0
        expected = Tile.HARD_WALL if border or pillar else Tile.EMPTY
        assert grid.get((x, y)) == expected, (x, y)


def test_from_strings_and_neighbors() -> None:
    grid = Grid.from_strings([
        "#####",
        "#..*#",
        "#.#.#",
        "#####",
    ])
    assert grid.get((3, 1)) == Tile.SOFT_WALL
    assert grid.neighbors((1, 1)) == [(1, 2), (2, 1)]   # UP, DOWN, LEFT, RIGHT order
    assert grid.neighbors((2, 1)) == [(1, 1)]           # soft wall on the right blocks
    assert not grid.is_walkable((10, 10))
    assert grid.to_strings()[1] == "#..*#"


@pytest.mark.parametrize("seed", [0, 1, 42, 12345])
def test_level_generation_is_reproducible(seed: int) -> None:
    a = generate_level(seed, num_enemies=3)
    b = generate_level(seed, num_enemies=3)
    assert a.grid == b.grid
    assert a.hidden_powerups == b.hidden_powerups
    assert a.enemy_spawns == b.enemy_spawns


def test_different_seeds_give_different_levels() -> None:
    assert generate_level(1).grid != generate_level(2).grid


@pytest.mark.parametrize("seed", SEEDS)
def test_spawn_l_shapes_are_clear(seed: int) -> None:
    level = generate_level(seed, num_enemies=len(config.ENEMY_SPAWN_CANDIDATES))
    for spawn in [level.player_spawn, *level.enemy_spawns]:
        cells = spawn_l_shape(spawn, level.grid.width, level.grid.height)
        assert len(cells) == 3
        for cell in cells:
            assert level.grid.get(cell) == Tile.EMPTY, (seed, spawn, cell)


@pytest.mark.parametrize("seed", SEEDS)
def test_all_spawns_reachable_from_player(seed: int) -> None:
    level = generate_level(seed, num_enemies=len(config.ENEMY_SPAWN_CANDIDATES))
    reachable = reachable_ignoring_soft_walls(level.grid, level.player_spawn)
    for spawn in level.enemy_spawns:
        assert spawn in reachable


@pytest.mark.parametrize("seed", SEEDS)
def test_player_can_leave_spawn(seed: int) -> None:
    level = generate_level(seed)
    assert len(level.grid.neighbors(level.player_spawn)) >= 2


def test_soft_wall_density_is_roughly_configured_value() -> None:
    ratios = []
    for seed in SEEDS:
        level = generate_level(seed, num_enemies=3)
        free = level.grid.count(Tile.EMPTY) + level.grid.count(Tile.SOFT_WALL) - 3 * 4
        ratios.append(level.grid.count(Tile.SOFT_WALL) / free)
    mean = sum(ratios) / len(ratios)
    assert abs(mean - config.SOFT_WALL_DENSITY) < 0.05


def test_hidden_powerups_only_under_soft_walls() -> None:
    level = generate_level(7, num_enemies=3)
    assert level.hidden_powerups, "expected at least one hidden power-up"
    for pos in level.hidden_powerups:
        assert level.grid.get(pos) == Tile.SOFT_WALL


def test_too_many_enemies_rejected() -> None:
    with pytest.raises(ValueError):
        generate_level(1, num_enemies=len(config.ENEMY_SPAWN_CANDIDATES) + 1)


def test_new_level_places_player_and_enemies() -> None:
    state = GameState.new_level(3, ["sprinter", "hunter"])
    assert state.player.pos == config.PLAYER_SPAWN
    assert [e.pos for e in state.enemies] == config.ENEMY_SPAWN_CANDIDATES[:2]
    assert [e.kind for e in state.enemies] == ["sprinter", "hunter"]

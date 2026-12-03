"""Seeded procedural level generation.

Layout: classic border + pillars, then soft walls placed with probability
SOFT_WALL_DENSITY on every free cell except a 3-cell L-shape around each spawn.
Power-ups are decided at generation time and hidden under soft walls, so the
game's step function never needs randomness (keeps the forward model deterministic).
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

import config
from game.entities import PowerUpType
from game.grid import Grid, Pos
from game.tiles import Tile


@dataclass
class Level:
    grid: Grid
    player_spawn: Pos
    enemy_spawns: list[Pos]
    hidden_powerups: dict[Pos, PowerUpType] = field(default_factory=dict)
    seed: int | None = None


def spawn_l_shape(spawn: Pos, width: int, height: int) -> list[Pos]:
    """The spawn cell plus one horizontal and one vertical neighbour pointing toward the centre."""
    x, y = spawn
    dx = -1 if x > width // 2 else 1
    dy = -1 if y > height // 2 else 1
    return [spawn, (x + dx, y), (x, y + dy)]


def generate_level(
    seed: int,
    num_enemies: int = 0,
    width: int = config.GRID_WIDTH,
    height: int = config.GRID_HEIGHT,
    soft_wall_density: float = config.SOFT_WALL_DENSITY,
) -> Level:
    """Generate a reproducible level for `seed` with `num_enemies` enemy spawn points."""
    if num_enemies > len(config.ENEMY_SPAWN_CANDIDATES):
        raise ValueError(
            f"at most {len(config.ENEMY_SPAWN_CANDIDATES)} enemies supported, got {num_enemies}"
        )
    rng = random.Random(seed)
    grid = Grid.classic(width, height)
    player_spawn = config.PLAYER_SPAWN
    enemy_spawns = list(config.ENEMY_SPAWN_CANDIDATES[:num_enemies])

    protected: set[Pos] = set()
    for spawn in [player_spawn, *enemy_spawns]:
        for cell in spawn_l_shape(spawn, width, height):
            if grid.get(cell) != Tile.EMPTY:
                raise ValueError(f"spawn L-shape cell {cell} is not free")
            protected.add(cell)

    # Abilities the player already starts with are not hidden under walls (they would be wasted).
    owned = {"kick": config.PLAYER_START_KICK}
    drops = {name: w for name, w in config.POWERUP_WEIGHTS.items() if not owned.get(name, False)}
    kinds = [PowerUpType(name) for name in drops]
    weights = list(drops.values())
    hidden: dict[Pos, PowerUpType] = {}
    for cell in grid.cells():
        if grid.get(cell) != Tile.EMPTY or cell in protected:
            continue
        if rng.random() < soft_wall_density:
            grid.set(cell, Tile.SOFT_WALL)
            if rng.random() < config.POWERUP_DROP_CHANCE:
                hidden[cell] = rng.choices(kinds, weights)[0]

    return Level(grid, player_spawn, enemy_spawns, hidden, seed)

"""Tile textures and the cached static board layer.

Floor and walls only change when a soft wall is destroyed, so the whole board is drawn
once into a Surface and re-used every frame (one blit instead of ~200 tiles x several
draw calls). It is rebuilt only when `grid.version` changes.
"""

from __future__ import annotations

import random

import pygame

import config
from game.grid import Grid
from game.tiles import Tile


def _shade(color: tuple[int, int, int], amount: int) -> tuple[int, int, int]:
    return tuple(max(0, min(255, c + amount)) for c in color)  # type: ignore[return-value]


class TileSet:
    """Pre-rendered tile textures at a given tile size."""

    def __init__(self, tile: int) -> None:
        self.tile = tile
        rng = random.Random(config.BOARD_TEXTURE_SEED)
        self.floors = [self._floor(rng, base) for base in (config.COLOR_FLOOR, config.COLOR_FLOOR_ALT)
                       for _ in range(config.FLOOR_VARIANTS)]
        self.hard = self._hard_wall()
        self.soft = self._soft_wall()
        self.shadow = self._shadow()

    def _floor(self, rng: random.Random, base: tuple[int, int, int]) -> pygame.Surface:
        t = self.tile
        surf = pygame.Surface((t, t))
        surf.fill(base)
        # subtle speckles and grass blades
        for _ in range(config.FLOOR_SPECKLES):
            x, y = rng.randrange(2, t - 2), rng.randrange(2, t - 2)
            color = _shade(base, rng.choice((-14, -9, 8, 12)))
            if rng.random() < 0.5:
                pygame.draw.rect(surf, color, (x, y, 2, 2))
            else:
                pygame.draw.line(surf, color, (x, y), (x + rng.choice((-1, 1)), y - 3), 1)
        pygame.draw.rect(surf, _shade(base, -6), surf.get_rect(), 1)
        return surf

    def _hard_wall(self) -> pygame.Surface:
        t = self.tile
        front = int(t * config.WALL_FRONT_FRACTION)
        surf = pygame.Surface((t, t), pygame.SRCALPHA)
        top = pygame.Rect(0, 0, t, t - front)
        pygame.draw.rect(surf, config.COLOR_HARD_FRONT, (0, 0, t, t), border_radius=6)
        pygame.draw.rect(surf, config.COLOR_HARD_TOP, top, border_radius=6)
        pygame.draw.rect(surf, config.COLOR_HARD_LIGHT, top.inflate(-8, -8), 2, border_radius=4)
        pygame.draw.line(surf, config.COLOR_HARD_LIGHT, (5, 3), (t - 6, 3), 2)
        # rivets
        for cx, cy in ((9, 9), (t - 10, 9), (9, t - front - 10), (t - 10, t - front - 10)):
            pygame.draw.circle(surf, config.COLOR_HARD_FRONT, (cx, cy), 2)
        pygame.draw.rect(surf, config.COLOR_OUTLINE, (0, 0, t, t), 2, border_radius=6)
        return surf

    def _soft_wall(self) -> pygame.Surface:
        t = self.tile
        front = int(t * config.WALL_FRONT_FRACTION)
        surf = pygame.Surface((t, t), pygame.SRCALPHA)
        pygame.draw.rect(surf, config.COLOR_SOFT_FRONT, (0, 0, t, t), border_radius=4)
        face = pygame.Rect(0, 0, t, t - front)
        pygame.draw.rect(surf, config.COLOR_SOFT_TOP, face, border_radius=4)
        rows = 3
        row_h = face.height / rows
        for r in range(rows):
            y0 = int(r * row_h)
            y1 = int((r + 1) * row_h)
            offset = 0 if r % 2 == 0 else t // 4
            x = offset - t // 2
            while x < t:
                brick = pygame.Rect(x + 2, y0 + 2, t // 2 - 3, y1 - y0 - 3).clip(face.inflate(-2, -2))
                if brick.width > 2:
                    pygame.draw.rect(surf, config.COLOR_SOFT_BRICK, brick, border_radius=2)
                    pygame.draw.line(surf, _shade(config.COLOR_SOFT_BRICK, 28),
                                     brick.topleft, (brick.right - 1, brick.top), 1)
                x += t // 2
        pygame.draw.rect(surf, config.COLOR_OUTLINE, (0, 0, t, t), 2, border_radius=4)
        return surf

    def _shadow(self) -> pygame.Surface:
        """Soft shadow a wall casts onto the floor cell below it."""
        t = self.tile
        h = int(t * config.WALL_SHADOW_FRACTION)
        surf = pygame.Surface((t, h), pygame.SRCALPHA)
        for y in range(h):
            alpha = int(config.WALL_SHADOW_ALPHA * (1 - y / h))
            pygame.draw.line(surf, (0, 0, 0, alpha), (0, y), (t, y))
        return surf


def build_board(grid: Grid, tiles: TileSet) -> pygame.Surface:
    """Draw every tile of `grid` into one Surface."""
    t = tiles.tile
    surf = pygame.Surface((grid.width * t, grid.height * t))
    surf.fill(config.COLOR_OUTLINE)
    for x, y in grid.cells():
        tile = grid.get((x, y))
        if tile == Tile.EMPTY:
            parity = (x + y) % 2
            variant = (x * 7 + y * 13) % config.FLOOR_VARIANTS
            surf.blit(tiles.floors[parity * config.FLOOR_VARIANTS + variant], (x * t, y * t))
            if y > 0 and grid.get((x, y - 1)) != Tile.EMPTY:
                surf.blit(tiles.shadow, (x * t, y * t))
    for x, y in grid.cells():
        tile = grid.get((x, y))
        if tile == Tile.HARD_WALL:
            surf.blit(tiles.hard, (x * t, y * t))
        elif tile == Tile.SOFT_WALL:
            surf.blit(tiles.soft, (x * t, y * t))
    return surf

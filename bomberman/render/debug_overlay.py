"""Debug overlay (F1): danger map with countdown, each enemy's explored nodes and planned path."""

from __future__ import annotations

import pygame

import config
from ai.controller import EnemyController
from ai.danger import DangerMap
from game.state import GameState
from render.ui import TextCache

_layer_cache: dict[tuple[int, int], pygame.Surface] = {}


def _layer(size: tuple[int, int]) -> pygame.Surface:
    """One reusable transparent layer instead of allocating a new one every frame."""
    surf = _layer_cache.get(size)
    if surf is None:
        surf = pygame.Surface(size, pygame.SRCALPHA)
        _layer_cache[size] = surf
    surf.fill((0, 0, 0, 0))
    return surf


def draw_overlay(screen: pygame.Surface, state: GameState, controller: EnemyController | None,
                 font: pygame.font.Font, text: TextCache, danger: DangerMap) -> None:
    tile = config.TILE_SIZE
    layer = _layer(screen.get_size())

    # Danger map: red tint + ticks until the flame arrives.
    labels = []
    for pos, ticks in danger.start.items():
        rect = pygame.Rect(pos[0] * tile + 1, pos[1] * tile + 1, tile - 2, tile - 2)
        pygame.draw.rect(layer, (*config.COLOR_DANGER, config.DANGER_ALPHA), rect, border_radius=6)
        labels.append((str(ticks), rect))

    if controller is not None:
        for enemy in state.living_enemies():
            brain = controller.brains.get(enemy.id)
            if brain is None:
                continue
            color = config.ENEMY_COLORS.get(enemy.kind, config.ENEMY_DEFAULT_COLOR)
            for pos in brain.last_explored:                   # explored nodes, faded
                rect = pygame.Rect(pos[0] * tile + 8, pos[1] * tile + 8, tile - 16, tile - 16)
                pygame.draw.rect(layer, (*color, config.EXPLORED_ALPHA), rect, border_radius=5)
            target = brain.last_target
            if target is not None and target != state.player.pos:   # e.g. Strategist intercept cell
                c = (target[0] * tile + tile // 2, target[1] * tile + tile // 2)
                for r in (tile // 3, tile // 6):
                    pygame.draw.circle(layer, (*color, 255), c, r, 3)
                pygame.draw.line(layer, (*color, 255), (c[0] - tile // 2, c[1]), (c[0] + tile // 2, c[1]), 2)
                pygame.draw.line(layer, (*color, 255), (c[0], c[1] - tile // 2), (c[0], c[1] + tile // 2), 2)
            if len(brain.last_path) >= 2:                     # planned path
                points = [(x * tile + tile // 2, y * tile + tile // 2) for x, y in brain.last_path]
                pygame.draw.lines(layer, (*config.COLOR_OUTLINE, 200), False, points, config.PATH_WIDTH + 4)
                pygame.draw.lines(layer, (*color, 255), False, points, config.PATH_WIDTH)
                for p in points[1:-1]:
                    pygame.draw.circle(layer, (*color, 255), p, config.PATH_WIDTH)
                pygame.draw.circle(layer, (*config.COLOR_OUTLINE, 220), points[-1], config.PATH_WIDTH + 5)
                pygame.draw.circle(layer, (*color, 255), points[-1], config.PATH_WIDTH + 3)

    screen.blit(layer, (0, 0))
    for label, rect in labels:
        surf = text.get(font, label, config.COLOR_TEXT)
        screen.blit(surf, (rect.x + 4, rect.y + 2))

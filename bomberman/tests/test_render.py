"""Rendering smoke tests (headless SDL): sprites, caches, effects, every screen draws."""

from __future__ import annotations

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402
import pytest  # noqa: E402

import config  # noqa: E402
from ai.controller import EnemyController  # noqa: E402
from game.entities import PowerUp, PowerUpType  # noqa: E402
from game.grid import Grid  # noqa: E402
from game.state import GameState, GameStatus  # noqa: E402
from game.tiles import Tile  # noqa: E402
from render import sprites  # noqa: E402
from render.effects import Motion, Snapshot, diff  # noqa: E402
from render.menu import Menu  # noqa: E402
from render.renderer import Renderer  # noqa: E402
from render.ui import TextCache  # noqa: E402


@pytest.fixture(scope="module")
def renderer() -> Renderer:
    pygame.init()
    screen = pygame.display.set_mode(Renderer.window_size())
    return Renderer(screen)


# --------------------------------------------------------------------------- sprites
def all_grids() -> list[list[str]]:
    grids = [g for frames in sprites.player_frames().values() for g in frames]
    for kind in [*config.ENEMY_COLORS, "random"]:
        grids.extend(sprites.enemy_frames(kind))
    return grids


def test_sprite_grids_are_16x16_and_use_palette() -> None:
    for grid in all_grids():
        assert len(grid) == sprites.SPRITE_PIXELS
        for row in grid:
            assert len(row) == sprites.SPRITE_PIXELS
            assert set(row) <= set(sprites.PALETTE) | {"."}


def test_sprite_bank_has_every_facing_and_kind(renderer: Renderer) -> None:
    bank = renderer.bank
    assert set(bank.player) == {"down", "up", "left", "right"}
    for kind in [*config.ENEMY_COLORS, "random"]:
        assert len(bank.enemies[kind]) == 2
        assert bank.enemy(kind, 0, True).get_size() == (config.TILE_SIZE, config.TILE_SIZE)
    assert bank.enemy("unknown-kind", 0, False) is bank.enemies["random"][0]


# --------------------------------------------------------------------------- caches & effects
def test_board_is_cached_until_a_wall_breaks(renderer: Renderer) -> None:
    state = GameState.new_level(4)
    first = renderer.board_surface(state)
    assert renderer.board_surface(state) is first
    soft = next(c for c in state.grid.cells() if state.grid.get(c) == Tile.SOFT_WALL)
    state.grid.set(soft, Tile.EMPTY)
    assert renderer.board_surface(state) is not first


def test_text_cache_reuses_surfaces(renderer: Renderer) -> None:
    cache = TextCache()
    a = cache.get(renderer.fonts.body, "hello", config.COLOR_TEXT)
    assert cache.get(renderer.fonts.body, "hello", config.COLOR_TEXT) is a


def test_motion_interpolates_and_snaps() -> None:
    m = Motion((1.0, 1.0), (1, 1))
    m.update((2, 1), now=0, duration=100)
    assert m.current(0) == (1.0, 1.0)
    x, y = m.current(50)
    assert 1.0 < x < 2.0 and y == 1.0
    assert m.current(200) == (2.0, 1.0)
    assert m.facing == "right"
    m.update((9, 9), now=300, duration=100)            # respawn: no sliding across the map
    assert m.current(300) == (9.0, 9.0)


def test_event_diff_detects_explosion_wall_and_death() -> None:
    state = GameState(Grid.from_strings([
        "#######",
        "#...*.#",
        "#######",
    ]), (5, 1), [(2, 1)], ["random"])
    state.add_bomb((1, 1), blast_range=3, timer=1)
    before = Snapshot.of(state)
    state.step()
    events, _ = diff(before, state)
    assert events.explosions == [(1, 1)]
    assert events.broken_walls == [(4, 1)]
    assert events.enemy_deaths == [0]
    assert set(events.new_flames) == set(state.flames)


# --------------------------------------------------------------------------- full frames
def busy_state() -> GameState:
    state = GameState.new_level(2, ["sprinter", "hunter", "strategist", "minimax"])
    state.player.invuln_ticks = 10**6
    state.add_bomb((1, 1), 2, timer=3)
    state.powerups[(2, 1)] = PowerUp((2, 1), PowerUpType.RANGE)
    return state


@pytest.mark.parametrize("debug,paused,help_on", [(False, False, False), (True, False, False),
                                                   (False, True, True)])
def test_frames_draw_through_an_explosion(renderer: Renderer, debug: bool, paused: bool, help_on: bool) -> None:
    state = busy_state()
    controller = EnemyController(state)
    now = 0.0
    for _ in range(12):
        from game.state import Actions
        state.step(Actions(enemy_moves=controller.actions(state)))
        for alpha in (0.0, 0.5):
            now += 50
            renderer.draw(state, paused, controller, debug, 0, help_on, 2, tick_alpha=alpha, now=now, fps=60)
    assert renderer.screen.get_size() == Renderer.window_size()


@pytest.mark.parametrize("status", [GameStatus.WON, GameStatus.LOST])
def test_end_banners_draw(renderer: Renderer, status: GameStatus) -> None:
    state = busy_state()
    state.status = status
    renderer.draw(state, now=1000)


def test_menu_draws_both_screens(renderer: Renderer) -> None:
    menu = Menu(seed=5)
    menu.draw(renderer.screen, renderer, now=0)
    menu.picking = True
    menu.draw(renderer.screen, renderer, now=100)

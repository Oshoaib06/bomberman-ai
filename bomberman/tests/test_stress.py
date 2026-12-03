"""Randomised stress tests: invariants over many ticks, deterministic replay, UI key mashing."""

from __future__ import annotations

import os
import random

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402
import pytest  # noqa: E402

import config  # noqa: E402
from ai.controller import EnemyController  # noqa: E402
from game.entities import MOVE_ACTIONS, Action  # noqa: E402
from game.state import Actions, GameState, GameStatus  # noqa: E402
from game.tiles import Tile  # noqa: E402

KINDS = ["sprinter", "hunter", "strategist", "minimax", "random"]


def assert_invariants(state: GameState) -> None:
    g, p = state.grid, state.player
    if p.alive:
        assert g.get(p.pos) == Tile.EMPTY
    for e in state.enemies:
        if e.alive:
            assert g.get(e.pos) == Tile.EMPTY
    uids = [b.uid for b in state.bombs.values()]
    assert len(uids) == len(set(uids))
    for pos, b in state.bombs.items():
        assert b.pos == pos and g.get(pos) == Tile.EMPTY and 0 < b.timer <= config.BOMB_FUSE_TICKS
    assert state.player_bomb_count() <= p.max_bombs
    for pos, f in state.flames.items():
        assert g.get(pos) != Tile.HARD_WALL and 0 < f.timer <= config.FLAME_TICKS
    for pos in state.powerups:
        assert g.get(pos) == Tile.EMPTY
    for pos in state.hidden_powerups:
        assert g.get(pos) == Tile.SOFT_WALL
    assert (p.lives <= 0) == (not p.alive)
    if state.status is GameStatus.WON:
        assert not any(e.alive for e in state.enemies)


@pytest.mark.parametrize("seed", range(8))
def test_random_games_keep_invariants_and_replay_exactly(seed: int) -> None:
    rng = random.Random(seed)
    kinds = [rng.choice(KINDS) for _ in range(rng.randint(1, 5))]
    state = GameState.new_level(seed, kinds, soft_wall_density=rng.choice([0.0, 0.3, 0.6]))
    state.player.invuln_ticks = rng.choice([0, 10**6])
    state.player.max_bombs, state.player.bomb_range = rng.randint(1, 4), rng.randint(1, 5)
    start = state.clone()
    controller = EnemyController(state)
    log = []
    for _ in range(200):
        actions = Actions(player_move=rng.choice(MOVE_ACTIONS + (Action.STAY,)),
                          place_bomb=rng.random() < 0.15, kick=rng.random() < 0.15)
        actions.enemy_moves = controller.actions(state)
        log.append(Actions(actions.player_move, actions.place_bomb, actions.kick, dict(actions.enemy_moves)))
        state.step(actions)
        assert_invariants(state)
    for actions in log:
        start.step(actions)
    assert start.signature() == state.signature()


def test_ui_key_mashing_never_crashes(tmp_path) -> None:
    from main import GameApp

    keys = [pygame.K_UP, pygame.K_DOWN, pygame.K_LEFT, pygame.K_RIGHT, pygame.K_SPACE, pygame.K_e,
            pygame.K_RETURN, pygame.K_ESCAPE, pygame.K_p, pygame.K_h, pygame.K_o, pygame.K_r, pygame.K_n,
            pygame.K_m, pygame.K_F1, pygame.K_F2, pygame.K_F3, pygame.K_F4, pygame.K_TAB, pygame.K_PERIOD]
    rng = random.Random(1)
    app = GameApp(None, 1, None, False)
    now = 0.0
    for _ in range(400):
        k = rng.choice(keys)
        if not app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=k, mod=0, unicode="")):
            app = GameApp(None, 1, None, False)
            continue
        app.handle_event(pygame.event.Event(pygame.KEYUP, key=k, mod=0, unicode=""))
        for _ in range(rng.randint(0, 2)):
            if app.state is not None and not app.frozen:
                app.game_tick()
            now += 16
            app.render_frame(now=now, tick_alpha=rng.random())

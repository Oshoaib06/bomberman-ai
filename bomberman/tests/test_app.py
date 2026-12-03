"""App-level behaviour: state flow (pause menu, help, results, levels), score, saves, caches."""

from __future__ import annotations

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402
import pytest  # noqa: E402

import config  # noqa: E402
import savefile  # noqa: E402
from game.entities import Flame, PowerUp, PowerUpType  # noqa: E402
from game.grid import Grid  # noqa: E402
from game.state import Actions, GameState, GameStatus  # noqa: E402
from game.tiles import Tile  # noqa: E402
from progress import Progress  # noqa: E402

ROOM = [
    "#########",
    "#.......#",
    "#.#.#.#.#",
    "#.......#",
    "#########",
]


def key(app, k) -> bool:
    ok = app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=k, mod=0, unicode=""))
    app.handle_event(pygame.event.Event(pygame.KEYUP, key=k, mod=0, unicode=""))
    return ok


@pytest.fixture
def app():
    from main import GameApp

    return GameApp(None, 1, None, False)


def win(app) -> None:
    for e in app.state.enemies:
        e.alive = False
    app.state.enemies[0].alive = True
    burn(app, 0)
    assert app.state.status is GameStatus.WON


def burn(app, enemy_id: int) -> None:
    """Set an enemy on fire (holding it still for the tick so it cannot step out first)."""
    enemy = app.state.enemies[enemy_id]
    enemy.move_cooldown = 5
    app.state.flames[enemy.pos] = Flame(enemy.pos, 3)
    app.game_tick()


# --------------------------------------------------------------------------- score
def test_score_for_walls_powerups_enemies_and_victory_bonus() -> None:
    state = GameState(Grid.from_strings([
        "#########",
        "#..*....#",
        "#########",
    ]), (1, 1), [(6, 1)], ["hunter"])
    state.player.invuln_ticks = 10**6
    state.add_bomb((2, 1), 1, timer=1)
    state.step()
    assert state.score == config.SCORE_SOFT_WALL
    state.powerups[(1, 1)] = PowerUp((1, 1), PowerUpType.BOMB)
    state.player.pos = (2, 1)
    state.step(Actions())
    state.player.pos = (1, 1)
    state.step()
    assert state.score == config.SCORE_SOFT_WALL + config.SCORE_POWERUP
    before = state.score
    state.flames[(6, 1)] = Flame((6, 1), 3)
    state.step()
    assert state.status is GameStatus.WON
    assert state.bonus["lives"] == state.player.lives * config.SCORE_PER_LIFE
    assert state.score == before + config.SCORE_ENEMY["hunter"] + state.bonus["time"] + state.bonus["lives"]
    assert state.clone().score == state.score


def test_flames_burn_out_after_game_over() -> None:
    state = GameState(Grid.from_strings(ROOM), (1, 1), [(5, 1)], ["random"])
    state.flames[(5, 1)] = Flame((5, 1), 4)
    state.step()
    assert state.is_over and state.flames
    tick = state.tick
    for _ in range(config.FLAME_TICKS):
        state.settle()
    assert not state.flames and state.tick == tick


# --------------------------------------------------------------------------- levels
def test_each_campaign_level_has_its_own_reproducible_layout() -> None:
    grids = [GameState.new_level(5, config.LEVELS[lvl], variant=lvl).grid for lvl in config.LEVELS]
    assert len({tuple(map(tuple, g.tiles)) for g in grids}) == len(grids)
    again = GameState.new_level(5, config.LEVELS[2], variant=2).grid
    assert again == grids[1]
    assert GameState.new_level(5, ["hunter"]).grid == GameState.new_level(5, ["hunter"], variant=0).grid


def test_campaign_loadout_grows_with_level() -> None:
    loadouts = [(GameState.new_level(1, config.LEVELS[lvl], variant=lvl).player.max_bombs,
                 GameState.new_level(1, config.LEVELS[lvl], variant=lvl).player.bomb_range) for lvl in config.LEVELS]
    assert loadouts == [config.LEVEL_LOADOUT[lvl] for lvl in config.LEVELS]
    assert loadouts == sorted(loadouts)


# --------------------------------------------------------------------------- identity / caches
def test_states_and_grids_have_unique_serials() -> None:
    a = GameState.new_level(1)
    b = a.clone()
    c = GameState.new_level(1)
    assert len({a.serial, b.serial, c.serial}) == 3
    assert len({a.grid.serial, b.grid.serial, c.grid.serial}) == 3


def test_board_cache_never_confuses_two_levels(app) -> None:
    r = app.renderer
    first = GameState.new_level(1)
    surf1 = r.board_surface(first).copy()
    second = GameState.new_level(2)
    second.grid.version = first.grid.version                 # same version number on purpose
    surf2 = r.board_surface(second)
    assert surf1.get_view("2").raw != surf2.get_view("2").raw


# --------------------------------------------------------------------------- saves
def test_best_scores_and_audio_share_the_save_file(tmp_path) -> None:
    from sound.settings import AudioSettings

    path = tmp_path / "s.json"
    AudioSettings(master=0.3).save(path)
    progress = Progress.load(path)
    assert progress.record(2, 1500, path) is True
    assert progress.record(2, 900, path) is False
    assert Progress.load(path).best(2) == 1500
    assert AudioSettings.load(path).master == 0.3            # not overwritten by the scores
    AudioSettings(master=0.6).save(path)
    assert Progress.load(path).best(2) == 1500                # and vice versa


# --------------------------------------------------------------------------- app flow
def test_escape_opens_pause_menu_instead_of_quitting(app) -> None:
    app.start(list(config.LEVELS[1]), 1, 1)
    assert key(app, pygame.K_ESCAPE)
    assert app.pause_menu.open and app.frozen
    tick = app.state.tick
    key(app, pygame.K_ESCAPE)                                 # Esc again resumes
    assert not app.pause_menu.open and not app.frozen
    assert app.state.tick == tick


def test_pause_menu_actions(app) -> None:
    app.start(list(config.LEVELS[1]), 1, 1)
    serial = app.state.serial
    key(app, pygame.K_p)
    key(app, pygame.K_DOWN)                                   # Restart level
    key(app, pygame.K_RETURN)
    assert app.state.serial != serial and not app.pause_menu.open
    key(app, pygame.K_p)
    for _ in range(4):
        key(app, pygame.K_DOWN)                               # Main menu
    key(app, pygame.K_RETURN)
    assert app.state is None
    app.start(list(config.LEVELS[1]), 1, 1)
    key(app, pygame.K_p)
    key(app, pygame.K_UP)                                     # wraps to "Quit game"
    assert key(app, pygame.K_RETURN) is False


def test_controls_from_pause_menu_returns_to_pause_menu(app) -> None:
    app.start(list(config.LEVELS[1]), 1, 1)
    key(app, pygame.K_ESCAPE)
    for _ in range(3):
        key(app, pygame.K_DOWN)                               # Controls
    key(app, pygame.K_RETURN)
    assert app.show_help and not app.pause_menu.open and app.frozen
    key(app, pygame.K_ESCAPE)
    assert not app.show_help and app.pause_menu.open


def test_help_pauses_the_game(app) -> None:
    app.start(list(config.LEVELS[1]), 1, 1)
    key(app, pygame.K_h)
    assert app.show_help and app.frozen
    key(app, pygame.K_h)
    assert not app.frozen


def test_next_level_only_after_a_win(app) -> None:
    app.start(list(config.LEVELS[1]), 1, 1)
    key(app, pygame.K_n)
    assert app.level == 1 and app.state.status is GameStatus.RUNNING   # no skipping
    win(app)
    assert app.result["new_best"] is True
    assert app.progress.best(1) == app.state.score
    key(app, pygame.K_n)
    assert app.level == 2 and app.state.status is GameStatus.RUNNING


def test_final_level_win_returns_to_menu(app) -> None:
    last = max(config.LEVELS)
    app.start(list(config.LEVELS[last]), 1, last)
    win(app)
    key(app, pygame.K_n)
    assert app.state is None


def test_result_screen_keys(app) -> None:
    app.start(list(config.LEVELS[1]), 1, 1)
    app.state.player.lives = 1
    app.state.flames[app.state.player.pos] = Flame(app.state.player.pos, 3)
    app.game_tick()
    assert app.state.status is GameStatus.LOST
    key(app, pygame.K_SPACE)                                  # ignored on the result screen
    key(app, pygame.K_r)
    assert app.state.status is GameStatus.RUNNING
    app.state.player.lives = 1
    app.state.flames[app.state.player.pos] = Flame(app.state.player.pos, 3)
    app.game_tick()
    key(app, pygame.K_ESCAPE)                                 # Esc on the result card -> menu
    assert app.state is None


def test_focus_loss_releases_keys_and_pauses(app) -> None:
    app.start(list(config.LEVELS[1]), 1, 1)
    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_d, mod=0, unicode=""))
    assert app.keyboard.held
    app.handle_event(pygame.event.Event(pygame.WINDOWFOCUSLOST))
    assert not app.keyboard.held and app.pause_menu.open


def test_selection_moves_on_when_selected_enemy_dies(app) -> None:
    app.start(list(config.LEVELS[1]), 1, 1)
    assert app.selected == 0
    burn(app, 0)
    assert not app.state.enemies[0].alive
    assert app.selected == 1


def test_menu_campaign_row_picks_a_level(app) -> None:
    key(app, pygame.K_RIGHT)
    key(app, pygame.K_RIGHT)
    key(app, pygame.K_RETURN)
    assert app.level == 3 and app.state.enemies
    assert [e.kind for e in app.state.enemies] == config.LEVELS[3]


def test_frames_render_in_every_screen(app) -> None:
    app.render_frame(now=0)                                   # menu
    app.start(list(config.LEVELS[4]), 2, 4)
    for k in (None, pygame.K_ESCAPE, pygame.K_RETURN, pygame.K_h, pygame.K_h, pygame.K_o, pygame.K_ESCAPE):
        if k:
            key(app, k)
        app.game_tick()
        app.render_frame(now=100, tick_alpha=0.5)
    win(app)
    app.render_frame(now=200)
    assert savefile.SETTINGS_PATH.name == "settings.json"

"""Bombs, explosions, power-ups, movement, deaths and the forward model."""

from __future__ import annotations

import config
from game.entities import Action, PowerUp, PowerUpType
from game.grid import Grid
from game.rules import blast_cells
from game.state import Actions, GameState, GameStatus
from game.tiles import Tile

OPEN_ROOM = [
    "#########",
    "#.......#",
    "#.......#",
    "#.......#",
    "#########",
]


def make_state(rows: list[str], player=(1, 1), enemies=()) -> GameState:
    return GameState(Grid.from_strings(rows), player, enemy_spawns=list(enemies),
                     enemy_kinds=["dummy"] * len(enemies))


def run(state: GameState, ticks: int, actions: Actions | None = None) -> None:
    for _ in range(ticks):
        state.step(actions)


# --------------------------------------------------------------------------- blast shape
def test_blast_stops_at_hard_wall() -> None:
    grid = Grid.from_strings([
        "#######",
        "#..#..#",
        "#######",
    ])
    cells = blast_cells(grid, (1, 1), blast_range=5)
    assert set(cells) == {(1, 1), (2, 1)}


def test_blast_destroys_only_first_soft_wall() -> None:
    state = make_state([
        "#########",
        "#...**..#",
        "#########",
    ], player=(7, 1))
    state.add_bomb((1, 1), blast_range=6, timer=1)
    state.step()
    assert state.grid.get((4, 1)) == Tile.EMPTY       # first soft wall destroyed
    assert state.grid.get((5, 1)) == Tile.SOFT_WALL   # second one survives
    assert set(state.flames) == {(1, 1), (2, 1), (3, 1), (4, 1)}


def test_blast_respects_range() -> None:
    grid = Grid.from_strings(OPEN_ROOM)
    cells = set(blast_cells(grid, (4, 2), blast_range=2))
    assert cells == {(4, 2), (3, 2), (2, 2), (5, 2), (6, 2), (4, 1), (4, 3)}


# --------------------------------------------------------------------------- timing
def test_bomb_explodes_after_fuse_ticks() -> None:
    state = make_state(OPEN_ROOM, player=(1, 1))
    state.step(Actions(place_bomb=True))            # tick 1: bomb placed
    assert (1, 1) in state.bombs
    state.player.pos = (7, 3)                       # move the player out of the way
    run(state, config.BOMB_FUSE_TICKS - 2)          # ticks 2..29
    assert (1, 1) in state.bombs and not state.flames
    state.step()                                    # tick 30
    assert (1, 1) not in state.bombs
    assert (1, 1) in state.flames


def test_flames_last_flame_ticks() -> None:
    state = make_state(OPEN_ROOM, player=(7, 3))
    state.add_bomb((1, 1), blast_range=1, timer=1)
    state.step()
    assert state.flames
    run(state, config.FLAME_TICKS - 1)
    assert state.flames
    state.step()
    assert not state.flames


# --------------------------------------------------------------------------- chain reactions
def test_chain_reaction_detonates_other_bomb() -> None:
    state = make_state([
        "###########",
        "#.........#",
        "###########",
    ], player=(9, 1))
    state.add_bomb((1, 1), blast_range=2, timer=1)
    state.add_bomb((3, 1), blast_range=3, timer=config.BOMB_FUSE_TICKS)
    state.step()
    assert not state.bombs                          # both exploded in the same tick
    assert (6, 1) in state.flames                   # reached only via the second bomb
    assert state.player.lives == config.PLAYER_LIVES


def test_chain_reaction_is_transitive() -> None:
    state = make_state([
        "###########",
        "#.........#",
        "###########",
    ], player=(9, 1))
    state.add_bomb((1, 1), blast_range=1, timer=1)
    state.add_bomb((2, 1), blast_range=1, timer=50)
    state.add_bomb((3, 1), blast_range=1, timer=50)
    state.step()
    assert not state.bombs
    assert (4, 1) in state.flames


def test_lingering_flame_detonates_bomb() -> None:
    state = make_state(OPEN_ROOM, player=(7, 3))
    state.add_bomb((1, 1), blast_range=2, timer=1)
    state.step()                                    # flames on (1..3, 1) and (1, 2..3)
    state.add_bomb((3, 1), blast_range=1, timer=50)
    state.step()
    assert (3, 1) not in state.bombs
    assert (4, 1) in state.flames


# --------------------------------------------------------------------------- power-ups
def test_destroyed_soft_wall_reveals_hidden_powerup() -> None:
    state = make_state([
        "#######",
        "#..*..#",
        "#######",
    ], player=(5, 1))
    state.hidden_powerups[(3, 1)] = PowerUpType.RANGE
    state.add_bomb((1, 1), blast_range=3, timer=1)
    state.step()
    assert state.powerups[(3, 1)].kind is PowerUpType.RANGE


def test_powerup_pickup_effects() -> None:
    state = make_state(OPEN_ROOM, player=(1, 1))
    state.powerups[(2, 1)] = PowerUp((2, 1), PowerUpType.BOMB)
    state.powerups[(3, 1)] = PowerUp((3, 1), PowerUpType.RANGE)
    state.powerups[(4, 1)] = PowerUp((4, 1), PowerUpType.SPEED)
    right = Actions(player_move=Action.RIGHT)
    run(state, 1, right)
    assert state.player.max_bombs == config.PLAYER_START_BOMBS + 1
    run(state, config.PLAYER_MOVE_TICKS, right)
    assert state.player.bomb_range == config.PLAYER_START_RANGE + 1
    run(state, config.PLAYER_MOVE_TICKS, right)
    assert state.player.move_ticks == config.PLAYER_MOVE_TICKS - 1
    assert not state.powerups


# --------------------------------------------------------------------------- movement & bombs
def test_player_moves_at_most_once_per_move_ticks() -> None:
    state = make_state(OPEN_ROOM, player=(1, 1))
    right = Actions(player_move=Action.RIGHT)
    positions = []
    for _ in range(6):
        state.step(right)
        positions.append(state.player.pos[0])
    assert positions == [2, 2, 3, 3, 4, 4]


def test_player_cannot_walk_into_walls() -> None:
    state = make_state(OPEN_ROOM, player=(1, 1))
    state.step(Actions(player_move=Action.UP))
    assert state.player.pos == (1, 1)


def test_bomb_blocks_movement_but_player_can_leave_own_bomb() -> None:
    state = make_state(OPEN_ROOM, player=(1, 1))
    state.step(Actions(place_bomb=True))
    run(state, config.PLAYER_MOVE_TICKS, Actions(player_move=Action.RIGHT))
    assert state.player.pos == (2, 1)               # walked off its own bomb
    run(state, config.PLAYER_MOVE_TICKS, Actions(player_move=Action.LEFT))
    assert state.player.pos == (2, 1)               # cannot walk back onto it


def test_bomb_limit() -> None:
    state = make_state(OPEN_ROOM, player=(1, 1))
    state.step(Actions(place_bomb=True))
    run(state, config.PLAYER_MOVE_TICKS, Actions(player_move=Action.RIGHT))
    state.step(Actions(place_bomb=True))
    assert len(state.bombs) == config.PLAYER_START_BOMBS


# --------------------------------------------------------------------------- deaths & game end
def test_player_dies_in_flame_and_respawns() -> None:
    state = make_state(OPEN_ROOM, player=(1, 1))
    state.player.pos = (3, 1)
    state.add_bomb((4, 1), blast_range=2, timer=1)
    state.step()
    assert state.player.lives == config.PLAYER_LIVES - 1
    assert state.player.pos == state.player_spawn
    assert state.player.invuln_ticks > 0
    assert state.status is GameStatus.RUNNING


def test_losing_all_lives_ends_game() -> None:
    state = make_state(OPEN_ROOM, player=(1, 1))
    state.player.lives = 1
    state.add_bomb((2, 1), blast_range=1, timer=1)
    state.step()
    assert state.status is GameStatus.LOST
    tick = state.tick
    state.step()
    assert state.tick == tick                       # finished games no longer advance


def test_enemy_touch_kills_player() -> None:
    state = make_state(OPEN_ROOM, player=(1, 1), enemies=[(2, 1)])
    state.step(Actions(player_move=Action.RIGHT))
    assert state.player.lives == config.PLAYER_LIVES - 1


def test_player_and_enemy_swapping_cells_counts_as_touch() -> None:
    state = make_state(OPEN_ROOM, player=(1, 1), enemies=[(2, 1)])
    state.step(Actions(player_move=Action.RIGHT, enemy_moves={0: Action.LEFT}))
    assert state.player.lives == config.PLAYER_LIVES - 1


def test_killing_all_enemies_wins() -> None:
    state = make_state(OPEN_ROOM, player=(7, 3), enemies=[(3, 1)])
    state.add_bomb((1, 1), blast_range=2, timer=1)
    state.step()
    assert not state.enemies[0].alive
    assert state.status is GameStatus.WON


def test_no_enemies_never_wins() -> None:
    state = make_state(OPEN_ROOM, player=(1, 1))
    run(state, 10)
    assert state.status is GameStatus.RUNNING


# --------------------------------------------------------------------------- forward model
def test_clone_is_independent() -> None:
    state = GameState.new_level(5, ["dummy"])
    copy = state.clone()
    copy.step(Actions(place_bomb=True, player_move=Action.RIGHT))
    copy.grid.set((1, 1), Tile.SOFT_WALL)
    assert state.tick == 0 and not state.bombs
    assert state.grid.get((1, 1)) == Tile.EMPTY
    assert copy.player is not state.player


def test_step_is_deterministic() -> None:
    script = [
        Actions(place_bomb=True), Actions(player_move=Action.RIGHT),
        Actions(player_move=Action.RIGHT), Actions(player_move=Action.DOWN),
    ] + [Actions(player_move=Action.DOWN)] * 40
    a = GameState.new_level(9, ["dummy"])
    b = a.clone()
    for actions in script:
        a.step(actions)
        b.step(actions)
        assert a.signature() == b.signature()
    assert GameState.new_level(9, ["dummy"]).signature() != a.signature()

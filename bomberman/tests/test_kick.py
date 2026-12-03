"""Kick ability (E key): sliding bombs, AI prediction, events."""

from __future__ import annotations

import config
from ai.danger import compute_danger_map
from game.entities import Action, PowerUp, PowerUpType
from game.grid import Grid
from game.rules import predict_slide
from game.state import Actions, GameState
from game.tiles import Tile
from render.effects import Snapshot, diff

LANE = [
    "###########",
    "#.........#",
    "#.#.#.#.#.#",
    "#.........#",
    "###########",
]


def lane_state(player=(1, 1), enemies=(), kick=True, facing=Action.RIGHT) -> GameState:
    state = GameState(Grid.from_strings(LANE), player, list(enemies), ["random"] * len(enemies))
    state.player.can_kick = kick
    state.player.facing = facing
    return state


def kick(state: GameState) -> None:
    state.step(Actions(kick=True))


def run(state: GameState, ticks: int) -> None:
    for _ in range(ticks):
        state.step()


# --------------------------------------------------------------------------- ability
def test_player_starts_with_kick_by_default() -> None:
    assert GameState.new_level(1).player.can_kick == config.PLAYER_START_KICK


def test_kick_power_up_grants_the_ability() -> None:
    state = lane_state(kick=False)
    state.powerups[(2, 1)] = PowerUp((2, 1), PowerUpType.KICK)
    state.step(Actions(player_move=Action.RIGHT))
    assert state.player.can_kick


def test_kick_without_the_ability_does_nothing() -> None:
    state = lane_state(kick=False)
    state.add_bomb((2, 1), 2, timer=30)
    kick(state)
    assert state.bombs[(2, 1)].moving is Action.STAY and "kick" not in state.events


# --------------------------------------------------------------------------- the kick button
def test_walking_into_a_bomb_does_not_kick_it() -> None:
    state = lane_state()
    state.add_bomb((2, 1), 2, timer=30)
    for _ in range(6):
        state.step(Actions(player_move=Action.RIGHT))
    assert state.player.pos == (1, 1)
    assert state.bombs[(2, 1)].moving is Action.STAY


def test_e_kicks_the_bomb_in_front_until_the_wall() -> None:
    state = lane_state()
    bomb = state.add_bomb((2, 1), 2, timer=30)
    kick(state)
    assert "kick" in state.events and state.player.pos == (1, 1)
    run(state, 10)
    assert bomb.pos == (9, 1) and state.bombs[(9, 1)] is bomb
    assert bomb.moving is Action.STAY


def test_kick_aims_in_the_facing_direction() -> None:
    state = lane_state(player=(3, 1), facing=Action.DOWN)
    state.add_bomb((4, 1), 2, timer=30)                 # to the right, but facing down
    kick(state)
    assert "kick" not in state.events
    state.player.facing = Action.RIGHT
    kick(state)
    assert "kick" in state.events


def test_kick_the_bomb_you_are_standing_on() -> None:
    state = lane_state(player=(3, 3))
    state.step(Actions(place_bomb=True))
    kick(state)
    run(state, 10)
    assert list(state.bombs) == [(9, 3)]


def test_facing_follows_move_attempts_even_when_blocked() -> None:
    state = lane_state(facing=Action.DOWN)
    state.step(Actions(player_move=Action.UP))          # wall
    assert state.player.facing is Action.UP
    assert state.player.last_move is Action.STAY


# --------------------------------------------------------------------------- sliding
def test_sliding_bomb_stops_before_an_enemy_and_soft_wall() -> None:
    state = lane_state(enemies=[(6, 1)])
    bomb = state.add_bomb((2, 1), 2, timer=30)
    kick(state)
    run(state, 8)
    assert bomb.pos == (5, 1)

    state = lane_state()
    state.grid.set((7, 1), Tile.SOFT_WALL)
    bomb = state.add_bomb((2, 1), 2, timer=30)
    kick(state)
    run(state, 8)
    assert bomb.pos == (6, 1)


def test_kick_needs_room_to_slide() -> None:
    state = lane_state(player=(8, 1))
    state.add_bomb((9, 1), 2, timer=30)                 # wall right behind the bomb
    kick(state)
    assert state.bombs[(9, 1)].moving is Action.STAY
    assert "kick" not in state.events


def test_sliding_bomb_into_fire_explodes() -> None:
    state = lane_state()
    state.player.invuln_ticks = 10**6
    state.add_bomb((2, 1), 1, timer=30)
    state.add_bomb((7, 1), 1, timer=1)
    state.step()                                        # fire on (6..8, 1)
    kick(state)                                         # kick the first one into the fire
    run(state, 4)
    assert not state.bombs


def test_danger_map_predicts_where_a_kicked_bomb_explodes() -> None:
    state = lane_state()
    state.add_bomb((2, 1), 1, timer=12)
    kick(state)
    bomb = next(iter(state.bombs.values()))
    assert predict_slide(state, bomb, bomb.timer) == (9, 1)
    danger = compute_danger_map(state)
    assert (9, 1) in danger and (8, 1) in danger and (9, 2) in danger
    assert (3, 1) not in danger                         # it will not explode where it is now
    run(state, bomb.timer)
    assert set(state.flames) <= set(danger.start)


# --------------------------------------------------------------------------- forward model & events
def test_clone_keeps_sliding_bombs_and_is_deterministic() -> None:
    state = lane_state()
    state.add_bomb((2, 1), 2, timer=30)
    kick(state)
    copy = state.clone()
    for _ in range(5):
        state.step()
        copy.step()
    assert state.signature() == copy.signature()


def test_moving_a_bomb_is_not_reported_as_explosion_or_new_bomb() -> None:
    state = lane_state()
    state.add_bomb((2, 1), 2, timer=30)
    before = Snapshot.of(state)
    kick(state)
    state.step()
    events, _ = diff(before, state)
    assert events.explosions == [] and events.placed == []


def test_kick_is_not_dropped_when_you_start_with_it(monkeypatch) -> None:
    from game.level_gen import generate_level

    monkeypatch.setattr(config, "PLAYER_START_KICK", True)
    for seed in range(20):
        assert PowerUpType.KICK not in set(generate_level(seed, 3).hidden_powerups.values())
    monkeypatch.setattr(config, "PLAYER_START_KICK", False)
    found = set()
    for seed in range(20):
        found |= set(generate_level(seed, 3).hidden_powerups.values())
    assert PowerUpType.KICK in found

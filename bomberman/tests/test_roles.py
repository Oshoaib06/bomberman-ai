"""Enemy roles: speeds, sight, wandering, intercepting, ambushing, bomb reaction, modes."""

from __future__ import annotations

from dataclasses import replace

import pytest

import config
from ai.base import mode_alert
from ai.brains import (AStarBrain, ExpectimaxBrain, GreedyBrain, MinimaxBrain, intercept_point)
from ai.controller import EnemyController
from ai.danger import compute_danger_map
from game.entities import Action
from game.grid import Grid
from game.state import Actions, GameState

ARENA = [
    "#################",
    "#...............#",
    "#.#.#.#.#.#.#.#.#",
    "#...............#",
    "#.#.#.#.#.#.#.#.#",
    "#...............#",
    "#################",
]
CORRIDOR = [
    "#################",
    "#...............#",
    "#######.#########",
    "#######.#########",
    "#################",
]


def state_with(rows, player, enemy, kind) -> GameState:
    return GameState(Grid.from_strings(rows), player, [enemy], [kind])


# --------------------------------------------------------------------------- speeds & state
def test_each_kind_has_its_own_speed() -> None:
    state = GameState.new_level(1, ["sprinter", "hunter", "strategist", "minimax"])
    speeds = {e.kind: e.move_ticks for e in state.enemies}
    assert speeds == {k: config.ENEMY_MOVE_TICKS_BY_KIND[k] for k in speeds}
    assert speeds["sprinter"] < speeds["hunter"] < speeds["strategist"]


def test_last_move_is_tracked_and_cloned() -> None:
    state = state_with(ARENA, (1, 1), (15, 5), "hunter")
    state.step(Actions(player_move=Action.RIGHT))
    assert state.player.last_move is Action.RIGHT
    assert state.clone().player.last_move is Action.RIGHT
    state.step(Actions(player_move=Action.UP))           # blocked: last successful move stays
    assert state.player.last_move is Action.RIGHT


def test_cycle_brain_updates_speed() -> None:
    state = state_with(ARENA, (1, 1), (15, 5), "sprinter")
    controller = EnemyController(state)
    controller.cycle_brain(state, 0)                      # sprinter -> hunter
    assert state.enemies[0].move_ticks == config.ENEMY_MOVE_TICKS_BY_KIND["hunter"]


# --------------------------------------------------------------------------- sprinter
def test_sprinter_wanders_when_player_out_of_sight() -> None:
    state = state_with(ARENA, (1, 1), (15, 5), "sprinter")   # Manhattan 18 > sight
    brain = GreedyBrain(seed=1)
    action = brain.decide(state, state.enemies[0])
    assert brain.mode == "wander"
    assert brain.last.nodes_expanded == 0
    assert state.is_passable(action.apply((15, 5)))


def test_sprinter_chases_within_sight() -> None:
    state = state_with(ARENA, (9, 3), (13, 3), "sprinter")
    brain = GreedyBrain(seed=1)
    assert brain.decide(state, state.enemies[0]) is Action.LEFT
    assert brain.mode == "chase"


def test_wandering_is_reproducible_with_a_seed() -> None:
    def walk(seed: int) -> list:
        state = state_with(ARENA, (1, 1), (15, 5), "sprinter")
        controller = EnemyController(state)
        controller.brains[0] = GreedyBrain(seed=seed)
        cells = []
        for _ in range(30):
            state.step(Actions(enemy_moves=controller.actions(state)))
            cells.append(state.enemies[0].pos)
        return cells

    assert walk(4) == walk(4)


@pytest.mark.parametrize("brain_cls,expect_escape", [(GreedyBrain, False), (AStarBrain, True)])
def test_sprinter_reacts_to_bombs_later_than_hunter(brain_cls, expect_escape: bool) -> None:
    # A bomb on the enemy's cell exploding in 6 ticks: inside the Hunter's reaction window (6)
    # but outside the reckless Sprinter's (5).
    state = state_with(ARENA, (9, 3), (13, 3), brain_cls.name)
    state.add_bomb((13, 3), blast_range=1, timer=6)        # escapable in 2 moves
    brain = brain_cls(seed=0)
    brain.sense = replace(brain.sense, miss_chance=0.0)
    brain.decide(state, state.enemies[0])
    assert (brain.mode == "escape") is expect_escape


# --------------------------------------------------------------------------- strategist
def test_intercept_point_is_ahead_of_a_moving_player() -> None:
    state = state_with(CORRIDOR, (2, 1), (7, 3), "strategist")
    state.step(Actions(player_move=Action.RIGHT))         # player now heading right at (3, 1)
    target = intercept_point(state, state.enemies[0])
    assert target[1] == 1 and target[0] > state.player.pos[0]


def test_intercept_falls_back_to_player_when_standing_still() -> None:
    state = state_with(CORRIDOR, (2, 1), (7, 3), "strategist")
    assert intercept_point(state, state.enemies[0]) == state.player.pos


def test_strategist_cuts_off_instead_of_following() -> None:
    state = state_with(CORRIDOR, (2, 1), (7, 3), "strategist")
    state.step(Actions(player_move=Action.RIGHT))
    brain = ExpectimaxBrain(time_budget_ms=None)
    action = brain.decide(state, state.enemies[0])
    assert brain.mode == "intercept"
    assert brain.last_target != state.player.pos
    assert action is Action.UP                            # heads to the corridor junction


# --------------------------------------------------------------------------- minimax
def test_minimax_waits_in_ambush_when_player_has_room() -> None:
    state = state_with(ARENA, (3, 3), (13, 3), "minimax")
    brain = MinimaxBrain(time_budget_ms=None)
    brain.decide(state, state.enemies[0])
    assert brain.mode == "ambush"


def test_minimax_charges_when_player_is_cornered() -> None:
    dead_end = [
        "###########",
        "#.........#",
        "#.#######.#",
        "#.#.......#",
        "#.#.#######",
        "#.#.......#",
        "###########",
    ]
    state = state_with(dead_end, (2, 1), (5, 1), "minimax")  # player stuck at the end of a lane
    state.grid.set((1, 1), state.grid.get((0, 0)))          # wall it in on the left
    brain = MinimaxBrain(time_budget_ms=None)
    brain.decide(state, state.enemies[0])
    assert brain.mode == "charge"


# --------------------------------------------------------------------------- modes & alerts
def test_mode_alert_rules() -> None:
    assert mode_alert("wander", "chase") == "spotted"
    assert mode_alert("ambush", "charge") == "spotted"
    assert mode_alert("chase", "wander") == "lost"
    assert mode_alert("idle", "chase") is None               # first decision: no alert
    assert mode_alert("chase", "escape") is None


def test_mode_changes_are_counted() -> None:
    state = state_with(ARENA, (1, 1), (15, 5), "sprinter")
    brain = GreedyBrain(seed=0)
    brain.decide(state, state.enemies[0])
    assert (brain.prev_mode, brain.mode, brain.mode_changes) == ("idle", "wander", 1)
    state.player.pos = (13, 5)
    brain.decide(state, state.enemies[0])
    assert (brain.prev_mode, brain.mode, brain.mode_changes) == ("wander", "chase", 2)


def test_enemy_decisions_are_staggered_but_all_happen() -> None:
    state = GameState.new_level(3, ["strategist", "strategist", "minimax", "hunter"])
    controller = EnemyController(state)
    first_tick = {}
    for _ in range(6):
        for enemy_id in controller.actions(state):
            first_tick.setdefault(enemy_id, state.tick)
        state.step()
    assert set(first_tick) == {0, 1, 2, 3}                   # everyone thinks early on ...
    assert len(set(first_tick.values())) > 1                 # ... but not all on the same tick


def test_ai_time_per_tick_is_bounded() -> None:
    import time as _time

    state = GameState.new_level(5, ["strategist", "strategist", "minimax", "minimax"], soft_wall_density=0.2)
    for e in state.enemies:
        e.move_cooldown = 0                                  # worst case: all decide together
    controller = EnemyController(state)
    t0 = _time.perf_counter()
    controller.actions(state)
    assert (_time.perf_counter() - t0) * 1000 < config.AI_TICK_BUDGET_MS + 25


def test_enemy_rests_after_deciding_to_stand_still() -> None:
    state = state_with(ARENA, (1, 1), (15, 5), "minimax")
    controller = EnemyController(state)

    class Still(MinimaxBrain):
        def choose(self, st, en, danger):
            from ai.base import Decision
            return Decision(Action.STAY)

    controller._install(0, Still())
    state.enemies[0].move_cooldown = 0
    assert 0 in controller.actions(state)
    state.step()
    assert controller.actions(state) == {}                   # resting

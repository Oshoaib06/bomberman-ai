"""Danger map predictions, BFS danger escape, registry and controller."""

from __future__ import annotations

import random
from dataclasses import replace

import pytest

import config
from ai.base import plan_escape
from ai.brains import AStarBrain, RandomBrain
from ai.controller import EnemyController
from ai.danger import compute_danger_map
from ai.registry import BRAINS, create_brain, next_kind
from game.entities import Action
from game.grid import Grid
from game.state import Actions, GameState

ROOM = [
    "#########",
    "#.......#",
    "#.#.#.#.#",
    "#.......#",
    "#########",
]


def make_state(rows=ROOM, player=(7, 3), enemies=(), kinds=None) -> GameState:
    kinds = kinds or ["random"] * len(enemies)
    return GameState(Grid.from_strings(rows), player, list(enemies), kinds)


def test_danger_map_cells_and_timing_for_one_bomb() -> None:
    state = make_state()
    state.add_bomb((3, 1), blast_range=2, timer=5)
    danger = compute_danger_map(state)
    expected = {(3, 1), (1, 1), (2, 1), (4, 1), (5, 1), (3, 2), (3, 3)}
    assert set(danger.start) == expected
    assert all(danger.start[c] == 5 for c in expected)
    assert all(danger.end[c] == 5 + config.FLAME_TICKS - 1 for c in expected)
    assert danger.ticks_until((7, 3)) is None


def test_danger_map_existing_flames() -> None:
    state = make_state()
    state.add_bomb((1, 1), blast_range=1, timer=1)
    state.step()
    danger = compute_danger_map(state)
    for pos, flame in state.flames.items():
        assert danger.start[pos] == 0
        assert danger.end[pos] == flame.timer - 1


def test_danger_map_chain_reaction_timing() -> None:
    state = make_state()
    state.add_bomb((1, 1), blast_range=2, timer=3)
    state.add_bomb((3, 1), blast_range=2, timer=30)   # caught by the first blast
    danger = compute_danger_map(state)
    assert danger.start[(5, 1)] == 3                  # reached only via the chained bomb


def random_bomb_state(seed: int) -> GameState:
    rng = random.Random(seed)
    state = GameState.new_level(seed, soft_wall_density=0.5)
    state.player.invuln_ticks = 10**6                 # keep the player out of the way
    free = [c for c in state.grid.cells() if state.grid.is_walkable(c)]
    for pos in rng.sample(free, 5):
        state.add_bomb(pos, rng.randint(1, 4), timer=rng.randint(1, 25))
    return state


@pytest.mark.parametrize("seed", range(25))
def test_danger_map_predicts_simulated_flames_exactly(seed: int) -> None:
    state = random_bomb_state(seed)
    danger = compute_danger_map(state)
    seen = set()
    for step in range(1, 40):
        state.step()
        for pos in state.flames:
            seen.add(pos)
            assert pos in danger, (step, pos)
            assert danger.start[pos] <= step <= danger.end[pos], (step, pos)
    assert seen == set(danger.start)                  # every predicted cell really burns


# --------------------------------------------------------------------------- escape
def test_escape_bfs_finds_safe_cell_in_time() -> None:
    state = make_state(enemies=[(3, 1)])
    state.add_bomb((3, 1), blast_range=2, timer=8)
    enemy = state.enemies[0]
    danger = compute_danger_map(state)
    result = plan_escape(state, enemy, danger)
    assert result.found
    goal = result.path[-1]
    assert goal not in danger
    # Nearest safe cells are 3 moves away, e.g. (3,1)->(4,1)->(5,1)->(5,2).
    assert result.length == 3


def test_enemy_escapes_bomb_and_survives() -> None:
    state = make_state(enemies=[(3, 1)], kinds=["hunter"])
    state.player.pos = (7, 3)
    state.add_bomb((3, 1), blast_range=2, timer=12)
    controller = EnemyController(state)
    brain = controller.brains[0]
    escaped_once = False
    for _ in range(12 + config.FLAME_TICKS):
        state.step(Actions(enemy_moves=controller.actions(state)))
        escaped_once |= brain.last.escaping
    assert escaped_once
    assert state.enemies[0].alive


def test_escape_overrides_brain_even_for_random() -> None:
    state = make_state(enemies=[(1, 1)])
    state.add_bomb((1, 1), blast_range=1, timer=5)        # within the reaction window, escapable
    brain = RandomBrain(seed=3)
    brain.sense = replace(brain.sense, miss_chance=0.0)
    action = brain.decide(state, state.enemies[0])
    assert brain.last.escaping
    assert action in (Action.RIGHT, Action.DOWN)


# --------------------------------------------------------------------------- registry & controller
def test_registry_creates_every_brain() -> None:
    for kind, cls in BRAINS.items():
        brain = create_brain(kind)
        assert isinstance(brain, cls) and brain.name == kind
    with pytest.raises(ValueError):
        create_brain("dragon")


def test_next_kind_cycles() -> None:
    assert next_kind("sprinter") == "hunter"
    assert next_kind("minimax") == "sprinter"


def test_controller_only_decides_when_enemy_can_move() -> None:
    state = make_state(enemies=[(1, 1)], kinds=["hunter"])
    controller = EnemyController(state)
    first = controller.actions(state)
    assert 0 in first
    state.step(Actions(enemy_moves=first))
    assert controller.actions(state) == {}             # cooldown running


def test_controller_cycle_brain() -> None:
    state = make_state(enemies=[(1, 1)], kinds=["hunter"])
    controller = EnemyController(state)
    assert isinstance(controller.brains[0], AStarBrain)
    assert controller.cycle_brain(state, 0) == "strategist"
    assert state.enemies[0].kind == "strategist"
    assert controller.brains[0].algorithm == "Expectimax"


# --------------------------------------------------------------------------- imperfect perception
from ai.brains import ExpectimaxBrain  # noqa: E402
from ai.danger import BombSense  # noqa: E402


def test_bombs_out_of_sight_or_far_in_time_are_not_noticed() -> None:
    state = make_state()
    state.add_bomb((1, 1), blast_range=1, timer=3)
    state.add_bomb((7, 3), blast_range=1, timer=20)
    sense = BombSense(react=10, sight=3)
    danger = compute_danger_map(state, sense, viewer=(1, 3))
    assert (1, 1) in danger              # close and soon
    assert (7, 3) not in danger          # too far away and not due yet
    assert compute_danger_map(state, BombSense(react=10, sight=10), viewer=(1, 3)).ticks_until((7, 3)) is None


def test_burning_flames_are_always_seen() -> None:
    state = make_state()
    state.add_bomb((1, 1), blast_range=1, timer=1)
    state.step()
    blind = BombSense(react=0, sight=-1)
    assert set(compute_danger_map(state, blind, viewer=(7, 3)).start) == set(state.flames)


def test_no_chain_foresight_and_range_misjudgement() -> None:
    state = make_state()
    state.add_bomb((1, 1), blast_range=2, timer=3)
    state.add_bomb((3, 1), blast_range=2, timer=30)
    naive = compute_danger_map(state, BombSense(react=50, chains=False, range_bias=-1), viewer=(1, 3))
    assert (5, 1) not in naive                 # does not foresee the chain
    assert (3, 1) not in naive or naive.start[(3, 1)] == 30
    assert (2, 1) in naive and (3, 1) not in {c for c, t in naive.start.items() if t == 3}


def test_misjudged_bomb_is_noticed_only_at_the_last_moment() -> None:
    state = make_state()
    state.add_bomb((1, 1), blast_range=1, timer=5)
    sense = BombSense(react=8, late_react=2)
    assert (1, 1) in compute_danger_map(state, sense, viewer=(1, 1))
    assert (1, 1) not in compute_danger_map(state, sense, viewer=(1, 1), late={(1, 1)})


def test_misjudgement_is_rolled_once_per_bomb_and_reproducible() -> None:
    def rolls(seed: int) -> list[bool]:
        state = make_state(enemies=[(1, 1)], kinds=["hunter"])
        brain = AStarBrain(seed=seed)
        out = []
        for i in range(6):
            state.bombs.clear()
            state.add_bomb((1 + i % 3, 1), blast_range=1, timer=9 + i)
            first = brain.misjudged_bombs(state, state.enemies[0])
            assert brain.misjudged_bombs(state, state.enemies[0]) == first   # stable
            out.append(bool(first))
        return out

    assert rolls(7) == rolls(7)


def test_lookahead_only_simulates_noticed_bombs() -> None:
    state = make_state(enemies=[(5, 1)], kinds=["strategist"])
    state.add_bomb((1, 3), blast_range=1, timer=25)        # not due yet: unnoticed
    state.add_bomb((4, 1), blast_range=1, timer=3)         # due soon and close: noticed
    brain = ExpectimaxBrain()
    brain.sense = replace(brain.sense, miss_chance=0.0)
    model = brain.mental_model(state, state.enemies[0])
    assert model.bombs[(1, 3)].timer == config.UNNOTICED_BOMB_TIMER
    assert model.bombs[(4, 1)].timer == 3
    assert state.bombs[(1, 3)].timer == 25                  # the real state is untouched

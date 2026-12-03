"""Expectimax, Minimax and alpha-beta: hand-built trees and real Bomberman states."""

from __future__ import annotations

import math
import random

import pytest

import config
from ai.adversarial import (BombermanProblem, PlyNode, _Budget, alphabeta, expectimax,
                            expectimax_decision, minimax, minimax_decision)
from ai.brains import ExpectimaxBrain, MinimaxBrain
from ai.danger import compute_danger_map
from ai.heuristics import manhattan
from game.entities import Action
from game.grid import Grid
from game.state import GameState


class TreeProblem:
    """A game tree given as a dict: inner node -> list of (action_or_prob, child); leaf -> value."""

    def __init__(self, tree: dict, values: dict) -> None:
        self.tree, self.values = tree, values

    def is_terminal(self, node) -> bool:
        return node in self.values

    def evaluate(self, node) -> float:
        return self.values.get(node, 0.0)   # inner nodes (cut off by depth) score 0

    def max_moves(self, node):
        return self.tree[node]

    def opponent_moves(self, node):
        return self.tree[node]


# root (MAX) -> a: chance node C1, b: chance node C2
TINY_TREE = TreeProblem(
    tree={
        "root": [("a", "C1"), ("b", "C2")],
        "C1": [(0.5, "L1"), (0.5, "L2")],
        "C2": [(0.25, "L3"), (0.75, "L4")],
    },
    values={"L1": 10.0, "L2": -2.0, "L3": 3.0, "L4": 1.0},
)


def test_chance_node_value_is_probability_weighted_average() -> None:
    assert expectimax(TINY_TREE, "C1", 1, max_turn=False) == pytest.approx(0.5 * 10 + 0.5 * -2)
    assert expectimax(TINY_TREE, "C2", 1, max_turn=False) == pytest.approx(0.25 * 3 + 0.75 * 1)


def test_max_node_takes_best_child() -> None:
    assert expectimax(TINY_TREE, "root", 2, max_turn=True) == pytest.approx(4.0)
    result = expectimax_decision(TINY_TREE, "root", 2)
    assert result.action == "a" and result.value == pytest.approx(4.0)


def test_minimax_differs_from_expectimax_on_risky_branch() -> None:
    # Minimax assumes the worst case: C1 -> -2, C2 -> 1, so it prefers the safe branch b.
    assert minimax(TINY_TREE, "root", 2, max_turn=True) == pytest.approx(1.0)
    assert minimax_decision(TINY_TREE, "root", 2, use_alphabeta=False).action == "b"
    assert minimax_decision(TINY_TREE, "root", 2, use_alphabeta=True).action == "b"


def random_tree(seed: int, depth: int = 4, branching: int = 3) -> TreeProblem:
    rng = random.Random(seed)
    tree, values = {}, {}
    counter = [0]

    def build(depth_left: int) -> str:
        counter[0] += 1
        name = f"n{counter[0]}"
        if depth_left == 0:
            values[name] = float(rng.randint(-20, 20))
            return name
        kids = [build(depth_left - 1) for _ in range(rng.randint(2, branching))]
        tree[name] = [(1 / len(kids), k) for k in kids]
        return name

    root = build(depth)
    tree[root] = [(f"move{i}", child) for i, (_, child) in enumerate(tree[root])]
    problem = TreeProblem(tree, values)
    problem.root = root  # type: ignore[attr-defined]
    return problem


@pytest.mark.parametrize("seed", range(30))
def test_alphabeta_matches_minimax_on_random_trees(seed: int) -> None:
    problem = random_tree(seed)
    root = problem.root  # type: ignore[attr-defined]
    plain_budget, ab_budget = _Budget(None), _Budget(None)
    plain = minimax(problem, root, 4, True, plain_budget)
    pruned = alphabeta(problem, root, 4, -math.inf, math.inf, True, ab_budget)
    assert plain == pruned
    assert ab_budget.nodes <= plain_budget.nodes
    a = minimax_decision(problem, root, 4, use_alphabeta=False)
    b = minimax_decision(problem, root, 4, use_alphabeta=True)
    assert a.action == b.action and a.value == b.value


# --------------------------------------------------------------------------- Bomberman states
ARENA = [
    "###########",
    "#.........#",
    "#.#.#.#.#.#",
    "#.........#",
    "#.#.#.#.#.#",
    "#.........#",
    "###########",
]


def arena_state(player=(1, 1), enemy=(7, 5), kind="strategist") -> GameState:
    return GameState(Grid.from_strings(ARENA), player, [enemy], [kind])


@pytest.mark.parametrize("player,enemy", [((1, 1), (9, 5)), ((5, 3), (9, 1)), ((3, 5), (5, 1))])
def test_alphabeta_matches_plain_minimax_on_game_states(player, enemy) -> None:
    state = arena_state(player, enemy, "minimax")
    problem = BombermanProblem(state, 0, compute_danger_map(state))
    plain = minimax_decision(problem, PlyNode(state), 4, use_alphabeta=False)
    pruned = minimax_decision(problem, PlyNode(state), 4, use_alphabeta=True)
    assert plain.action == pruned.action
    assert plain.value == pytest.approx(pruned.value)
    assert pruned.nodes_expanded < plain.nodes_expanded


def test_player_model_probabilities() -> None:
    state = arena_state(player=(5, 3), enemy=(9, 3))
    problem = BombermanProblem(state, 0, compute_danger_map(state))
    dist = problem.player_distribution(state, (9, 3))
    assert sum(p for p, _ in dist) == pytest.approx(1.0)
    flee = [p for p, a in dist if manhattan(a.apply((5, 3)), (9, 3)) > 4]
    assert sum(flee) == pytest.approx(config.PLAYER_FLEE_PROBABILITY)
    assert {a for _, a in dist} == {Action.STAY, Action.UP, Action.DOWN, Action.LEFT, Action.RIGHT}


def test_simulation_uses_forward_model_and_does_not_touch_root() -> None:
    state = arena_state()
    before = state.signature()
    problem = BombermanProblem(state, 0, compute_danger_map(state))
    sim = problem.simulate(state, Action.LEFT, Action.RIGHT)
    assert state.signature() == before
    assert sim.tick == state.tick + state.enemies[0].move_ticks
    assert sim.enemies[0].pos == (6, 5)


@pytest.mark.parametrize("seed", range(10))
def test_expectimax_returns_legal_action_within_time_budget(seed: int) -> None:
    state = GameState.new_level(seed, ["strategist"], soft_wall_density=0.2)
    brain = ExpectimaxBrain()
    enemy = state.enemies[0]
    action = brain.decide(state, enemy)
    legal = BombermanProblem.legal_actions(state, enemy.pos)
    assert action in legal
    # Search stops at the budget; allow a little slack for the node in progress.
    assert brain.last.time_ms <= config.EXPECTIMAX_TIME_BUDGET_MS + 10


def test_tiny_time_budget_still_returns_legal_action() -> None:
    state = arena_state()
    brain = ExpectimaxBrain(max_depth=8, time_budget_ms=0.01)
    action = brain.decide(state, state.enemies[0])
    assert action in BombermanProblem.legal_actions(state, state.enemies[0].pos)


def test_expectimax_moves_toward_player_in_open_arena() -> None:
    state = arena_state(player=(1, 1), enemy=(9, 1))
    brain = ExpectimaxBrain(time_budget_ms=None)
    action = brain.decide(state, state.enemies[0])
    assert action is Action.LEFT


def test_expectimax_goes_for_the_catch_when_adjacent() -> None:
    state = arena_state(player=(3, 1), enemy=(4, 1))
    brain = ExpectimaxBrain(time_budget_ms=None)
    assert brain.decide(state, state.enemies[0]) is Action.LEFT


def test_expectimax_avoids_suicide_into_flames() -> None:
    state = arena_state(player=(1, 1), enemy=(5, 1))
    state.add_bomb((3, 1), blast_range=1, timer=1)   # (2..4, 1) burn next tick
    brain = ExpectimaxBrain(time_budget_ms=None)
    action = brain.decide(state, state.enemies[0])
    assert action.apply((5, 1)) != (4, 1)


def test_expectimax_reaches_full_depth_without_budget() -> None:
    state = arena_state()
    problem = BombermanProblem(state, 0, compute_danger_map(state))
    result = expectimax_decision(problem, PlyNode(state), 4)
    assert result.depth_reached == 4 and not result.timed_out


def test_minimax_brain_returns_legal_action() -> None:
    state = arena_state(kind="minimax")
    brain = MinimaxBrain()
    action = brain.decide(state, state.enemies[0])
    assert action in BombermanProblem.legal_actions(state, state.enemies[0].pos)
    assert brain.last.nodes_expanded > 0

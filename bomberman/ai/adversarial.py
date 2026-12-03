"""Adversarial search: Expectimax, plain Minimax and Minimax with alpha-beta pruning.

The algorithms are written against a tiny `AdversarialProblem` interface, so they can
be unit-tested on hand-built trees and reused for Bomberman via `BombermanProblem`.
Plies alternate: MAX (the enemy) then the opponent (the player), MAX, opponent, ...
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol, TypeVar

import config
from ai.heuristics import EvalCache, evaluate, manhattan
from game.entities import MOVE_ACTIONS, Action
from game.state import Actions

if TYPE_CHECKING:
    from ai.danger import DangerMap
    from game.state import GameState

N = TypeVar("N")


class AdversarialProblem(Protocol[N]):
    """What the search algorithms need to know about a game."""

    def is_terminal(self, node: N) -> bool: ...

    def evaluate(self, node: N) -> float: ...

    def max_moves(self, node: N) -> list[tuple[Any, N]]:
        """MAX's options as (action, child), in the order they should be tried."""
        ...

    def opponent_moves(self, node: N) -> list[tuple[float, N]]:
        """The opponent's replies as (probability, child). Minimax ignores the probabilities."""
        ...


class SearchTimeout(Exception):
    """Raised inside the recursion when the time budget is used up."""


@dataclass
class AdversarialResult:
    action: Any
    value: float
    nodes_expanded: int
    depth_reached: int
    timed_out: bool


class _Budget:
    """Counts expanded nodes and enforces an optional deadline."""

    def __init__(self, deadline: float | None) -> None:
        self.deadline = deadline
        self.nodes = 0

    def tick(self) -> None:
        self.nodes += 1
        if self.deadline is not None and time.perf_counter() > self.deadline:
            raise SearchTimeout


# --------------------------------------------------------------------------- the algorithms
def expectimax(problem: AdversarialProblem, node, depth: int, max_turn: bool,
               budget: _Budget | None = None) -> float:
    """Expectimax: MAX nodes take the best child, chance nodes the probability-weighted
    average of their children. Models an opponent that is not perfectly adversarial."""
    if budget:
        budget.tick()
    if depth == 0 or problem.is_terminal(node):
        return problem.evaluate(node)
    if max_turn:
        return max(expectimax(problem, child, depth - 1, False, budget)
                   for _, child in problem.max_moves(node))
    return sum(p * expectimax(problem, child, depth - 1, True, budget)
               for p, child in problem.opponent_moves(node))


def minimax(problem: AdversarialProblem, node, depth: int, max_turn: bool,
            budget: _Budget | None = None) -> float:
    """Plain Minimax: the opponent is a MIN node that always picks the worst child for us."""
    if budget:
        budget.tick()
    if depth == 0 or problem.is_terminal(node):
        return problem.evaluate(node)
    if max_turn:
        return max(minimax(problem, c, depth - 1, False, budget) for _, c in problem.max_moves(node))
    return min(minimax(problem, c, depth - 1, True, budget) for _, c in problem.opponent_moves(node))


def alphabeta(problem: AdversarialProblem, node, depth: int, alpha: float, beta: float,
              max_turn: bool, budget: _Budget | None = None) -> float:
    """Minimax with alpha-beta pruning: same value as Minimax, but skips children that
    cannot change the result (alpha = best MAX can force, beta = best MIN can force)."""
    if budget:
        budget.tick()
    if depth == 0 or problem.is_terminal(node):
        return problem.evaluate(node)
    if max_turn:
        value = -math.inf
        for _, child in problem.max_moves(node):
            value = max(value, alphabeta(problem, child, depth - 1, alpha, beta, False, budget))
            alpha = max(alpha, value)
            if alpha >= beta:
                break
        return value
    value = math.inf
    for _, child in problem.opponent_moves(node):
        value = min(value, alphabeta(problem, child, depth - 1, alpha, beta, True, budget))
        beta = min(beta, value)
        if alpha >= beta:
            break
    return value


# --------------------------------------------------------------------------- root decisions
def _root_search(problem: AdversarialProblem, root, depth: int, budget: _Budget,
                 child_value: Callable[[Any, int, float], float]) -> tuple[Any, float]:
    """Evaluate every MAX move at the root; keep the first best (strict >)."""
    best_action, best_value = None, -math.inf
    for action, child in problem.max_moves(root):
        value = child_value(child, depth - 1, best_value)
        if value > best_value:
            best_action, best_value = action, value
    return best_action, best_value


def _iterative_deepening(problem: AdversarialProblem, root, max_depth: int,
                         time_budget_ms: float | None,
                         child_value_factory: Callable[[_Budget], Callable[[Any, int, float], float]],
                         ) -> AdversarialResult:
    """Search depth 2, 4, ... up to `max_depth` (whole rounds), keeping the deepest result
    that finished before the deadline. Always returns a legal action."""
    budget = _Budget(None if time_budget_ms is None else time.perf_counter() + time_budget_ms / 1000)
    child_value = child_value_factory(budget)
    moves = problem.max_moves(root)
    result = AdversarialResult(moves[0][0] if moves else None, -math.inf, 0, 0, False)
    depths = list(range(2, max_depth + 1, 2)) or [max_depth]
    if max_depth % 2 and max_depth not in depths:
        depths.append(max_depth)
    for depth in depths:
        try:
            action, value = _root_search(problem, root, depth, budget, child_value)
        except SearchTimeout:
            result.timed_out = True
            break
        result.action, result.value, result.depth_reached = action, value, depth
    result.nodes_expanded = budget.nodes
    return result


def expectimax_decision(problem: AdversarialProblem, root, max_depth: int,
                        time_budget_ms: float | None = None) -> AdversarialResult:
    def factory(budget: _Budget):
        return lambda child, depth, _best: expectimax(problem, child, depth, False, budget)
    return _iterative_deepening(problem, root, max_depth, time_budget_ms, factory)


def minimax_decision(problem: AdversarialProblem, root, max_depth: int,
                     time_budget_ms: float | None = None, use_alphabeta: bool = True,
                     ) -> AdversarialResult:
    def factory(budget: _Budget):
        if use_alphabeta:
            return lambda child, depth, best: alphabeta(problem, child, depth, best, math.inf,
                                                        False, budget)
        return lambda child, depth, _best: minimax(problem, child, depth, False, budget)
    return _iterative_deepening(problem, root, max_depth, time_budget_ms, factory)


# --------------------------------------------------------------------------- Bomberman adapter
@dataclass(slots=True)
class PlyNode:
    """A search node. `enemy_action` is set after MAX moved and before the player replies;
    the round (enemy move + player move + `move_ticks` game ticks) is simulated only then."""

    state: GameState
    enemy_action: Action | None = None


class BombermanProblem:
    """Bomberman as a two-player game: the enemy (MAX) vs the player (chance or MIN).

    One round = enemy picks a move, player picks a move, then the real forward model
    `GameState.step()` runs for `enemy.move_ticks` ticks on a clone. Other enemies stand still.
    """

    def __init__(self, root: GameState, enemy_id: int, danger: DangerMap,
                 flee_probability: float = config.PLAYER_FLEE_PROBABILITY, target=None,
                 keep_distance: int | None = None, trap_weight: float = config.EVAL_TRAP_WEIGHT) -> None:
        self.enemy_id = enemy_id
        self.target = target                  # aim here instead of at the player (intercept)
        self.keep_distance = keep_distance    # hover this far away (ambush)
        self.trap_weight = trap_weight
        self.danger = danger
        self.flee_probability = flee_probability
        self.root_lives = root.player.lives
        self.root_tick = root.tick
        self.round_ticks = root.enemies[enemy_id].move_ticks
        self.cache = EvalCache()

    @staticmethod
    def legal_actions(state: GameState, pos) -> list[Action]:
        """STAY plus every move onto a passable cell (moves into walls would equal STAY)."""
        return [Action.STAY] + [a for a in MOVE_ACTIONS if state.is_passable(a.apply(pos))]

    def is_terminal(self, node: PlyNode) -> bool:
        s = node.state
        return (s.is_over or s.player.lives < self.root_lives
                or not s.enemies[self.enemy_id].alive)

    def evaluate(self, node: PlyNode) -> float:
        state = node.state
        if node.enemy_action is not None:       # odd depth: finish the round with an idle player
            state = self.simulate(state, node.enemy_action, Action.STAY)
        return evaluate(state, self.enemy_id, self.root_lives, self.root_tick, self.danger, self.cache,
                        self.target, self.keep_distance, self.trap_weight)

    def max_moves(self, node: PlyNode) -> list[tuple[Action, PlyNode]]:
        """Enemy moves, ordered by how close they bring us to the player (move ordering)."""
        state = node.state
        enemy = state.enemies[self.enemy_id]
        target = self.target if self.target is not None else state.player.pos
        actions = self.legal_actions(state, enemy.pos)
        actions.sort(key=lambda a: manhattan(a.apply(enemy.pos), target))
        return [(a, PlyNode(state, a)) for a in actions]

    def player_distribution(self, state: GameState, enemy_pos) -> list[tuple[float, Action]]:
        """Player model: `flee_probability` spread over moves that increase the distance to
        the enemy, the rest spread evenly over the other legal moves. Walking straight onto
        the enemy is excluded (unless nothing else is possible): otherwise the enemy learns
        to wait for a blunder instead of hunting."""
        player = state.player.pos
        actions = [a for a in self.legal_actions(state, player) if a.apply(player) != enemy_pos]
        if not actions:
            actions = [Action.STAY]
        current = manhattan(player, enemy_pos)
        flee = [a for a in actions if manhattan(a.apply(player), enemy_pos) > current]
        other = [a for a in actions if a not in flee]
        if not flee or not other:
            return [(1 / len(actions), a) for a in actions]
        p_flee = self.flee_probability / len(flee)
        p_other = (1 - self.flee_probability) / len(other)
        return [(p_flee, a) for a in flee] + [(p_other, a) for a in other]

    def opponent_moves(self, node: PlyNode) -> list[tuple[float, PlyNode]]:
        state, enemy_action = node.state, node.enemy_action
        assert enemy_action is not None
        enemy_pos = state.enemies[self.enemy_id].pos
        moved = enemy_action.apply(enemy_pos)
        if state.is_passable(moved):
            enemy_pos = moved
        return [(p, PlyNode(self.simulate(state, enemy_action, a)))
                for p, a in self.player_distribution(state, enemy_pos)]

    def simulate(self, state: GameState, enemy_action: Action, player_action: Action) -> GameState:
        """Clone and run one round of the real forward model. Each side moves at most one
        tile per round (one ply = one move), even if the player is fast enough for two."""
        sim = state.clone()
        actions = Actions(player_move=player_action, enemy_moves={self.enemy_id: enemy_action})
        lives = sim.player.lives
        start = sim.player.pos
        for _ in range(self.round_ticks):
            sim.step(actions)
            if sim.is_over or sim.player.lives < lives or not sim.enemies[self.enemy_id].alive:
                break
            if sim.player.pos != start:
                actions.player_move = Action.STAY
        return sim

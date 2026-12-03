"""The enemy brains: one classic AI algorithm per enemy type, each with its own role.

| Enemy      | Algorithm          | Role                                                         |
|------------|--------------------|--------------------------------------------------------------|
| Sprinter   | Greedy Best-First  | fast and short-sighted: wanders until it sees you, then rushes; reacts to bombs late |
| Hunter     | A*                 | relentless tracker: always knows where you are, optimal route, avoids blasts |
| Strategist | Expectimax         | slow planner: heads for where you are *going* and cuts you off |
| Minimax    | Minimax alpha-beta | cautious ambusher: keeps its distance at a chokepoint, charges once you are cornered |
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import config
from ai.adversarial import (AdversarialResult, BombermanProblem, PlyNode, expectimax_decision,
                            minimax_decision)
from ai.base import Decision, EnemyBrain, action_towards, passable_neighbors, safe_neighbors
from ai.heuristics import EvalCache, bfs_distance, danger_aware_cost, manhattan, player_reach
from ai.search import SearchResult, a_star, bfs_distances, greedy_best_first
from game.entities import MOVE_ACTIONS, Action, Enemy
from game.grid import Pos

if TYPE_CHECKING:
    from ai.danger import DangerMap
    from game.state import GameState


class RandomBrain(EnemyBrain):
    """Baseline for testing: a random legal move (seeded, so games stay reproducible)."""

    name = "random"
    algorithm = "Random"
    default_mode = "wander"

    def choose(self, state: GameState, enemy: Enemy, danger: DangerMap) -> Decision:
        options = [a for a in MOVE_ACTIONS if state.is_passable(a.apply(enemy.pos))]
        return Decision(self.rng.choice(options) if options else Action.STAY)


class PathBrain(EnemyBrain):
    """Shared logic for path-following brains: (re)plan a path to the player, take its first step.

    With `replan_every = N` a new search runs every N moves; in between the cached path is
    followed as long as its next cell is still passable.
    """

    def __init__(self, replan_every: int = config.REPLAN_EVERY, seed: int = 0) -> None:
        super().__init__(seed)
        self.replan_every = max(1, replan_every)
        self._cached: list = []
        self._moves_since_plan = 0

    def search(self, state: GameState, enemy: Enemy, danger: DangerMap) -> SearchResult:
        raise NotImplementedError

    def choose(self, state: GameState, enemy: Enemy, danger: DangerMap) -> Decision:
        goal = state.player.pos
        path = self._cached
        reuse = (self._moves_since_plan < self.replan_every and len(path) >= 2
                 and enemy.pos in path[:-1])
        if reuse:
            path = path[path.index(enemy.pos):]
            reuse = state.is_passable(path[1])
        if reuse:
            self._moves_since_plan += 1
            self._cached = path
            return Decision(action_towards(path[0], path[1]), 0, path, [], target=goal)

        result = self.search(state, enemy, danger)
        self._cached = result.path
        self._moves_since_plan = 1
        action = action_towards(enemy.pos, result.path[1]) if result.length > 0 else Action.STAY
        return Decision(action, result.nodes_expanded, result.path, result.explored, target=goal)


class GreedyBrain(PathBrain):
    """Sprinter: fast (as fast as the player) but short-sighted. It only notices the player within
    SPRINTER_SIGHT tiles and wanders otherwise; when it sees you it rushes with a tiny Greedy
    Best-First search (Manhattan only, burning cells blocked). It reacts to bombs late."""

    name = "sprinter"
    algorithm = "Greedy Best-First"

    def choose(self, state: GameState, enemy: Enemy, danger: DangerMap) -> Decision:
        if manhattan(enemy.pos, state.player.pos) > config.SPRINTER_SIGHT:
            self._cached = []
            return self.wander(state, enemy, danger)
        decision = super().choose(state, enemy, danger)
        decision.mode = "chase"
        return decision

    def search(self, state: GameState, enemy: Enemy, danger: DangerMap) -> SearchResult:
        return greedy_best_first(enemy.pos, state.player.pos, safe_neighbors(state, enemy, danger),
                                 max_nodes=config.SPRINTER_MAX_NODES)


class AStarBrain(PathBrain):
    """Hunter: relentless tracker. Always knows where you are and takes the optimal A* route,
    step cost 1 + big penalty for cells that burn when it arrives."""

    name = "hunter"
    algorithm = "A*"

    def search(self, state: GameState, enemy: Enemy, danger: DangerMap) -> SearchResult:
        return a_star(enemy.pos, state.player.pos, passable_neighbors(state),
                      cost_fn=danger_aware_cost(enemy, danger))


class _AdversarialBrain(EnemyBrain):
    """Common code for the adversarial brains: build the problem, run the search, report stats."""

    def __init__(self, max_depth: int, time_budget_ms: float | None, seed: int = 0) -> None:
        super().__init__(seed)
        self.max_depth = max_depth
        self.time_budget_ms = time_budget_ms
        self.last_result: AdversarialResult | None = None

    def run(self, problem: BombermanProblem, root: PlyNode) -> AdversarialResult:
        raise NotImplementedError

    def plan(self, state: GameState, enemy: Enemy, danger: DangerMap) -> tuple[BombermanProblem, str, Pos]:
        """Build the search problem for this decision; returns (problem, mode, target cell)."""
        return BombermanProblem(state, enemy.id, danger), "chase", state.player.pos

    def mental_model(self, state: GameState, enemy: Enemy) -> GameState:
        """The state as this enemy believes it to be: bombs it has not noticed yet will (as far
        as it knows) never explode, and blast ranges are as it judges them. The look-ahead
        simulates this belief, so its search cannot 'see' bombs its senses missed."""
        model = state.clone()
        late = self.misjudged_bombs(state, enemy)
        for pos, bomb in model.bombs.items():
            window = self.sense.late_react if pos in late else self.sense.react
            noticed = self.sense.sees(enemy.pos, pos) and bomb.timer <= window
            if not noticed:
                bomb.timer = config.UNNOTICED_BOMB_TIMER
            bomb.range = self.sense.perceived_range(bomb.range)
        return model

    def choose(self, state: GameState, enemy: Enemy, danger: DangerMap) -> Decision:
        if state.bombs:
            state = self.mental_model(state, enemy)
        problem, mode, target = self.plan(state, enemy, danger)
        result = self.run(problem, PlyNode(state))
        self.last_result = result
        action = result.action or Action.STAY
        nxt = action.apply(enemy.pos)
        path = [enemy.pos, nxt] if nxt != enemy.pos else [enemy.pos]
        return Decision(action, result.nodes_expanded, path, [], mode=mode, target=target)


def intercept_point(state: GameState, enemy: Enemy) -> Pos:
    """Where to cut the player off: walk along the player's current heading and return the first
    cell the enemy can reach no later than the player (BFS distances x speeds). If none, the
    furthest reachable cell along the heading; if the player is standing still or close, the
    player itself."""
    player = state.player
    heading = player.last_move
    if heading is Action.STAY:
        return player.pos
    dist = bfs_distances(enemy.pos, lambda p: [n for n in state.grid.neighbors(p) if n not in state.bombs])
    if dist.get(player.pos, config.STRATEGIST_CHASE_DIST + 1) <= config.STRATEGIST_CHASE_DIST:
        return player.pos
    best, cell = player.pos, player.pos
    for k in range(1, config.STRATEGIST_LEAD + 1):
        nxt = heading.apply(cell)
        if not state.is_passable(nxt):
            break
        cell = nxt
        if cell in dist:
            best = cell
            if dist[cell] * enemy.move_ticks <= k * player.move_ticks:
                return cell
    return best


class ExpectimaxBrain(_AdversarialBrain):
    """Strategist: slow, but plans. Expectimax (the player is a chance node that usually flees)
    with the goal set to an intercept cell ahead of the player, so it cuts you off instead of
    following you. The evaluation also rewards shrinking the player's reachable area."""

    name = "strategist"
    algorithm = "Expectimax"

    def __init__(self, max_depth: int = config.EXPECTIMAX_DEPTH,
                 time_budget_ms: float | None = config.EXPECTIMAX_TIME_BUDGET_MS, seed: int = 0) -> None:
        super().__init__(max_depth, time_budget_ms, seed)

    def plan(self, state: GameState, enemy: Enemy, danger: DangerMap) -> tuple[BombermanProblem, str, Pos]:
        target = intercept_point(state, enemy)
        if target == state.player.pos:
            return BombermanProblem(state, enemy.id, danger), "chase", target
        return BombermanProblem(state, enemy.id, danger, target=target), "intercept", target

    def run(self, problem: BombermanProblem, root: PlyNode) -> AdversarialResult:
        return expectimax_decision(problem, root, self.max_depth, self.time_budget_ms)


class MinimaxBrain(_AdversarialBrain):
    """Minimax with alpha-beta: a cautious ambusher. The player is a MIN node (perfect play).
    While the player still has room it hovers MINIMAX_KEEP_DISTANCE moves away at the spot
    that cuts the player's escape routes most; once the player is cornered (or too close)
    it charges."""

    name = "minimax"
    algorithm = "Minimax a-b"

    def __init__(self, max_depth: int = config.MINIMAX_DEPTH,
                 time_budget_ms: float | None = config.EXPECTIMAX_TIME_BUDGET_MS, seed: int = 0) -> None:
        super().__init__(max_depth, time_budget_ms, seed)

    def plan(self, state: GameState, enemy: Enemy, danger: DangerMap) -> tuple[BombermanProblem, str, Pos]:
        cache = EvalCache()
        player = state.player.pos
        reach = player_reach(state, player, enemy.pos, cache)
        dist = bfs_distance(state, player, enemy.pos, cache)
        cornered = reach <= config.MINIMAX_CHARGE_REACH
        close = dist is not None and dist <= config.MINIMAX_CHARGE_DIST
        if cornered or close:
            return BombermanProblem(state, enemy.id, danger), "charge", player
        problem = BombermanProblem(state, enemy.id, danger, keep_distance=config.MINIMAX_KEEP_DISTANCE,
                                   trap_weight=config.MINIMAX_AMBUSH_TRAP_WEIGHT)
        return problem, "ambush", player

    def run(self, problem: BombermanProblem, root: PlyNode) -> AdversarialResult:
        return minimax_decision(problem, root, self.max_depth, self.time_budget_ms)

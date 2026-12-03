"""EnemyBrain base class: the decide() template, BFS danger escape and stats tracking."""

from __future__ import annotations

import random
import time
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import config
from ai.danger import (INFINITY, BombSense, DangerMap, arrival_step, compute_danger_map, first_move_step,
                       is_cell_deadly_for)
from ai.search import SearchResult, bfs
from game.entities import MOVE_ACTIONS, Action, Enemy
from game.grid import Pos

if TYPE_CHECKING:
    from game.state import GameState


@dataclass
class Decision:
    """What a brain's `choose()` returns: the action plus data for stats and the overlay."""

    action: Action
    nodes_expanded: int = 0
    path: list[Pos] = field(default_factory=list)
    explored: list[Pos] = field(default_factory=list)
    mode: str | None = None          # what the enemy is doing, e.g. "chase", "wander", "ambush"
    target: Pos | None = None        # the cell it is aiming for (shown in the debug overlay)


@dataclass
class DecisionStats:
    nodes_expanded: int = 0
    time_ms: float = 0.0
    path_length: int | None = None
    escaping: bool = False
    mode: str = "idle"


@dataclass
class StatsTotals:
    decisions: int = 0
    nodes_expanded: int = 0
    time_ms: float = 0.0
    escapes: int = 0

    @property
    def avg_nodes(self) -> float:
        return self.nodes_expanded / self.decisions if self.decisions else 0.0

    @property
    def avg_time_ms(self) -> float:
        return self.time_ms / self.decisions if self.decisions else 0.0


def action_towards(src: Pos, dst: Pos) -> Action:
    """The single-step action that moves from `src` to the adjacent cell `dst`."""
    delta = (dst[0] - src[0], dst[1] - src[1])
    for action in MOVE_ACTIONS:
        if action.delta == delta:
            return action
    return Action.STAY


def safe_neighbors(state: GameState, enemy: Enemy, danger: DangerMap) -> Callable[[Pos, int], Iterable[Pos]]:
    """Neighbour function for searches: passable cells that are not burning when we stand on them."""
    def neighbors(pos: Pos, steps: int) -> Iterable[Pos]:
        for nxt in state.grid.neighbors(pos):
            if nxt not in state.bombs and not is_cell_deadly_for(enemy, danger, nxt, steps + 1):
                yield nxt
    return neighbors


def passable_neighbors(state: GameState) -> Callable[[Pos, int], Iterable[Pos]]:
    """Neighbour function ignoring danger: walkable tiles without a bomb."""
    def neighbors(pos: Pos, steps: int) -> Iterable[Pos]:
        return [n for n in state.grid.neighbors(pos) if n not in state.bombs]
    return neighbors


def needs_escape(enemy: Enemy, danger: DangerMap, horizon: int = config.DANGER_ESCAPE_HORIZON) -> bool:
    """True if the enemy's current cell will burn within `horizon` ticks."""
    return danger.is_threatened(enemy.pos, horizon)


def plan_escape(state: GameState, enemy: Enemy, danger: DangerMap) -> SearchResult:
    """BFS to the nearest cell that is never on fire after we arrive, through cells that are
    not burning while we pass. BFS guarantees the fewest moves, i.e. the earliest arrival."""
    def goal(pos: Pos, steps: int) -> bool:
        return not danger.is_deadly(pos, arrival_step(enemy, steps), INFINITY)
    return bfs(enemy.pos, goal, safe_neighbors(state, enemy, danger))


ALERT_MODES = {"chase", "intercept", "charge"}
CALM_MODES = {"wander", "ambush"}


def mode_alert(prev: str, new: str) -> str | None:
    """'spotted' when an enemy switches from a calm mode to hunting the player, 'lost' when it
    goes back to wandering. Used for the '!'/'?' bubbles and the alert sounds."""
    if prev in CALM_MODES and new in ALERT_MODES:
        return "spotted"
    if prev in ALERT_MODES and new == "wander":
        return "lost"
    return None


class EnemyBrain(ABC):
    """Decides one enemy's next move. Subclasses implement `choose()` with their algorithm."""

    name: str = "base"          # registry name, e.g. "hunter"
    algorithm: str = "?"        # human-readable algorithm name for the HUD
    default_mode: str = "chase"

    def __init__(self, seed: int = 0) -> None:
        self.rng = random.Random(seed)
        # How this enemy perceives bombs (config.BOMB_SENSE): nobody is omniscient.
        self.sense = BombSense(**config.BOMB_SENSE.get(self.name, config.BOMB_SENSE["random"]))
        self._bomb_judgement: dict[tuple[Pos, int], bool] = {}   # (bomb, explode tick) -> misjudged?
        self.last = DecisionStats()
        self.totals = StatsTotals()
        self.last_path: list[Pos] = []
        self.last_explored: list[Pos] = []
        self.last_target: Pos | None = None
        self.mode = "idle"
        self.prev_mode = "idle"
        self.mode_changes = 0       # increments on every mode change (renderer/audio watch it)
        self._wander_dir = Action.STAY

    def decide(self, state: GameState, enemy: Enemy, danger: DangerMap | None = None) -> Action:
        """Danger escape (BFS) overrides the brain; otherwise ask `choose()`. Records stats.
        `danger` may be passed in when several enemies decide on the same tick."""
        t0 = time.perf_counter()
        if danger is None:
            danger = compute_danger_map(state, self.sense, enemy.pos, self.misjudged_bombs(state, enemy))
        escaping = False
        decision: Decision | None = None
        if needs_escape(enemy, danger, self.sense.react):
            escape = plan_escape(state, enemy, danger)
            if escape.found:
                escaping = True
                action = action_towards(enemy.pos, escape.path[1]) if escape.length > 0 else Action.STAY
                decision = Decision(action, escape.nodes_expanded, escape.path, escape.explored)
        if decision is None:
            decision = self.choose(state, enemy, danger)
            decision.action = self._safety_check(state, enemy, danger, decision.action)

        mode = "escape" if escaping else (decision.mode or self.default_mode)
        if mode != self.mode:
            self.prev_mode, self.mode = self.mode, mode
            self.mode_changes += 1
        self.last_target = decision.target

        elapsed_ms = (time.perf_counter() - t0) * 1000
        self.last = DecisionStats(decision.nodes_expanded, elapsed_ms,
                                  len(decision.path) - 1 if decision.path else None, escaping, mode)
        self.totals.decisions += 1
        self.totals.nodes_expanded += decision.nodes_expanded
        self.totals.time_ms += elapsed_ms
        self.totals.escapes += int(escaping)
        self.last_path = decision.path
        self.last_explored = decision.explored
        return decision.action

    def misjudged_bombs(self, state: GameState, enemy: Enemy) -> set[Pos]:
        """Bombs whose timer this enemy misjudged. Rolled once per bomb (seeded, reproducible)
        the first time the bomb is in sight; those are only noticed at the last moment."""
        if not state.bombs or self.sense.miss_chance <= 0:
            return set()
        late = set()
        for pos, bomb in state.bombs.items():
            if not self.sense.sees(enemy.pos, pos):
                continue
            key = (pos, state.tick + bomb.timer)
            if key not in self._bomb_judgement:
                self._bomb_judgement[key] = self.rng.random() < self.sense.miss_chance
            if self._bomb_judgement[key]:
                late.add(pos)
        if len(self._bomb_judgement) > config.BOMB_JUDGEMENT_MEMORY:
            self._bomb_judgement = {k: v for k, v in self._bomb_judgement.items() if k[1] >= state.tick}
        return late

    @abstractmethod
    def choose(self, state: GameState, enemy: Enemy, danger: DangerMap) -> Decision:
        """The brain's own algorithm. Called only when no danger escape is needed."""

    def wander(self, state: GameState, enemy: Enemy, danger: DangerMap) -> Decision:
        """Patrol when the player is not noticed: keep going straight (with probability
        WANDER_PERSISTENCE), avoid U-turns unless stuck, never step into a burning cell."""
        def ok(a: Action) -> bool:
            target = a.apply(enemy.pos)
            return state.is_passable(target) and not is_cell_deadly_for(enemy, danger, target, 1)

        options = [a for a in MOVE_ACTIONS if ok(a)]
        if not options:
            return Decision(Action.STAY, mode="wander")
        back = {Action.UP: Action.DOWN, Action.DOWN: Action.UP,
                Action.LEFT: Action.RIGHT, Action.RIGHT: Action.LEFT}.get(self._wander_dir)
        forward = [a for a in options if a is not back] or options
        if self._wander_dir in forward and self.rng.random() < config.WANDER_PERSISTENCE:
            choice = self._wander_dir
        else:
            choice = self.rng.choice(forward)
        self._wander_dir = choice
        return Decision(choice, path=[enemy.pos, choice.apply(enemy.pos)], mode="wander")

    @staticmethod
    def _safety_check(state: GameState, enemy: Enemy, danger: DangerMap, action: Action) -> Action:
        """Never step into a cell that will burn while we stand on it if a safe option exists."""
        def deadly(a: Action) -> bool:
            if a is Action.STAY:   # staying keeps us here at least until the next tick
                return danger.is_deadly(enemy.pos, 0, first_move_step(enemy))
            target = a.apply(enemy.pos)
            return not state.is_passable(target) or is_cell_deadly_for(enemy, danger, target, 1)

        if not deadly(action):
            return action
        for alternative in (Action.STAY, *MOVE_ACTIONS):
            if not deadly(alternative):
                return alternative
        return action

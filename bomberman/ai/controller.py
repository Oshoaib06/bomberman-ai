"""Connects brains to enemies: asks each living enemy's brain for a move when it can move."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

import config
from ai.base import EnemyBrain
from ai.registry import create_brain, next_kind
from game.entities import Action

if TYPE_CHECKING:
    from game.state import GameState


class EnemyController:
    """Runs the brains each tick, keeping the total AI time per tick bounded:

    * an enemy only thinks on ticks where it can actually move;
    * after deciding to stand still it rests ENEMY_REST_TICKS ticks before thinking again
      (unless it is escaping a bomb), instead of re-planning every single tick;
    * the time-budgeted (adversarial) brains share AI_TICK_BUDGET_MS per tick, so several
      Expectimax / Minimax enemies deciding together cannot stall a frame.
    """

    def __init__(self, state: GameState) -> None:
        self.base_seed = state.seed or 0
        self.brains: dict[int, EnemyBrain] = {}
        self._budget: dict[int, float | None] = {}
        self._rest_until: dict[int, int] = {}
        for enemy in state.enemies:
            self._install(enemy.id, create_brain(enemy.kind, self._seed(enemy.id)))

    def _seed(self, enemy_id: int) -> int:
        return self.base_seed * 101 + enemy_id

    def _install(self, enemy_id: int, brain: EnemyBrain) -> None:
        self.brains[enemy_id] = brain
        self._budget[enemy_id] = getattr(brain, "time_budget_ms", None)
        self._rest_until.pop(enemy_id, None)

    def actions(self, state: GameState) -> dict[int, Action]:
        """One action per living enemy that may move this tick."""
        t0 = time.perf_counter()
        deciding = [e for e in state.enemies if e.alive and e.move_cooldown <= 1
                    and state.tick >= self._rest_until.get(e.id, 0)]
        budgeted = [e for e in deciding if self._budget[e.id] is not None]
        moves: dict[int, Action] = {}
        for enemy in deciding:
            brain = self.brains[enemy.id]
            base = self._budget[enemy.id]
            if base is not None:
                spent = (time.perf_counter() - t0) * 1000
                share = (config.AI_TICK_BUDGET_MS - spent) / max(1, len(budgeted))
                brain.time_budget_ms = max(config.AI_MIN_DECISION_MS, min(base, share))
                budgeted.remove(enemy)
            # Each brain builds its own danger map: what *it* has noticed (BombSense).
            action = brain.decide(state, enemy)
            moves[enemy.id] = action
            if action is Action.STAY and brain.mode != "escape":
                self._rest_until[enemy.id] = state.tick + config.ENEMY_REST_TICKS
        return moves

    def cycle_brain(self, state: GameState, enemy_id: int) -> str:
        """Swap an enemy to the next algorithm (F3). Returns the new kind."""
        enemy = state.enemies[enemy_id]
        enemy.kind = next_kind(enemy.kind)
        enemy.move_ticks = config.ENEMY_MOVE_TICKS_BY_KIND.get(enemy.kind, config.ENEMY_MOVE_TICKS)
        self._install(enemy_id, create_brain(enemy.kind, self._seed(enemy_id)))
        return enemy.kind

"""Game rules: explosions, power-ups, collisions and win/lose checks.

These are plain functions that mutate a `GameState`; `GameState.step` calls
them in a fixed order every tick.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Container
from typing import TYPE_CHECKING

import config
from game.entities import Flame, PowerUp, PowerUpType
from game.grid import DIRECTIONS, Grid, Pos
from game.tiles import Tile

if TYPE_CHECKING:
    from game.state import GameState


# --------------------------------------------------------------------------- explosions
def blast_cells(grid: Grid, origin: Pos, blast_range: int, bombs: Container[Pos] = ()) -> list[Pos]:
    """Cells covered by a '+'-shaped blast from `origin`.

    Each arm stops *before* a hard wall, stops *after* the first soft wall,
    and stops *after* reaching another bomb (that bomb is chain-detonated).
    """
    cells = [origin]
    ox, oy = origin
    for dx, dy in DIRECTIONS:
        for dist in range(1, blast_range + 1):
            cell = (ox + dx * dist, oy + dy * dist)
            if not grid.in_bounds(cell):
                break
            tile = grid.get(cell)
            if tile == Tile.HARD_WALL:
                break
            cells.append(cell)
            if tile == Tile.SOFT_WALL or cell in bombs:
                break
    return cells


def predict_slide(state: GameState, bomb, ticks: int) -> Pos:
    """Where a kicked (sliding) bomb will be after `ticks` more ticks, assuming nothing else moves.
    Mirrors GameState._slide_bombs."""
    from game.entities import Action

    pos, cooldown = bomb.pos, bomb.slide_cooldown
    if bomb.moving is Action.STAY:
        return pos
    for _ in range(ticks):
        if cooldown > 0:
            cooldown -= 1
            continue
        nxt = bomb.moving.apply(pos)
        if not state.bomb_can_enter(nxt):
            break
        pos, cooldown = nxt, config.BOMB_SLIDE_TICKS - 1
    return pos


def detonate(state: GameState, triggered: list[Pos]) -> set[Pos]:
    """Explode the `triggered` bombs plus every bomb caught in the chain reaction.

    Chain detection is a BFS over bombs: each exploding bomb's blast queues the
    bombs it touches. All blasts are computed against the grid as it was before
    the explosion, so walls are destroyed simultaneously. Returns the flame cells.
    """
    queue = deque(triggered)
    exploded: set[Pos] = set()
    flame_cells: set[Pos] = set()
    while queue:
        pos = queue.popleft()
        if pos in exploded or pos not in state.bombs:
            continue
        exploded.add(pos)
        bomb = state.bombs[pos]
        for cell in blast_cells(state.grid, pos, bomb.range, state.bombs):
            flame_cells.add(cell)
            if cell in state.bombs and cell not in exploded:
                queue.append(cell)

    for pos in exploded:
        del state.bombs[pos]
    for cell in flame_cells:
        if state.grid.get(cell) == Tile.SOFT_WALL:
            state.grid.set(cell, Tile.EMPTY)
            state.score += config.SCORE_SOFT_WALL
            hidden = state.hidden_powerups.pop(cell, None)
            if hidden is not None:
                state.powerups[cell] = PowerUp(cell, hidden)
        state.flames[cell] = Flame(cell, config.FLAME_TICKS)
    return flame_cells


def tick_bombs(state: GameState) -> set[Pos]:
    """Count down every fuse; explode bombs whose fuse ran out or that sit in a flame."""
    triggered = []
    for pos, bomb in state.bombs.items():
        bomb.timer -= 1
        if bomb.timer <= 0 or pos in state.flames:
            triggered.append(pos)
    if not triggered:
        return set()
    return detonate(state, triggered)


def decay_flames(state: GameState) -> None:
    """Count down flames and remove the ones that burned out."""
    expired = []
    for pos, flame in state.flames.items():
        flame.timer -= 1
        if flame.timer <= 0:
            expired.append(pos)
    for pos in expired:
        del state.flames[pos]


# --------------------------------------------------------------------------- power-ups
def collect_powerup(state: GameState) -> PowerUpType | None:
    """Give the player the power-up on its cell, if any."""
    player = state.player
    if not player.alive:
        return None
    powerup = state.powerups.pop(player.pos, None)
    if powerup is None:
        return None
    if powerup.kind is PowerUpType.BOMB:
        player.max_bombs = min(player.max_bombs + 1, config.MAX_BOMBS)
    elif powerup.kind is PowerUpType.RANGE:
        player.bomb_range = min(player.bomb_range + 1, config.MAX_RANGE)
    elif powerup.kind is PowerUpType.SPEED:
        player.move_ticks = max(player.move_ticks - 1, config.PLAYER_MIN_MOVE_TICKS)
    elif powerup.kind is PowerUpType.KICK:
        player.can_kick = True
    state.score += config.SCORE_POWERUP
    state.events.append("pickup")
    return powerup.kind


# --------------------------------------------------------------------------- collisions
def kill_player(state: GameState) -> None:
    """Lose a life; respawn with a short invulnerability, or die for good."""
    player = state.player
    player.lives -= 1
    if player.lives <= 0:
        player.alive = False
        return
    player.pos = state.player_spawn
    player.move_cooldown = 0
    player.invuln_ticks = config.RESPAWN_INVULN_TICKS


def resolve_collisions(state: GameState, prev_player: Pos, prev_enemies: dict[int, Pos]) -> None:
    """Flames kill enemies and the player; touching an enemy kills the player.

    'Touching' also covers the player and an enemy swapping cells in the same tick.
    """
    for enemy in state.enemies:
        if enemy.alive and enemy.pos in state.flames:
            enemy.alive = False
            state.score += config.SCORE_ENEMY.get(enemy.kind, config.SCORE_ENEMY_DEFAULT)

    player = state.player
    if not player.alive or player.invuln_ticks > 0:
        return
    if player.pos in state.flames:
        kill_player(state)
        return
    for enemy in state.enemies:
        if not enemy.alive:
            continue
        same_cell = enemy.pos == player.pos
        swapped = enemy.pos == prev_player and prev_enemies.get(enemy.id) == player.pos
        if same_cell or swapped:
            kill_player(state)
            return


def award_victory_bonus(state: GameState) -> None:
    """Level cleared: bonus for every life left and for finishing quickly."""
    seconds = state.tick / config.TICK_RATE
    time_bonus = max(0, int(config.SCORE_TIME_BONUS_MAX - seconds * config.SCORE_TIME_BONUS_DECAY))
    lives_bonus = state.player.lives * config.SCORE_PER_LIFE
    state.bonus = {"time": time_bonus, "lives": lives_bonus}
    state.score += time_bonus + lives_bonus


def is_won(state: GameState) -> bool:
    """Won when the level had enemies and all of them are dead."""
    return bool(state.enemies) and not any(e.alive for e in state.enemies)


def is_lost(state: GameState) -> bool:
    return not state.player.alive

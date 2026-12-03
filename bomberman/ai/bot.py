"""Scripted player for headless runs and the benchmark: a random walk that avoids danger."""

from __future__ import annotations

import random
from typing import TYPE_CHECKING

import config
from ai.base import action_towards, plan_escape
from ai.danger import compute_danger_map
from game.entities import MOVE_ACTIONS, Action
from game.state import Actions

if TYPE_CHECKING:
    from game.state import GameState


class RandomWalkBot:
    """Moves randomly (keeping its direction with probability `persistence`), never steps into
    a cell that will burn or holds an enemy, and runs a BFS escape when its cell is threatened.
    It never places bombs, so the benchmark measures pure chasing."""

    def __init__(self, seed: int = 0, persistence: float = config.BOT_PERSISTENCE) -> None:
        self.rng = random.Random(seed)
        self.persistence = persistence
        self.last = Action.STAY

    def act(self, state: GameState) -> Actions:
        player = state.player
        if not player.alive or player.move_cooldown > 1:
            return Actions()
        danger = compute_danger_map(state)
        if danger.is_threatened(player.pos, config.DANGER_ESCAPE_HORIZON):
            escape = plan_escape(state, player, danger)  # Player has the same timing fields
            if escape.found and escape.length > 0:
                self.last = action_towards(player.pos, escape.path[1])
                return Actions(player_move=self.last)

        enemy_cells = {e.pos for e in state.living_enemies()}
        window = (1, player.move_ticks + 1)
        safe = [a for a in MOVE_ACTIONS
                if state.is_passable(a.apply(player.pos))
                and a.apply(player.pos) not in enemy_cells
                and not danger.is_deadly(a.apply(player.pos), *window)]
        if self.last in safe and self.rng.random() < self.persistence:
            choice = self.last
        elif safe:
            choice = self.rng.choice(safe)
        else:
            choice = Action.STAY
        self.last = choice
        return Actions(player_move=choice)


class FleeBot(RandomWalkBot):
    """Harder scripted player: picks the safe move that maximises its BFS distance to the
    nearest enemy (ties broken randomly). Moves faster than enemies, so it can only be caught
    by cornering it -- useful to compare chasing (A*, Greedy) with trapping (Expectimax)."""

    def act(self, state: GameState) -> Actions:
        from ai.heuristics import EvalCache, bfs_distance

        player = state.player
        if not player.alive or player.move_cooldown > 1:
            return Actions()
        danger = compute_danger_map(state)
        if danger.is_threatened(player.pos, config.DANGER_ESCAPE_HORIZON):
            return super().act(state)
        enemies = [e.pos for e in state.living_enemies()]
        if not enemies:
            return super().act(state)
        cache = EvalCache()
        window = (1, player.move_ticks + 1)
        best, best_score = [Action.STAY], -1.0
        for action in (Action.STAY, *MOVE_ACTIONS):
            target = action.apply(player.pos)
            if action is not Action.STAY and not state.is_passable(target):
                continue
            if target in enemies or danger.is_deadly(target, *window):
                continue
            dists = [bfs_distance(state, e, target, cache) for e in enemies]
            score = min(d if d is not None else config.GRID_WIDTH * config.GRID_HEIGHT for d in dists)
            if score > best_score:
                best, best_score = [action], score
            elif score == best_score:
                best.append(action)
        self.last = self.rng.choice(best)
        return Actions(player_move=self.last)


class BomberBot(RandomWalkBot):
    """Aggressive scripted player used to measure how killable each enemy is.

    Each turn: escape (BFS) if its cell is threatened; otherwise drop a bomb when an enemy is
    on the bomb's blast line or closing in (within BOT_BOMB_DIST) and a safe escape route
    exists afterwards -- like a human who drops a bomb and runs so the chaser walks into it; otherwise walk towards
    the nearest enemy along a safe A* path, stopping BOT_ENGAGE_DIST tiles short of it; if brick
    walls block every route, it bombs its way through them.
    """

    def act(self, state: GameState) -> Actions:
        from ai.base import passable_neighbors
        from ai.search import a_star
        from game.rules import blast_cells

        player = state.player
        if not player.alive:
            return Actions()
        danger = compute_danger_map(state)
        if danger.is_threatened(player.pos, config.DANGER_ESCAPE_HORIZON):
            if player.move_cooldown > 1:
                return Actions()
            escape = plan_escape(state, player, danger)
            if escape.found and escape.length > 0:
                return Actions(player_move=action_towards(player.pos, escape.path[1]))
            return Actions()

        enemies = [e for e in state.living_enemies()]
        if not enemies:
            return Actions()
        if state.bombs:
            # A bomb is ticking: get out of every blast and away from the enemies (like FleeBot).
            if player.move_cooldown > 1:
                return Actions()
            from ai.danger import INFINITY
            if player.pos in danger:
                escape = plan_escape(state, player, danger)
                if escape.found and escape.length > 0:
                    return Actions(player_move=action_towards(player.pos, escape.path[1]))
            # Bait: wait just outside the blast so the chasing enemy has to come through it;
            # only back off when an enemy gets too close.
            enemy_cells = {e.pos for e in enemies}
            closest = min(abs(e.pos[0] - player.pos[0]) + abs(e.pos[1] - player.pos[1]) for e in enemies)
            if closest > config.BOT_BAIT_DIST:
                return Actions()
            best, best_score = [Action.STAY], -1
            for action in (Action.STAY, *MOVE_ACTIONS):
                cell = action.apply(player.pos)
                if action is not Action.STAY and not state.is_passable(cell):
                    continue
                if cell in enemy_cells or danger.is_deadly(cell, 1, INFINITY):
                    continue
                score = min(abs(e.pos[0] - cell[0]) + abs(e.pos[1] - cell[1]) for e in enemies)
                if score > best_score:
                    best, best_score = [action], score
                elif score == best_score:
                    best.append(action)
            return Actions(player_move=self.rng.choice(best))
        if state.can_place_bomb():
            blast = set(blast_cells(state.grid, player.pos, player.bomb_range, state.bombs))
            near = any(abs(e.pos[0] - player.pos[0]) + abs(e.pos[1] - player.pos[1]) <= config.BOT_BOMB_DIST
                       for e in enemies)
            if near or any(e.pos in blast for e in enemies):
                trial = state.clone()
                trial.add_bomb(player.pos, player.bomb_range)
                if plan_escape(trial, trial.player, compute_danger_map(trial)).found:
                    return Actions(place_bomb=True)

        if player.move_cooldown > 1:
            return Actions()
        target = min(enemies, key=lambda e: abs(e.pos[0] - player.pos[0]) + abs(e.pos[1] - player.pos[1]))
        result = a_star(player.pos, target.pos, passable_neighbors(state))
        enemy_cells = {e.pos for e in enemies}
        if not result.found:
            return self._dig(state, target.pos, danger) or super().act(state)
        if result.length > config.BOT_ENGAGE_DIST:
            nxt = result.path[1]
            if nxt not in enemy_cells and not danger.is_deadly(nxt, 1, player.move_ticks + 1):
                return Actions(player_move=action_towards(player.pos, nxt))
        return super().act(state)

    def _dig(self, state: GameState, goal, danger) -> Actions | None:
        """No open route to the target: plan through brick walls (each costs extra) and bomb the
        first wall in the way, like a player tunnelling towards the enemies."""
        from ai.search import a_star
        from game.tiles import Tile

        player = state.player

        def through_walls(pos, steps):
            x, y = pos
            for nxt in ((x, y - 1), (x, y + 1), (x - 1, y), (x + 1, y)):
                if state.grid.in_bounds(nxt) and state.grid.get(nxt) != Tile.HARD_WALL and nxt not in state.bombs:
                    yield nxt

        def cost(pos, steps):
            return config.BOT_DIG_COST if state.grid.get(pos) == Tile.SOFT_WALL else 1.0

        route = a_star(player.pos, goal, through_walls, cost_fn=cost)
        if route.length < 1:
            return None
        nxt = route.path[1]
        if state.grid.get(nxt) == Tile.SOFT_WALL:
            if state.can_place_bomb():
                trial = state.clone()
                trial.add_bomb(player.pos, player.bomb_range)
                if plan_escape(trial, trial.player, compute_danger_map(trial)).found:
                    return Actions(place_bomb=True)
            return None
        if not danger.is_deadly(nxt, 1, player.move_ticks + 1):
            return Actions(player_move=action_towards(player.pos, nxt))
        return None

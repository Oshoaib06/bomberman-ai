"""GameState: a full snapshot of the game plus the forward model `step()`.

`clone()` + `step()` are deterministic and pygame-free, so AI code can
simulate future states without drawing anything.
"""

from __future__ import annotations

import itertools
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import Enum

import config
from game import rules
from game.entities import Action, Bomb, Enemy, Flame, Player, PowerUp, PowerUpType
from game.grid import Grid, Pos
from game.level_gen import generate_level


_serials = itertools.count(1)


class GameStatus(Enum):
    RUNNING = "running"
    WON = "won"
    LOST = "lost"


@dataclass
class Actions:
    """Everything that can happen by choice during one tick."""

    player_move: Action = Action.STAY
    place_bomb: bool = False
    kick: bool = False                  # kick the bomb in front (needs the Kick ability)
    enemy_moves: dict[int, Action] = field(default_factory=dict)


class GameState:
    def __init__(
        self,
        grid: Grid,
        player_spawn: Pos,
        enemy_spawns: Sequence[Pos] = (),
        enemy_kinds: Sequence[str] = (),
        hidden_powerups: dict[Pos, PowerUpType] | None = None,
        seed: int | None = None,
    ) -> None:
        if len(enemy_kinds) != len(enemy_spawns):
            raise ValueError("need exactly one enemy kind per enemy spawn")
        self.grid = grid
        self.seed = seed
        self.serial = next(_serials)    # unique per state object (render caches key on it)
        self.tick = 0
        self.score = 0
        self.bonus: dict[str, int] = {}  # victory bonuses, filled in when the level is won
        self.status = GameStatus.RUNNING
        self.player_spawn = player_spawn
        self.player = Player(
            pos=player_spawn,
            lives=config.PLAYER_LIVES,
            max_bombs=config.PLAYER_START_BOMBS,
            bomb_range=config.PLAYER_START_RANGE,
            move_ticks=config.PLAYER_MOVE_TICKS,
        )
        self.enemies = []
        for i, (kind, spawn) in enumerate(zip(enemy_kinds, enemy_spawns)):
            ticks = config.ENEMY_MOVE_TICKS_BY_KIND.get(kind, config.ENEMY_MOVE_TICKS)
            # Stagger first moves (enemy i starts i ticks later, modulo its speed) so the enemies'
            # AI decisions fall on different ticks instead of all at once.
            self.enemies.append(Enemy(id=i, kind=kind, pos=spawn, move_ticks=ticks,
                                      move_cooldown=1 + i % ticks))
        self.bombs: dict[Pos, Bomb] = {}
        self.flames: dict[Pos, Flame] = {}
        self.powerups: dict[Pos, PowerUp] = {}
        self.hidden_powerups: dict[Pos, PowerUpType] = dict(hidden_powerups or {})
        self.player.can_kick = config.PLAYER_START_KICK
        self.next_bomb_uid = 1
        self.events: list[str] = []     # what happened in the last step ("kick", "bomb_stop", ...)

    @classmethod
    def new_level(cls, seed: int, enemy_kinds: Sequence[str] = (),
                  soft_wall_density: float = config.SOFT_WALL_DENSITY, variant: int = 0) -> GameState:
        """Generate a reproducible level from `seed` with one enemy per entry of `enemy_kinds`.
        `variant` (the campaign level number) gives each level its own layout for the same seed."""
        layout_seed = seed * config.LEVEL_SEED_STRIDE + variant if variant else seed
        level = generate_level(layout_seed, len(enemy_kinds), soft_wall_density=soft_wall_density)
        state = cls(level.grid, level.player_spawn, level.enemy_spawns, enemy_kinds,
                    level.hidden_powerups, seed)
        if variant in config.LEVEL_LOADOUT:
            state.player.max_bombs, state.player.bomb_range = config.LEVEL_LOADOUT[variant]
        return state

    # ------------------------------------------------------------------ copying
    def clone(self) -> GameState:
        """Deep copy of everything mutable (positions are immutable tuples)."""
        new = GameState.__new__(GameState)
        new.grid = self.grid.clone()
        new.seed = self.seed
        new.serial = next(_serials)
        new.tick = self.tick
        new.score = self.score
        new.bonus = dict(self.bonus)
        new.status = self.status
        new.player_spawn = self.player_spawn
        new.player = self.player.copy()
        new.enemies = [e.copy() for e in self.enemies]
        new.bombs = {p: b.copy() for p, b in self.bombs.items()}
        new.flames = {p: f.copy() for p, f in self.flames.items()}
        new.powerups = dict(self.powerups)          # PowerUp is frozen
        new.hidden_powerups = dict(self.hidden_powerups)
        new.next_bomb_uid = self.next_bomb_uid
        new.events = []
        return new

    def signature(self) -> tuple:
        """Hashable summary of the full state (used for equality checks and caching)."""
        p = self.player
        return (
            self.tick,
            self.status,
            self.score,
            tuple(map(tuple, self.grid.tiles)),
            (p.pos, p.lives, p.max_bombs, p.bomb_range, p.move_ticks, p.move_cooldown,
             p.invuln_ticks, p.alive, p.last_move),
            tuple((e.id, e.kind, e.pos, e.move_cooldown, e.alive, e.last_move) for e in self.enemies),
            (p.facing, p.can_kick),
            tuple(sorted((pos, b.timer, b.range, b.moving.name) for pos, b in self.bombs.items())),
            tuple(sorted((pos, f.timer) for pos, f in self.flames.items())),
            tuple(sorted((pos, pu.kind.value) for pos, pu in self.powerups.items())),
        )

    # ------------------------------------------------------------------ queries
    @property
    def is_over(self) -> bool:
        return self.status is not GameStatus.RUNNING

    def living_enemies(self) -> list[Enemy]:
        return [e for e in self.enemies if e.alive]

    def is_passable(self, pos: Pos) -> bool:
        """Can an entity step onto `pos`? (empty tile and no bomb)."""
        return self.grid.is_walkable(pos) and pos not in self.bombs

    def player_bomb_count(self) -> int:
        return sum(1 for b in self.bombs.values() if b.owner == "player")

    def can_place_bomb(self) -> bool:
        p = self.player
        return (p.alive and p.pos not in self.bombs
                and self.player_bomb_count() < p.max_bombs)

    # ------------------------------------------------------------------ mutation helpers
    def add_bomb(self, pos: Pos, blast_range: int, timer: int = config.BOMB_FUSE_TICKS,
                 owner: str = "player") -> Bomb:
        bomb = Bomb(pos, timer, blast_range, owner, uid=self.next_bomb_uid)
        self.next_bomb_uid += 1
        self.bombs[pos] = bomb
        return bomb

    def _move_bomb(self, bomb: Bomb, to: Pos) -> None:
        """Bombs are keyed by position, so moving one re-keys it."""
        del self.bombs[bomb.pos]
        bomb.pos = to
        self.bombs[to] = bomb

    def bomb_can_enter(self, pos: Pos) -> bool:
        """A sliding or thrown bomb may stop on: empty floor, no bomb, no player, no living enemy."""
        return (self.grid.is_walkable(pos) and pos not in self.bombs and pos != self.player.pos
                and not any(e.alive and e.pos == pos for e in self.enemies))

    def _try_move(self, entity: Player | Enemy, action: Action) -> None:
        """Tile-based movement with a per-entity cooldown between moves."""
        if entity.move_cooldown > 0:
            entity.move_cooldown -= 1
        if action is Action.STAY or entity.move_cooldown > 0:
            return
        if entity is self.player:
            entity.facing = action
        target = action.apply(entity.pos)
        if self.is_passable(target):
            entity.pos = target
            entity.move_cooldown = entity.move_ticks
            entity.last_move = action

    def _kick(self) -> None:
        """Kick key: the bomb in front of the player (in its facing direction) starts sliding away;
        if there is none, the bomb the player stands on is kicked. It slides until blocked."""
        player = self.player
        direction = player.facing
        if direction is Action.STAY:
            return
        bomb = self.bombs.get(direction.apply(player.pos)) or self.bombs.get(player.pos)
        if bomb is None or bomb.moving is not Action.STAY:
            return
        if self.bomb_can_enter(direction.apply(bomb.pos)):
            bomb.moving, bomb.slide_cooldown = direction, 0
            self.events.append("kick")

    def _slide_bombs(self) -> None:
        """Kicked bombs slide one tile every BOMB_SLIDE_TICKS until something blocks them."""
        for bomb in sorted(self.bombs.values(), key=lambda b: b.uid):
            if bomb.moving is Action.STAY:
                continue
            if bomb.slide_cooldown > 0:
                bomb.slide_cooldown -= 1
                continue
            nxt = bomb.moving.apply(bomb.pos)
            if self.bomb_can_enter(nxt):
                self._move_bomb(bomb, nxt)
                bomb.slide_cooldown = config.BOMB_SLIDE_TICKS - 1
            else:
                bomb.moving = Action.STAY
                self.events.append("bomb_stop")

    # ------------------------------------------------------------------ forward model
    def step(self, actions: Actions | None = None) -> None:
        """Advance the game by exactly one tick.

        Order: place bomb -> kick -> move player -> move enemies -> kicked bombs slide ->
        pick up power-ups -> flames burn out -> bomb fuses / explosions -> deaths -> win/lose check.
        """
        self.events = []
        if self.is_over:
            return
        actions = actions or Actions()
        player = self.player
        prev_player = player.pos
        prev_enemies = {e.id: e.pos for e in self.enemies}

        if actions.place_bomb and self.can_place_bomb():
            self.add_bomb(player.pos, player.bomb_range)
        if actions.kick and player.alive and player.can_kick:
            self._kick()
        if player.alive:
            self._try_move(player, actions.player_move)
        for enemy in self.enemies:
            if enemy.alive:
                self._try_move(enemy, actions.enemy_moves.get(enemy.id, Action.STAY))
        if self.bombs:
            self._slide_bombs()

        rules.collect_powerup(self)
        rules.decay_flames(self)
        rules.tick_bombs(self)
        rules.resolve_collisions(self, prev_player, prev_enemies)
        if player.invuln_ticks > 0:
            player.invuln_ticks -= 1

        if rules.is_lost(self):
            self.status = GameStatus.LOST
        elif rules.is_won(self):
            self.status = GameStatus.WON
            rules.award_victory_bonus(self)
        self.tick += 1

    def settle(self) -> None:
        """After the game is over nothing moves any more, but flames still burn out so the final
        explosion does not stay frozen on screen behind the result card."""
        if self.is_over and self.flames:
            rules.decay_flames(self)

"""Actions and the dynamic objects of the game: player, enemies, bombs, flames, power-ups."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from game.grid import Pos


class Action(Enum):
    """A one-tile move (or standing still). Used by both the player and enemies."""

    UP = (0, -1)
    DOWN = (0, 1)
    LEFT = (-1, 0)
    RIGHT = (1, 0)
    STAY = (0, 0)

    @property
    def delta(self) -> Pos:
        return self.value

    def apply(self, pos: Pos) -> Pos:
        dx, dy = _DELTAS[self]          # dict lookup: much faster than Enum.value in hot loops
        return (pos[0] + dx, pos[1] + dy)


_DELTAS: dict[Action, Pos] = {a: a.value for a in Action}
MOVE_ACTIONS: tuple[Action, ...] = (Action.UP, Action.DOWN, Action.LEFT, Action.RIGHT)


class PowerUpType(Enum):
    BOMB = "bomb"     # +1 simultaneous bomb
    RANGE = "range"   # +1 blast range
    SPEED = "speed"   # move one tick faster
    KICK = "kick"     # kick key: the bomb in front of you slides until it hits something


@dataclass(slots=True)
class Player:
    pos: Pos
    lives: int
    max_bombs: int
    bomb_range: int
    move_ticks: int          # ticks between moves (lower = faster)
    move_cooldown: int = 0   # ticks until the next move is allowed
    invuln_ticks: int = 0    # > 0 means flames/enemies cannot kill the player
    alive: bool = True
    last_move: Action = Action.STAY   # direction of the most recent successful move
    facing: Action = Action.DOWN      # direction of the most recent move attempt (aims kicks)
    can_kick: bool = False

    def copy(self) -> Player:
        return Player(self.pos, self.lives, self.max_bombs, self.bomb_range, self.move_ticks,
                      self.move_cooldown, self.invuln_ticks, self.alive, self.last_move,
                      self.facing, self.can_kick)


@dataclass(slots=True)
class Enemy:
    id: int
    kind: str                # e.g. "sprinter"; decides which AI brain drives it
    pos: Pos
    move_ticks: int
    move_cooldown: int = 0
    alive: bool = True
    last_move: Action = Action.STAY

    def copy(self) -> Enemy:
        return Enemy(self.id, self.kind, self.pos, self.move_ticks, self.move_cooldown, self.alive,
                     self.last_move)


@dataclass(slots=True)
class Bomb:
    pos: Pos
    timer: int               # ticks until it explodes
    range: int
    owner: str = "player"
    uid: int = 0             # stable identity (bombs are keyed by position, which changes when kicked)
    moving: Action = Action.STAY     # direction it is sliding after a kick
    slide_cooldown: int = 0          # ticks until its next sliding step

    def copy(self) -> Bomb:
        return Bomb(self.pos, self.timer, self.range, self.owner, self.uid, self.moving,
                    self.slide_cooldown)


@dataclass(slots=True)
class Flame:
    pos: Pos
    timer: int               # ticks until the flame disappears

    def copy(self) -> Flame:
        return Flame(self.pos, self.timer)


@dataclass(slots=True, frozen=True)
class PowerUp:
    pos: Pos
    kind: PowerUpType

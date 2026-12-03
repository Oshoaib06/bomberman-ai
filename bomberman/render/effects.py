"""Purely visual effects: smooth movement, particles, screen shake and event detection.

None of this touches the game logic; the renderer compares consecutive GameStates to
notice explosions, broken walls, deaths and pick-ups, and spawns effects for them.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

import pygame

import config
from game.entities import PowerUp
from game.grid import Pos
from game.state import GameState
from game.tiles import Tile


# --------------------------------------------------------------------------- movement
@dataclass
class Motion:
    """Interpolates an entity's drawn position between tiles so movement looks continuous."""

    start: tuple[float, float]
    end: Pos
    t0: float = 0.0
    duration: float = 1.0
    facing: str = "down"
    last_move_at: float = -1e9
    linear: bool = False          # constant speed (sliding bombs) instead of eased

    def glide_to(self, pos: Pos, now: float, duration: float, linear: bool = False) -> None:
        """Move to `pos` from wherever it is drawn now."""
        self.start = self.current(now)
        self.end, self.t0, self.duration = pos, now, max(1.0, duration)
        self.linear = linear

    def progress(self, now: float) -> float:
        return min(1.0, max(0.0, (now - self.t0) / self.duration))

    def update(self, pos: Pos, now: float, duration: float) -> None:
        if pos == self.end:
            return
        dx, dy = pos[0] - self.end[0], pos[1] - self.end[1]
        if abs(dx) + abs(dy) == 1:
            self.start = self.current(now)
            self.t0, self.duration = now, max(1.0, duration)
            self.last_move_at = now
            self.facing = {(1, 0): "right", (-1, 0): "left", (0, 1): "down", (0, -1): "up"}[(dx, dy)]
        else:                                   # respawn / teleport: snap
            self.start = (float(pos[0]), float(pos[1]))
            self.t0, self.duration = now, 1.0
        self.end = pos

    def current(self, now: float) -> tuple[float, float]:
        t = self.progress(now)
        if not self.linear:
            t = t * t * (3 - 2 * t)             # smoothstep easing
        sx, sy = self.start
        return (sx + (self.end[0] - sx) * t, sy + (self.end[1] - sy) * t)

    def is_walking(self, now: float) -> bool:
        return now - self.last_move_at < self.duration + config.WALK_LINGER_MS


# --------------------------------------------------------------------------- particles
@dataclass(slots=True)
class Particle:
    x: float
    y: float
    vx: float
    vy: float
    life: float
    max_life: float
    size: float
    color: tuple[int, int, int]
    gravity: float = 0.0
    glow: bool = False


@dataclass
class DeathFx:
    kind: str                     # enemy kind or "player"
    x: float
    y: float
    t0: float


class Effects:
    """Particles, deaths and screen shake, updated every frame."""

    def __init__(self, tile: int) -> None:
        self.tile = tile
        self.particles: list[Particle] = []
        self.deaths: list[DeathFx] = []
        self.shake_until = 0.0
        self.shake_strength = 0.0
        self.rng = random.Random(config.EFFECTS_SEED)
        self._dot_cache: dict[tuple, pygame.Surface] = {}

    def clear(self) -> None:
        self.particles.clear()
        self.deaths.clear()
        self.shake_until = 0.0

    # ------------------------------------------------------------------ spawning
    def burst(self, cell: tuple[float, float], count: int, speed: float, colors: list[tuple[int, int, int]],
              life: float, size: float, gravity: float = 0.0, glow: bool = False) -> None:
        if len(self.particles) > config.MAX_PARTICLES:
            return
        cx = (cell[0] + 0.5) * self.tile
        cy = (cell[1] + 0.5) * self.tile
        for _ in range(count):
            angle = self.rng.uniform(0, 2 * math.pi)
            v = self.rng.uniform(0.3, 1.0) * speed
            lifetime = self.rng.uniform(0.6, 1.0) * life
            self.particles.append(Particle(
                cx + self.rng.uniform(-0.2, 0.2) * self.tile, cy + self.rng.uniform(-0.2, 0.2) * self.tile,
                math.cos(angle) * v, math.sin(angle) * v - gravity * 0.15,
                lifetime, lifetime, self.rng.uniform(0.6, 1.0) * size,
                self.rng.choice(colors), gravity, glow))

    def shake(self, now: float, strength: float) -> None:
        self.shake_strength = max(self.shake_strength if now < self.shake_until else 0.0, strength)
        self.shake_until = now + config.SHAKE_MS

    def shake_offset(self, now: float) -> tuple[int, int]:
        if now >= self.shake_until:
            return (0, 0)
        k = (self.shake_until - now) / config.SHAKE_MS * self.shake_strength
        return (int(self.rng.uniform(-k, k)), int(self.rng.uniform(-k, k)))

    # ------------------------------------------------------------------ update & draw
    def update(self, dt_s: float, now: float) -> None:
        alive = []
        for p in self.particles:
            p.life -= dt_s
            if p.life <= 0:
                continue
            p.vy += p.gravity * dt_s
            p.vx *= config.PARTICLE_DRAG
            p.vy *= config.PARTICLE_DRAG
            p.x += p.vx * dt_s
            p.y += p.vy * dt_s
            alive.append(p)
        self.particles = alive
        self.deaths = [d for d in self.deaths if now - d.t0 < config.DEATH_FX_MS]

    def _dot(self, size: int, color: tuple[int, int, int], alpha: int, glow: bool) -> pygame.Surface:
        key = (size, color, alpha // 32, glow)
        surf = self._dot_cache.get(key)
        if surf is None:
            a = (alpha // 32) * 32
            if glow:   # additive: brightness baked into RGB on black
                surf = pygame.Surface((size * 2, size * 2))
                surf.fill((0, 0, 0))
                k = a / 255
                pygame.draw.circle(surf, tuple(int(c * k * 0.35) for c in color), (size, size), size)
                pygame.draw.circle(surf, tuple(int(c * k) for c in color), (size, size), max(1, size // 2))
            else:
                surf = pygame.Surface((size * 2, size * 2), pygame.SRCALPHA)
                pygame.draw.rect(surf, (*color, a), (size // 2, size // 2, size, size))
            self._dot_cache[key] = surf
        return surf

    def draw_particles(self, surface: pygame.Surface) -> None:
        for p in self.particles:
            fade = p.life / p.max_life
            size = max(1, int(p.size * (0.4 + 0.6 * fade)))
            dot = self._dot(size, p.color, int(255 * min(1.0, fade * 1.5)), p.glow)
            flags = pygame.BLEND_ADD if p.glow else 0
            surface.blit(dot, (p.x - size, p.y - size), special_flags=flags)


# --------------------------------------------------------------------------- event detection
@dataclass
class Snapshot:
    tick: int
    grid_version: int
    soft_walls: set[Pos]
    bombs: dict[int, Pos]          # bomb uid -> position
    flames: set[Pos]
    powerups: dict[Pos, PowerUp]
    enemies_alive: dict[int, bool]
    player_lives: int
    player_pos: Pos

    @classmethod
    def of(cls, state: GameState, soft_walls: set[Pos] | None = None) -> Snapshot:
        if soft_walls is None:
            soft_walls = {c for c in state.grid.cells() if state.grid.get(c) == Tile.SOFT_WALL}
        return cls(state.tick, state.grid.version, soft_walls,
                   {b.uid: pos for pos, b in state.bombs.items()}, set(state.flames),
                   dict(state.powerups), {e.id: e.alive for e in state.enemies},
                   state.player.lives, state.player.pos)


@dataclass
class WorldEvents:
    placed: list[Pos] = field(default_factory=list)          # new bombs
    explosions: list[Pos] = field(default_factory=list)      # bomb cells that went off
    new_flames: list[Pos] = field(default_factory=list)
    broken_walls: list[Pos] = field(default_factory=list)
    enemy_deaths: list[int] = field(default_factory=list)
    player_hit: Pos | None = None
    pickups: list[PowerUp] = field(default_factory=list)


def diff(prev: Snapshot, state: GameState) -> tuple[WorldEvents, Snapshot]:
    """Compare the previous snapshot with the current state and report what happened."""
    soft = prev.soft_walls
    if state.grid.version != prev.grid_version:
        soft = {c for c in state.grid.cells() if state.grid.get(c) == Tile.SOFT_WALL}
    current = Snapshot.of(state, soft)
    events = WorldEvents()
    events.placed = [p for uid, p in current.bombs.items() if uid not in prev.bombs]
    events.explosions = [p for uid, p in prev.bombs.items() if uid not in current.bombs]
    events.new_flames = [p for p, f in state.flames.items()
                         if p not in prev.flames or f.timer == config.FLAME_TICKS]
    events.broken_walls = list(prev.soft_walls - current.soft_walls)
    events.enemy_deaths = [eid for eid, alive in current.enemies_alive.items()
                           if not alive and prev.enemies_alive.get(eid, False)]
    if current.player_lives < prev.player_lives:
        events.player_hit = prev.player_pos
    events.pickups = [pu for pos, pu in prev.powerups.items()
                      if pos not in current.powerups and pos == current.player_pos]
    return events, current

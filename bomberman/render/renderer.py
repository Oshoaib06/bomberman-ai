"""Draws the game: cached board, animated sprites, explosions, effects and the HUD.

Performance notes: the static board is cached and rebuilt only when a wall breaks;
sprites, glows and text are pre-rendered once; per-frame work is mostly blits.
"""

from __future__ import annotations

import math

import pygame

import config
from ai.controller import EnemyController
from ai.base import mode_alert
from ai.danger import DangerMap, compute_danger_map
from game.entities import Action
from game.state import GameState, GameStatus
from render import sprites
from render.board import TileSet, build_board
from render.effects import DeathFx, Effects, Motion, Snapshot, diff
from render.hud import Hud
from render.ui import Fonts, TextCache, blit_text, key_chip, panel

FLAME_LAYERS = (
    (config.COLOR_FLAME_OUTER, 1.0),
    (config.COLOR_FLAME_MID, 0.78),
    (config.COLOR_FLAME_INNER, 0.5),
    (config.COLOR_FLAME_CORE, 0.16),
)
DIRS = ((0, -1), (0, 1), (-1, 0), (1, 0))


class Renderer:
    def __init__(self, screen: pygame.Surface) -> None:
        self.screen = screen
        self.tile = config.TILE_SIZE
        self.board_rect = pygame.Rect(0, 0, config.GRID_WIDTH * self.tile, config.GRID_HEIGHT * self.tile)
        self.hud_rect = pygame.Rect(self.board_rect.right, 0, config.HUD_WIDTH, self.board_rect.height)
        self.layer = pygame.Surface(self.board_rect.size)
        self.fonts = Fonts()
        self.text = TextCache()
        self.tiles = TileSet(self.tile)
        self.bank = sprites.SpriteBank(self.tile)
        self.hud = Hud(self.fonts, self.text, self.bank)
        self.effects = Effects(self.tile)
        self._build_static_art()
        # per-game caches
        self._state_id: int | None = None
        self._board: pygame.Surface | None = None
        self._board_key: tuple | None = None
        self._danger: DangerMap | None = None
        self._danger_key: tuple | None = None
        self._snapshot: Snapshot | None = None
        self._motions: dict[object, Motion] = {}
        self._bomb_motions: dict[int, Motion] = {}
        self._enemy_left: dict[int, bool] = {}
        self._blast_centers: set = set()
        self._mode_seen: dict[int, int] = {}
        self._toast: tuple[str, float] | None = None
        self._popups: list[tuple[str, float, float, float]] = []   # (text, x, y, start)
        self._bubbles: dict[int, tuple[str, tuple[int, int, int], float]] = {}
        self._last_now: float | None = None
        self._hud_surface = pygame.Surface(self.hud_rect.size)
        self._hud_key: tuple | None = None
        self._fps_shown: float | None = None
        self._fps_at = -1e9

    @staticmethod
    def window_size() -> tuple[int, int]:
        return (config.GRID_WIDTH * config.TILE_SIZE + config.HUD_WIDTH,
                config.GRID_HEIGHT * config.TILE_SIZE)

    # ------------------------------------------------------------------ pre-rendered art
    def _build_static_art(self) -> None:
        t = self.tile
        self.shadow = pygame.Surface((int(t * 0.62), int(t * 0.2)), pygame.SRCALPHA)
        pygame.draw.ellipse(self.shadow, (0, 0, 0, config.ENTITY_SHADOW_ALPHA), self.shadow.get_rect())
        # Additive glows (pre-multiplied, several intensities) for flames, fuses and power-ups.
        levels = config.GLOW_LEVELS
        self.glows = [self._radial(int(t * config.FLAME_GLOW_RADIUS), config.COLOR_GLOW,
                                   config.GLOW_STRENGTH * (i + 1) / levels) for i in range(levels)]
        self.small_glow = self._radial(int(t * 0.45), config.COLOR_GLOW, config.SMALL_GLOW_STRENGTH)
        self.fuse_glows = [self._radial(int(t * 0.4 * s), config.COLOR_GLOW, config.SMALL_GLOW_STRENGTH * 1.4)
                           for s in config.FUSE_GLOW_SCALES]
        # The bomb at a few pulse sizes (no scaling at draw time), normal and red-hot.
        self.bombs = [self._bomb(int(t * config.BOMB_RADIUS * s), False) for s in config.BOMB_PULSE_SCALES]
        self.bombs_hot = [self._bomb(int(t * config.BOMB_RADIUS * s), True) for s in config.BOMB_PULSE_SCALES]
        self.badges = {kind: self._badge(kind) for kind in config.POWERUP_COLORS}
        self.danger_tile = pygame.Surface((t, t), pygame.SRCALPHA)
        self.danger_tile.fill((*config.COLOR_DANGER, 255))

    @staticmethod
    def _radial(radius: int, color: tuple[int, int, int], strength: float) -> pygame.Surface:
        """Radial glow for BLEND_ADD. Additive blending ignores per-pixel alpha, so the
        falloff is baked into the RGB values on a black (= adds nothing) background."""
        surf = pygame.Surface((radius * 2, radius * 2))
        surf.fill((0, 0, 0))
        steps = 16
        for i in range(steps, 0, -1):
            k = strength * (1 - i / steps) ** 1.8
            pygame.draw.circle(surf, tuple(int(c * k) for c in color), (radius, radius), int(radius * i / steps))
        return surf

    def _bomb(self, radius: int, hot: bool) -> pygame.Surface:
        size = radius * 2 + 6
        surf = pygame.Surface((size, size), pygame.SRCALPHA)
        c = size // 2
        base = config.COLOR_BOMB_HOT if hot else config.COLOR_BOMB
        pygame.draw.circle(surf, config.COLOR_OUTLINE, (c, c), radius + 2)
        steps = 6
        for i in range(steps):          # shading: lighter towards the top-left
            shade = tuple(min(255, ch + i * 9) for ch in base)
            off = int(i * radius * 0.06)
            pygame.draw.circle(surf, shade, (c - off, c - off), int(radius * (1 - i / (steps + 2))))
        pygame.draw.ellipse(surf, config.COLOR_BOMB_SHINE,
                            (c - radius * 0.55, c - radius * 0.62, radius * 0.45, radius * 0.3))
        pygame.draw.rect(surf, config.COLOR_FUSE_CAP,
                         (c + radius * 0.3, c - radius * 1.0, radius * 0.42, radius * 0.38), border_radius=2)
        return surf

    def _badge(self, kind: str) -> pygame.Surface:
        size = int(self.tile * config.POWERUP_SIZE)
        surf = pygame.Surface((size, size), pygame.SRCALPHA)
        color = config.POWERUP_COLORS[kind]
        rect = surf.get_rect()
        pygame.draw.rect(surf, config.COLOR_OUTLINE, rect, border_radius=9)
        pygame.draw.rect(surf, color, rect.inflate(-4, -4), border_radius=8)
        top = rect.inflate(-8, -8)
        top.height //= 2
        pygame.draw.rect(surf, tuple(min(255, c + 40) for c in color), top, border_radius=6)
        pygame.draw.rect(surf, config.COLOR_BADGE_RIM, rect.inflate(-4, -4), 2, border_radius=8)
        pygame.draw.circle(surf, config.COLOR_BADGE_ICON_BG, rect.center, int(size * 0.32))
        sprites.POWERUP_ICONS[kind](surf, rect.center, int(size * config.BADGE_ICON_SCALE))
        return surf

    # ------------------------------------------------------------------ per-game caches
    def reset(self) -> None:
        """Forget everything tied to the previous game (done automatically on a new state)."""
        self._state_id = None
        self._board_key = None
        self._danger_key = None
        self._snapshot = None
        self._motions.clear()
        self._bomb_motions.clear()
        self._enemy_left.clear()
        self._blast_centers = set()
        self._mode_seen.clear()
        self._bubbles.clear()
        self._popups.clear()
        self.effects.clear()

    def board_surface(self, state: GameState) -> pygame.Surface:
        key = (state.grid.serial, state.grid.version)
        if key != self._board_key or self._board is None:
            self._board = build_board(state.grid, self.tiles)
            self._board_key = key
        return self._board

    def danger_map(self, state: GameState) -> DangerMap:
        """Danger map cached per tick (shared by the warning tint and the debug overlay)."""
        key = (state.serial, state.tick, len(state.bombs))
        if self._danger is None or self._danger_key != key:
            self._danger = compute_danger_map(state)
            self._danger_key = key
        return self._danger

    def _sync_modes(self, state: GameState, controller: EnemyController | None, now: float) -> None:
        """Pop a '!' bubble when an enemy spots the player and '?' when it loses track."""
        if controller is None:
            return
        for enemy in state.enemies:
            brain = controller.brains.get(enemy.id)
            if brain is None:
                continue
            seen = self._mode_seen.get(enemy.id)
            self._mode_seen[enemy.id] = brain.mode_changes
            if seen is None or seen == brain.mode_changes:
                continue
            alert = mode_alert(brain.prev_mode, brain.mode)
            if alert == "spotted":
                self._bubbles[enemy.id] = ("!", config.COLOR_LOSE, now)
            elif alert == "lost":
                self._bubbles[enemy.id] = ("?", config.COLOR_TEXT_DIM, now)

    def _draw_bubble(self, surface: pygame.Surface, enemy_id: int, x: float, y: float, now: float) -> None:
        bubble = self._bubbles.get(enemy_id)
        if bubble is None:
            return
        text, color, t0 = bubble
        age = now - t0
        if age > config.BUBBLE_MS:
            del self._bubbles[enemy_id]
            return
        pop = min(1.0, age / config.BUBBLE_POP_MS)
        size = int(config.BUBBLE_SIZE * (0.6 + 0.4 * pop))
        cx, cy = self._px(x, y)
        rect = pygame.Rect(0, 0, size, size)
        rect.midbottom = (cx + self.tile // 3, cy - self.tile // 2 - 2)
        pygame.draw.polygon(surface, config.COLOR_OUTLINE, [(rect.centerx - 5, rect.bottom - 2),
                                                            (rect.centerx + 3, rect.bottom - 2),
                                                            (rect.centerx - 6, rect.bottom + 6)])
        pygame.draw.rect(surface, config.COLOR_OUTLINE, rect.inflate(4, 4), border_radius=size // 2)
        pygame.draw.rect(surface, config.COLOR_FLASH, rect, border_radius=size // 2)
        blit_text(surface, self.text, self.fonts.body_bold, text, color, rect.center, anchor="center")

    def _sync_bombs(self, state: GameState, now: float, tick_ms: float) -> None:
        """Kicked bombs glide tile to tile at constant speed."""
        alive = set()
        for pos, bomb in state.bombs.items():
            alive.add(bomb.uid)
            motion = self._bomb_motions.get(bomb.uid)
            if motion is None:
                self._bomb_motions[bomb.uid] = Motion((float(pos[0]), float(pos[1])), pos)
            elif motion.end != pos:
                motion.glide_to(pos, now, config.BOMB_SLIDE_TICKS * tick_ms, linear=True)
        for uid in list(self._bomb_motions):
            if uid not in alive:
                del self._bomb_motions[uid]

    def _sync(self, state: GameState, now: float) -> None:
        """Track movement and detect world events since the last frame."""
        if state.serial != self._state_id:
            self.reset()
            self._state_id = state.serial
        tick_ms = 1000 / config.TICK_RATE
        entities = [("player", state.player)] + [(e.id, e) for e in state.enemies]
        for key, entity in entities:
            motion = self._motions.get(key)
            if motion is None:
                self._motions[key] = Motion((float(entity.pos[0]), float(entity.pos[1])), entity.pos)
                continue
            before = motion.end
            motion.update(entity.pos, now, entity.move_ticks * tick_ms * config.MOVE_ANIM_FRACTION)
            if key != "player" and entity.pos[0] != before[0]:
                self._enemy_left[key] = entity.pos[0] < before[0]
        self._sync_bombs(state, now, tick_ms)

        if self._snapshot is None:
            self._snapshot = Snapshot.of(state)
            return
        if self._snapshot.tick == state.tick:
            return
        events, self._snapshot = diff(self._snapshot, state)
        fx, t = self.effects, self.tile
        self._blast_centers = {c for c in self._blast_centers if c in state.flames} | set(events.explosions)
        if events.explosions:
            fx.shake(now, min(config.SHAKE_MAX, config.SHAKE_PER_BOMB * len(events.explosions)))
            for cell in events.explosions:
                fx.burst(cell, config.EXPLOSION_SPARKS, t * 4.0, config.SPARK_COLORS, 0.45, 4, glow=True)
        for cell in events.new_flames:
            fx.burst(cell, config.FLAME_SPARKS, t * 1.5, config.SPARK_COLORS, 0.35, 3, glow=True)
        for cell in events.broken_walls:
            fx.burst(cell, config.DEBRIS_PARTICLES, t * 3.0, config.DEBRIS_COLORS, 0.7, 5, gravity=t * 14)
        for enemy_id in events.enemy_deaths:
            enemy = state.enemies[enemy_id]
            x, y = self._motions[enemy_id].current(now)
            fx.deaths.append(DeathFx(enemy.kind, x, y, now))
            points = config.SCORE_ENEMY.get(enemy.kind, config.SCORE_ENEMY_DEFAULT)
            self._popups.append((f"+{points}", x, y, now))
            color = config.ENEMY_COLORS.get(enemy.kind, config.ENEMY_DEFAULT_COLOR)
            fx.burst((x, y), config.DEATH_PARTICLES, t * 3.0, [color, config.COLOR_FLASH], 0.6, 5, gravity=t * 6)
        if events.player_hit is not None:
            fx.burst(events.player_hit, config.DEATH_PARTICLES, t * 3.0,
                     [config.COLOR_FLASH, config.COLOR_PLAYER_PARTICLE], 0.7, 5, gravity=t * 6)
            fx.shake(now, config.SHAKE_MAX)
        for pu in events.pickups:
            fx.burst(pu.pos, config.PICKUP_PARTICLES, t * 2.0,
                     [config.POWERUP_COLORS[pu.kind.value], config.COLOR_FLASH], 0.5, 3, glow=True)

    # ------------------------------------------------------------------ board layers
    def _px(self, x: float, y: float) -> tuple[int, int]:
        return (int((x + 0.5) * self.tile), int((y + 0.5) * self.tile))

    def _draw_warnings(self, surface: pygame.Surface, state: GameState, now: float) -> None:
        """Faint pulsing red on cells about to be hit, so explosions are telegraphed."""
        if not state.bombs:
            return
        danger = self.danger_map(state)
        pulse = 0.5 + 0.5 * math.sin(now * config.WARNING_PULSE_SPEED)
        for pos, start in danger.start.items():
            if 0 < start <= config.BOMB_WARNING_TICKS and state.grid.is_walkable(pos):
                urgency = 1 - start / (config.BOMB_WARNING_TICKS + 1)
                self.danger_tile.set_alpha(int(config.WARNING_ALPHA * (0.4 + 0.6 * pulse) * urgency) + 10)
                surface.blit(self.danger_tile, (pos[0] * self.tile, pos[1] * self.tile))

    def _draw_powerups(self, surface: pygame.Surface, state: GameState, now: float) -> None:
        for pos, pu in state.powerups.items():
            if pos in state.flames:
                continue
            cx, cy = self._px(*pos)
            bob = math.sin(now * config.POWERUP_BOB_SPEED + pos[0] * 1.3) * config.POWERUP_BOB_PX
            surface.blit(self.small_glow, self.small_glow.get_rect(center=(cx, cy)),
                         special_flags=pygame.BLEND_ADD)
            badge = self.badges[pu.kind.value]
            surface.blit(badge, badge.get_rect(center=(cx, int(cy + bob))))

    def _draw_bombs(self, surface: pygame.Surface, state: GameState, now: float, tick_alpha: float) -> None:
        n = len(config.BOMB_PULSE_SCALES)
        for pos, bomb in state.bombs.items():
            motion = self._bomb_motions.get(bomb.uid)
            fx, fy = motion.current(now) if motion else pos
            cx, cy = self._px(fx, fy)
            remaining = max(0.0, bomb.timer - tick_alpha)
            urgency = 1 - remaining / config.BOMB_FUSE_TICKS
            phase = 0.5 + 0.5 * math.sin(now * config.BOMB_PULSE_SPEED * (1 + 3 * urgency))
            hot = remaining <= config.BOMB_WARNING_TICKS and int(now / config.BOMB_FLASH_MS) % 2 == 0
            sprite = (self.bombs_hot if hot else self.bombs)[min(n - 1, int(phase * n))]
            surface.blit(self.shadow, self.shadow.get_rect(center=(cx, cy + int(self.tile * 0.32))))
            rect = sprite.get_rect(center=(cx, cy + 2))
            surface.blit(sprite, rect)
            # fuse spark with a flickering glow
            sx, sy = rect.centerx + int(rect.width * 0.26), rect.top + 3
            glow = self.fuse_glows[int(now / config.FUSE_FLICKER_MS + bomb.uid) % len(self.fuse_glows)]
            surface.blit(glow, glow.get_rect(center=(sx, sy)), special_flags=pygame.BLEND_ADD)
            pygame.draw.circle(surface, config.COLOR_FUSE, (sx, sy), 3)
            pygame.draw.circle(surface, config.COLOR_FLASH, (sx, sy), 1)

    def _draw_flames(self, surface: pygame.Surface, state: GameState, now: float, tick_alpha: float) -> None:
        """Connected fire beams. Every cell draws a core blob plus half-beams towards neighbouring
        flame cells, in four colour layers (red -> white-hot). Wobbling 'puffs' along each beam
        give a bubbly flame edge; the cell where the bomb was gets a bigger fireball.
        Width pops in within FLAME_GROW_TICKS and shrinks as the flame dies."""
        if not state.flames:
            return
        t = self.tile
        quarter = t // 4
        cells = []
        for pos, flame in state.flames.items():
            age = config.FLAME_TICKS - flame.timer + tick_alpha
            grow = min(1.0, age / config.FLAME_GROW_TICKS)
            life = max(0.0, (flame.timer - tick_alpha) / config.FLAME_TICKS)
            width = t * config.FLAME_WIDTH * grow * (0.4 + 0.6 * life ** 0.6)
            links = [d for d in DIRS if (pos[0] + d[0], pos[1] + d[1]) in state.flames]
            seed = pos[0] * 1.7 + pos[1] * 2.3
            puffs = [1 + config.FLAME_FLICKER * math.sin(now * 0.035 + seed + k * 2.1) for k in range(5)]
            center = pos in self._blast_centers
            cells.append((self._px(*pos), width, links, puffs, center))
            level = int(grow * life * len(self.glows))
            if level > 0:
                glow = self.glows[min(level, len(self.glows)) - 1]
                surface.blit(glow, glow.get_rect(center=self._px(*pos)), special_flags=pygame.BLEND_ADD)
        half = t // 2 + 1
        for color, scale in FLAME_LAYERS:
            for (cx, cy), width, links, puffs, center in cells:
                w = max(2, int(width * scale))
                r = w / 2
                core = r * (config.FLAME_CENTER_SCALE if center else (1.0 if links else 1.12)) * puffs[0]
                pygame.draw.circle(surface, color, (cx, cy), int(core))
                for i, (dx, dy) in enumerate(links, start=1):
                    if dx:
                        pygame.draw.rect(surface, color, (cx if dx > 0 else cx - half + 1, cy - w // 2, half, w))
                    else:
                        pygame.draw.rect(surface, color, (cx - w // 2, cy if dy > 0 else cy - half + 1, w, half))
                    pygame.draw.circle(surface, color, (cx + dx * quarter, cy + dy * quarter), int(r * puffs[i]))

    def _draw_entity(self, surface: pygame.Surface, sprite: pygame.Surface, x: float, y: float,
                     lift: float = 0.0) -> None:
        cx, cy = self._px(x, y)
        surface.blit(self.shadow, self.shadow.get_rect(center=(cx, cy + int(self.tile * 0.38))))
        surface.blit(sprite, sprite.get_rect(midbottom=(cx, cy + self.tile // 2 - 1 - int(lift))))

    def _draw_enemies(self, surface: pygame.Surface, state: GameState, now: float,
                      selected: int | None) -> None:
        for enemy in state.living_enemies():
            motion = self._motions[enemy.id]
            x, y = motion.current(now)
            walking = motion.is_walking(now)
            frame_ms = config.WALK_FRAME_MS if walking else config.IDLE_FRAME_MS
            frame = int((now + enemy.id * 137) / frame_ms) % 2
            lift = 0.0
            if enemy.kind == "strategist":
                lift = 3 + 3 * math.sin(now * 0.006 + enemy.id)
            elif walking and enemy.kind == "sprinter":
                lift = abs(math.sin(now * 0.02)) * 4
            sprite = self.bank.enemy(enemy.kind, frame, self._enemy_left.get(enemy.id, False))
            self._draw_entity(surface, sprite, x, y, lift)
            self._draw_bubble(surface, enemy.id, x, y - lift / self.tile, now)

    def _draw_player(self, surface: pygame.Surface, state: GameState, now: float) -> None:
        p = state.player
        if not p.alive:
            return
        motion = self._motions["player"]
        x, y = motion.current(now)
        facing = {Action.UP: "up", Action.DOWN: "down", Action.LEFT: "left", Action.RIGHT: "right"}
        frames = self.bank.player[facing.get(p.facing, motion.facing)]
        frame = int(now / config.WALK_FRAME_MS) % len(frames) if motion.is_walking(now) else 0
        sprite = frames[frame]
        if p.invuln_ticks > 0 and int(now / config.INVULN_BLINK_MS) % 2:
            sprite = self.bank.player_flash
        bob = config.PLAYER_BOB_PX if frame % 2 else 0      # body rises on each step
        self._draw_entity(surface, sprite, x, y, bob)

    def _draw_popups(self, surface: pygame.Surface, now: float) -> None:
        """'+300' rising and fading above a defeated enemy."""
        alive = []
        for text, x, y, t0 in self._popups:
            k = (now - t0) / config.POPUP_MS
            if k >= 1:
                continue
            alive.append((text, x, y, t0))
            cx, cy = self._px(x, y - 0.4 - 0.8 * k)
            label = self.text.get(self.fonts.body_bold, text, config.COLOR_ACCENT)
            shadow = self.text.get(self.fonts.body_bold, text, config.COLOR_OUTLINE)
            alpha = int(255 * min(1.0, 2.5 * (1 - k)))
            for surf, dx in ((shadow, 2), (label, 0)):
                surf.set_alpha(alpha)
                surface.blit(surf, surf.get_rect(center=(cx + dx, cy + dx)))
                surf.set_alpha(None)
        self._popups = alive

    def _draw_deaths(self, surface: pygame.Surface, now: float) -> None:
        for d in self.effects.deaths:
            k = (now - d.t0) / config.DEATH_FX_MS
            base = self.bank.enemy_flash.get(d.kind, self.bank.player_flash)
            size = int(base.get_width() * (1 + 0.5 * k))
            sprite = pygame.transform.scale(base, (size, size))
            sprite.set_alpha(int(255 * max(0.0, 1 - k)))
            surface.blit(sprite, sprite.get_rect(center=self._px(d.x, d.y)))

    # ------------------------------------------------------------------ overlays
    def toast(self, text: str) -> None:
        """Show a short message at the bottom of the board (e.g. 'Music off')."""
        self._toast = (text, pygame.time.get_ticks())

    def draw_toast(self, surface: pygame.Surface, now: float | None = None) -> None:
        if self._toast is None:
            return
        now = pygame.time.get_ticks() if now is None else now
        text, t0 = self._toast
        if now - t0 > config.TOAST_MS:
            self._toast = None
            return
        f = self.fonts
        label = self.text.get(f.body_bold, text, config.COLOR_TEXT)
        pill = pygame.Rect(0, 0, label.get_width() + 36, 36)
        pill.midbottom = (self.board_rect.centerx, self.board_rect.bottom - 16)
        panel(surface, pill, radius=18, alpha=config.CARD_ALPHA)
        surface.blit(label, label.get_rect(center=pill.center))

    def _draw_pause(self, surface: pygame.Surface) -> None:
        f, t = self.fonts, self.text
        pill = pygame.Rect(0, 0, 250, 36)
        pill.midtop = (self.board_rect.centerx, 12)
        panel(surface, pill, radius=18, alpha=config.CARD_ALPHA)
        r = blit_text(surface, t, f.body_bold, "PAUSED", config.COLOR_ACCENT, (pill.x + 18, pill.centery),
                      anchor="midleft")
        chip = key_chip(surface, t, f.tiny, ".", (r.right + 14, pill.centery - 10))
        blit_text(surface, t, f.small, "step one tick", config.COLOR_TEXT_DIM, (chip.right + 6, pill.centery),
                  anchor="midleft")

    def _draw_banner(self, surface: pygame.Surface, state: GameState, level: int | None,
                     result: dict | None) -> None:
        """Result card shown when the level ends: what happened, the score (with victory bonuses),
        the best score for campaign levels, and what to press next."""
        if state.status is GameStatus.RUNNING:
            return
        f, t = self.fonts, self.text
        result = result or {}
        overlay = pygame.Surface(self.board_rect.size, pygame.SRCALPHA)
        overlay.fill(config.COLOR_OVERLAY)
        surface.blit(overlay, (0, 0))
        won = state.status is GameStatus.WON
        last_level = level is not None and level == max(config.LEVELS)
        if not won:
            title, color = "GAME OVER", config.COLOR_LOSE
        elif level is None:
            title, color = "VICTORY", config.COLOR_WIN
        elif last_level:
            title, color = "CAMPAIGN COMPLETE", config.COLOR_ACCENT
        else:
            title, color = "LEVEL CLEARED", config.COLOR_WIN
        card = pygame.Rect(0, 0, config.RESULT_CARD_W, config.RESULT_CARD_H)
        card.center = self.board_rect.center
        panel(surface, card, alpha=config.CARD_ALPHA)
        pygame.draw.rect(surface, color, (card.x, card.y, card.width, 5), border_radius=3)
        blit_text(surface, t, f.banner, title, color, (card.centerx, card.y + 50), anchor="center")
        where = (f"Level {level}  ·  {config.LEVEL_NAMES.get(level, '')}" if level is not None
                 else f"Custom game  ·  seed {state.seed}")
        blit_text(surface, t, f.small, f"{where}  ·  {state.tick / config.TICK_RATE:.1f} s",
                  config.COLOR_TEXT_DIM, (card.centerx, card.y + 88), anchor="center")
        blit_text(surface, t, f.title, f"Score  {state.score:,}", config.COLOR_TEXT,
                  (card.centerx, card.y + 122), anchor="center")
        details = []
        if state.bonus:
            details.append(f"+{state.bonus['time']:,} time bonus  ·  +{state.bonus['lives']:,} lives bonus")
        if result.get("new_best"):
            details.append("New best score!")
        elif result.get("best") is not None:
            details.append(f"Best  {result['best']:,}")
        for i, line in enumerate(details):
            highlight = line.startswith("New best")
            blit_text(surface, t, f.body_bold if highlight else f.small, line,
                      config.COLOR_ACCENT if highlight else config.COLOR_TEXT_DIM,
                      (card.centerx, card.y + 152 + i * 22), anchor="center")
        if not won:
            hints = [("R", "retry"), ("M", "menu")]
        elif level is None:
            hints = [("N", "new map"), ("R", "replay"), ("M", "menu")]
        elif last_level:
            hints = [("R", "replay"), ("M", "menu")]
        else:
            hints = [("N", "next level"), ("R", "replay"), ("M", "menu")]
        widths = [t.get(f.tiny, k, config.COLOR_TEXT).get_width() + 16 + t.get(f.small, d, config.COLOR_TEXT).get_width()
                  for k, d in hints]
        x = card.centerx - (sum(widths) + 24 * (len(hints) - 1)) // 2
        for (key, desc), w in zip(hints, widths):
            chip = key_chip(surface, t, f.tiny, key, (x, card.bottom - 38))
            blit_text(surface, t, f.small, desc, config.COLOR_TEXT, (chip.right + 6, chip.centery), anchor="midleft")
            x += w + 24

    # ------------------------------------------------------------------ frame
    def draw(self, state: GameState, paused: bool = False, controller: EnemyController | None = None,
             debug: bool = False, selected: int | None = None, show_help: bool = False,
             level: int | None = None, tick_alpha: float = 0.0, now: float | None = None,
             fps: float | None = None, frozen: bool = False, result: dict | None = None) -> None:
        """Draw one frame. `tick_alpha` (0..1) is how far we are into the current logic tick,
        used to fade flames and fuses smoothly between ticks. `paused` shows the debug-step
        pill (F2); `frozen` just stops the effects (pause menu / help / settings open)."""
        from render.debug_overlay import draw_overlay

        now = pygame.time.get_ticks() if now is None else now
        dt = 0.0 if self._last_now is None else max(0.0, min(0.1, (now - self._last_now) / 1000))
        self._last_now = now
        self._sync(state, now)
        self._sync_modes(state, controller, now)
        if not (paused or frozen):
            self.effects.update(dt, now)

        layer = self.layer
        layer.blit(self.board_surface(state), (0, 0))
        self._draw_warnings(layer, state, now)
        self._draw_powerups(layer, state, now)
        self._draw_bombs(layer, state, now, tick_alpha)
        self._draw_flames(layer, state, now, tick_alpha)
        if debug:
            draw_overlay(layer, state, controller, self.fonts.tiny, self.text, self.danger_map(state))
        self._draw_enemies(layer, state, now, selected)
        self._draw_deaths(layer, now)
        self._draw_player(layer, state, now)
        self.effects.draw_particles(layer)
        self._draw_popups(layer, now)

        self.screen.fill(config.COLOR_OUTLINE, self.board_rect)
        self.screen.blit(layer, self.effects.shake_offset(now))
        if show_help:
            self.hud.draw_help(self.screen, self.board_rect)
        if paused:
            self._draw_pause(self.screen)
        self._draw_banner(self.screen, state, level, result)
        self.draw_toast(self.screen, now)
        self._draw_hud(state, controller, selected, level, fps, now)

    def _draw_hud(self, state: GameState, controller: EnemyController | None, selected: int | None,
                  level: int | None, fps: float | None, now: float) -> None:
        """The side panel only changes once per logic tick, so it is drawn into a cached
        surface and just blitted on other frames. The FPS readout refreshes twice a second."""
        if fps is not None and now - self._fps_at >= config.FPS_REFRESH_MS:
            self._fps_shown, self._fps_at = round(fps), now
        kinds = tuple(e.kind for e in state.enemies)
        key = (state.serial, state.tick, state.status, selected, level, self._fps_shown, kinds)
        if key != self._hud_key:
            self.hud.draw(self._hud_surface, self._hud_surface.get_rect(), state, controller, selected,
                          level, self._fps_shown)
            self._hud_key = key
        self.screen.blit(self._hud_surface, self.hud_rect)

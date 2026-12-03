"""Start screen: level select, custom enemy picker, seed and debug toggle."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import pygame

import config
from ai.registry import BRAINS, CYCLE_ORDER

NONE_SLOT = "-"


def _summary(kinds: list[str]) -> str:
    """'2x Sprinter, 1x Hunter' style summary of an enemy list."""
    counts: dict[str, int] = {}
    for k in kinds:
        counts[k] = counts.get(k, 0) + 1
    return ", ".join(f"{n}x {k.capitalize()}" for k, n in counts.items())


@dataclass
class GameSetup:
    """What the menu hands to the game when the player presses Start."""

    enemy_kinds: list[str]
    seed: int
    level: int | None = None          # None = custom enemy mix
    debug: bool = False


@dataclass
class Menu:
    seed: int = config.DEFAULT_SEED
    debug: bool = False
    custom: list[str] = field(default_factory=lambda: ["hunter", "strategist"] + [NONE_SLOT] * 4)
    selected: int = 0
    picking: bool = False             # True while the custom enemy picker is open
    slot: int = 0
    level: int = 1                    # campaign level chosen on the first row
    best_scores: dict[int, int] = field(default_factory=dict)
    _bg: pygame.Surface | None = field(default=None, repr=False)
    _bg_seed: int | None = field(default=None, repr=False)

    # Rows on the main screen: Campaign (level picker), Custom, Seed, Debug, Audio, Quit.
    def rows(self) -> list[str]:
        name = config.LEVEL_NAMES.get(self.level, "")
        rows = [f"Campaign:  <  Level {self.level}  ·  {name}  >"]
        custom = [k for k in self.custom if k != NONE_SLOT]
        rows.append(f"Custom game:  {_summary(custom) or 'no enemies'}")
        rows.append(f"Seed:  <  {self.seed}  >")
        rows.append(f"AI debug overlay:  {'ON' if self.debug else 'off'}")
        rows.append("Audio settings:  volume, mute")
        rows.append("Quit")
        return rows

    def handle_key(self, key: int) -> GameSetup | str | None:
        """Returns a GameSetup to start, "audio" to open the audio settings, "quit" to exit,
        or None to stay in the menu."""
        if self.picking:
            return self._picker_key(key)
        levels = sorted(config.LEVELS)
        n_rows = len(self.rows())
        campaign_row, custom_row, seed_row, debug_row, audio_row, quit_row = range(6)
        if key in (pygame.K_UP, pygame.K_w):
            self.selected = (self.selected - 1) % n_rows
        elif key in (pygame.K_DOWN, pygame.K_s):
            self.selected = (self.selected + 1) % n_rows
        elif key in (pygame.K_LEFT, pygame.K_a, pygame.K_RIGHT, pygame.K_d):
            delta = -1 if key in (pygame.K_LEFT, pygame.K_a) else 1
            if self.selected == campaign_row:
                index = (levels.index(self.level) + delta) % len(levels)
                self.level = levels[index]
            elif self.selected == seed_row:
                self.seed = max(0, self.seed + delta)
            elif self.selected == debug_row:
                self.debug = not self.debug
        elif key in (pygame.K_RETURN, pygame.K_SPACE, pygame.K_KP_ENTER):
            if self.selected == campaign_row:
                return GameSetup(list(config.LEVELS[self.level]), self.seed, self.level, self.debug)
            if self.selected == custom_row:
                self.picking = True
            elif self.selected == debug_row:
                self.debug = not self.debug
            elif self.selected == audio_row:
                return "audio"
            elif self.selected == quit_row:
                return "quit"
        elif key == pygame.K_ESCAPE:
            return "quit"
        return None

    def _picker_key(self, key: int) -> GameSetup | None:
        options = [NONE_SLOT, *CYCLE_ORDER, *(k for k in BRAINS if k not in CYCLE_ORDER)]
        if key in (pygame.K_UP, pygame.K_w):
            self.slot = (self.slot - 1) % len(self.custom)
        elif key in (pygame.K_DOWN, pygame.K_s):
            self.slot = (self.slot + 1) % len(self.custom)
        elif key in (pygame.K_LEFT, pygame.K_a, pygame.K_RIGHT, pygame.K_d):
            delta = -1 if key in (pygame.K_LEFT, pygame.K_a) else 1
            current = options.index(self.custom[self.slot])
            self.custom[self.slot] = options[(current + delta) % len(options)]
        elif key in (pygame.K_RETURN, pygame.K_SPACE, pygame.K_KP_ENTER):
            kinds = [k for k in self.custom if k != NONE_SLOT]
            self.picking = False
            return GameSetup(kinds, self.seed, None, self.debug)
        elif key == pygame.K_ESCAPE:
            self.picking = False
        return None

    # ------------------------------------------------------------------ drawing
    def _background(self, renderer) -> pygame.Surface:
        """The level for the selected seed, dimmed, as a backdrop (cached per seed)."""
        if self._bg_seed != self.seed or self._bg is None:
            from game.state import GameState

            board = renderer.board_surface(GameState.new_level(self.seed)).copy()
            shade = pygame.Surface(board.get_size(), pygame.SRCALPHA)
            shade.fill(config.COLOR_MENU_SHADE)
            board.blit(shade, (0, 0))
            self._bg, self._bg_seed = board, self.seed
            renderer.reset()
        return self._bg

    def draw(self, screen: pygame.Surface, renderer, now: float | None = None) -> None:
        from render.ui import blit_text, key_chip, panel

        now = pygame.time.get_ticks() if now is None else now
        f, t = renderer.fonts, renderer.text
        screen.fill(config.COLOR_HUD_BG)
        bg = self._background(renderer)
        sw, sh = screen.get_size()
        scale = max(sw / bg.get_width(), sh / bg.get_height())     # cover, keep aspect ratio
        scaled = pygame.transform.scale(bg, (int(bg.get_width() * scale), int(bg.get_height() * scale)))
        screen.blit(scaled, scaled.get_rect(center=(sw // 2, sh // 2)))

        card = pygame.Rect(0, 0, config.MENU_CARD_W, screen.get_height() - 40)
        card.center = screen.get_rect().center
        panel(screen, card, alpha=config.CARD_ALPHA)
        cx = card.centerx

        r = blit_text(screen, t, f.banner, "BOMBERMAN", config.COLOR_TEXT, (cx - 24, card.y + 44), anchor="center")
        blit_text(screen, t, f.banner, "AI", config.COLOR_ACCENT, (r.right + 10, r.centery), anchor="midleft")
        blit_text(screen, t, f.small, "Classic search algorithms as enemy brains", config.COLOR_TEXT_DIM,
                  (cx, card.y + 82), anchor="center")

        # Animated enemy line-up: algorithm and role of each enemy.
        kinds = ("sprinter", "hunter", "strategist", "minimax")
        slot_w = (card.width - 60) // len(kinds)
        for i, kind in enumerate(kinds):
            sx = card.x + 30 + i * slot_w + slot_w // 2
            frame = int((now + i * 150) / config.IDLE_FRAME_MS) % 2
            sprite = renderer.bank.enemy(kind, frame, False)
            lift = abs(math.sin(now * 0.004 + i)) * 4
            screen.blit(renderer.shadow, renderer.shadow.get_rect(center=(sx, card.y + 150)))
            screen.blit(sprite, sprite.get_rect(midbottom=(sx, card.y + 148 - int(lift))))
            blit_text(screen, t, f.body_bold, kind.capitalize(), config.COLOR_TEXT, (sx, card.y + 160), anchor="midtop")
            blit_text(screen, t, f.small, BRAINS[kind].algorithm, config.ENEMY_COLORS[kind], (sx, card.y + 181),
                      anchor="midtop")
            blit_text(screen, t, f.tiny, config.ROLE_TAGS[kind], config.COLOR_TEXT_DIM, (sx, card.y + 200),
                      anchor="midtop")

        y = card.y + 228
        row_w = card.width - 80
        if self.picking:
            blit_text(screen, t, f.body_bold, "Custom enemies", config.COLOR_TEXT, (cx, y), anchor="midtop")
            y += 32
            for i, kind in enumerate(self.custom):
                active = i == self.slot
                row = pygame.Rect(cx - row_w // 2, y, row_w, config.MENU_ROW_H - 6)
                self._row(screen, row, active)
                blit_text(screen, t, f.small, f"Slot {i + 1}", config.COLOR_TEXT_DIM, (row.x + 16, row.centery),
                          anchor="midleft")
                color = config.ENEMY_COLORS.get(kind, config.COLOR_TEXT_DIM)
                label = "empty" if kind == NONE_SLOT else f"{kind.capitalize()}  ·  {BRAINS[kind].algorithm}"
                text = f"<  {label}  >" if active else label
                blit_text(screen, t, f.body_bold if active else f.body, text,
                          color if kind != NONE_SLOT else config.COLOR_TEXT_DIM,
                          (row.centerx + 30, row.centery), anchor="center")
                y += config.MENU_ROW_H - 2
            hints = [("Up/Down", "slot"), ("Left/Right", "change"), ("Enter", "start"), ("Esc", "back")]
        else:
            for i, row_text in enumerate(self.rows()):
                active = i == self.selected
                row = pygame.Rect(cx - row_w // 2, y, row_w, config.MENU_ROW_H - 6)
                self._row(screen, row, active)
                color = config.COLOR_TEXT if active else config.COLOR_TEXT_DIM
                label, _, value = row_text.partition(":")
                blit_text(screen, t, f.body_bold if active else f.body, label, color, (row.x + 18, row.centery),
                          anchor="midleft")
                if value:
                    blit_text(screen, t, f.small, value.strip(),
                              config.COLOR_ACCENT if active else config.COLOR_TEXT_DIM,
                              (row.right - 18, row.centery), anchor="midright")
                y += config.MENU_ROW_H
            # What the chosen campaign level holds, and the best score on it.
            info = f"Level {self.level}:  {_summary(config.LEVELS[self.level])}"
            best = self.best_scores.get(self.level)
            info += f"   ·   best score {best:,}" if best is not None else "   ·   not cleared yet"
            blit_text(screen, t, f.small, info, config.COLOR_TEXT_DIM, (cx, y + 6), anchor="midtop")
            hints = [("Up/Down", "select"), ("Left/Right", "change"), ("Enter", "start"), ("Esc", "quit")]

        # Footer key hints, centred.
        widths = [t.get(f.tiny, k, config.COLOR_TEXT).get_width() + 16 + t.get(f.small, d, config.COLOR_TEXT).get_width()
                  for k, d in hints]
        x = cx - (sum(widths) + 22 * (len(hints) - 1)) // 2
        for (key, desc), w in zip(hints, widths):
            chip = key_chip(screen, t, f.tiny, key, (x, card.bottom - 34))
            blit_text(screen, t, f.small, desc, config.COLOR_TEXT_DIM, (chip.right + 6, chip.centery), anchor="midleft")
            x += w + 22

    @staticmethod
    def _row(screen: pygame.Surface, row: pygame.Rect, active: bool) -> None:
        if active:
            pygame.draw.rect(screen, config.COLOR_ROW_ACTIVE, row, border_radius=row.height // 2)
            pygame.draw.rect(screen, config.COLOR_ACCENT, row, 2, border_radius=row.height // 2)
        else:
            pygame.draw.rect(screen, config.COLOR_ROW, row, border_radius=row.height // 2)

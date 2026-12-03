"""Audio settings card: master / music / sound-effect volume sliders and a mute toggle.

Opened from the main menu ("Audio settings") or in game with O. Up/Down selects a row,
Left/Right changes a volume in VOLUME_STEP steps, Enter toggles mute or closes, Esc closes.
"""

from __future__ import annotations

import pygame

import config
from render.ui import blit_text, key_chip, panel
from sound.audio import Audio

ROWS = [("master", "Master volume"), ("music", "Music"), ("sfx", "Sound effects"),
        ("muted", "Mute all audio"), ("back", "Back")]


class AudioPanel:
    def __init__(self, audio: Audio) -> None:
        self.audio = audio
        self.selected = 0
        self.open = False

    def show(self) -> None:
        self.open, self.selected = True, 0

    def handle_key(self, key: int) -> None:
        """Process a key while the panel is open (closes itself on Back / Esc)."""
        name = ROWS[self.selected][0]
        settings = self.audio.settings
        if key in (pygame.K_UP, pygame.K_w):
            self.selected = (self.selected - 1) % len(ROWS)
            self.audio.play("menu_move")
        elif key in (pygame.K_DOWN, pygame.K_s):
            self.selected = (self.selected + 1) % len(ROWS)
            self.audio.play("menu_move")
        elif key in (pygame.K_LEFT, pygame.K_a, pygame.K_RIGHT, pygame.K_d):
            sign = -1 if key in (pygame.K_LEFT, pygame.K_a) else 1
            if name in ("master", "music", "sfx"):
                self.audio.adjust(name, sign * config.VOLUME_STEP)
                self.audio.play("pickup" if name == "sfx" else "menu_move")   # preview the level
                settings.save()
            elif name == "muted":
                self._toggle_mute()
        elif key in (pygame.K_RETURN, pygame.K_SPACE, pygame.K_KP_ENTER):
            if name == "muted":
                self._toggle_mute()
            elif name == "back":
                self.close()
        elif key in (pygame.K_ESCAPE, pygame.K_o):
            self.close()

    def _toggle_mute(self) -> None:
        self.audio.toggle_mute()
        self.audio.settings.save()
        self.audio.play("menu_select")

    def close(self) -> None:
        self.open = False
        self.audio.settings.save()

    # ------------------------------------------------------------------ drawing
    def draw(self, surface: pygame.Surface, renderer, area: pygame.Rect) -> None:
        f, t = renderer.fonts, renderer.text
        dim = pygame.Surface(area.size, pygame.SRCALPHA)
        dim.fill(config.COLOR_OVERLAY)
        surface.blit(dim, area.topleft)

        card = pygame.Rect(0, 0, config.SETTINGS_CARD_W, 112 + len(ROWS) * config.SETTINGS_ROW_H)
        card.center = area.center
        panel(surface, card, alpha=config.CARD_ALPHA)
        pygame.draw.rect(surface, config.COLOR_ACCENT, (card.x, card.y, card.width, 4), border_radius=3)
        blit_text(surface, t, f.title, "Audio settings", config.COLOR_TEXT, (card.x + 24, card.y + 20))
        if not self.audio.available:
            blit_text(surface, t, f.small, "no audio device found", config.COLOR_WARN,
                      (card.right - 24, card.y + 30), anchor="topright")

        settings = self.audio.settings
        y = card.y + 64
        for i, (name, label) in enumerate(ROWS):
            active = i == self.selected
            row = pygame.Rect(card.x + 16, y, card.width - 32, config.SETTINGS_ROW_H - 8)
            if active:
                pygame.draw.rect(surface, config.COLOR_ROW_ACTIVE, row, border_radius=row.height // 2)
                pygame.draw.rect(surface, config.COLOR_ACCENT, row, 2, border_radius=row.height // 2)
            color = config.COLOR_TEXT if active else config.COLOR_TEXT_DIM
            blit_text(surface, t, f.body_bold if active else f.body, label, color, (row.x + 18, row.centery),
                      anchor="midleft")
            if name in ("master", "music", "sfx"):
                value = getattr(settings, name)
                self._slider(surface, renderer, row, value, active, settings.muted)
            elif name == "muted":
                state = "ON" if settings.muted else "off"
                blit_text(surface, t, f.body_bold, state,
                          config.COLOR_LOSE if settings.muted else config.COLOR_TEXT_DIM,
                          (row.right - 18, row.centery), anchor="midright")
            y += config.SETTINGS_ROW_H

        hints = [("Up/Down", "select"), ("Left/Right", "adjust"), ("Enter", "toggle"), ("Esc", "close")]
        x = card.x + 24
        for key, desc in hints:
            chip = key_chip(surface, t, f.tiny, key, (x, card.bottom - 30))
            r = blit_text(surface, t, f.small, desc, config.COLOR_TEXT_DIM, (chip.right + 6, chip.centery),
                          anchor="midleft")
            x = r.right + 18

    @staticmethod
    def _slider(surface: pygame.Surface, renderer, row: pygame.Rect, value: float, active: bool,
                muted: bool) -> None:
        f, t = renderer.fonts, renderer.text
        track = pygame.Rect(0, 0, config.SLIDER_W, 8)
        track.midright = (row.right - 70, row.centery)
        pygame.draw.rect(surface, config.COLOR_BAR_BG, track, border_radius=4)
        fill = track.copy()
        fill.width = max(0, int(track.width * value))
        color = config.COLOR_TEXT_DIM if muted else (config.COLOR_ACCENT if active else config.COLOR_TEXT)
        if fill.width:
            pygame.draw.rect(surface, color, fill, border_radius=4)
        pygame.draw.circle(surface, color, (track.x + fill.width, track.centery), 8 if active else 6)
        blit_text(surface, t, f.body_bold if active else f.body, f"{round(value * 100)}%",
                  config.COLOR_TEXT if active else config.COLOR_TEXT_DIM, (row.right - 18, row.centery),
                  anchor="midright")

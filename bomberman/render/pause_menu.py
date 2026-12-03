"""In-game pause menu (Esc or P): resume, restart, audio settings, controls, main menu, quit."""

from __future__ import annotations

import pygame

import config
from render.ui import blit_text, key_chip, panel

ITEMS = [("resume", "Resume"), ("restart", "Restart level"), ("audio", "Audio settings"),
         ("controls", "Controls"), ("menu", "Main menu"), ("quit", "Quit game")]


class PauseMenu:
    def __init__(self) -> None:
        self.open = False
        self.selected = 0

    def show(self) -> None:
        self.open, self.selected = True, 0

    def handle_key(self, key: int) -> str | None:
        """Returns the chosen action ('resume', 'restart', ...) or None. Esc / P resume."""
        if key in (pygame.K_UP, pygame.K_w):
            self.selected = (self.selected - 1) % len(ITEMS)
        elif key in (pygame.K_DOWN, pygame.K_s):
            self.selected = (self.selected + 1) % len(ITEMS)
        elif key in (pygame.K_RETURN, pygame.K_SPACE, pygame.K_KP_ENTER):
            return ITEMS[self.selected][0]
        elif key in (pygame.K_ESCAPE, pygame.K_p):
            return "resume"
        return None

    def draw(self, surface: pygame.Surface, renderer, area: pygame.Rect, subtitle: str = "") -> None:
        f, t = renderer.fonts, renderer.text
        dim = pygame.Surface(area.size, pygame.SRCALPHA)
        dim.fill(config.COLOR_OVERLAY)
        surface.blit(dim, area.topleft)
        card = pygame.Rect(0, 0, config.PAUSE_CARD_W, 120 + len(ITEMS) * config.PAUSE_ROW_H)
        card.center = area.center
        panel(surface, card, alpha=config.CARD_ALPHA)
        pygame.draw.rect(surface, config.COLOR_ACCENT, (card.x, card.y, card.width, 4), border_radius=3)
        blit_text(surface, t, f.title, "Paused", config.COLOR_TEXT, (card.centerx, card.y + 34), anchor="center")
        if subtitle:
            blit_text(surface, t, f.small, subtitle, config.COLOR_TEXT_DIM, (card.centerx, card.y + 60),
                      anchor="center")
        y = card.y + 80
        for i, (_, label) in enumerate(ITEMS):
            active = i == self.selected
            row = pygame.Rect(card.x + 24, y, card.width - 48, config.PAUSE_ROW_H - 8)
            if active:
                pygame.draw.rect(surface, config.COLOR_ROW_ACTIVE, row, border_radius=row.height // 2)
                pygame.draw.rect(surface, config.COLOR_ACCENT, row, 2, border_radius=row.height // 2)
            blit_text(surface, t, f.body_bold if active else f.body, label,
                      config.COLOR_TEXT if active else config.COLOR_TEXT_DIM, row.center, anchor="center")
            y += config.PAUSE_ROW_H
        hints = [("Up/Down", "select"), ("Enter", "choose"), ("Esc", "resume")]
        widths = [t.get(f.tiny, k, config.COLOR_TEXT).get_width() + 16 + t.get(f.small, d, config.COLOR_TEXT).get_width()
                  for k, d in hints]
        x = card.centerx - (sum(widths) + 18 * (len(hints) - 1)) // 2
        for (key, desc), w in zip(hints, widths):
            chip = key_chip(surface, t, f.tiny, key, (x, card.bottom - 30))
            blit_text(surface, t, f.small, desc, config.COLOR_TEXT_DIM, (chip.right + 6, chip.centery), anchor="midleft")
            x += w + 18

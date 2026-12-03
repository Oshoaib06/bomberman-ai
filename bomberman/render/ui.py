"""Fonts, cached text rendering and small drawing helpers shared by the HUD and menus."""

from __future__ import annotations

import pygame

import config

Color = tuple[int, int, int]


def load_font(size: int, bold: bool = False) -> pygame.font.Font:
    """A clean system UI font if available, else pygame's default font."""
    for name in config.UI_FONT_NAMES:
        path = pygame.font.match_font(name, bold=bold)
        if path:
            return pygame.font.Font(path, size)
    font = pygame.font.Font(None, int(size * 1.3))
    font.set_bold(bold)
    return font


class Fonts:
    def __init__(self) -> None:
        self.tiny = load_font(config.FONT_TINY)
        self.small = load_font(config.FONT_SMALL)
        self.body = load_font(config.FONT_BODY)
        self.body_bold = load_font(config.FONT_BODY, bold=True)
        self.title = load_font(config.FONT_TITLE, bold=True)
        self.banner = load_font(config.FONT_BANNER, bold=True)


class TextCache:
    """Rendering text is one of the slowest pygame calls; HUD text rarely changes,
    so every (font, text, colour) surface is rendered once and reused."""

    def __init__(self) -> None:
        self._cache: dict[tuple[int, str, Color], pygame.Surface] = {}

    def get(self, font: pygame.font.Font, text: str, color: Color) -> pygame.Surface:
        key = (id(font), text, color)
        surf = self._cache.get(key)
        if surf is None:
            if len(self._cache) > config.TEXT_CACHE_LIMIT:
                self._cache.clear()
            surf = font.render(text, True, color)
            self._cache[key] = surf
        return surf


def panel(surface: pygame.Surface, rect: pygame.Rect, color: Color = config.COLOR_PANEL,
          border: Color | None = config.COLOR_PANEL_BORDER, radius: int = config.UI_RADIUS,
          alpha: int = 255) -> None:
    """Rounded card, optionally translucent."""
    if alpha < 255:
        layer = pygame.Surface(rect.size, pygame.SRCALPHA)
        pygame.draw.rect(layer, (*color, alpha), layer.get_rect(), border_radius=radius)
        if border:
            pygame.draw.rect(layer, (*border, alpha), layer.get_rect(), 1, border_radius=radius)
        surface.blit(layer, rect.topleft)
        return
    pygame.draw.rect(surface, color, rect, border_radius=radius)
    if border:
        pygame.draw.rect(surface, border, rect, 1, border_radius=radius)


def blit_text(surface: pygame.Surface, cache: TextCache, font: pygame.font.Font, text: str,
              color: Color, pos: tuple[int, int], anchor: str = "topleft") -> pygame.Rect:
    surf = cache.get(font, text, color)
    rect = surf.get_rect(**{anchor: pos})
    surface.blit(surf, rect)
    return rect


def key_chip(surface: pygame.Surface, cache: TextCache, font: pygame.font.Font, key: str,
             pos: tuple[int, int]) -> pygame.Rect:
    """A small rounded 'keyboard key' label."""
    text = cache.get(font, key, config.COLOR_TEXT)
    rect = pygame.Rect(pos, (max(text.get_width() + 10, config.KEY_CHIP_MIN_WIDTH), text.get_height() + 4))
    pygame.draw.rect(surface, config.COLOR_KEY_CHIP, rect, border_radius=4)
    pygame.draw.rect(surface, config.COLOR_PANEL_BORDER, rect, 1, border_radius=4)
    surface.blit(text, text.get_rect(center=rect.center))
    return rect


def bar(surface: pygame.Surface, rect: pygame.Rect, fraction: float, color: Color) -> None:
    """Thin progress bar (e.g. decision time vs. budget)."""
    pygame.draw.rect(surface, config.COLOR_BAR_BG, rect, border_radius=rect.height // 2)
    filled = rect.copy()
    filled.width = max(rect.height, int(rect.width * max(0.0, min(1.0, fraction))))
    pygame.draw.rect(surface, color, filled, border_radius=rect.height // 2)

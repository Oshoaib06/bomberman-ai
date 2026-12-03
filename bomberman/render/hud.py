"""Side panel: player status, one card per enemy with live AI stats, controls hint."""

from __future__ import annotations

import pygame

import config
from ai.controller import EnemyController
from game.state import GameState
from render import sprites
from render.ui import Fonts, TextCache, bar, blit_text, key_chip, panel

CONTROLS = [
    ("WASD", "move"), ("Space", "bomb"),
    ("E", "kick bomb"), ("Esc / P", "pause menu"),
    ("R", "restart"), ("N", "next level (won)"),
    ("M", "main menu"), ("O", "audio settings"),
    ("F4", "mute / unmute"), ("H", "close help"),
    ("F1", "AI overlay"), ("F2", "freeze (debug)"),
    (".", "step (frozen)"), ("Tab", "select enemy"),
    ("F3", "swap algorithm"),
]


POWERUP_LEGEND = [
    ("bomb", "Bomb", "+1 bomb at a time"),
    ("range", "Fire", "+1 blast range"),
    ("speed", "Speed", "move faster"),
    ("kick", "Kick", "E: kick a bomb"),
]


class Hud:
    def __init__(self, fonts: Fonts, text: TextCache, bank: sprites.SpriteBank) -> None:
        self.fonts = fonts
        self.text = text
        self.thumbs = {kind: bank.thumbnail(kind, config.HUD_THUMB) for kind in bank.enemies}

    def draw(self, surface: pygame.Surface, area: pygame.Rect, state: GameState,
             controller: EnemyController | None, selected: int | None, level: int | None,
             fps: float | None) -> None:
        f, t = self.fonts, self.text
        pygame.draw.rect(surface, config.COLOR_HUD_BG, area)
        pygame.draw.line(surface, config.COLOR_PANEL_BORDER, area.topleft, area.bottomleft, 1)
        pad = config.HUD_PADDING
        x, y = area.x + pad, area.y + pad
        width = area.width - 2 * pad

        # Title
        r = blit_text(surface, t, f.title, "BOMBERMAN", config.COLOR_TEXT, (x, y))
        blit_text(surface, t, f.title, "AI", config.COLOR_ACCENT, (r.right + 6, y))
        y = r.bottom + 2
        if level is not None:
            subtitle = f"Level {level}/{max(config.LEVELS)}  ·  {config.LEVEL_NAMES.get(level, '')}"
        else:
            subtitle = f"Custom game  ·  seed {state.seed}"
        blit_text(surface, t, f.small, subtitle, config.COLOR_TEXT_DIM, (x, y))
        y += config.HUD_SECTION_GAP + 10

        # Player card
        card = pygame.Rect(x, y, width, config.HUD_PLAYER_CARD_H)
        panel(surface, card)
        p = state.player
        hx = card.x + 18
        for i in range(config.PLAYER_LIVES):
            color = config.COLOR_HEART if i < p.lives else config.COLOR_HEART_EMPTY
            sprites.draw_heart_icon(surface, (hx + i * 26, card.y + 20), 9, color)
        r = blit_text(surface, t, f.body_bold, f"{state.score:,}", config.COLOR_ACCENT,
                      (card.right - 12, card.y + 20), anchor="midright")
        blit_text(surface, t, f.tiny, "SCORE", config.COLOR_TEXT_DIM, (r.left - 6, card.y + 21), anchor="midright")
        speed = config.PLAYER_MOVE_TICKS - p.move_ticks + 1
        chips = [
            (sprites.draw_bomb_icon, f"{state.player_bomb_count()}/{p.max_bombs}", True),
            (sprites.draw_flame_icon, str(p.bomb_range), True),
            (sprites.draw_bolt_icon, str(speed), True),
            (sprites.draw_boot_icon, "", p.can_kick),
        ]
        widths = [74, 66, 66, 66]
        x0 = card.x + 8
        for (icon, value, owned), w in zip(chips, widths):
            chip = pygame.Rect(x0, card.y + 38, w - 6, 28)
            x0 += w
            pygame.draw.rect(surface, config.COLOR_CHIP, chip, border_radius=6)
            icon(surface, (chip.x + 16 if value else chip.centerx, chip.centery), 7)
            if value:
                blit_text(surface, t, f.body_bold, value, config.COLOR_TEXT, (chip.x + 30, chip.centery),
                          anchor="midleft")
            if not owned:      # ability not collected yet: greyed out
                veil = pygame.Surface(chip.size, pygame.SRCALPHA)
                veil.fill((*config.COLOR_CHIP, config.LOCKED_ALPHA))
                surface.blit(veil, chip.topleft)
        y = card.bottom + config.HUD_SECTION_GAP

        # Enemy cards
        alive = len(state.living_enemies())
        blit_text(surface, t, f.small, "ENEMIES", config.COLOR_TEXT_DIM, (x, y))
        blit_text(surface, t, f.small, f"{alive}/{len(state.enemies)} left", config.COLOR_TEXT_DIM,
                  (x + width, y), anchor="topright")
        y += 22
        footer_top = area.bottom - pad - config.HUD_FOOTER_H
        for enemy in state.enemies:
            if y + config.HUD_ENEMY_CARD_H > footer_top:
                break
            self._enemy_card(surface, pygame.Rect(x, y, width, config.HUD_ENEMY_CARD_H), enemy,
                             controller, enemy.id == selected)
            y += config.HUD_ENEMY_CARD_H + 6
        if not state.enemies:
            blit_text(surface, t, f.small, "No enemies - sandbox mode", config.COLOR_TEXT_DIM, (x, y))
            y += 22

        # Power-up legend, anchored just above the footer (skipped if the enemy list needs the room).
        legend_h = 22 + len(POWERUP_LEGEND) * config.HUD_LEGEND_ROW_H
        legend_top = footer_top - legend_h - 6
        if y + 4 <= legend_top:
            self._powerup_legend(surface, x, legend_top, width)

        # Footer
        fy = area.bottom - pad - 22
        chip = key_chip(surface, t, f.tiny, "H", (x, fy))
        blit_text(surface, t, f.small, "controls", config.COLOR_TEXT_DIM, (chip.right + 6, chip.centery),
                  anchor="midleft")
        right = f"{state.tick / config.TICK_RATE:.0f} s"
        if fps is not None:
            right += f"  ·  {fps:.0f} FPS"
        blit_text(surface, t, f.small, right, config.COLOR_TEXT_DIM, (x + width, chip.centery), anchor="midright")

    def _powerup_legend(self, surface: pygame.Surface, x: int, y: int, width: int) -> None:
        """'POWER-UPS' section: each badge icon next to what it does."""
        f, t = self.fonts, self.text
        blit_text(surface, t, f.small, "POWER-UPS", config.COLOR_TEXT_DIM, (x, y))
        y += 22
        size = config.HUD_LEGEND_ICON
        for kind, name, effect in POWERUP_LEGEND:
            badge = pygame.Rect(x, y + (config.HUD_LEGEND_ROW_H - size) // 2 - 2, size, size)
            pygame.draw.rect(surface, config.POWERUP_COLORS[kind], badge, border_radius=6)
            pygame.draw.circle(surface, config.COLOR_BADGE_ICON_BG, badge.center, size // 2 - 1)
            sprites.POWERUP_ICONS[kind](surface, badge.center, size // 3)
            blit_text(surface, t, f.body_bold, name, config.COLOR_TEXT, (badge.right + 10, badge.centery),
                      anchor="midleft")
            blit_text(surface, t, f.small, effect, config.COLOR_TEXT_DIM, (badge.right + 70, badge.centery),
                      anchor="midleft")
            y += config.HUD_LEGEND_ROW_H

    def _enemy_card(self, surface: pygame.Surface, rect: pygame.Rect, enemy, controller,
                    selected: bool) -> None:
        f, t = self.fonts, self.text
        color = config.ENEMY_COLORS.get(enemy.kind, config.ENEMY_DEFAULT_COLOR)
        panel(surface, rect, border=color if selected else config.COLOR_PANEL_BORDER)
        if selected:
            pygame.draw.rect(surface, color, (rect.x, rect.y + 8, 3, rect.height - 16), border_radius=2)
        thumb = self.thumbs.get(enemy.kind) or self.thumbs["random"]
        if not enemy.alive:
            thumb = thumb.copy()
            thumb.set_alpha(config.DEAD_ALPHA)
        surface.blit(thumb, (rect.x + 8, rect.centery - thumb.get_height() // 2))
        tx = rect.x + 14 + config.HUD_THUMB
        name_color = config.COLOR_TEXT if enemy.alive else config.COLOR_TEXT_DIM
        r = blit_text(surface, t, f.body_bold, enemy.kind.capitalize(), name_color, (tx, rect.y + 6))
        brain = controller.brains.get(enemy.id) if controller else None
        if brain:
            blit_text(surface, t, f.small, brain.algorithm, color if enemy.alive else config.COLOR_TEXT_DIM,
                      (r.right + 8, r.centery), anchor="midleft")
        if not enemy.alive:
            blit_text(surface, t, f.small, "defeated", config.COLOR_TEXT_DIM, (tx, rect.y + 28))
            return
        if brain:
            st = brain.last
            detail = f"{st.nodes_expanded} nodes  ·  {st.time_ms:.2f} ms"
            blit_text(surface, t, f.small, detail, config.COLOR_TEXT_DIM, (tx, rect.y + 26))
            label = config.MODE_LABELS.get(brain.mode, "")
            if label:
                blit_text(surface, t, f.tiny, label, config.MODE_COLORS.get(brain.mode, config.COLOR_TEXT_DIM),
                          (rect.right - 8, rect.y + 28), anchor="topright")
            bar(surface, pygame.Rect(tx, rect.bottom - 8, rect.right - tx - 12, 3),
                st.time_ms / config.EXPECTIMAX_TIME_BUDGET_MS, color)

    def draw_help(self, surface: pygame.Surface, board: pygame.Rect) -> None:
        """Controls card shown over the board while H is toggled on."""
        f, t = self.fonts, self.text
        rows = (len(CONTROLS) + 1) // 2
        dim = pygame.Surface(board.size, pygame.SRCALPHA)
        dim.fill(config.COLOR_OVERLAY)
        surface.blit(dim, board.topleft)
        card = pygame.Rect(0, 0, config.HELP_CARD_W, 70 + rows * 30)
        card.center = board.center
        panel(surface, card, alpha=config.CARD_ALPHA)
        blit_text(surface, t, f.body_bold, "Controls", config.COLOR_TEXT, (card.x + 20, card.y + 16))
        col_w = (card.width - 40) // 2
        for i, (key, desc) in enumerate(CONTROLS):
            cx = card.x + 20 + (i % 2) * col_w
            cy = card.y + 52 + (i // 2) * 30
            chip = key_chip(surface, t, f.tiny, key, (cx, cy))
            blit_text(surface, t, f.small, desc, config.COLOR_TEXT_DIM, (max(cx + 62, chip.right + 8), chip.centery),
                      anchor="midleft")

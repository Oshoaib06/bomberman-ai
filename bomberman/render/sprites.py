"""Original pixel-art sprites, defined as 16x16 character grids and built once at startup.

Each character is a palette key ('.' = transparent). Sprites are scaled up with
nearest-neighbour so they stay crisp, and cached as pygame Surfaces, so drawing a
character costs a single blit per frame.
"""

from __future__ import annotations

import pygame

import config

SPRITE_PIXELS = 16

PALETTE: dict[str, tuple[int, int, int]] = {
    "K": (24, 22, 34),      # outline
    "W": (246, 246, 250),   # white
    "w": (196, 202, 222),   # white shade
    "L": (255, 255, 255),   # highlight
    "B": (64, 150, 255),    # visor
    "b": (176, 228, 255),   # visor shine
    "U": (52, 96, 210),     # suit
    "u": (34, 62, 150),     # suit shade
    "R": (232, 64, 64),     # red
    "r": (150, 30, 44),     # red shade
    "Y": (252, 214, 64),    # yellow
    "y": (206, 150, 34),    # yellow shade
    "O": (248, 140, 44),    # orange
    "H": (76, 128, 244),    # blue
    "h": (40, 70, 172),     # blue shade
    "P": (172, 96, 226),    # purple
    "p": (108, 52, 160),    # purple shade
    "M": (255, 96, 150),    # pink
    "G": (150, 152, 166),   # grey
    "g": (96, 98, 112),     # grey shade
}

# --------------------------------------------------------------------------- player
# The player is assembled from a head (rows 0-7), a torso (rows 8-11) and legs (rows 12-15),
# so the walk cycle can swing the arms and lift a boot independently.
_HEAD_FRONT = [
    "................",
    ".....KKKKKK.....",
    "....KWWWWWWK....",
    "...KWWWWWWWwK...",
    "...KWKKKKKKwK...",
    "...KWKbBBBKwK...",
    "...KWKBBBBKwK...",
    "...KwwKKKKwwK...",
]
_HEAD_BACK = [
    "................",
    ".....KKKKKK.....",
    "....KWWWWWWK....",
    "...KWWWWWWWwK...",
    "...KWWWWWWWwK...",
    "...KWWWWWWwwK...",
    "...KwWWWWWwwK...",
    "...KKwwwwwwKK...",
]
# Torsos: arms at rest, left hand raised (right lowered), right hand raised (left lowered).
_TORSO_FRONT = {
    "rest":  ["....KKUUUUKK....", "...KUURRRRUUK...", "..KWKURRRRuKWK..", "..KKKUUUUUuKKK.."],
    "left":  ["....KKUUUUKK....", "..KWKURRRRUUK...", "...KUURRRRuUK...", "...KKUUUUUuKWK.."],
    "right": ["....KKUUUUKK....", "...KUURRRRUKWK..", "...KUURRRRuUK...", "..KWKUUUUUuKK..."],
}
_TORSO_BACK = {
    "rest":  ["....KKUUUUKK....", "...KUUGGGGUUK...", "..KWKUGGGGuKWK..", "..KKKuUUUUuKKK.."],
    "left":  ["....KKUUUUKK....", "..KWKUGGGGUUK...", "...KUUGGGGuUK...", "...KKuUUUUuKWK.."],
    "right": ["....KKUUUUKK....", "...KUUGGGGUKWK..", "...KUUGGGGuUK...", "..KWKuUUUUuKK..."],
}
# Legs: standing, left boot lifted, right boot lifted (a gap keeps the legs readable).
_LEGS_FRONT = {
    "stand": ["....KUUKKUuK....", "....KuuKKuuK....", "...KKKK..KKKK...", "................"],
    "left":  ["....KUUKKUuK....", "...KKKK.KuuK....", ".........KKKK...", "................"],
    "right": ["....KUUKKUuK....", "....KuuK.KKKK...", "...KKKK.........", "................"],
}
_PLAYER_SIDE_TOP = [
    "................",
    ".....KKKKKK.....",
    "....KWWWWWWK....",
    "...KWWWWWWWWK...",
    "...KWWWWKKKKK...",
    "...KWWWKbBBBK...",
    "...KwWWKBBBBK...",
    "...KwwwwKKKKK...",
    "....KKUUUUKK....",
    "....KGUURRUK....",
    "....KGUURRWK....",
    "....KKUUUUuK....",
]
_LEGS_SIDE = [
    [
        ".....KUUUuK.....",
        ".....KuuuuK.....",
        ".....KKKKKKK....",
        "................",
    ],
    [
        ".....KUUKuK.....",
        "....KuK..KuK....",
        "....KK....KKK...",
        "................",
    ],
]

# --------------------------------------------------------------------------- enemies
# Sprinter: a quick yellow chick-bug.
_SPRINTER = [
    "........KYK.....",
    ".......KYK......",
    "......KKKK......",
    "....KKYYYYKK....",
    "...KYYLLYYYYK...",
    "..KYYYYYYYYYYK..",
    "..KYWWKYYWWKYK..",
    "..KYWKKYYWKKYK..",
    "..KYYYYYYYYYYK..",
    "..KYyOOOOOOyyK..",
    "..KYyyOOOOyyyK..",
    "...KyyyyyyyyK...",
    "....KKKKKKKK....",
]
_SPRINTER_FEET = [
    ["....KOK..KOK....", "...KOOK..KOOK...", "................"],
    ["...KOK....KOK...", "..KOOK....KOOK..", "................"],
]

# Hunter: a horned red brute.
_HUNTER = [
    "..KK........KK..",
    "..KWK......KWK..",
    "...KWKKKKKKWK...",
    "...KRRRRRRRRK...",
    "..KRRLRRRRRRrK..",
    "..KRKKRRRRKKrK..",
    "..KRWWKRRKWWrK..",
    "..KRWKKRRKKWrK..",
    "..KRRRRRRRRRrK..",
    "..KRKWKWKWKWrK..",
    "..KRrKKKKKKrrK..",
    "...KrrrrrrrrK...",
    "....KKrrrrKK....",
]
_HUNTER_FEET = [
    ["....KrK..KrK....", "...KKKK..KKKK...", "................"],
    ["...KrK....KrK...", "..KKKK....KKKK..", "................"],
]

# Strategist: a one-eyed blue spectre.
_STRATEGIST = [
    "................",
    "......KKKK......",
    "....KKHHHHKK....",
    "...KHHHHHHHHK...",
    "..KHHLHHHHHHhK..",
    "..KHHHKKKKHHhK..",
    "..KHHKWWWbKHhK..",
    "..KHHKWKKWKHhK..",
    "..KHHKWWWWKHhK..",
    "..KHHHKKKKHHhK..",
    "..KHHHHHHHHHhK..",
    "..KHHHHHHHHhhK..",
    "..KhHHhHHhHHhK..",
]
_STRATEGIST_TAIL = [
    ["..KhhKhhKhhKhK..", "...K..K..K..K...", "................"],
    ["..KhKhhKhhKhhK..", "..K..K..K..K....", "................"],
]

# Minimax: a purple robot.
_MINIMAX_TOP = [
    ".......KKK......",
    ".......KMK......",
    "........K.......",
    "...KKKKKKKKKK...",
    "...KPPPPPPPpK...",
    "...KPKKKKKKpK...",
]
_MINIMAX_EYES = ["...KPKMKKMKpK...", "...KPKKKKKKpK..."]   # open / blinking
_MINIMAX_BOTTOM = [
    "...KPKKKKKKpK...",
    "...KPPPPPPPpK...",
    "...KPGKGKGKpK...",
    "...KppppppppK...",
    "...KKKKKKKKKK...",
]
_MINIMAX_TREADS = [
    ["....KGK..KGK....", "...KGGK..KGGK...", "...KKKK..KKKK..."],
    ["....KgK..KgK....", "...KggK..KggK...", "...KKKK..KKKK..."],
]

# Grey palette swap for the random-move test enemy.
_GREY_SWAP = {"Y": "G", "y": "g", "O": "W", "L": "W"}


def _swap(rows: list[str], mapping: dict[str, str]) -> list[str]:
    return ["".join(mapping.get(c, c) for c in row) for row in rows]


def _pad(rows: list[str]) -> list[str]:
    """Pad to 16 rows at the top so feet stay on the bottom of the tile."""
    return ["." * SPRITE_PIXELS] * (SPRITE_PIXELS - len(rows)) + rows


def enemy_frames(kind: str) -> list[list[str]]:
    """The two animation frames (as character grids) of an enemy kind."""
    if kind == "sprinter":
        return [_pad(_SPRINTER + f) for f in _SPRINTER_FEET]
    if kind == "hunter":
        return [_pad(_HUNTER + f) for f in _HUNTER_FEET]
    if kind == "strategist":
        return [_pad(_STRATEGIST + f) for f in _STRATEGIST_TAIL]
    if kind == "minimax":
        return [_pad(_MINIMAX_TOP + [eyes] + _MINIMAX_BOTTOM + treads)
                for eyes, treads in zip(_MINIMAX_EYES, _MINIMAX_TREADS)]
    return [_pad(_swap(_SPRINTER, _GREY_SWAP) + _swap(f, _GREY_SWAP)) for f in _SPRINTER_FEET]


def player_frames() -> dict[str, list[list[str]]]:
    """Walk cycles per facing: 'down', 'up', 'right' ('left' is mirrored at build time)."""
    def cycle(head: list[str], torsos: dict[str, list[str]]) -> list[list[str]]:
        # Contact, left step (right arm swings up), contact, right step (left arm up).
        return [
            head + torsos["rest"] + _LEGS_FRONT["stand"],
            head + torsos["right"] + _LEGS_FRONT["left"],
            head + torsos["rest"] + _LEGS_FRONT["stand"],
            head + torsos["left"] + _LEGS_FRONT["right"],
        ]

    side = [_PLAYER_SIDE_TOP + legs for legs in _LEGS_SIDE]
    return {
        "down": cycle(_HEAD_FRONT, _TORSO_FRONT),
        "up": cycle(_HEAD_BACK, _TORSO_BACK),
        "right": [side[0], side[1], side[0], side[1]],
    }


# --------------------------------------------------------------------------- building
def build_surface(rows: list[str], scale: int, palette: dict[str, tuple[int, int, int]] = PALETTE,
                  ) -> pygame.Surface:
    """Turn a character grid into a scaled, per-pixel-alpha Surface."""
    height, width = len(rows), len(rows[0])
    small = pygame.Surface((width, height), pygame.SRCALPHA)
    for y, row in enumerate(rows):
        if len(row) != width:
            raise ValueError(f"sprite row {y} has length {len(row)}, expected {width}")
        for x, char in enumerate(row):
            if char != ".":
                small.set_at((x, y), palette[char])
    return pygame.transform.scale(small, (width * scale, height * scale))


def silhouette(surface: pygame.Surface, color: tuple[int, int, int]) -> pygame.Surface:
    """Same shape as `surface`, filled with one colour (used for hit/death flashes)."""
    mask = pygame.mask.from_surface(surface)
    return mask.to_surface(setcolor=(*color, 255), unsetcolor=(0, 0, 0, 0))


class SpriteBank:
    """All character sprites, pre-built at the tile scale."""

    def __init__(self, tile: int) -> None:
        scale = max(1, tile // SPRITE_PIXELS)
        self.size = SPRITE_PIXELS * scale
        self.player: dict[str, list[pygame.Surface]] = {}
        for facing, frames in player_frames().items():
            self.player[facing] = [build_surface(f, scale) for f in frames]
        self.player["left"] = [pygame.transform.flip(s, True, False) for s in self.player["right"]]
        self.player_flash = silhouette(self.player["down"][0], config.COLOR_FLASH)

        self.enemies: dict[str, list[pygame.Surface]] = {}
        self.enemies_left: dict[str, list[pygame.Surface]] = {}
        self.enemy_flash: dict[str, pygame.Surface] = {}
        for kind in [*config.ENEMY_COLORS, "random"]:
            frames = [build_surface(f, scale) for f in enemy_frames(kind)]
            self.enemies[kind] = frames
            self.enemies_left[kind] = [pygame.transform.flip(s, True, False) for s in frames]
            self.enemy_flash[kind] = silhouette(frames[0], config.COLOR_FLASH)

    def enemy(self, kind: str, frame: int, facing_left: bool) -> pygame.Surface:
        frames = (self.enemies_left if facing_left else self.enemies).get(kind) or self.enemies["random"]
        return frames[frame % len(frames)]

    def thumbnail(self, kind: str, size: int) -> pygame.Surface:
        frames = self.enemies.get(kind) or self.enemies["random"]
        return pygame.transform.smoothscale(frames[0], (size, size))


# --------------------------------------------------------------------------- vector icons
def draw_bomb_icon(surface: pygame.Surface, center: tuple[int, int], radius: int) -> None:
    cx, cy = center
    pygame.draw.circle(surface, config.COLOR_BOMB, (cx, cy + radius // 6), radius)
    pygame.draw.circle(surface, config.COLOR_BOMB_SHINE, (cx - radius // 3, cy - radius // 6),
                       max(1, radius // 4))
    pygame.draw.line(surface, config.COLOR_FUSE_ROPE, (cx + radius // 2, cy - radius // 2),
                     (cx + radius, cy - radius), max(1, radius // 4))
    pygame.draw.circle(surface, config.COLOR_FUSE, (cx + radius, cy - radius), max(1, radius // 4))


def draw_flame_icon(surface: pygame.Surface, center: tuple[int, int], radius: int) -> None:
    cx, cy = center

    def drop(r: float, color: tuple[int, int, int]) -> None:
        """Teardrop: a circle for the round bottom plus a triangle for the tip."""
        base_y = cy + r * 0.3
        pygame.draw.circle(surface, color, (cx, int(base_y)), int(r * 0.72))
        pygame.draw.polygon(surface, color, [(cx - r * 0.7, base_y - r * 0.15), (cx, cy - r * 1.1),
                                             (cx + r * 0.7, base_y - r * 0.15)])

    drop(radius, config.COLOR_FLAME_OUTER)
    drop(radius * 0.55, config.COLOR_FLAME_INNER)


def draw_bolt_icon(surface: pygame.Surface, center: tuple[int, int], radius: int,
                   color: tuple[int, int, int] = config.COLOR_BOLT) -> None:
    cx, cy = center
    r = radius
    points = [(cx + 0.2 * r, cy - 1.1 * r), (cx - 0.6 * r, cy + 0.15 * r), (cx - 0.05 * r, cy + 0.15 * r),
              (cx - 0.25 * r, cy + 1.1 * r), (cx + 0.6 * r, cy - 0.2 * r), (cx + 0.05 * r, cy - 0.2 * r)]
    pygame.draw.polygon(surface, color, points)


def draw_heart_icon(surface: pygame.Surface, center: tuple[int, int], radius: int,
                    color: tuple[int, int, int]) -> None:
    cx, cy = center
    r = radius
    pygame.draw.circle(surface, color, (int(cx - r * 0.45), int(cy - r * 0.2)), int(r * 0.55))
    pygame.draw.circle(surface, color, (int(cx + r * 0.45), int(cy - r * 0.2)), int(r * 0.55))
    pygame.draw.polygon(surface, color, [(cx - r, cy - r * 0.05), (cx + r, cy - r * 0.05), (cx, cy + r)])


def draw_boot_icon(surface: pygame.Surface, center: tuple[int, int], radius: int) -> None:
    """Kick power-up: a boot (shaft, rounded toe, dark sole, laces)."""
    cx, cy = center
    r = radius
    shaft = pygame.Rect(int(cx - 0.6 * r), int(cy - 1.0 * r), int(0.85 * r), int(1.4 * r))
    foot = pygame.Rect(int(cx - 0.6 * r), int(cy - 0.05 * r), int(1.65 * r), int(0.8 * r))
    for rect, rad in ((shaft, max(1, r // 4)), (foot, max(2, int(r * 0.4)))):
        pygame.draw.rect(surface, config.COLOR_OUTLINE, rect.inflate(2, 2), border_radius=rad)
    pygame.draw.rect(surface, config.COLOR_BOOT, shaft, border_radius=max(1, r // 4))
    pygame.draw.rect(surface, config.COLOR_BOOT, foot, border_radius=max(2, int(r * 0.4)))
    pygame.draw.rect(surface, config.COLOR_OUTLINE, (foot.x, foot.bottom - max(2, r // 4), foot.width,
                                                     max(2, r // 4)))
    for i in range(2):
        y = int(cy - 0.6 * r + i * 0.4 * r)
        pygame.draw.line(surface, config.COLOR_BOOT_LACE, (shaft.x + 2, y), (shaft.right - 3, y), max(1, r // 6))


POWERUP_ICONS = {"bomb": draw_bomb_icon, "range": draw_flame_icon, "speed": draw_bolt_icon,
                 "kick": draw_boot_icon}

"""Tile types of the static grid."""

from __future__ import annotations

from enum import IntEnum


class Tile(IntEnum):
    EMPTY = 0
    HARD_WALL = 1   # indestructible
    SOFT_WALL = 2   # destroyed by explosions, may hide a power-up

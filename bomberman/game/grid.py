"""The static tile grid: walls and walkability.

Bombs, flames and entities live in `GameState`; the grid only knows tiles.
Positions are `(x, y)` tuples, x = column, y = row, (0, 0) = top-left.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterator, Sequence

from game.tiles import Tile

Pos = tuple[int, int]

# Fixed neighbour order (UP, DOWN, LEFT, RIGHT) keeps every search deterministic.
DIRECTIONS: tuple[Pos, ...] = ((0, -1), (0, 1), (-1, 0), (1, 0))

_CHAR_TO_TILE = {".": Tile.EMPTY, "#": Tile.HARD_WALL, "*": Tile.SOFT_WALL}
_TILE_TO_CHAR = {tile: char for char, tile in _CHAR_TO_TILE.items()}
_serials = itertools.count(1)


class Grid:
    """A width x height grid of tiles stored row-major as `tiles[y][x]`."""

    __slots__ = ("width", "height", "tiles", "version", "serial")

    def __init__(self, width: int, height: int, tiles: list[list[Tile]] | None = None) -> None:
        self.width = width
        self.height = height
        self.tiles = tiles if tiles is not None else [[Tile.EMPTY] * width for _ in range(height)]
        self.version = 0   # bumped on every change; lets AI caches detect a modified grid
        # Unique per Grid object (never reused, unlike id()), so render caches can key on it.
        self.serial = next(_serials)

    # ------------------------------------------------------------------ construction
    @classmethod
    def classic(cls, width: int, height: int) -> Grid:
        """Border of hard walls plus a hard-wall pillar on every (even, even) cell."""
        grid = cls(width, height)
        for y in range(height):
            for x in range(width):
                border = x == 0 or y == 0 or x == width - 1 or y == height - 1
                pillar = x % 2 == 0 and y % 2 == 0
                if border or pillar:
                    grid.tiles[y][x] = Tile.HARD_WALL
        return grid

    @classmethod
    def from_strings(cls, rows: Sequence[str]) -> Grid:
        """Build a grid from text: '#' hard wall, '*' soft wall, anything else empty."""
        height = len(rows)
        width = len(rows[0])
        if any(len(row) != width for row in rows):
            raise ValueError("all rows must have the same length")
        tiles = [[_CHAR_TO_TILE.get(char, Tile.EMPTY) for char in row] for row in rows]
        return cls(width, height, tiles)

    def clone(self) -> Grid:
        copy = Grid(self.width, self.height, [row[:] for row in self.tiles])
        copy.version = self.version
        return copy

    # ------------------------------------------------------------------ queries
    def in_bounds(self, pos: Pos) -> bool:
        x, y = pos
        return 0 <= x < self.width and 0 <= y < self.height

    def get(self, pos: Pos) -> Tile:
        x, y = pos
        return self.tiles[y][x]

    def set(self, pos: Pos, tile: Tile) -> None:
        x, y = pos
        self.tiles[y][x] = tile
        self.version += 1

    def is_walkable(self, pos: Pos) -> bool:
        """True if the tile itself can be stood on (ignores bombs and entities)."""
        return self.in_bounds(pos) and self.get(pos) == Tile.EMPTY

    def neighbors(self, pos: Pos) -> list[Pos]:
        """Walkable 4-neighbours of `pos`, in the fixed order UP, DOWN, LEFT, RIGHT."""
        x, y = pos
        result = []
        for dx, dy in DIRECTIONS:
            nxt = (x + dx, y + dy)
            if self.is_walkable(nxt):
                result.append(nxt)
        return result

    def cells(self) -> Iterator[Pos]:
        for y in range(self.height):
            for x in range(self.width):
                yield (x, y)

    def count(self, tile: Tile) -> int:
        return sum(row.count(tile) for row in self.tiles)

    def to_strings(self) -> list[str]:
        return ["".join(_TILE_TO_CHAR[t] for t in row) for row in self.tiles]

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Grid) and self.tiles == other.tiles

    def __repr__(self) -> str:
        return "Grid(\n  " + "\n  ".join(self.to_strings()) + "\n)"

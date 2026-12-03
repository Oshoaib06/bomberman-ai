"""Uninformed and informed path search: BFS, A*, Greedy Best-First.

All three share one interface so they can be compared directly:

* `neighbors(pos, steps)` yields the cells reachable in one move from `pos`, where `steps`
  is how many moves it took to reach `pos` (lets callers reject cells that will be on fire
  at the moment we would arrive).
* Every search returns a `SearchResult` with the path, the number of expanded nodes and the
  expansion order (for the debug overlay).
"""

from __future__ import annotations

import heapq
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

import config
from ai.heuristics import manhattan
from game.grid import Pos

NeighborFn = Callable[[Pos, int], Iterable[Pos]]
CostFn = Callable[[Pos, int], float]          # cost of entering `pos` as move number `steps`
Heuristic = Callable[[Pos, Pos], float]


@dataclass
class SearchResult:
    path: list[Pos] = field(default_factory=list)      # start .. end, inclusive
    nodes_expanded: int = 0
    explored: list[Pos] = field(default_factory=list)  # nodes in expansion order
    found: bool = False                                 # False => path leads to the closest node

    @property
    def length(self) -> int:
        """Number of moves in the path (0 if the path is just the start, -1 if empty)."""
        return len(self.path) - 1


def reconstruct_path(parents: dict[Pos, Pos | None], end: Pos) -> list[Pos]:
    path = [end]
    while parents[path[-1]] is not None:
        path.append(parents[path[-1]])  # type: ignore[arg-type]
    path.reverse()
    return path


# --------------------------------------------------------------------------- BFS
def bfs(
    start: Pos,
    goal_test: Callable[[Pos, int], bool],
    neighbors: NeighborFn,
    max_nodes: int = config.SEARCH_MAX_NODES,
) -> SearchResult:
    """Breadth-First Search: expand nodes in FIFO order, i.e. by number of moves.

    The first node that passes `goal_test` is therefore one with the fewest moves.
    Used for the danger-escape planner (goal = any safe cell) and for distances.
    """
    parents: dict[Pos, Pos | None] = {start: None}
    depth = {start: 0}
    frontier = deque([start])
    result = SearchResult()
    while frontier and result.nodes_expanded < max_nodes:
        node = frontier.popleft()
        result.nodes_expanded += 1
        result.explored.append(node)
        if goal_test(node, depth[node]):
            result.path = reconstruct_path(parents, node)
            result.found = True
            return result
        for nxt in neighbors(node, depth[node]):
            if nxt not in parents:
                parents[nxt] = node
                depth[nxt] = depth[node] + 1
                frontier.append(nxt)
    return result


def bfs_distances(start: Pos, neighbors: Callable[[Pos], Iterable[Pos]],
                  max_depth: int | None = None) -> dict[Pos, int]:
    """BFS flood fill: number of moves from `start` to every reachable cell (up to `max_depth`)."""
    dist = {start: 0}
    frontier = deque([start])
    while frontier:
        node = frontier.popleft()
        d = dist[node]
        if max_depth is not None and d >= max_depth:
            continue
        for nxt in neighbors(node):
            if nxt not in dist:
                dist[nxt] = d + 1
                frontier.append(nxt)
    return dist


# --------------------------------------------------------------------------- best-first family
def _best_first(
    start: Pos,
    goal: Pos,
    neighbors: NeighborFn,
    priority: Callable[[float, Pos], float],
    cost_fn: CostFn,
    heuristic: Heuristic,
    max_nodes: int,
    reparent: bool = True,
) -> SearchResult:
    """Shared engine: pop the frontier node with the lowest `priority(g, node)`.

    Nodes are closed when expanded; ties are broken by lower heuristic, then FIFO.
    With `reparent=False` a node keeps the parent it was first discovered from.
    If the goal is unreachable the path leads to the explored node closest to the goal.
    """
    parents: dict[Pos, Pos | None] = {start: None}
    g = {start: 0.0}
    steps = {start: 0}
    counter = 0
    frontier = [(priority(0.0, start), heuristic(start, goal), counter, start)]
    closed: set[Pos] = set()
    result = SearchResult()
    best = start
    while frontier and result.nodes_expanded < max_nodes:
        _, h, _, node = heapq.heappop(frontier)
        if node in closed:
            continue
        closed.add(node)
        result.nodes_expanded += 1
        result.explored.append(node)
        if node == goal:
            result.path = reconstruct_path(parents, node)
            result.found = True
            return result
        if (h, g[node]) < (heuristic(best, goal), g[best]):
            best = node
        for nxt in neighbors(node, steps[node]):
            if nxt in closed:
                continue
            new_g = g[node] + cost_fn(nxt, steps[node] + 1)
            if nxt not in g or (reparent and new_g < g[nxt]):
                g[nxt] = new_g
                steps[nxt] = steps[node] + 1
                parents[nxt] = node
                counter += 1
                heapq.heappush(frontier, (priority(new_g, nxt), heuristic(nxt, goal), counter, nxt))
    result.path = reconstruct_path(parents, best)
    return result


def unit_cost(pos: Pos, steps: int) -> float:
    return 1.0


def a_star(
    start: Pos,
    goal: Pos,
    neighbors: NeighborFn,
    cost_fn: CostFn = unit_cost,
    heuristic: Heuristic = manhattan,
    max_nodes: int = config.SEARCH_MAX_NODES,
) -> SearchResult:
    """A*: expand the node with the lowest f = g + h.

    g = path cost so far (1 per step + danger penalties), h = Manhattan distance.
    Manhattan never overestimates on a 4-connected grid with step cost >= 1, so the
    returned path is optimal.
    """
    return _best_first(start, goal, neighbors, lambda g, n: g + heuristic(n, goal),
                       cost_fn, heuristic, max_nodes)


def greedy_best_first(
    start: Pos,
    goal: Pos,
    neighbors: NeighborFn,
    heuristic: Heuristic = manhattan,
    max_nodes: int = config.SEARCH_MAX_NODES,
) -> SearchResult:
    """Greedy Best-First: expand the node with the lowest h only (ignores cost so far).

    Very fast when the straight line is open, but it can run into dead ends
    (e.g. a U-shaped wall) and returns paths that are not necessarily shortest.
    """
    return _best_first(start, goal, neighbors, lambda g, n: heuristic(n, goal),
                       unit_cost, heuristic, max_nodes, reparent=False)

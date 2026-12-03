# Bomberman AI Project — Spec for Claude Code

## Goal
Build a playable, grid-based Bomberman game in **Python 3.11+ with Pygame**. The game's focus is the **enemy AI**: each enemy type uses a different classic AI algorithm. The algorithms must be clearly separated, easy to read for a university AI course, and measurable (nodes expanded, decision time, path length).

Algorithms to implement (core): **A\***, **Greedy Best-First**, **Expectimax**, and **BFS** (BFS is used as a support algorithm: the danger-escape planner and the distance measure inside Expectimax's evaluation).
Optional stretch goal only if the core is finished and polished: **Minimax with alpha-beta**, as a comparison against Expectimax.
Do NOT implement DFS, Hill Climbing or MCTS.

## Tech constraints
- Python 3.11+, `pygame` only (no other game engines). `pytest` for tests.
- No ML libraries. All algorithms written from scratch.
- Code must be readable: type hints, docstrings on every AI function explaining the algorithm in 2–4 lines.
- The game logic must be **separate from rendering**, so AI can simulate future states without drawing anything.

## Game rules
- Grid: 15 columns × 13 rows (outer border of hard walls, hard-wall pillars on every even (x, y) cell, like classic Bomberman).
- Tiles: `EMPTY`, `HARD_WALL` (indestructible), `SOFT_WALL` (destroyed by explosions, may drop a power-up 25% of the time).
- Movement is tile-based (one tile per move). Game runs at a fixed tick rate (e.g. 10 ticks/sec). The player moves at most one tile every 2 ticks; enemies move one tile every 3 ticks (configurable per enemy).
- Player: arrow keys / WASD to move, Space to place a bomb. Starts with 1 bomb and blast range 2.
- Bomb: explodes after 30 ticks (3 s) in a + shape up to its range; the blast stops at hard walls and stops *after* destroying the first soft wall. Explosions chain-detonate other bombs. Flames last 5 ticks.
- Power-ups: `+1 bomb`, `+1 range`, `speed up`.
- Player dies when touching an enemy or a flame. Enemies die when hit by flames.
- Win: all enemies dead. Lose: player dies (3 lives).
- Levels: procedurally generated soft walls (~60% density) with a guaranteed clear 3-cell L-shape around the player spawn and each enemy spawn. Seeded RNG so a level can be reproduced (`--seed`).

## Architecture
```
bomberman/
  main.py                 # entry point, CLI args (--seed, --enemies, --debug, --headless)
  config.py               # all constants (sizes, timings, colors, AI budgets)
  game/
    tiles.py              # Tile enum
    grid.py               # Grid class: walls, neighbors(), is_walkable()
    entities.py           # Player, Enemy, Bomb, Flame, PowerUp dataclasses
    state.py              # GameState: full snapshot + clone() + step(actions) forward model
    level_gen.py          # seeded procedural level generation
    rules.py              # explosion propagation, collisions, win/lose checks
  ai/
    base.py               # EnemyBrain abstract class: decide(state, enemy) -> Action; stats tracking
    danger.py             # danger map: for each cell, ticks until a flame reaches it (or None)
    heuristics.py         # manhattan, danger-aware cost, evaluation function for adversarial search
    search.py             # BFS, A*, Greedy Best-First (shared SearchResult type)
    adversarial.py        # Expectimax (+ optional Minimax with alpha-beta)
    registry.py           # maps names -> brain classes so enemies are configurable
  render/
    renderer.py           # draws grid, entities, HUD
    debug_overlay.py      # draws each enemy's planned path, explored nodes, danger map
  benchmark.py            # runs headless games and compares algorithms
  tests/
    test_grid.py, test_bombs.py, test_search.py, test_adversarial.py
```

### Key design rules
1. **`GameState.clone()` + `GameState.step(actions)`** must be fast and deterministic (given a seed). Expectimax (and optional Minimax) depends on it.
2. Every brain implements `decide(state, enemy) -> Action`, where `Action` is one of `UP, DOWN, LEFT, RIGHT, STAY`. Enemies do not place bombs.
3. **Danger escape (BFS)**: if an enemy is standing on a cell that will be in flames before it can leave, it overrides its normal brain and uses BFS to the nearest safe cell that it can reach in time.
4. Every brain records per-decision stats: `nodes_expanded`, `time_ms`, `path_length` (if applicable). Path-based brains also store `last_path` and `last_explored` for the debug overlay.
5. Path-finding brains **replan** every move (or every N moves, configurable) because the player moves.
6. All path-finding treats `SOFT_WALL`, `HARD_WALL` and bombs as blocked, and uses the **danger map** to avoid cells that will be in flames when the enemy arrives.

## Enemy types (one algorithm each)
| Enemy | Algorithm | Behavior |
|---|---|---|
| **Sprinter** (yellow) | **Greedy Best-First** | Expands the node closest to the player by Manhattan distance only. Fast, cheap, but takes non-optimal paths and can get fooled by walls. The "easy" enemy. |
| **Hunter** (red) | **A\*** | Optimal path to the player. Cost = 1 per step + large penalty for cells that will be in flames when the enemy arrives. Heuristic = Manhattan distance (admissible). Replans every move. The "medium" enemy. |
| **Strategist** (blue) | **Expectimax** | Depth-limited (default 4 plies: enemy, player, enemy, player). Enemy = MAX node; player = chance node with weighted probabilities (e.g. 60% move that increases distance from the enemy, 40% spread over other legal moves). Evaluation: −(BFS distance to player) − danger penalty + bonus for reducing the number of cells the player can reach (trapping). Uses move ordering and caches BFS distances per decision. The "hard" enemy that tries to corner you instead of just following you. |
| *(optional)* **Minimax** (purple) | **Minimax + alpha-beta** | Same evaluation as Strategist, but the player is a MIN node (assumes perfect play). Only for the comparison section of the report. |

BFS is not its own enemy: it powers danger escape for all enemies and the distance/reachability measures in the Expectimax evaluation.

The enemy mix per level is configurable: `--enemies sprinter,hunter,strategist`. Default level 1: 3× Sprinter. Level 2: 2× Sprinter, 2× Hunter. Level 3: 2× Hunter, 2× Strategist.

## Debug / demo features (important for presenting the project)
- `--debug` flag or **F1** key toggles the overlay: each enemy's planned path (in its color), explored nodes (faded), danger map (red tint with tick countdown).
- **F2**: pause and step one tick at a time.
- HUD side panel: for each enemy, show algorithm name, nodes expanded last decision, decision time (ms).
- **F3**: cycle the algorithm of a selected enemy live, for side-by-side comparison.

## Benchmark mode
`python benchmark.py --games 50 --seed 1` runs headless games where the player is a simple scripted bot (random-walk that avoids danger) against each enemy type alone, and outputs a CSV + printed table with:
- average ticks to catch the player, catch rate, average nodes expanded per decision, average decision time, times stuck (no progress for 20 ticks).
Also produce matplotlib charts (optional dependency) for the report.

## Tests (pytest)
- Grid generation is reproducible with a seed, and spawns are always reachable.
- Explosion propagation: stops at hard walls, destroys the first soft wall, chain reaction works.
- BFS and A* return the same path *length* on random mazes; A* expands ≤ nodes than BFS.
- Greedy returns a valid (not necessarily optimal) path, and on a hand-built "U-shaped wall" map it is longer than A*'s path.
- Expectimax value equals the probability-weighted average of children at chance nodes (hand-built tiny tree).
- Expectimax returns a legal action within its time budget (default 30 ms).
- (Optional) Minimax with alpha-beta returns the same move as plain minimax on small test states.
- Danger map correctly predicts flame cells and their timing; danger escape moves the enemy to a safe cell in time.

## Build order (do one phase at a time, run tests after each)
1. **Core game**: grid, level gen, player movement, bombs, explosions, power-ups, renderer, win/lose. Playable with no enemies.
2. **AI framework**: `EnemyBrain`, registry, danger map, BFS danger escape, stats tracking, a random-move enemy for testing.
3. **Search enemies**: Greedy Best-First and A* + debug overlay for paths/explored nodes.
4. **Adversarial**: `GameState.clone/step`, Expectimax Strategist.
5. **Levels, HUD, menus** (start screen, level select, enemy picker).
6. **Benchmark script + charts**, final README with how to run and an algorithm comparison section.
7. *(Optional)* Minimax with alpha-beta and its comparison against Expectimax.

## Code style
- Keep each algorithm in a clearly named function (e.g. `def a_star(grid, start, goal, cost_fn) -> SearchResult`) so it can be shown in the report.
- No magic numbers: everything goes in `config.py`.
- Write `README.md` with setup (`pip install -r requirements.txt`), controls, CLI flags, and a short explanation of each algorithm.

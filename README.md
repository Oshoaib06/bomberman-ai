# Bomberman AI

A grid-based Bomberman in Python + Pygame built for an AI course. Each enemy uses a
different classic algorithm, so you can compare them while playing and in a headless
benchmark: **Greedy Best-First**, **A\***, **Expectimax**, **Minimax with alpha-beta**,
and **BFS** (danger escape and distance measures).

## Setup
```
python -m venv .venv
.venv\Scripts\activate              # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt     # pygame, numpy (audio synthesis), pytest
pip install matplotlib              # optional, only for benchmark charts
```

## Run
All commands run from the `bomberman/` folder:
```
cd bomberman
python main.py                                  # start screen: campaign / custom game
python main.py --level 3                        # jump into a campaign level
python main.py --enemies hunter,strategist --seed 7 --debug
python main.py --headless --level 2 --ticks 600 # no window, a scripted bot plays
python benchmark.py --games 50 --seed 1         # algorithm comparison (CSV + charts)
```
Tests (from the project root): `pytest`

### CLI flags (`main.py`)
| Flag | Meaning |
|---|---|
| `--seed N` | level seed; the same seed always gives the same level |
| `--level 1\|2\|3\|4` | start a campaign level directly (skips the menu) |
| `--enemies a,b,c` | custom enemy mix: `sprinter`, `hunter`, `strategist`, `minimax`, `random` (max 6) |
| `--debug` | start with the debug overlay on |
| `--mute` | start with all audio muted |
| `--headless [--ticks N]` | simulate without a window; a random-walk bot plays; prints per-enemy stats |

### Controls
| Key | Action |
|---|---|
| Arrows / WASD | move |
| Space | place bomb |
| E | kick the bomb in front of you (or the one you stand on): it slides until it hits something |
| Esc / P | pause menu: resume, restart, audio settings, controls, main menu, quit |
| H | controls card (pauses the game) |
| O | audio settings: master, music and sound-effect volume, mute (pauses the game) |
| F4 | mute / unmute all audio |
| R | restart the level (same map) |
| N | after a win: next campaign level (or a new map in a custom game) |
| M | back to the main menu |
| F1 | AI debug overlay (planned paths, explored nodes, danger map with countdown, intercept target) |
| F2 / `.` | debug freeze / advance one tick while frozen |
| Tab / F3 | select an enemy (highlighted in the side panel) / swap its algorithm live |

On the result card: **R** retry, **N** next level (after a win), **M** or **Esc** main menu.
Losing window focus pauses the game.

### Campaign
Pick a level on the **Campaign** row of the start screen (Left/Right), or play them in order:
clearing a level shows a result card and **N** goes to the next one.

| Level | Name | Enemies | You start with |
|---|---|---|---|
| 1 | Warm-up | 3x Sprinter | 1 bomb, range 2 |
| 2 | The Hunt | 2x Sprinter, 2x Hunter | 2 bombs, range 2 |
| 3 | Outsmarted | 2x Hunter, 2x Strategist | 2 bombs, range 3 |
| 4 | Final Exam | Sprinter, Hunter, Strategist, Minimax | 3 bombs, range 3 |

Each level has its own map for a given seed (the seed is shown on the start screen and is the
same `--seed` the CLI takes). The starting loadout grows with the level, like power-ups you
would have collected on the way, because the enemies get much smarter.

**Score:** 100 / 200 / 300 / 300 points for a Sprinter / Hunter / Strategist / Minimax, 10 per
brick wall, 50 per power-up, and on a win a time bonus (3000 minus 15 per second) plus 500 per
life left. The best score per level is saved and shown on the start screen and the result card.

The side panel shows, for each enemy, its algorithm, the nodes expanded and the time (ms)
of its last decision (the bar is the time against the 30 ms budget), and what it is doing
right now: *wandering*, *chasing*, *cutting you off*, *lying in wait*, *CHARGING* or
*escaping*. A "!" bubble pops up when an enemy spots you, a "?" when it loses you. Cells
about to be hit by a bomb pulse red in the last second before it explodes.

### Enemy roles
Every enemy still decides with one algorithm, but each has its own speed, senses and goal,
so they play differently:

| Enemy | Algorithm | Speed | Role |
|---|---|---|---|
| Sprinter (yellow) | Greedy Best-First | fast: 1 tile / 2 ticks (as fast as you) | **Short-sighted rusher.** Only notices you within 6 tiles; otherwise wanders. Uses a tiny 40-node search, so walls fool it easily. Reacts to bombs late. |
| Hunter (red) | A* | 1 tile / 3 ticks | **Relentless tracker.** Always knows where you are and takes the optimal route around walls and blasts. |
| Strategist (blue) | Expectimax | slow: 1 tile / 4 ticks | **Cuts you off.** Looks along the direction you are moving and aims for the first cell it can reach before you (the target shows as a crosshair in the F1 overlay). Leaves a bomb's reach early. |
| Minimax (purple) | Minimax alpha-beta | 1 tile / 3 ticks | **Waits in ambush.** While you have room it hovers about 4 moves away at the spot that cuts off most of your escape routes, then charges once you are cornered or come too close. |

### How to kill enemies
Enemies are not all-knowing about your bombs. Each one only **notices** a bomb when it is
within a few tiles and about to go off, and sometimes **misjudges** a bomb's timer and only
reacts at the very last moment. Until then it will happily chase you straight through a
bomb's future blast. Burning fire is always seen. Settings are in `config.BOMB_SENSE`:

| Enemy | Notices a bomb | Misjudges timer | Other blind spots |
|---|---|---|---|
| Sprinter | within 4 tiles, 0.5 s before | 50% | thinks blasts are 1 tile shorter; no chain reactions |
| Hunter | within 6 tiles, 0.6 s before | 45% | no chain reactions |
| Strategist | within 6 tiles, 0.6 s before | 45% | - |
| Minimax | within 6 tiles, 0.6 s before | 45% | - |

Tips: drop a bomb as an enemy closes in, then wait just outside the blast so it walks
through the blast area chasing you. Trap enemies in corridors, where a bomb blocks one end. Use
chain reactions on the Sprinter and Hunter, which cannot foresee them. With **Kick** (E), send a
bomb sliding down a corridor at an enemy (it stops right in front of them); Space then E drops a
bomb and kicks it away in one move. The AI predicts where a sliding bomb will be when it explodes,
so kick it late, when the fuse is nearly out.

### Audio
Music and sound effects are synthesized in code (`sound/synth.py`, numpy). There are no audio
files, and the melodies are original. There is a calm menu loop and an upbeat in-game loop
(A minor, 132 BPM, square-wave lead, triangle bass, noise drums). Sound effects cover
placing a bomb, explosions, crumbling walls, power-ups, getting hurt, defeating an enemy, the
"spotted" alert, menu clicks, and victory / game-over jingles. Music ducks while paused. If
there is no sound device the game runs silently.

Volumes: **Audio settings** in the main menu, or **O** in game, has sliders for master,
music and sound-effect volume plus "Mute all audio" (F4 toggles mute anywhere). Settings
are saved to `bomberman/settings.json` (together with your best scores) and remembered next time.

### Graphics
All art is original and drawn in code. There are no image files to download. Characters are 16x16
pixel-art sprites defined as text grids in `render/sprites.py` (easy to edit), scaled x3.
Entities glide smoothly between tiles. Explosions are layered fire beams with glow,
sparks, flying wall debris and a short screen shake.

Rendering is cheap: the board is drawn once and cached until a wall breaks, sprites/glows/text
are pre-rendered, and the side panel is redrawn only when the game ticks (about 0.7 ms per frame
on average, including the game logic). AI work per tick is bounded: enemies think only when they
can move, rest briefly after deciding to stand still, start staggered so they rarely think on the
same tick, and the Expectimax/Minimax enemies share a 30 ms budget per tick.

## Rules (short)
15x13 grid with hard-wall border and pillars, ~60% soft walls (seeded), 10 ticks/s.
The player moves one tile per 2 ticks; enemy speed depends on the type (see above). Bombs explode after
30 ticks in a + shape (range 2 at start), stop at hard walls, destroy the first soft wall
and chain-detonate other bombs; flames last 5 ticks. Soft walls hide power-ups 25% of the
time: +1 bomb, +1 range, speed and **Kick**. 3 lives; kill all enemies to win.
**Kick:** press E to kick the bomb in front of you (the way you last moved or pressed); if there is
none, the bomb you are standing on is kicked. It slides until it hits a wall, a bomb or an enemy,
and explodes if it slides into fire. You start every level able to kick (`PLAYER_START_KICK` in
`config.py`; set it to `False` to find Kick as a power-up instead).

## Code layout
```
bomberman/
  main.py              entry point + GameApp (menus, pause menu, result screens, input, loop)
  config.py            all constants (timings, sizes, colours, levels, score, AI weights and budgets)
  savefile.py          settings.json (sections: audio, best_scores); progress.py: best scores
  game/                pure game logic, no pygame: grid, level_gen, entities, rules,
                       state (GameState.clone() + step() forward model)
  ai/
    search.py          bfs, bfs_distances, a_star, greedy_best_first (shared SearchResult)
    adversarial.py     expectimax, minimax, alphabeta + BombermanProblem adapter
    danger.py          danger map: when each cell will be on fire
    heuristics.py      manhattan, danger-aware A* cost, evaluation function
    base.py            EnemyBrain: decide() template, BFS danger escape, stats
    brains.py          RandomBrain, GreedyBrain, AStarBrain, ExpectimaxBrain, MinimaxBrain
    registry.py        "hunter" -> AStarBrain, ...;  controller.py runs the brains each tick
    bot.py             scripted players: random walk, flee, bomber (benchmark / headless)
  render/              renderer (frame), board (cached tiles), sprites (pixel art), effects
                       (movement, particles, shake), hud, menu, pause_menu, settings_panel,
                       debug_overlay, ui helpers
  sound/               synth (oscillators, drums, sequencer, music, sfx), audio (mixer manager),
                       settings (volumes + mute, saved to settings.json)
  benchmark.py         headless comparison of the enemy types
  tests/               pytest suite (incl. randomised stress tests of the game and the UI)
```

## The algorithms

**Danger map (`ai/danger.py`).** For every cell, the tick interval during which it will be
on fire. Each enemy builds its *own* map from what it has noticed (`BombSense`: sight range,
reaction window, chain-reaction foresight, misjudged range, per-bomb timer misjudgement).
Expectimax and Minimax likewise search a *mental model* of the state in which bombs they have
not noticed never explode, so their look-ahead cannot cheat. Bombs are processed in explosion order (Dijkstra-style), so a bomb caught in an
earlier blast inherits that earlier time (chain reactions), and soft walls destroyed by an
earlier explosion no longer stop later blasts. The tests check it against the real
simulation on random states.

**BFS (`bfs`, `bfs_distances`).** Expands nodes in FIFO order, so the first goal found has
the fewest moves. Used for:
- *Danger escape* (all enemies): if an enemy's cell will burn within `DANGER_ESCAPE_HORIZON`
  ticks, its brain is overridden and BFS searches for the nearest cell that is never on fire
  after arrival, only passing through cells that are not burning while the enemy is on them.
- *Distances and reachability* inside the Expectimax/Minimax evaluation (cached per decision).

**Greedy Best-First — Sprinter (yellow).** Always expands the frontier node with the smallest
Manhattan distance to the player and ignores the cost so far. Cheap, but it can be fooled:
on the U-shaped wall in `tests/test_search.py` it takes 33 moves where A* needs 11. Cells
that will be on fire when the enemy arrives are treated as walls. The Sprinter caps the
search at 40 nodes and only searches when you are within sight; otherwise it wanders.

**A\* — Hunter (red).** Expands the lowest `f = g + h` node. `g` = 1 per step plus
`DANGER_PENALTY` for a cell that burns while the enemy stands on it; `h` = Manhattan
distance, which is admissible (never overestimates), so the path is optimal. Replans every
move (`REPLAN_EVERY`). Tests check that it matches BFS path lengths and never expands more
nodes than BFS.

**Expectimax — Strategist (blue).** Depth-limited game-tree search over plies
enemy -> player -> enemy -> player (depth 4). Each round runs the real forward model
(`GameState.clone()` + `step()`) for one enemy move. The enemy is a MAX node. The player is
a chance node: 60% spread over moves that increase its distance from the enemy, 40% over the
other legal moves (stepping straight onto the enemy is excluded). The evaluation is
`-10 x BFS distance - danger penalty - (cells the player can reach within 6 moves)`, plus
large terminal scores for a catch or for dying. It uses move ordering (moves toward the
player first), caches BFS results per decision, and uses iterative deepening (depth 2, then 4)
under a 30 ms budget, so it always returns a legal move in time. The Strategist's distance
term is measured to an *intercept cell* ahead of the player rather than to the player
(`intercept_point` in `ai/brains.py`: the first cell along your heading it can reach no
later than you).

**Minimax with alpha-beta — purple (optional comparison).** Same evaluation and simulation,
but the player is a MIN node (assumes perfect play). Alpha-beta skips branches that cannot
change the result; tests check it returns the same move and value as plain Minimax while
expanding fewer nodes. In *ambush* mode the evaluation rewards keeping 4 moves away and
weights the trap term 3x; it switches to the normal "charge" evaluation when the player can
reach at most 10 cells or is within 2 moves.

## Algorithm comparison

`python benchmark.py --games 50 --seed 1` puts each enemy type alone against a scripted
player on 50 levels (the same levels and bot seeds for every type). Benchmark levels use 30%
soft walls, with a corridor cleared between the spawns (the random and flee bots never bomb). A game
ends at the first catch or after 600 ticks. "Stuck" counts 20-tick stretches without moving.
Results from this machine (charts and CSVs are in `bomberman/benchmark_results/`):

**Random-walk bot (`--bot random`, as in the spec):**

| Enemy | Algorithm | Catch rate | Avg ticks to catch | Nodes / decision | ms / decision | Stuck |
|---|---|---|---|---|---|---|
| Sprinter | Greedy Best-First | 100% | 58.3 | 1.7 | 0.02 | 0 |
| Hunter | A* | 100% | 60.5 | 14.9 | 0.08 | 0 |
| Strategist | Expectimax | 100% | 82.6 | 179.6 | 4.4 | 0 |
| Minimax | Minimax a-b | 100% | 66.6 | 68.6 | 2.3 | 0 |

**Fleeing bot (`--bot flee`: moves to maximise its BFS distance from the enemy):**

| Enemy | Algorithm | Catch rate | Avg ticks to catch | Nodes / decision | ms / decision | Stuck |
|---|---|---|---|---|---|---|
| Sprinter | Greedy Best-First | 72% | 82.4 | 8.6 | 0.06 | 67 |
| Hunter | A* | 78% | 73.2 | 15.6 | 0.09 | 0 |
| Strategist | Expectimax | 76% | 97.0 | 150.3 | 3.9 | 0 |
| Minimax | Minimax a-b | 70% | 73.0 | 83.4 | 2.7 | 342 |

**Bomber bot (`--bot bomber`: hunts enemies with bombs, waits just outside the blast, runs
when they get close; the game ends at the first catch, so it effectively has one life):**

| Enemy | Algorithm | Kill rate | Kill rate if enemies knew every bomb (old behaviour) | Bot caught |
|---|---|---|---|---|
| Sprinter | Greedy Best-First | 30% | 0% | 68% |
| Hunter | A* | 10% | 0% | 90% |
| Strategist | Expectimax | 24% | 0% | 76% |
| Minimax | Minimax a-b | 18% | 0% | 82% |

What the numbers show:
- **Imperfect bomb awareness is what makes enemies beatable.** With perfect knowledge of every
  bomb, not one of 200 games ended in a kill; with the per-enemy senses above, every type
  dies regularly. The Hunter is the hardest to bomb, not because it dodges better, but because
  it never lets up the chase (it catches the bot 90% of the time). Trap it rather than
  out-wait it.
- **The roles are visible in the data.** Against the random walker, the fast Sprinter catches
  first (58.3 ticks) while spending almost nothing (1.7 nodes per decision, because it mostly wanders
  until it sees you). The slow Strategist takes longest (83 ticks) simply because it moves
  one tile per 4 ticks.
- **Intercepting makes up for being slow.** Against the fleeing bot the Strategist, the slowest
  enemy, catches about as often as the Hunter (76% vs 78%). It gets there by heading for where
  the player is going instead of following, with no "stuck" periods.
- **The Sprinter's short sight costs it against a runner.** It loses track (72%; 67 stuck
  stretches while it wanders) even though it is the fastest enemy.
- **Minimax ambushes.** Its 342 "stuck" periods are mostly deliberate waiting at chokepoints.
  Against a player who never walks into the trap that is a weakness (70%), which shows how
  much Minimax depends on its "perfect opponent" assumption.
- **Greedy vs A\*.** On these fairly open maps Greedy's paths are usually as short as A*'s.
  Its weakness shows on walls that point the heuristic the wrong way (the U-shape test:
  33 vs 11 moves).
- **Cost.** The path searches need ~15 nodes and ~0.1 ms per decision. Expectimax needs ~10x
  the nodes (it cannot prune chance nodes); Minimax with alpha-beta about half of that.
- **A fleeing player can loop around the pillars**, so a lone enemy (other than an
  intercepting one) struggles. Cornering a faster player needs teamwork, which is why
  levels mix enemy types.
- Expectimax and Minimax run under a wall-clock budget, so their numbers can vary slightly
  between machines and runs. Greedy and A* results are fully deterministic.

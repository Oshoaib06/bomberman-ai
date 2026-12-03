"""Headless benchmark: each enemy type alone vs a scripted random-walk player.

    python benchmark.py --games 50 --seed 1
    python benchmark.py --games 20 --kinds hunter,strategist --no-charts
    python benchmark.py --games 50 --bot flee      # harder player that runs away

For every game index the *same* level and the same bot seed are used for every enemy
type, so the algorithms face identical situations. A game ends when the enemy catches
the player once (one life lost) or after --max-ticks ticks.

Outputs (in benchmark_results/): games.csv (one row per game), summary.csv, and
summary.png if matplotlib is installed.
"""

from __future__ import annotations

import argparse
import csv
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

import config
from ai.bot import BomberBot, FleeBot, RandomWalkBot
from ai.controller import EnemyController
from ai.registry import BRAINS
from game.grid import Pos
from game.state import GameState
from game.tiles import Tile


@dataclass
class GameResult:
    kind: str
    game: int
    seed: int
    caught: bool
    killed: bool               # the enemy died (bomber bot)
    ticks: int                 # ticks until the catch (or max ticks)
    decisions: int
    nodes_expanded: int
    decision_ms: float         # total time spent deciding
    stuck: int                 # times the enemy did not move for BENCHMARK_STUCK_TICKS ticks


@dataclass
class Summary:
    kind: str
    algorithm: str
    games: int
    catch_rate: float
    kill_rate: float
    avg_ticks_to_catch: float | None
    avg_nodes_per_decision: float
    avg_ms_per_decision: float
    stuck_total: int
    stuck_per_game: float


def carve_path(state: GameState, start: Pos, goal: Pos) -> None:
    """Guarantee the enemy can reach the player: clear soft walls along the shortest
    route through non-hard cells (BFS). Keeps levels fair because the bot never bombs."""
    from collections import deque

    parents: dict[Pos, Pos | None] = {start: None}
    queue = deque([start])
    while queue:
        node = queue.popleft()
        if node == goal:
            break
        x, y = node
        for nxt in ((x, y - 1), (x, y + 1), (x - 1, y), (x + 1, y)):
            if nxt not in parents and state.grid.in_bounds(nxt) and state.grid.get(nxt) != Tile.HARD_WALL:
                parents[nxt] = node
                queue.append(nxt)
    node: Pos | None = goal
    while node is not None:
        if state.grid.get(node) == Tile.SOFT_WALL:
            state.grid.set(node, Tile.EMPTY)
            state.hidden_powerups.pop(node, None)
        node = parents[node]


def benchmark_level(seed: int, kind: str, density: float) -> GameState:
    state = GameState.new_level(seed, [kind], soft_wall_density=density)
    carve_path(state, state.enemies[0].pos, state.player.pos)
    return state


BOTS = {"random": RandomWalkBot, "flee": FleeBot, "bomber": BomberBot}


def play_game(kind: str, game: int, seed: int, max_ticks: int, density: float,
              bot_name: str = "random") -> GameResult:
    state = benchmark_level(seed, kind, density)
    controller = EnemyController(state)
    bot = BOTS[bot_name](seed=seed)
    enemy = state.enemies[0]
    lives = state.player.lives
    still_for, stuck, last_pos = 0, 0, enemy.pos
    caught = killed = False
    for _ in range(max_ticks):
        actions = bot.act(state)
        actions.enemy_moves = controller.actions(state)
        state.step(actions)
        if state.player.lives < lives or state.is_over:
            caught = state.player.lives < lives
            break
        if not enemy.alive:
            killed = True
            break
        still_for = still_for + 1 if enemy.pos == last_pos else 0
        last_pos = enemy.pos
        if still_for >= config.BENCHMARK_STUCK_TICKS:
            stuck += 1
            still_for = 0
    totals = controller.brains[0].totals
    killed = killed or not enemy.alive
    return GameResult(kind, game, seed, caught, killed, state.tick, totals.decisions,
                      totals.nodes_expanded, round(totals.time_ms, 3), stuck)


def summarize(kind: str, results: list[GameResult]) -> Summary:
    caught = [r for r in results if r.caught]
    decisions = sum(r.decisions for r in results)
    return Summary(
        kind=kind,
        algorithm=BRAINS[kind].algorithm,
        games=len(results),
        catch_rate=len(caught) / len(results),
        kill_rate=sum(r.killed for r in results) / len(results),
        avg_ticks_to_catch=(sum(r.ticks for r in caught) / len(caught)) if caught else None,
        avg_nodes_per_decision=sum(r.nodes_expanded for r in results) / decisions if decisions else 0.0,
        avg_ms_per_decision=sum(r.decision_ms for r in results) / decisions if decisions else 0.0,
        stuck_total=sum(r.stuck for r in results),
        stuck_per_game=sum(r.stuck for r in results) / len(results),
    )


def print_table(summaries: list[Summary]) -> None:
    header = (f"{'enemy':<11}{'algorithm':<19}{'games':>6}{'catch%':>8}{'kill%':>7}{'ticks':>8}"
              f"{'nodes/dec':>11}{'ms/dec':>9}{'stuck':>7}")
    print(header)
    print("-" * len(header))
    for s in summaries:
        ticks = f"{s.avg_ticks_to_catch:.1f}" if s.avg_ticks_to_catch is not None else "-"
        print(f"{s.kind:<11}{s.algorithm:<19}{s.games:>6}{s.catch_rate * 100:>7.0f}%{s.kill_rate * 100:>6.0f}%{ticks:>8}"
              f"{s.avg_nodes_per_decision:>11.1f}{s.avg_ms_per_decision:>9.3f}{s.stuck_total:>7}")


def write_csv(path: Path, rows: list) -> None:
    with path.open("w", newline="") as f:
        dicts = [asdict(r) for r in rows]
        writer = csv.DictWriter(f, fieldnames=list(dicts[0]))
        writer.writeheader()
        writer.writerows(dicts)


def make_charts(summaries: list[Summary], path: Path) -> bool:
    """Bar charts for the report. Returns False if matplotlib is not installed."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return False
    names = [f"{s.kind}\n({s.algorithm})" for s in summaries]
    colors = [tuple(c / 255 for c in config.ENEMY_COLORS.get(s.kind, config.ENEMY_DEFAULT_COLOR))
              for s in summaries]
    panels = [
        ("Catch rate (%)", [s.catch_rate * 100 for s in summaries]),
        ("Avg ticks to catch", [s.avg_ticks_to_catch or 0 for s in summaries]),
        ("Avg nodes expanded / decision", [s.avg_nodes_per_decision for s in summaries]),
        ("Avg decision time (ms)", [s.avg_ms_per_decision for s in summaries]),
    ]
    fig, axes = plt.subplots(2, 2, figsize=(11, 8))
    for ax, (title, values) in zip(axes.flat, panels):
        ax.bar(names, values, color=colors, edgecolor="black")
        ax.set_title(title)
        ax.tick_params(axis="x", labelsize=8)
        for i, v in enumerate(values):
            ax.annotate(f"{v:.1f}" if v < 100 else f"{v:.0f}", (i, v), ha="center", va="bottom",
                        fontsize=8)
    fig.suptitle(f"Enemy algorithms vs scripted bot ({summaries[0].games} games each)")
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)
    return True


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--games", type=int, default=50)
    parser.add_argument("--seed", type=int, default=1, help="seed of the first game")
    parser.add_argument("--kinds", type=str, default=",".join(config.BENCHMARK_KINDS))
    parser.add_argument("--max-ticks", type=int, default=config.BENCHMARK_MAX_TICKS)
    parser.add_argument("--density", type=float, default=config.BENCHMARK_SOFT_WALL_DENSITY,
                        help="soft wall density of benchmark levels")
    parser.add_argument("--bot", choices=sorted(BOTS), default="random",
                        help="scripted player: random walk (spec default), flee (harder) or bomber "
                             "(hunts enemies with bombs; measures kill rate)")
    parser.add_argument("--out", type=str, default=config.BENCHMARK_OUTPUT_DIR)
    parser.add_argument("--no-charts", action="store_true")
    return parser.parse_args(argv)


def run(args: argparse.Namespace) -> list[Summary]:
    kinds = [k.strip() for k in args.kinds.split(",") if k.strip()]
    for kind in kinds:
        if kind not in BRAINS:
            raise SystemExit(f"unknown enemy kind {kind!r}")
    all_results: list[GameResult] = []
    summaries: list[Summary] = []
    for kind in kinds:
        results = []
        for game in range(args.games):
            results.append(play_game(kind, game, args.seed + game, args.max_ticks, args.density,
                                      args.bot))
            print(f"\r{kind:<11} game {game + 1}/{args.games}", end="", file=sys.stderr, flush=True)
        print(file=sys.stderr)
        all_results.extend(results)
        summaries.append(summarize(kind, results))

    print()
    print_table(summaries)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    write_csv(out / "games.csv", all_results)
    write_csv(out / "summary.csv", summaries)
    print(f"\nwrote {out / 'games.csv'} and {out / 'summary.csv'}")
    if not args.no_charts:
        if make_charts(summaries, out / "summary.png"):
            print(f"wrote {out / 'summary.png'}")
        else:
            print("matplotlib not installed: skipped charts (pip install matplotlib)")
    return summaries


def main(argv: list[str] | None = None) -> int:
    run(parse_args(argv))
    return 0


if __name__ == "__main__":
    sys.exit(main())

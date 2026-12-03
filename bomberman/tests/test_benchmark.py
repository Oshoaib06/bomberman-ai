"""Benchmark harness, scripted bots and the headless entry point."""

from __future__ import annotations

import csv

import pytest

import benchmark
import main
from ai.bot import FleeBot, RandomWalkBot
from ai.search import bfs_distances
from game.entities import Action
from game.grid import Grid
from game.state import GameState


def test_carved_level_connects_enemy_and_player() -> None:
    for seed in range(10):
        state = benchmark.benchmark_level(seed, "hunter", density=0.9)
        reach = bfs_distances(state.enemies[0].pos, state.grid.neighbors)
        assert state.player.pos in reach


def test_play_game_is_reproducible_for_path_brains() -> None:
    a = benchmark.play_game("hunter", 0, 3, 300, 0.3)
    b = benchmark.play_game("hunter", 0, 3, 300, 0.3)
    assert (a.caught, a.ticks, a.nodes_expanded) == (b.caught, b.ticks, b.nodes_expanded)


def test_benchmark_writes_csv(tmp_path) -> None:
    args = benchmark.parse_args(["--games", "2", "--kinds", "sprinter,hunter", "--max-ticks", "200",
                                 "--out", str(tmp_path), "--no-charts"])
    summaries = benchmark.run(args)
    assert [s.kind for s in summaries] == ["sprinter", "hunter"]
    rows = list(csv.DictReader((tmp_path / "games.csv").open()))
    assert len(rows) == 4
    assert (tmp_path / "summary.csv").exists()
    for s in summaries:
        assert 0.0 <= s.catch_rate <= 1.0


def test_random_walk_bot_avoids_enemy_cells() -> None:
    state = GameState(Grid.from_strings([
        "#####",
        "#...#",
        "#####",
    ]), (1, 1), [(2, 1)], ["random"])
    bot = RandomWalkBot(seed=0)
    for _ in range(20):
        assert bot.act(state).player_move is not Action.RIGHT


def test_flee_bot_moves_away_from_enemy() -> None:
    state = GameState(Grid.from_strings([
        "#######",
        "#.....#",
        "#######",
    ]), (3, 1), [(4, 1)], ["random"])
    assert FleeBot(seed=0).act(state).player_move is Action.LEFT


@pytest.mark.parametrize("level", [1, 2, 3])
def test_headless_main_runs_each_level(level: int, capsys) -> None:
    assert main.main(["--headless", "--level", str(level), "--ticks", "60"]) == 0
    assert "status=" in capsys.readouterr().out


def test_unknown_enemy_kind_is_rejected() -> None:
    with pytest.raises(SystemExit):
        main.main(["--headless", "--enemies", "dragon"])


def test_bomber_bot_bombs_a_close_enemy_when_it_can_escape() -> None:
    from ai.bot import BomberBot

    state = GameState(Grid.from_strings([
        "#########",
        "#.......#",
        "#.#.#.#.#",
        "#.......#",
        "#########",
    ]), (3, 3), [(6, 3)], ["random"])
    assert BomberBot(seed=0).act(state).place_bomb


def test_benchmark_reports_kills_for_bomber_bot() -> None:
    result = benchmark.play_game("sprinter", 0, 5, 300, 0.3, "bomber")
    assert isinstance(result.killed, bool)
    summary = benchmark.summarize("sprinter", [result])
    assert summary.kill_rate in (0.0, 1.0)

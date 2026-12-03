"""Entry point.

    python main.py                       # start screen (level select / enemy picker)
    python main.py --level 2             # jump straight into a preset level
    python main.py --enemies hunter,strategist --seed 7 --debug
    python main.py --headless --enemies hunter --ticks 600   # no window, scripted player
"""

from __future__ import annotations

import argparse
import random
import sys

import config
from ai.bot import RandomWalkBot
from ai.controller import EnemyController
from ai.registry import BRAINS
from game.entities import Action
from game.state import Actions, GameState, GameStatus


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Grid-based Bomberman with classic AI enemies.")
    parser.add_argument("--seed", type=int, default=config.DEFAULT_SEED,
                        help="level seed (same seed = same level)")
    parser.add_argument("--enemies", type=str, default=None,
                        help=f"comma-separated enemy kinds ({', '.join(BRAINS)}); skips the menu")
    parser.add_argument("--level", type=int, choices=sorted(config.LEVELS), default=None,
                        help="start a preset level directly; skips the menu")
    parser.add_argument("--debug", action="store_true", help="start with the AI debug overlay on")
    parser.add_argument("--mute", action="store_true", help="start with all audio muted")
    parser.add_argument("--headless", action="store_true",
                        help="no window: a scripted bot plays; prints a summary")
    parser.add_argument("--ticks", type=int, default=config.HEADLESS_DEFAULT_TICKS,
                        help="number of ticks to simulate in --headless mode")
    return parser.parse_args(argv)


def parse_enemy_kinds(text: str) -> list[str]:
    kinds = [kind.strip().lower() for kind in text.split(",") if kind.strip()]
    unknown = [k for k in kinds if k not in BRAINS]
    if unknown:
        raise SystemExit(f"unknown enemy kind(s): {', '.join(unknown)}; choose from {', '.join(BRAINS)}")
    if len(kinds) > config.MAX_ENEMIES:
        raise SystemExit(f"at most {config.MAX_ENEMIES} enemies")
    return kinds


def run_headless(state: GameState, ticks: int) -> GameState:
    """Simulate `ticks` ticks with the scripted bot as the player and no rendering."""
    controller = EnemyController(state)
    bot = RandomWalkBot(seed=state.seed or 0)
    for _ in range(ticks):
        if state.is_over:
            break
        actions = bot.act(state)
        actions.enemy_moves = controller.actions(state)
        state.step(actions)
    print(f"seed={state.seed} tick={state.tick} status={state.status.value} "
          f"lives={state.player.lives} enemies_alive={len(state.living_enemies())}")
    for enemy in state.enemies:
        brain = controller.brains[enemy.id]
        print(f"  enemy {enemy.id} {enemy.kind:10s} {brain.algorithm:18s} "
              f"decisions={brain.totals.decisions:4d} avg_nodes={brain.totals.avg_nodes:7.1f} "
              f"avg_ms={brain.totals.avg_time_ms:6.2f}")
    return state


class KeyboardInput:
    """Turns pygame key events into per-tick `Actions` for the player.

    Held direction keys form a stack, so the most recently pressed one wins.
    A quick tap between two ticks is remembered until the player can move.
    """

    def __init__(self) -> None:
        import pygame

        self.key_to_action = {
            pygame.K_UP: Action.UP, pygame.K_w: Action.UP,
            pygame.K_DOWN: Action.DOWN, pygame.K_s: Action.DOWN,
            pygame.K_LEFT: Action.LEFT, pygame.K_a: Action.LEFT,
            pygame.K_RIGHT: Action.RIGHT, pygame.K_d: Action.RIGHT,
        }
        self.held: list[int] = []
        self.tapped: Action | None = None
        self.bomb_requested = False
        self.kick_requested = False

    def key_down(self, key: int) -> None:
        if key in self.key_to_action:
            if key in self.held:
                self.held.remove(key)
            self.held.append(key)
            self.tapped = self.key_to_action[key]

    def key_up(self, key: int) -> None:
        if key in self.held:
            self.held.remove(key)

    def actions_for_tick(self) -> Actions:
        move = self.key_to_action[self.held[-1]] if self.held else (self.tapped or Action.STAY)
        return Actions(player_move=move, place_bomb=self.bomb_requested, kick=self.kick_requested)

    def after_tick(self, move_was_attempted: bool) -> None:
        self.bomb_requested = False
        self.kick_requested = False
        if move_was_attempted:
            self.tapped = None

    def reset(self) -> None:
        self.held.clear()
        self.tapped = None
        self.bomb_requested = False
        self.kick_requested = False


class GameApp:
    """Window, menus and play loop. Game logic runs at TICK_RATE, drawing at RENDER_FPS.

    Screens / overlays, in order of priority for key presses:
    audio settings panel > main menu (no game) > pause menu > help card > the game itself.
    The game only advances while none of the overlays is open (and F2 debug-freeze is off).
    """

    def __init__(self, enemy_kinds: list[str] | None, seed: int, level: int | None, debug: bool,
                 mute: bool = False) -> None:
        import pygame

        from progress import Progress
        from render.menu import Menu
        from render.pause_menu import PauseMenu
        from render.renderer import Renderer
        from render.settings_panel import AudioPanel
        from sound.audio import Audio
        from sound.settings import AudioSettings

        pygame.mixer.pre_init(config.AUDIO_SAMPLE_RATE, -16, 2, config.AUDIO_BUFFER)
        pygame.init()
        pygame.display.set_caption("Bomberman AI")
        self.pygame = pygame
        self.screen = pygame.display.set_mode(Renderer.window_size())
        self.renderer = Renderer(self.screen)
        pygame.display.set_icon(self.renderer.bank.player["down"][0])
        settings = AudioSettings.load()
        if mute:
            settings.muted = True
        self.audio = Audio(settings)
        self.audio_panel = AudioPanel(self.audio)
        self.pause_menu = PauseMenu()
        self.progress = Progress.load()
        self._snapshot = None
        self._modes_heard: dict[int, int] = {}
        self._end_handled = False
        self._help_from_pause = False
        self.result: dict | None = None
        self.menu_nav_keys = {pygame.K_UP, pygame.K_DOWN, pygame.K_LEFT, pygame.K_RIGHT,
                              pygame.K_w, pygame.K_s, pygame.K_a, pygame.K_d}
        self.clock = pygame.time.Clock()
        self.keyboard = KeyboardInput()
        self.menu = Menu(seed=seed, debug=debug, level=level or 1, best_scores=self.progress.best_scores)
        self.debug = debug
        self.paused = False             # F2 debug freeze (step with '.')
        self.show_help = False
        self.selected: int | None = None
        self.seed = seed
        self.level = level
        self.enemy_kinds: list[str] = []
        self.state: GameState | None = None
        self.controller: EnemyController | None = None
        if level is not None:
            self.start(list(config.LEVELS[level]), seed, level)
        elif enemy_kinds is not None:
            self.start(enemy_kinds, seed, None)
        else:
            self.audio.play_music("menu")

    # ------------------------------------------------------------------ state of the app
    @property
    def frozen(self) -> bool:
        """True while the game must not advance (an overlay is open or F2 debug-freeze is on)."""
        return (self.paused or self.pause_menu.open or self.show_help or self.audio_panel.open)

    def _update_music_duck(self) -> None:
        self.audio.duck(self.state is not None and self.frozen and not self.state.is_over)

    def _close_overlays(self) -> None:
        self.pause_menu.open = False
        self.show_help = False
        self._help_from_pause = False
        self.audio_panel.open = False
        self.paused = False

    # ------------------------------------------------------------------ game control
    def start(self, enemy_kinds: list[str], seed: int, level: int | None) -> None:
        """Start (or restart) a level. Campaign levels get their own layout for the seed."""
        from render.effects import Snapshot

        self.enemy_kinds, self.seed, self.level = enemy_kinds, seed, level
        self.state = GameState.new_level(seed, enemy_kinds, variant=level or 0)
        self.controller = EnemyController(self.state)
        self.selected = 0 if self.state.enemies else None
        self._close_overlays()
        self.keyboard.reset()
        self.renderer.reset()
        self.result = None
        self._snapshot = Snapshot.of(self.state)
        self._modes_heard = {}
        self._end_handled = False
        if level is not None:
            self.menu.level = level
        self.audio.duck(False)
        self.audio.play_music("game")

    def back_to_menu(self) -> None:
        self._close_overlays()
        self.state = None
        self.controller = None
        self.renderer.reset()
        self.keyboard.reset()
        self.audio.duck(False)
        self.audio.play_music("menu")

    def next_level(self) -> None:
        """After a win only: next campaign level (menu after the last one), or a new random map
        for custom games."""
        if self.state is None or self.state.status is not GameStatus.WON:
            return
        if self.level is None:
            self.start(self.enemy_kinds, random.randrange(1_000_000), None)
        elif self.level + 1 in config.LEVELS:
            self.start(list(config.LEVELS[self.level + 1]), self.seed, self.level + 1)
        else:
            self.back_to_menu()

    def game_tick(self) -> None:
        state, controller = self.state, self.controller
        if state is None or controller is None:
            return
        if state.is_over:
            state.settle()                  # let the last flames burn out behind the result card
            return
        actions = self.keyboard.actions_for_tick()
        actions.enemy_moves = controller.actions(state)
        move_attempted = state.player.move_cooldown <= 1
        state.step(actions)
        self.keyboard.after_tick(move_attempted)
        self._follow_selection()
        self.play_tick_sounds()
        if state.is_over and not self._end_handled:
            self._end_handled = True
            self._on_level_end()

    def _follow_selection(self) -> None:
        """If the selected enemy died, select the next living one (Tab / F3 target)."""
        state = self.state
        if state is None or self.selected is None or state.enemies[self.selected].alive:
            return
        alive = [e.id for e in state.enemies if e.alive]
        self.selected = alive[0] if alive else None

    def _on_level_end(self) -> None:
        state = self.state
        assert state is not None
        won = state.status is GameStatus.WON
        self.audio.play_music(None)
        self.audio.play("victory" if won else "game_over")
        self.keyboard.reset()
        if self.level is None:
            self.result = {}
            return
        best_before = self.progress.best(self.level)
        new_best = won and self.progress.record(self.level, state.score)
        self.result = {"new_best": new_best, "best": best_before}

    def play_tick_sounds(self) -> None:
        """Compare the state with the previous tick and play a sound for each event."""
        from ai.base import mode_alert
        from render.effects import diff

        state, audio = self.state, self.audio
        if state is None or self._snapshot is None:
            return
        events, self._snapshot = diff(self._snapshot, state)
        for name in state.events:
            if name in ("kick", "bomb_stop"):
                audio.play(name)
        if events.placed:
            audio.play("place")
        if events.explosions:
            audio.play("explosion", min(1.0, 0.7 + 0.15 * len(events.explosions)))
        if events.broken_walls:
            audio.play("crumble")
        if events.pickups:
            audio.play("pickup")
        if events.enemy_deaths:
            audio.play("enemy_die")
        if events.player_hit is not None and state.player.alive:
            audio.play("hurt")
        if self.controller is not None:
            for enemy in state.enemies:
                brain = self.controller.brains.get(enemy.id)
                if brain is None or not enemy.alive:
                    continue
                heard = self._modes_heard.get(enemy.id)
                self._modes_heard[enemy.id] = brain.mode_changes
                if heard is not None and heard != brain.mode_changes:
                    alert = mode_alert(brain.prev_mode, brain.mode)
                    if alert == "spotted":
                        audio.play("alert")
                    elif alert == "lost":
                        audio.play("lost")

    # ------------------------------------------------------------------ input
    def handle_audio_key(self, key: int) -> bool:
        """F4 mutes / unmutes everything (anywhere). Returns True if the key was used."""
        if key == self.pygame.K_F4:
            muted = self.audio.toggle_mute()
            self.audio.settings.save()
            self.renderer.toast("Audio muted" if muted else "Audio on")
            return True
        return False

    def open_audio_panel(self) -> None:
        """O in game / 'Audio settings' in the menus. The game does not advance while it is open."""
        self.audio_panel.show()

    def open_pause_menu(self) -> None:
        if self.state is not None and not self.state.is_over:
            self.pause_menu.show()
            self.audio.play("pause")

    def _pause_action(self, action: str | None) -> bool:
        """Carry out a pause-menu choice. Returns False to quit the app."""
        if action is None:
            return True
        self.audio.play("menu_select")
        if action == "resume":
            self.pause_menu.open = False
        elif action == "restart":
            self.start(self.enemy_kinds, self.seed, self.level)
        elif action == "audio":
            self.open_audio_panel()            # the pause menu stays open underneath
        elif action == "controls":
            self.pause_menu.open = False
            self.show_help, self._help_from_pause = True, True
        elif action == "menu":
            self.back_to_menu()
        elif action == "quit":
            return False
        return True

    def handle_game_key(self, key: int) -> bool:
        """Keys during a level (no overlay open). Returns False to quit the app."""
        pg = self.pygame
        state = self.state
        assert state is not None and self.controller is not None
        if state.is_over:                      # result card
            if key == pg.K_r:
                self.start(self.enemy_kinds, self.seed, self.level)
            elif key == pg.K_n:
                self.next_level()
            elif key in (pg.K_m, pg.K_ESCAPE):
                self.back_to_menu()
            return True
        if key in (pg.K_ESCAPE, pg.K_p):
            self.open_pause_menu()
        elif key == pg.K_SPACE:
            self.keyboard.bomb_requested = True
        elif key == pg.K_e:
            self.keyboard.kick_requested = True
        elif key == pg.K_F1:
            self.debug = not self.debug
        elif key == pg.K_F2:
            self.paused = not self.paused
            self.audio.play("pause")
        elif key == pg.K_PERIOD and self.paused:
            self.paused = False
            self.game_tick()
            self.paused = True
        elif key == pg.K_TAB and state.enemies:
            alive = [e.id for e in state.enemies if e.alive] or [e.id for e in state.enemies]
            current = alive.index(self.selected) if self.selected in alive else -1
            self.selected = alive[(current + 1) % len(alive)]
        elif key == pg.K_F3 and self.selected is not None and state.enemies[self.selected].alive:
            self.controller.cycle_brain(state, self.selected)
        elif key == pg.K_h:
            self.show_help, self._help_from_pause = True, False
        elif key == pg.K_o:
            self.open_audio_panel()
        elif key == pg.K_r:
            self.start(self.enemy_kinds, self.seed, self.level)
        elif key == pg.K_m:
            self.back_to_menu()
        else:
            self.keyboard.key_down(key)
        return True

    def handle_event(self, event) -> bool:
        """Route one pygame event. Returns False when the app should quit."""
        running = self._route_event(event)
        self._update_music_duck()
        return running

    def _route_event(self, event) -> bool:
        pg = self.pygame
        if event.type == pg.QUIT:
            return False
        if event.type == getattr(pg, "WINDOWFOCUSLOST", -1):
            # Key-up events are lost while unfocused: forget held keys and pause the level.
            self.keyboard.reset()
            if self.state is not None and not self.state.is_over and not self.frozen:
                self.open_pause_menu()
            return True
        if event.type == pg.KEYUP:
            self.keyboard.key_up(event.key)
            return True
        if event.type != pg.KEYDOWN:
            return True
        key = event.key
        if self.handle_audio_key(key):
            return True
        if self.audio_panel.open:
            self.audio_panel.handle_key(key)
            return True
        if self.state is None:
            return self._menu_key(key)
        if self.pause_menu.open:
            return self._pause_action(self.pause_menu.handle_key(key))
        if self.show_help:
            if key in (pg.K_h, pg.K_ESCAPE, pg.K_RETURN):
                self.show_help = False
                if self._help_from_pause:
                    self._help_from_pause = False
                    self.pause_menu.open = True
            return True
        return self.handle_game_key(key)

    def _menu_key(self, key: int) -> bool:
        choice = self.menu.handle_key(key)
        if choice == "quit":
            return False
        if choice == "audio":
            self.audio.play("menu_select")
            self.open_audio_panel()
        elif choice is not None:
            self.audio.play("menu_select")
            self.debug = choice.debug
            self.start(choice.enemy_kinds, choice.seed, choice.level)
        elif key in self.menu_nav_keys:
            self.audio.play("menu_move")
        return True

    # ------------------------------------------------------------------ drawing / loop
    def render_frame(self, now: float | None = None, tick_alpha: float = 0.0) -> None:
        if self.state is None:
            self.menu.draw(self.screen, self.renderer, now=now)
            if self.audio_panel.open:
                self.audio_panel.draw(self.screen, self.renderer, self.screen.get_rect())
            self.renderer.draw_toast(self.screen, now)
            return
        overlay = self.pause_menu.open or self.audio_panel.open or self.show_help
        self.renderer.draw(self.state, self.paused and not overlay, self.controller, self.debug,
                           self.selected, self.show_help, self.level, tick_alpha=tick_alpha, now=now,
                           fps=self.clock.get_fps(), frozen=self.frozen, result=self.result)
        if self.pause_menu.open:
            where = (f"Level {self.level}  ·  {config.LEVEL_NAMES.get(self.level, '')}"
                     if self.level is not None else "Custom game")
            self.pause_menu.draw(self.screen, self.renderer, self.renderer.board_rect, where)
        if self.audio_panel.open:
            self.audio_panel.draw(self.screen, self.renderer, self.renderer.board_rect)

    def run(self) -> None:
        pg = self.pygame
        tick_ms = 1000 / config.TICK_RATE
        accumulator = 0.0
        running = True
        while running:
            accumulator += self.clock.tick(config.RENDER_FPS)
            for event in pg.event.get():
                state_before = self.state
                running = self.handle_event(event) and running
                if self.state is not state_before:
                    accumulator = 0.0
            if self.state is None or self.frozen:
                accumulator = 0.0
            # Catch up at most a few ticks after a hitch instead of spiralling.
            ticks_due = min(int(accumulator // tick_ms), config.MAX_CATCHUP_TICKS)
            accumulator = min(accumulator - ticks_due * tick_ms, tick_ms)
            for _ in range(ticks_due):
                self.game_tick()
            self.render_frame(tick_alpha=accumulator / tick_ms)
            pg.display.flip()
        pg.quit()


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    enemy_kinds = parse_enemy_kinds(args.enemies) if args.enemies is not None else None
    if args.headless:
        kinds = enemy_kinds if enemy_kinds is not None else list(config.LEVELS[args.level or 1])
        run_headless(GameState.new_level(args.seed, kinds, variant=args.level or 0), args.ticks)
    else:
        GameApp(enemy_kinds, args.seed, args.level, args.debug, mute=args.mute).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())

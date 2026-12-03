"""Audio manager: owns the mixer, the synthesized sounds and the music loops.

Volumes come from AudioSettings (master x music, master x sound effects, mute). Fails soft:
if there is no audio device or numpy is missing, every call is a no-op, so the game (and the
tests) run fine without sound.
"""

from __future__ import annotations

import threading

import pygame

import config
from sound.settings import AudioSettings


class Audio:
    def __init__(self, settings: AudioSettings | None = None) -> None:
        self.settings = settings if settings is not None else AudioSettings()
        self.available = False
        self.sounds: dict[str, pygame.mixer.Sound] = {}
        self.tracks: dict[str, pygame.mixer.Sound] = {}
        self.current_track: str | None = None
        self._wanted_track: str | None = None
        self._last_played: dict[str, int] = {}
        self._ducked = False
        self._channels = 1
        try:
            import numpy  # noqa: F401  (synthesis needs it)

            if not pygame.mixer.get_init():
                pygame.mixer.init(config.AUDIO_SAMPLE_RATE, -16, 2, config.AUDIO_BUFFER)
            freq, _fmt, self._channels = pygame.mixer.get_init()
            if freq != config.AUDIO_SAMPLE_RATE:
                return
            pygame.mixer.set_num_channels(16)
            pygame.mixer.set_reserved(1)
            self.music_channel = pygame.mixer.Channel(0)
        except Exception:          # no device, no numpy, driver error ... -> silent game
            return
        from sound import synth

        self.sounds = {name: self._make(arr) for name, arr in synth.sound_effects().items()}
        self.tracks["menu"] = self._make(synth.menu_music())
        self.available = True
        # The longer game loop is synthesized in the background so the window opens instantly.
        threading.Thread(target=self._build_game_track, daemon=True).start()

    def _build_game_track(self) -> None:
        from sound import synth

        self.tracks["game"] = self._make(synth.game_music())
        if self._wanted_track == "game" and self.current_track != "game":
            self.play_music("game")

    def _make(self, samples) -> pygame.mixer.Sound:
        import numpy as np

        pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype(np.int16)
        if self._channels == 2:
            pcm = np.ascontiguousarray(np.column_stack([pcm, pcm]))
        return pygame.sndarray.make_sound(pcm)

    # ------------------------------------------------------------------ effects
    def play(self, name: str, volume: float = 1.0) -> None:
        level = self.settings.sfx_level() * volume
        if not self.available or name not in self.sounds or level <= 0:
            return
        now = pygame.time.get_ticks()
        if now - self._last_played.get(name, -10**9) < config.SFX_COOLDOWN_MS.get(name, 0):
            return
        self._last_played[name] = now
        channel = self.sounds[name].play()
        if channel is not None:
            channel.set_volume(min(1.0, level))

    # ------------------------------------------------------------------ music
    def play_music(self, name: str | None) -> None:
        """Cross-fade to the named loop ('menu' / 'game'), or fade out with None. Music keeps
        playing (silently) while muted, so unmuting resumes it where it is."""
        self._wanted_track = name
        if not self.available:
            return
        if name is None:
            self.music_channel.fadeout(config.MUSIC_FADE_MS)
            self.current_track = None
            return
        if name == self.current_track or name not in self.tracks:
            return
        self.music_channel.fadeout(config.MUSIC_FADE_MS // 2)
        self.music_channel.play(self.tracks[name], loops=-1, fade_ms=config.MUSIC_FADE_MS)
        self.current_track = name
        self.apply_volumes()

    def duck(self, ducked: bool) -> None:
        """Lower the music while the game is paused."""
        self._ducked = ducked
        self.apply_volumes()

    def apply_volumes(self) -> None:
        """Push the current settings to the music channel (sound effects read them on play)."""
        if self.available:
            factor = config.PAUSED_MUSIC_FACTOR if self._ducked else 1.0
            self.music_channel.set_volume(self.settings.music_level() * factor)

    # ------------------------------------------------------------------ settings
    def adjust(self, name: str, delta: float) -> float:
        value = self.settings.adjust(name, delta)
        self.apply_volumes()
        return value

    def toggle_mute(self) -> bool:
        """Mute / unmute everything. Returns True if now muted."""
        self.settings.muted = not self.settings.muted
        self.apply_volumes()
        return self.settings.muted

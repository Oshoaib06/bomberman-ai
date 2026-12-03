"""Synthesizer and audio manager (runs without a sound card)."""

from __future__ import annotations

import os

os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import numpy as np  # noqa: E402
import pygame  # noqa: E402
import pytest  # noqa: E402

import config  # noqa: E402
from sound import synth  # noqa: E402
from sound.audio import Audio  # noqa: E402
from sound.settings import AudioSettings  # noqa: E402

SR = config.AUDIO_SAMPLE_RATE


def test_note_frequencies() -> None:
    assert synth.note_freq("A4") == pytest.approx(440.0)
    assert synth.note_freq("C5") == pytest.approx(523.25, abs=0.01)
    assert synth.note_freq("G#4") == pytest.approx(synth.note_freq("Ab4"))
    assert synth.note_freq("A3") == pytest.approx(220.0)


def test_sequence_holds_notes_for_dash_steps() -> None:
    step = 0.1
    out = synth.sequence(["A4", "-", ".", "."], step, lambda f, s: np.ones(int(s * SR)), 1.0)
    assert np.all(out[: int(0.2 * SR) - 1] == 1.0)
    assert np.all(out[int(0.2 * SR) + 1: int(0.4 * SR)] == 0.0)


def test_sound_effects_are_valid() -> None:
    fx = synth.sound_effects()
    expected = {"place", "explosion", "crumble", "pickup", "hurt", "enemy_die", "alert", "lost",
                "menu_move", "menu_select", "pause", "victory", "game_over"}
    assert expected <= set(fx)
    for name, wave in fx.items():
        assert np.all(np.isfinite(wave)), name
        assert np.max(np.abs(wave)) <= config.SFX_PEAK + 1e-6, name
        assert np.max(np.abs(wave)) > 0.1, name


@pytest.mark.parametrize("make,bpm,bars", [(synth.game_music, config.GAME_MUSIC_BPM, 16),
                                           (synth.menu_music, config.MENU_MUSIC_BPM, 8)])
def test_music_loops_have_exact_length_and_level(make, bpm: int, bars: int) -> None:
    wave = make()
    expected = int(60 / bpm / 4 * 16 * bars * SR)
    assert abs(len(wave) - expected) <= 1
    assert np.max(np.abs(wave)) == pytest.approx(config.MUSIC_PEAK, abs=1e-6)
    assert np.std(wave) > 0.05                              # not silence


def test_music_is_deterministic() -> None:
    assert np.array_equal(synth.menu_music(), synth.menu_music())


def test_audio_manager_fails_soft_and_mutes() -> None:
    pygame.init()
    audio = Audio(AudioSettings())
    audio.play("explosion")
    audio.play("no-such-sound")
    audio.play_music("menu")
    audio.duck(True)
    assert audio.toggle_mute() is True
    assert audio.settings.music_level() == 0 and audio.settings.sfx_level() == 0
    audio.play("pickup")                                    # muted: no error
    assert audio.toggle_mute() is False
    audio.play_music(None)
    if audio.available:
        assert set(audio.sounds) >= {"explosion", "pickup"}
        assert "menu" in audio.tracks


# --------------------------------------------------------------------------- settings
def test_volume_levels_combine_master_and_channel() -> None:
    s = AudioSettings(master=0.5, music=0.8, sfx=0.4)
    assert s.music_level() == pytest.approx(0.4)
    assert s.sfx_level() == pytest.approx(0.2)
    s.muted = True
    assert s.music_level() == 0 and s.sfx_level() == 0


def test_adjust_clamps_to_0_and_1() -> None:
    s = AudioSettings(master=0.95)
    assert s.adjust("master", 0.1) == 1.0
    for _ in range(15):
        s.adjust("music", -0.1)
    assert s.music == 0.0


def test_settings_save_and_load_roundtrip(tmp_path) -> None:
    path = tmp_path / "s.json"
    AudioSettings(master=0.3, music=0.2, sfx=0.9, muted=True).save(path)
    loaded = AudioSettings.load(path)
    assert (loaded.master, loaded.music, loaded.sfx, loaded.muted) == (0.3, 0.2, 0.9, True)


def test_broken_settings_file_falls_back_to_defaults(tmp_path) -> None:
    path = tmp_path / "s.json"
    path.write_text("{not json", encoding="utf-8")
    assert AudioSettings.load(path) == AudioSettings()
    assert AudioSettings.load(tmp_path / "missing.json") == AudioSettings()


def test_audio_panel_keys_change_volumes_mute_and_close() -> None:
    import savefile
    from render.settings_panel import AudioPanel

    pygame.init()
    audio = Audio(AudioSettings(master=0.5))
    panel = AudioPanel(audio)
    panel.show()
    panel.handle_key(pygame.K_RIGHT)                         # master +10%
    assert audio.settings.master == pytest.approx(0.6)
    panel.handle_key(pygame.K_DOWN)
    panel.handle_key(pygame.K_LEFT)                          # music -10%
    assert audio.settings.music == pytest.approx(config.DEFAULT_MUSIC_VOLUME - 0.1)
    panel.handle_key(pygame.K_DOWN)
    panel.handle_key(pygame.K_DOWN)                          # "Mute all audio"
    panel.handle_key(pygame.K_RETURN)
    assert audio.settings.muted
    assert AudioSettings.load(savefile.SETTINGS_PATH).muted   # saved straight away
    panel.handle_key(pygame.K_ESCAPE)
    assert not panel.open

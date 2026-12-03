"""A tiny chiptune synthesizer: oscillators, envelopes, drums, a step sequencer, and the
game's sound effects and two original music loops. Everything is generated with numpy as
float arrays in [-1, 1] at SAMPLE_RATE; `audio.py` turns them into pygame Sounds.
"""

from __future__ import annotations

import numpy as np

import config

SR = config.AUDIO_SAMPLE_RATE
_NOTE_INDEX = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


# --------------------------------------------------------------------------- basics
def note_freq(name: str) -> float:
    """'A4' -> 440.0, 'C#5', 'Bb3' ..."""
    letter, rest = name[0], name[1:]
    semitone = _NOTE_INDEX[letter]
    if rest.startswith("#"):
        semitone, rest = semitone + 1, rest[1:]
    elif rest.startswith("b"):
        semitone, rest = semitone - 1, rest[1:]
    midi = 12 * (int(rest) + 1) + semitone
    return 440.0 * 2 ** ((midi - 69) / 12)


def _n(seconds: float) -> int:
    return max(1, int(seconds * SR))


def osc(shape: str, freq, seconds: float, duty: float = 0.5) -> np.ndarray:
    """Oscillator. `freq` may be a number or an array (for pitch sweeps)."""
    n = _n(seconds)
    f = np.broadcast_to(np.asarray(freq, dtype=np.float64), (n,))
    phase = np.cumsum(f) / SR
    frac = phase % 1.0
    if shape == "square":
        return np.where(frac < duty, 1.0, -1.0)
    if shape == "triangle":
        return 4.0 * np.abs(frac - 0.5) - 1.0
    if shape == "saw":
        return 2.0 * frac - 1.0
    return np.sin(2 * np.pi * phase)


def noise(seconds: float, seed: int = 0) -> np.ndarray:
    return np.random.default_rng(seed).uniform(-1.0, 1.0, _n(seconds))


def sweep(f0: float, f1: float, seconds: float, curve: float = 1.0) -> np.ndarray:
    """Pitch glide from f0 to f1 (exponential when curve > 1)."""
    t = np.linspace(0.0, 1.0, _n(seconds)) ** curve
    return f0 * (f1 / f0) ** t


def adsr(n: int, attack: float = 0.005, decay: float = 0.05, sustain: float = 0.7,
         release: float = 0.05) -> np.ndarray:
    env = np.full(n, sustain)
    a, d, r = _n(attack), _n(decay), _n(release)
    a = min(a, n)
    env[:a] = np.linspace(0.0, 1.0, a)
    d_end = min(n, a + d)
    env[a:d_end] = np.linspace(1.0, sustain, d_end - a)
    r = min(r, n)
    env[n - r:] *= np.linspace(1.0, 0.0, r)
    return env


def decay_env(n: int, speed: float) -> np.ndarray:
    """Exponential decay: amplitude ~ exp(-speed * t)."""
    return np.exp(-speed * np.arange(n) / SR)


def lowpass(x: np.ndarray, width: int) -> np.ndarray:
    """Cheap low-pass: moving average over `width` samples."""
    if width <= 1:
        return x
    kernel = np.ones(width) / width
    return np.convolve(x, kernel, mode="same")


def highpass(x: np.ndarray, width: int) -> np.ndarray:
    return x - lowpass(x, width)


def mix(*parts: np.ndarray) -> np.ndarray:
    n = max(len(p) for p in parts)
    out = np.zeros(n)
    for p in parts:
        out[:len(p)] += p
    return out


def concat(*parts: np.ndarray) -> np.ndarray:
    return np.concatenate(parts)


def normalize(x: np.ndarray, peak: float = 0.9) -> np.ndarray:
    m = np.max(np.abs(x))
    return x if m == 0 else x * (peak / m)


# --------------------------------------------------------------------------- instruments
def lead(freq: float, seconds: float, duty: float = 0.25) -> np.ndarray:
    n = _n(seconds)
    vibrato = freq * (1 + 0.004 * np.sin(2 * np.pi * 5.5 * np.arange(n) / SR))
    return lowpass(osc("square", vibrato, seconds, duty), 3) * adsr(n, 0.004, 0.08, 0.55, 0.04)


def bass(freq: float, seconds: float) -> np.ndarray:
    n = _n(seconds)
    return osc("triangle", freq, seconds) * adsr(n, 0.003, 0.05, 0.85, 0.03)


def pluck(freq: float, seconds: float) -> np.ndarray:
    n = _n(seconds)
    return lowpass(osc("square", freq, seconds, 0.125), 4) * decay_env(n, 14)


def soft_lead(freq: float, seconds: float) -> np.ndarray:
    n = _n(seconds)
    vibrato = freq * (1 + 0.006 * np.sin(2 * np.pi * 4.5 * np.arange(n) / SR))
    tone = 0.7 * osc("triangle", vibrato, seconds) + 0.3 * lowpass(osc("square", vibrato, seconds, 0.5), 8)
    return tone * adsr(n, 0.03, 0.2, 0.6, 0.15)


def kick(seconds: float = 0.16) -> np.ndarray:
    n = _n(seconds)
    return osc("sine", sweep(130, 42, seconds, 0.6), seconds) * decay_env(n, 22)


def snare(seconds: float = 0.14, seed: int = 1) -> np.ndarray:
    n = _n(seconds)
    body = 0.4 * osc("triangle", 190, seconds) * decay_env(n, 35)
    hiss = 0.8 * highpass(noise(seconds, seed), 6) * decay_env(n, 24)
    return body + hiss


def hat(seconds: float = 0.045, seed: int = 2) -> np.ndarray:
    n = _n(seconds)
    return highpass(noise(seconds, seed), 3) * decay_env(n, 70)


# --------------------------------------------------------------------------- sequencer
def sequence(tokens: list[str], step_s: float, instrument, volume: float) -> np.ndarray:
    """Render one voice. Tokens per step: a note name starts a note, '-' holds it, '.' rests."""
    out = np.zeros(_n(step_s * len(tokens)) + _n(1.0))
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok in ("-", "."):
            i += 1
            continue
        length = 1
        while i + length < len(tokens) and tokens[i + length] == "-":
            length += 1
        note = instrument(note_freq(tok), step_s * length) * volume
        start = int(step_s * i * SR)          # sample offset (may be 0)
        out[start:start + len(note)] += note
        i += length
    return out


def drum_track(pattern: dict[str, str], step_s: float, bars: int, volume: float) -> np.ndarray:
    """pattern: {'k': 'x...x...', 's': ..., 'h': ...} over one bar of 16 steps."""
    sounds = {"k": kick(), "s": snare(), "h": hat()}
    gains = {"k": 1.0, "s": 0.55, "h": 0.22}
    steps = len(next(iter(pattern.values())))
    out = np.zeros(_n(step_s * steps * bars) + _n(0.5))
    for bar in range(bars):
        for voice, line in pattern.items():
            for s, ch in enumerate(line):
                if ch == "x":
                    start = int(step_s * (bar * steps + s) * SR)
                    hit = sounds[voice] * gains[voice] * volume
                    out[start:start + len(hit)] += hit
    return out


def bass_line(roots: list[str], fifth_last: bool = True) -> list[str]:
    """Driving root/octave eighth notes for each bar's chord root."""
    tokens: list[str] = []
    for root in roots:
        letter, octave = root[:-1], int(root[-1])
        hi = f"{letter}{octave + 1}"
        bar = [root, "-", hi, ".", root, "-", hi, ".", root, "-", hi, ".", root, "-", hi, "."]
        if fifth_last:
            bar[15] = root
        tokens += bar
    return tokens


def arpeggio(chords: list[list[str]]) -> list[str]:
    tokens: list[str] = []
    for chord in chords:
        for s in range(16):
            tokens.append(chord[s % len(chord)] if s % 2 == 0 else "-")
    return tokens


def _loop(*voices: np.ndarray, length_s: float) -> np.ndarray:
    """Mix voices and wrap the tail past the loop end back to the start (seamless loop)."""
    n = _n(length_s)
    out = np.zeros(n)
    for v in voices:
        body, tail = v[:n], v[n:]
        out[:len(body)] += body
        out[:len(tail)] += tail[:n]
    return normalize(out, config.MUSIC_PEAK)


# --------------------------------------------------------------------------- music
def _bars(text: str) -> list[str]:
    return text.split()


def game_music() -> np.ndarray:
    """Upbeat A-minor loop (Am F C G), 16 bars, original melody."""
    step = 60 / config.GAME_MUSIC_BPM / 4
    melody_a = _bars("""
        A4 - . C5 E5 - . A5 G5 - E5 - D5 - C5 -
        C5 - A4 - F4 - A4 C5 F5 - E5 - C5 - A4 -
        E5 - G5 - C6 - . G5 E5 - D5 - C5 - E5 -
        D5 - - - B4 - G4 - B4 - D5 - G5 - - -
    """)
    melody_b = _bars("""
        E5 - . E5 D5 - C5 - B4 - C5 - A4 - - -
        A4 - C5 - F5 - E5 - D5 - C5 - D5 - . .
        G5 - . G5 E5 - C5 - D5 - E5 - G5 - A5 -
        B5 - - - G5 - - - D5 - B4 - G#4 - - -
    """)
    melody = melody_a + melody_b + melody_a + _bars("""
        E5 - . E5 D5 - C5 - B4 - C5 - A4 - - -
        A4 - C5 - F5 - E5 - D5 - C5 - D5 - . .
        G5 - E5 - C5 - E5 - G5 - C6 - B5 - G5 -
        A5 - - - E5 - - - A4 - - - . . . .
    """)
    roots = ["A2", "F2", "C3", "G2"] * 2 + ["A2", "F2", "C3", "G2", "A2", "F2", "C3", "E2"]
    chords = {"A2": ["A3", "C4", "E4"], "F2": ["F3", "A3", "C4"], "C3": ["C4", "E4", "G4"],
              "G2": ["G3", "B3", "D4"], "E2": ["E3", "G#3", "B3"]}
    bars = len(roots)
    length = step * 16 * bars
    drums = drum_track({"k": "x.......x.x.....", "s": "....x.......x...", "h": "x.x.x.x.x.x.x.xx"},
                       step, bars, 0.9)
    return _loop(
        sequence(melody, step, lead, 0.32),
        sequence(bass_line(roots), step, bass, 0.5),
        sequence(arpeggio([chords[r] for r in roots]), step, pluck, 0.10),
        drums * 0.45,
        length_s=length,
    )


def menu_music() -> np.ndarray:
    """Calm loop for the menu (Am Em F G), soft lead over arpeggios."""
    step = 60 / config.MENU_MUSIC_BPM / 4
    melody = _bars("""
        E5 - - - - - C5 - - - B4 - A4 - - -
        G4 - - - B4 - - - E5 - - - D5 - - -
        C5 - - - - - A4 - - - C5 - F5 - - -
        E5 - - - D5 - - - B4 - - - G4 - - -
        E5 - - - - - C5 - - - B4 - A4 - - -
        G4 - - - B4 - - - E5 - - - G5 - - -
        F5 - - - E5 - - - C5 - - - A4 - - -
        B4 - - - - - - - G#4 - - - - - - -
    """)
    roots = ["A2", "E2", "F2", "G2", "A2", "E2", "F2", "E2"]
    chords = {"A2": ["A3", "C4", "E4", "A4"], "E2": ["E3", "G3", "B3", "E4"],
              "F2": ["F3", "A3", "C4", "F4"], "G2": ["G3", "B3", "D4", "G4"]}
    chords_e = dict(chords, E2=["E3", "G#3", "B3", "E4"])
    bars = len(roots)
    length = step * 16 * bars
    arp_chords = [chords[r] if i < 7 else chords_e[r] for i, r in enumerate(roots)]
    bass_tokens = []
    for r in roots:
        bass_tokens += [r] + ["-"] * 7 + [r] + ["-"] * 7
    return _loop(
        sequence(melody, step, soft_lead, 0.30),
        sequence(arpeggio(arp_chords), step, pluck, 0.13),
        sequence(bass_tokens, step, bass, 0.40),
        drum_track({"h": "....x.......x..."}, step, bars, 0.5),
        length_s=length,
    )


# --------------------------------------------------------------------------- sound effects
def _blips(notes: list[str], each: float, shape: str = "square", duty: float = 0.5) -> np.ndarray:
    parts = []
    for name in notes:
        n = _n(each)
        parts.append(osc(shape, note_freq(name), each, duty) * adsr(n, 0.002, 0.03, 0.6, 0.02))
    return concat(*parts)


def sound_effects() -> dict[str, np.ndarray]:
    """All game sound effects, normalized."""
    fx: dict[str, np.ndarray] = {}

    n = _n(0.09)   # bomb placed: soft wooden 'tock'
    fx["place"] = osc("sine", sweep(320, 150, 0.09), 0.09) * decay_env(n, 40) \
        + 0.25 * lowpass(noise(0.09, 3), 8) * decay_env(n, 90)

    n = _n(0.75)   # explosion: low boom + filtered noise roar
    boom = osc("sine", sweep(95, 32, 0.75, 0.5), 0.75) * decay_env(n, 6)
    roar = lowpass(noise(0.75, 4), 14) * decay_env(n, 5.5)
    crackle = highpass(noise(0.75, 5), 4) * decay_env(n, 18) * 0.35
    fx["explosion"] = boom * 0.9 + roar * 1.4 + crackle

    n = _n(0.22)   # soft wall crumbles
    fx["crumble"] = lowpass(noise(0.22, 6), 5) * decay_env(n, 16) \
        * (0.6 + 0.4 * osc("square", 23, 0.22))

    fx["pickup"] = _blips(["C6", "E6", "G6", "C7"], 0.055, duty=0.25)

    n = _n(0.3)    # kick: a thump followed by a scraping slide
    thump = osc("sine", sweep(180, 70, 0.3, 0.5), 0.3) * decay_env(n, 30)
    scrape = lowpass(noise(0.3, 8), 6) * adsr(n, 0.03, 0.05, 0.6, 0.12) * 0.5
    fx["kick"] = thump + scrape

    n = _n(0.12)   # a sliding bomb bumps into something
    fx["bomb_stop"] = osc("sine", sweep(140, 70, 0.12), 0.12) * decay_env(n, 30) * 0.8

    n = _n(0.55)   # player hurt: falling wobbly tone
    wobble = sweep(700, 110, 0.55, 0.7) * (1 + 0.06 * np.sin(2 * np.pi * 18 * np.arange(n) / SR))
    fx["hurt"] = lowpass(osc("square", wobble, 0.55, 0.5), 3) * adsr(n, 0.002, 0.1, 0.7, 0.15)

    n = _n(0.32)   # enemy defeated: zap down + pop
    fx["enemy_die"] = 0.7 * osc("square", sweep(1200, 180, 0.32, 0.5), 0.32, 0.25) * decay_env(n, 9) \
        + 0.5 * highpass(noise(0.32, 7), 3) * decay_env(n, 30)

    fx["alert"] = concat(_blips(["E6"], 0.06, duty=0.25), np.zeros(_n(0.03)), _blips(["A6"], 0.09, duty=0.25))
    fx["lost"] = _blips(["E5", "C5"], 0.07, shape="triangle")

    fx["menu_move"] = _blips(["A5"], 0.035, duty=0.25)
    fx["menu_select"] = _blips(["E5", "A5", "E6"], 0.045, duty=0.25)
    fx["pause"] = _blips(["A5", "E5"], 0.05, shape="triangle")

    victory = sequence(_bars("C5 E5 G5 C6 - E6 - G6 - - - - . . . ."), 0.075,
                       lambda f, s: lead(f, s, 0.5), 1.0)
    victory_bass = sequence(_bars("C3 - - - - - - - G3 - - - C3 - - -"), 0.075, bass, 0.7)
    fx["victory"] = mix(victory, victory_bass)[:_n(1.6)]

    over = sequence(_bars("E5 - - D#5 - - D5 - - C#5 - - - - - - A3 - - - - - - -"), 0.11,
                    lambda f, s: lead(f, s, 0.5), 1.0)
    fx["game_over"] = over[:_n(2.8)]

    return {name: normalize(sound, config.SFX_PEAK) for name, sound in fx.items()}

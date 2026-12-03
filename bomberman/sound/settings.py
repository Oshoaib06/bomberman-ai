"""Audio settings (master / music / sound-effect volume, mute) saved to a small JSON file."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

import config
import savefile


def _clamp(value: float) -> float:
    return round(min(1.0, max(0.0, float(value))), 2)


@dataclass
class AudioSettings:
    master: float = config.DEFAULT_MASTER_VOLUME
    music: float = config.DEFAULT_MUSIC_VOLUME
    sfx: float = config.DEFAULT_SFX_VOLUME
    muted: bool = False

    def adjust(self, name: str, delta: float) -> float:
        """Change one volume ('master', 'music' or 'sfx') by `delta`, clamped to 0..1."""
        value = _clamp(getattr(self, name) + delta)
        setattr(self, name, value)
        return value

    def music_level(self) -> float:
        return 0.0 if self.muted else self.master * self.music

    def sfx_level(self) -> float:
        return 0.0 if self.muted else self.master * self.sfx

    # ------------------------------------------------------------------ persistence
    @classmethod
    def load(cls, path: Path | None = None) -> AudioSettings:
        """Read saved settings; fall back to defaults if the file is missing or broken."""
        data = savefile.load_section("audio", path)
        try:
            return cls(master=_clamp(data.get("master", cls.master)),
                       music=_clamp(data.get("music", cls.music)),
                       sfx=_clamp(data.get("sfx", cls.sfx)),
                       muted=bool(data.get("muted", False)))
        except (TypeError, ValueError):
            return cls()

    def save(self, path: Path | None = None) -> bool:
        return savefile.save_section("audio", asdict(self), path)

"""The single save file (settings.json next to main.py), split into named sections.

Every section is read and written independently (read-merge-write), so saving the audio settings
never wipes the best scores and vice versa. A missing or corrupt file just means defaults.
"""

from __future__ import annotations

import json
from pathlib import Path

import config

SETTINGS_PATH = Path(__file__).resolve().parent / config.SETTINGS_FILE


def _read_all(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def load_section(name: str, path: Path | None = None) -> dict:
    section = _read_all(Path(path or SETTINGS_PATH)).get(name, {})
    return section if isinstance(section, dict) else {}


def save_section(name: str, data: dict, path: Path | None = None) -> bool:
    target = Path(path or SETTINGS_PATH)
    everything = _read_all(target)
    everything[name] = data
    try:
        target.write_text(json.dumps(everything, indent=2), encoding="utf-8")
        return True
    except OSError:
        return False

"""Shared test setup: never touch the player's real settings file."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _isolated_settings(tmp_path, monkeypatch):
    import savefile

    monkeypatch.setattr(savefile, "SETTINGS_PATH", tmp_path / "settings.json")

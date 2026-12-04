"""Locating the AC install and reading display names from its content folders."""

from __future__ import annotations

import json
import re
from pathlib import Path

# The AC install folder. None = find it through Steam (registry + library folders).
# Set it here, e.g. Path(r"D:\Programs\Steam\steamapps\common\assettocorsa"), if detection fails.
AC_ROOT: Path | None = None


def _steam_path() -> Path | None:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            steam_path, _value_type = winreg.QueryValueEx(key, "SteamPath")
            return Path(steam_path)
    except (ImportError, OSError):
        return None


def find_ac_root() -> Path | None:
    """The AC install folder in any of the Steam libraries; None if it isn't found."""
    steam = _steam_path()
    if steam is None:
        return None

    libraries = [steam]
    vdf = steam / "steamapps" / "libraryfolders.vdf"
    if vdf.exists():
        text = vdf.read_text(encoding="utf-8", errors="ignore")
        # Each library appears as "path"  "D:\\Games\\Steam", with its backslashes escaped.
        for escaped_path in re.findall(r'"path"\s+"([^"]+)"', text):
            libraries.append(Path(escaped_path.replace("\\\\", "\\")))

    for library in libraries:
        candidate = library / "steamapps" / "common" / "assettocorsa"
        if candidate.is_dir():
            return candidate

    return None


def track_dir(root: Path, track: str, layout: str) -> Path:
    base = Path(root) / "content" / "tracks" / track
    return base / layout if layout else base


def _ui_name(path: Path) -> str | None:
    """The "name" from one of AC's ui JSON files; None if missing, unreadable or blank."""
    try:
        text = path.read_text(encoding="utf-8-sig", errors="ignore")
        # strict=False accepts raw newlines and tabs inside strings, which these files often have.
        data = json.loads(text, strict=False)
    except (OSError, ValueError):
        return None

    if not isinstance(data, dict):
        return None

    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        return None
    return name.strip()


def track_name(root: Path, track: str, layout: str) -> str | None:
    ui_folder = Path(root) / "content" / "tracks" / track / "ui"
    if layout:
        ui_folder = ui_folder / layout
    return _ui_name(ui_folder / "ui_track.json")


def car_name(root: Path, car: str) -> str | None:
    ui_folder = Path(root) / "content" / "cars" / car / "ui"
    return _ui_name(ui_folder / "ui_car.json")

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
            return Path(winreg.QueryValueEx(key, "SteamPath")[0])
    except (ImportError, OSError):
        return None


def find_ac_root() -> Path | None:
    steam = _steam_path()
    if steam is None:
        return None
    libraries = [steam]
    vdf = steam / "steamapps" / "libraryfolders.vdf"
    if vdf.exists():
        text = vdf.read_text(encoding="utf-8", errors="ignore")
        libraries += [
            Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', text)
        ]
    for lib in libraries:
        candidate = lib / "steamapps" / "common" / "assettocorsa"
        if candidate.is_dir():
            return candidate
    return None


def track_dir(root: Path, track: str, layout: str) -> Path:
    base = Path(root) / "content" / "tracks" / track
    return base / layout if layout else base


def _ui_name(path: Path) -> str | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig", errors="ignore"), strict=False)
    except (OSError, ValueError):
        return None
    name = data.get("name") if isinstance(data, dict) else None
    return name.strip() if isinstance(name, str) and name.strip() else None


def track_name(root: Path, track: str, layout: str) -> str | None:
    ui = Path(root) / "content" / "tracks" / track / "ui"
    return _ui_name((ui / layout if layout else ui) / "ui_track.json")


def car_name(root: Path, car: str) -> str | None:
    return _ui_name(Path(root) / "content" / "cars" / car / "ui" / "ui_car.json")

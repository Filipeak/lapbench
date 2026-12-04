"""Named corners from AC's content/tracks/<track>/[<layout>/]data/sections.ini.

Each [SECTION_n] has IN and OUT (fractions of the lap from the line) and TEXT (the corner's name).
Kunos tracks ship one; many mod tracks don't.
"""

from __future__ import annotations

import configparser
import logging
from pathlib import Path

from ..base import TrackSection

log = logging.getLogger(__name__)


def _text(path: Path) -> str:
    raw = path.read_bytes()
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def read_sections(path: Path) -> tuple[TrackSection, ...]:
    """The file's sections in file order; malformed ones are skipped. () if the file is missing or unreadable."""
    path = Path(path)
    if not path.exists():
        return ()
    cp = configparser.ConfigParser(strict=False, interpolation=None)
    try:
        cp.read_string(_text(path))
    except (OSError, configparser.Error) as exc:
        log.warning("cannot read %s: %s", path, exc)
        return ()
    out = []
    for name in cp.sections():
        sec = cp[name]
        try:
            start, end = float(sec["IN"]), float(sec["OUT"])
        except (KeyError, ValueError):
            continue
        out.append(TrackSection(sec.get("TEXT", "").strip() or name, start, end))
    return tuple(out)

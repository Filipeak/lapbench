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
    """The file's sections in file order; malformed ones are skipped.

    Returns () if the file is missing or unreadable.
    """
    path = Path(path)
    if not path.exists():
        return ()

    parser = configparser.ConfigParser(strict=False, interpolation=None)
    try:
        parser.read_string(_text(path))
    except (OSError, configparser.Error) as exc:
        log.warning("cannot read %s: %s", path, exc)
        return ()

    sections = []
    for name in parser.sections():
        section = parser[name]
        try:
            start = float(section["IN"])
            end = float(section["OUT"])
        except (KeyError, ValueError):
            continue

        # Without a TEXT, fall back to the ini section's own name (e.g. SECTION_3).
        label = section.get("TEXT", "").strip() or name
        sections.append(TrackSection(label, start, end))

    return tuple(sections)

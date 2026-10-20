"""Plugin registries. Sources register themselves here; callers never import a source directly.

A plugin is any module or sub-package inside this package (lapbench/sources/<name>). It is found
by load_plugins() and registers what it provides with the register_* functions below.
"""
from __future__ import annotations

import importlib
import logging
import pkgutil
from pathlib import Path
from typing import Callable

from ..config import Settings
from .base import FileImporter, LiveSource, TrackGeometryProvider

log = logging.getLogger(__name__)

_LIVE: dict[str, Callable[[Settings], LiveSource]] = {}
_GEOMETRY: dict[str, Callable[[Settings], TrackGeometryProvider]] = {}
_IMPORTERS: dict[str, FileImporter] = {}
_NAMES: dict[str, str] = {}

_NOT_PLUGINS = {"base"}


def register_source_info(source_id: str, name: str) -> None:
    """Human-readable name for a source id, shown in the UI (e.g. "ac" -> "Assetto Corsa")."""
    _NAMES[source_id] = name


def source_name(source_id: str) -> str:
    return _NAMES.get(source_id, source_id)


def register_live_source(name: str):
    def deco(factory):
        _LIVE[name] = factory
        return factory
    return deco


def register_geometry(source: str):
    def deco(factory):
        _GEOMETRY[source] = factory
        return factory
    return deco


def register_importer(importer: FileImporter) -> FileImporter:
    _IMPORTERS[importer.name] = importer
    return importer


def live_source(name: str, settings: Settings) -> LiveSource:
    if name not in _LIVE:
        raise ValueError(f"unknown live source {name!r}; known: {', '.join(sorted(_LIVE)) or 'none'}")
    return _LIVE[name](settings)


def live_source_names() -> list[str]:
    return sorted(_LIVE)


def geometry_provider(source: str, settings: Settings) -> TrackGeometryProvider | None:
    factory = _GEOMETRY.get(source)
    return factory(settings) if factory else None


def importer_for(path: Path) -> FileImporter:
    ext = Path(path).suffix.lower()
    for importer in _IMPORTERS.values():
        if ext in importer.extensions:
            return importer
    raise ValueError(f"no importer for {ext or 'files without an extension'}")


def load_plugins(package: str = __name__) -> list[str]:
    """Import every plugin module in `package`; a broken plugin is logged and skipped."""
    pkg = importlib.import_module(package)
    loaded = []
    for info in sorted(pkgutil.iter_modules(pkg.__path__), key=lambda i: i.name):
        if info.name.startswith("_") or info.name in _NOT_PLUGINS:
            continue
        try:
            importlib.import_module(f"{package}.{info.name}")
        except Exception:
            log.exception("plugin %s failed to load and is skipped", info.name)
            continue
        loaded.append(info.name)
    return loaded

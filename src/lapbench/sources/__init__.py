"""Plugin registries. Sources register themselves here; callers never import a source directly."""
from __future__ import annotations

import importlib
import logging
from pathlib import Path
from typing import Callable

from ..config import Settings
from .base import FileImporter, LiveSource, TrackGeometryProvider

log = logging.getLogger(__name__)

_LIVE: dict[str, Callable[[Settings], LiveSource]] = {}
_GEOMETRY: dict[str, Callable[[Settings], TrackGeometryProvider]] = {}
_IMPORTERS: dict[str, FileImporter] = {}

BUILTIN_PLUGINS = ("lapbench.sources.ac", "lapbench.sources.demo", "lapbench.sources.csv_import")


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


def load_builtin_plugins() -> None:
    for module in BUILTIN_PLUGINS:
        try:
            importlib.import_module(module)
        except ModuleNotFoundError as exc:
            if exc.name != module:
                raise
            log.debug("plugin %s not available", module)

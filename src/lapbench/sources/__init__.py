"""Plugin registries for telemetry sources.

Sources register themselves here; callers never import a source directly.

A plugin is any module or sub-package inside this package (lapbench/sources/<name>). It is found
by load_plugins() and registers what it provides with the register_* functions below.
"""

from __future__ import annotations

import importlib
import logging
import pkgutil
from argparse import ArgumentParser, Namespace
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .base import FileImporter, LiveSource, TrackGeometryProvider

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class PluginCommand:
    name: str
    help: str
    configure: Callable[[ArgumentParser], None]  # add the command's arguments
    run: Callable[[Namespace], int]  # exit code


_LIVE: dict[str, Callable[[], LiveSource]] = {}
_GEOMETRY: dict[str, Callable[[], TrackGeometryProvider]] = {}
_IMPORTERS: dict[str, FileImporter] = {}
_NAMES: dict[str, str] = {}
_COMMANDS: dict[str, PluginCommand] = {}

# Modules in this package that are not plugins.
_NOT_PLUGINS = {"base"}


def register_command(
    name: str,
    help: str,
    configure: Callable[[ArgumentParser], None],
    run: Callable[[Namespace], int],
) -> None:
    """Register a plugin's own CLI command (e.g. a raw-capture tool) as `lapbench <name>`."""
    _COMMANDS[name] = PluginCommand(name, help, configure, run)


def plugin_commands() -> list[PluginCommand]:
    return [_COMMANDS[name] for name in sorted(_COMMANDS)]


def register_source_info(source_id: str, name: str) -> None:
    """Register the human-readable name the UI shows for a source id ("ac" -> "Assetto Corsa")."""
    _NAMES[source_id] = name


def source_name(source_id: str) -> str:
    return _NAMES.get(source_id, source_id)


def register_live_source(name: str):
    def decorator(factory):
        _LIVE[name] = factory
        return factory

    return decorator


def register_geometry(source: str):
    def decorator(factory):
        _GEOMETRY[source] = factory
        return factory

    return decorator


def register_importer(importer: FileImporter) -> FileImporter:
    _IMPORTERS[importer.name] = importer
    return importer


def live_source(name: str) -> LiveSource:
    if name not in _LIVE:
        known = ", ".join(sorted(_LIVE)) or "none"
        raise ValueError(f"unknown live source {name!r}; known: {known}")

    factory = _LIVE[name]
    return factory()


def live_source_names() -> list[str]:
    return sorted(_LIVE)


def geometry_provider(source: str) -> TrackGeometryProvider | None:
    factory = _GEOMETRY.get(source)
    return factory() if factory else None


def geometry_providers() -> list[tuple[str, TrackGeometryProvider]]:
    return [(source, factory()) for source, factory in sorted(_GEOMETRY.items())]


def importer_for(path: Path) -> FileImporter:
    extension = Path(path).suffix.lower()
    for importer in _IMPORTERS.values():
        if extension in importer.extensions:
            return importer

    described = extension or "files without an extension"
    raise ValueError(f"no importer for {described}")


def load_plugins(package: str = __name__) -> list[str]:
    """Import every plugin module in `package`; a broken plugin is logged and skipped."""
    package_module = importlib.import_module(package)
    modules = sorted(pkgutil.iter_modules(package_module.__path__), key=lambda info: info.name)

    loaded = []
    for info in modules:
        if info.name.startswith("_") or info.name in _NOT_PLUGINS:
            continue

        try:
            importlib.import_module(f"{package}.{info.name}")
        except Exception:
            log.exception("plugin %s failed to load and is skipped", info.name)
            continue

        loaded.append(info.name)

    return loaded

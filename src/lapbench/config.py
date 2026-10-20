"""Settings: defaults, overridden by lapbench.toml, overridden by CLI flags.

Top-level keys are core settings. Each TOML table ([name]) is that plugin's own section, passed
through untouched: the core never interprets it.
"""
from __future__ import annotations

import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

_PATH_FIELDS = ("data_dir",)


@dataclass
class Settings:
    data_dir: Path = Path("data")
    source: str | None = None          # live source for run / record, e.g. "ac"
    sample_hz: float = 60.0
    host: str = "127.0.0.1"
    port: int = 8765
    plugins: dict[str, dict] = field(default_factory=dict)   # [section] tables, keyed by plugin name

    def plugin(self, name: str) -> dict:
        return self.plugins.get(name, {})


def load_settings(path: Path = Path("lapbench.toml"), **overrides) -> Settings:
    values: dict = {}
    path = Path(path)
    if path.exists():
        values.update(tomllib.loads(path.read_text(encoding="utf-8")))
    values.update({k: v for k, v in overrides.items() if v is not None})
    plugins = {k: v for k, v in values.items() if isinstance(v, dict) and k != "plugins"}
    values = {**{k: v for k, v in values.items() if k not in plugins},
              "plugins": {**values.get("plugins", {}), **plugins}}
    known = {f.name for f in fields(Settings)}
    values = {k: v for k, v in values.items() if k in known}
    for key in _PATH_FIELDS:
        if values.get(key) is not None:
            values[key] = Path(values[key])
    return Settings(**values)

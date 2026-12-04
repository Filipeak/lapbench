"""One compressed .npz file per lap: root/laps/<session_id>/lap_<NNN>.npz."""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

from .model import FORMAT_VERSION, Lap, LapMeta, make_session_id

log = logging.getLogger(__name__)

# Hardcoded on purpose (no config file): the project's own data folder, so `record`, `serve` and
# plugin commands always meet in the same place whichever terminal or folder they start from.
DATA_DIR = Path(__file__).resolve().parents[2] / "data"


class LapStore:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.laps_dir = self.root / "laps"
        self._meta_cache: dict[Path, tuple[float, LapMeta]] = {}

    def _path(self, session_id: str, lap_number: int) -> Path:
        return self.laps_dir / session_id / f"lap_{lap_number:03d}.npz"

    def new_session_id(self, source: str, started: datetime) -> str:
        """A session id no other session in this store uses; reserved atomically by creating its folder."""
        while True:
            session_id = make_session_id(source, started)
            try:
                (self.laps_dir / session_id).mkdir(parents=True, exist_ok=False)
                return session_id
            except FileExistsError:
                started += timedelta(seconds=1)

    def save(self, lap: Lap) -> Path:
        path = self._path(lap.meta.session_id, lap.meta.lap_number)
        path.parent.mkdir(parents=True, exist_ok=True)
        meta = {**lap.meta.to_dict(), "format": FORMAT_VERSION}
        tmp = path.with_name(path.name + ".tmp")
        with open(tmp, "wb") as fh:
            np.savez_compressed(fh, meta_json=np.array(json.dumps(meta)), **lap.channels)
        os.replace(tmp, path)
        return path

    def _read_meta(self, path: Path) -> LapMeta | None:
        try:
            mtime = path.stat().st_mtime
            cached = self._meta_cache.get(path)
            if cached and cached[0] == mtime:
                return cached[1]
            with np.load(path, allow_pickle=False) as npz:
                meta = LapMeta.from_dict(json.loads(str(npz["meta_json"])))
        except Exception as exc:  # unreadable or foreign file: skip it, never break the list
            log.warning("skipping unreadable lap file %s: %s", path, exc)
            return None
        self._meta_cache[path] = (mtime, meta)
        return meta

    def list(self, source=None, track=None, layout=None, car=None) -> list[LapMeta]:
        wanted = {"source": source, "track": track, "layout": layout, "car": car}
        metas = []
        for path in sorted(self.laps_dir.glob("*/lap_*.npz")):
            meta = self._read_meta(path)
            if meta is None:
                continue
            if all(v is None or getattr(meta, k) == v for k, v in wanted.items()):
                metas.append(meta)
        metas.sort(key=lambda m: m.lap_number)
        metas.sort(key=lambda m: m.session_started, reverse=True)
        return metas

    def load(self, lap_id: str) -> Lap:
        session_id, _, number = lap_id.rpartition("-")
        if not session_id or not number.isdigit():
            raise KeyError(lap_id)
        path = self._path(session_id, int(number))
        if not path.exists():
            raise KeyError(lap_id)
        with np.load(path, allow_pickle=False) as npz:
            meta = LapMeta.from_dict(json.loads(str(npz["meta_json"])))
            channels = {k: npz[k] for k in npz.files if k != "meta_json"}
        return Lap(meta, channels)

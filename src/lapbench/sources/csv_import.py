"""Import one lap from a CSV whose columns are canonical channel names.

Required: time, speed, x, z (dist is integrated from speed when missing). Every other known channel is optional.
"""

from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

import numpy as np

from ..analysis import integrate_distance
from ..model import CHANNELS, REQUIRED_CHANNELS, Lap, LapMeta, make_session_id
from . import register_importer, register_source_info


class CsvImporter:
    name = "csv"
    extensions = (".csv",)

    def load(
        self, path: Path, source=None, track=None, layout=None, car=None, lap_time_ms=None
    ) -> list[Lap]:
        path = Path(path)
        with open(path, newline="", encoding="utf-8-sig") as fh:
            rows = list(csv.DictReader(fh))
        columns = set(rows[0]) if rows else set()
        missing = [c for c in REQUIRED_CHANNELS if c != "dist" and c not in columns]
        if missing:
            raise ValueError(f"{path.name} is missing columns: {', '.join(missing)}")
        names = [c for c in CHANNELS if c in columns]
        ch = {c: np.array([float(r[c]) for r in rows]) for c in names}
        if "gear" in ch:
            ch["gear"] = np.rint(ch["gear"]).astype(np.int64)
        if "dist" not in ch:
            ch["dist"] = integrate_distance(ch["speed"], ch["time"])
        span = float(ch["time"][-1] - ch["time"][0])
        started = datetime.fromtimestamp(path.stat().st_mtime).replace(microsecond=0)
        source = source or "csv"
        meta = LapMeta(
            source=source,
            track=track or "unknown",
            layout=layout or "",
            car=car or "unknown",
            session_id=make_session_id(source, started),
            session_started=started,
            lap_number=1,
            lap_time_ms=int(lap_time_ms) if lap_time_ms else round(span * 1000),
            valid=True,
            out_lap=False,
            in_lap=False,
            track_length=float(ch["dist"][-1]),
            sample_hz=(len(rows) - 1) / span if span > 0 else 0.0,
            recorded_at=datetime.now(),
        )
        return [Lap(meta, ch)]


register_source_info("csv", "CSV import")
register_importer(CsvImporter())

"""Import one lap from a CSV whose columns are canonical channel names.

Required: time, speed, x, z (dist is integrated from speed when missing). Every other known channel
is optional.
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

        # dist is not required: it can be integrated from speed.
        columns = set(rows[0]) if rows else set()
        missing = [name for name in REQUIRED_CHANNELS if name != "dist" and name not in columns]
        if missing:
            raise ValueError(f"{path.name} is missing columns: {', '.join(missing)}")

        channels = {}
        for name in CHANNELS:
            if name in columns:
                channels[name] = np.array([float(row[name]) for row in rows])

        if "gear" in channels:
            channels["gear"] = np.rint(channels["gear"]).astype(np.int64)
        if "dist" not in channels:
            channels["dist"] = integrate_distance(channels["speed"], channels["time"])

        duration = float(channels["time"][-1] - channels["time"][0])
        lap_time = int(lap_time_ms) if lap_time_ms else round(duration * 1000)
        sample_hz = (len(rows) - 1) / duration if duration > 0 else 0.0

        # The file's modification time stands in for when the session was driven.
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
            lap_time_ms=lap_time,
            valid=True,
            out_lap=False,
            in_lap=False,
            track_length=float(channels["dist"][-1]),
            sample_hz=sample_hz,
            recorded_at=datetime.now(),
        )
        return [Lap(meta, channels)]


register_source_info("csv", "CSV import")
register_importer(CsvImporter())

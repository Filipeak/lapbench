# lapbench

Record, import and analyse racing laps from any telemetry source. You get synced plots of speed, pedals, steering, gear, RPM and the time delta, plus a zoomable track map with the real track edges and your racing line, so you can compare laps.

Assetto Corsa (via its live shared memory) is the first source. Sources are plugins inside this project (`src/lapbench/sources/`). See [docs/plugins.md](docs/plugins.md) for the data contract and how to add one.

## Install

```
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
```

## Use

```
.venv\Scripts\lapbench run                 # record laps in the background + open the app
.venv\Scripts\lapbench record              # only record
.venv\Scripts\lapbench serve               # only the app (http://127.0.0.1:8765/)
.venv\Scripts\lapbench demo --laps 4 --track ks_brands_hatch --layout gp   # sample laps
.venv\Scripts\lapbench import lap.csv --track spa                         # import a CSV lap
.venv\Scripts\lapbench ac-probe --out captures\first.acprobe.gz           # raw AC capture (AC plugin command)
```

`python -m lapbench …` works too.

**Assetto Corsa:** start a session and drive. Each completed lap is saved automatically and shows up in the app within a few seconds. Laps that cut the track, out laps and in laps are recorded and tagged.

## Settings

Optional `lapbench.toml` in the folder you run from (see `lapbench.toml.example`):

| key | default | meaning |
|---|---|---|
| `data_dir` | `data` | where laps are stored (one compressed file per lap) |
| `source` | — | live source for `run` / `record` (e.g. `"ac"`) |
| `host`, `port` | `127.0.0.1`, `8765` | where the app listens |

Each plugin can have its own `[name]` section. For Assetto Corsa, `[ac]`:

| key | default | meaning |
|---|---|---|
| `root` | auto-detected from Steam | AC install folder (track edges and names) |
| `sample_hz` | `60` | recording rate for AC (it publishes ~333 Hz; 60–120 is plenty) |

## Tests

```
.venv\Scripts\python -m pytest -q
node --test "src/lapbench/web/js/tests/*.test.mjs"
.venv\Scripts\python scripts\smoke_ui.py          # headless Edge check of the real app
```

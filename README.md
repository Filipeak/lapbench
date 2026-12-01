# lapbench

Record, import and analyse racing laps from any telemetry source. You get synced plots of speed, pedals, wheel slip, steering, gear, RPM and the time delta, plus a zoomable track map with the real track edges and your racing line and a G-G circle (sideways against forward/back G), so you can compare laps.

The **Corners** row shows where a lap gains and loses time, corner by corner, against the reference lap or against your best run of each corner. It also shows your **theoretical best**: your best corners from all your clean laps, added up. Click a corner to zoom the plots and the map to it. Each corner also shows how far a typical clean lap is from your best there (sort by it to find where you're least consistent), and flags lock-ups and wheelspin from the wheel speeds. The map's **Δ** button colours the line green where the lap gains on the reference and red where it loses. Corner names come from the track (AC's `data/sections.ini`). On tracks without them, corners are found in your fastest lap.

To keep the screen short, click the chips above the plots to hide charts you don't need (or All / None), collapse the Corners panel with the chevron next to its name, and turn the corner markers on the map off and on with ◉. The browser remembers these choices.

Sources are plugins inside this project (`src/lapbench/sources/`). Assetto Corsa (via its live shared memory) is the first one. See [docs/plugins.md](docs/plugins.md) for the data contract and how to add a source.

## Install

```
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
```

## How it works

Recording and analysis are **two separate programs** that share nothing but the lap files in the project's `data\laps\` folder:

```
lapbench record ac   ──writes a file per finished lap──▶   data\laps\   ◀──reads──   lapbench serve ──▶ browser
```

Open two terminals in the project folder:

```
.venv\Scripts\lapbench record ac      # waits for Assetto Corsa; saves every finished lap
.venv\Scripts\lapbench serve          # the web app at http://127.0.0.1:8765/
```

Either can run without the other, start in any order, and be restarted at any time. `serve` rescans the folder on every refresh (the page polls every 5 s), so laps saved by the recorder appear on their own. Laps are written to a temporary file and renamed, so `serve` never sees a half-written lap.

Other commands:

```
.venv\Scripts\lapbench demo --laps 4 --track ks_brands_hatch --layout gp   # sample laps (demo plugin command)
.venv\Scripts\lapbench import lap.csv --track spa                         # import a CSV lap
.venv\Scripts\lapbench ac-probe --out captures\first.acprobe.gz           # raw AC capture (AC plugin command)
```

`python -m lapbench …` works too, and so does `lapbench recorder ac`.

## No configuration

There is no config file. The few values are constants in the code:

| what | where | value |
|---|---|---|
| laps folder | `DATA_DIR` in `src/lapbench/storage.py` | `<project>\data` |
| web address | `HOST`, `PORT` in `src/lapbench/__main__.py` | `127.0.0.1:8765` |
| AC recording rate | `SAMPLE_HZ` in `src/lapbench/sources/ac/live.py` | 60 samples/s (AC publishes ~333 Hz) |
| AC install folder | `AC_ROOT` in `src/lapbench/sources/ac/install.py` | `None` = auto-detect from Steam |

## Tests

```
.venv\Scripts\python -m pytest -q
node --test "src/lapbench/web/js/tests/*.test.mjs"
.venv\Scripts\python scripts\smoke_ui.py          # headless Edge check of the real app
```

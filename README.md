# lapbench

Record, import and analyse sim racing laps. lapbench saves every lap you drive and shows them
side by side in a local web app, so you can see where you gain and lose time, corner by corner.

Assetto Corsa is supported out of the box. Other games can be added as source plugins.

![lapbench comparing two laps at Silverstone](assets/overview.png)

## What it does

- **Records laps live** from Assetto Corsa's shared memory, one file per finished lap. Out laps,
  in laps and laps over track limits are tagged, and your best and the reference lap are marked.
- **Synced plots** of speed, throttle and brake, wheel slip, steering, gear, RPM and the time
  delta to a reference lap, against distance or time. Compare up to four laps at once.
- **Track map** with the real track edges and each lap's racing line. Scroll to zoom, drag to
  move, and hover the line to read every channel at that point. The Δ button colours the line
  green where the lap gains on the reference and red where it loses.
- **G-G circle**: sideways against forward/back G for every lap you compare.
- **Corners**: the time gained or lost in each corner against the reference lap or against your
  best run of that corner, with entry, slowest and exit speed, braking point and where full
  throttle comes back. Click a corner, in the list or on the map, to zoom the plots and the map
  to it.
- **Theoretical best**: your best run of every corner from all your clean laps, added up.
- **Consistency**: how far a typical clean lap is from your best in each corner, so you can sort
  by where you are least consistent.
- **Lock-ups and wheelspin**, found from the wheel speeds and flagged per corner.
- **CSV import** and a **demo source** that generates laps, so you can try it without a game.

Corner names come from the track (Assetto Corsa's `data/sections.ini`). On tracks without them,
corners are found in your fastest lap.

![Corners panel with per-corner gains and losses](assets/corners.png)

Hover any plot or the map and the cursor follows in all of them. Drag across a plot to zoom the
plots and the map to that stretch:

![Hovering and zooming](assets/hover-zoom.gif)

## Quick start

You need Windows and Python 3.11 or newer. Recording live laps also needs Assetto Corsa.

```
git clone https://github.com/Filipeak/lapbench.git
cd lapbench
python -m venv .venv
.venv\Scripts\python -m pip install -e .
```

Try it without a game first:

```
.venv\Scripts\lapbench demo      # 5 sample laps on a built-in test track
.venv\Scripts\lapbench serve     # open http://127.0.0.1:8765/
```

Record your own laps in Assetto Corsa. Run these in two terminals, in any order:

```
.venv\Scripts\lapbench record ac     # waits for the game, saves every finished lap
.venv\Scripts\lapbench serve         # the web app at http://127.0.0.1:8765/
```

Drive, and each lap shows up in the browser a few seconds after you cross the line. Tick laps in
the list to compare them; click a lap to make it the reference.

## How it works

Recording and analysis are two separate programs. They share nothing but the lap files in the
project's `data\laps\` folder:

```
lapbench record ac  ──writes a file per finished lap──▶  data\laps\  ◀──reads──  lapbench serve ──▶ browser
```

Either can run without the other and be restarted at any time. `serve` rescans the folder on
every refresh (the page polls every 5 s), so new laps appear on their own. Laps are written to a
temporary file and renamed, so `serve` never sees a half-written lap.

Track edges and corner names are read from your Assetto Corsa install, which is found through
Steam.

## Commands

```
lapbench record ac                                  # record live laps from Assetto Corsa
lapbench serve                                      # the web app
lapbench demo --track ks_silverstone --layout gp    # sample laps on an installed AC track
lapbench import lap.csv --track spa                 # import a CSV lap
lapbench ac-probe --out captures\first.acprobe.gz   # raw shared memory capture, for debugging
```

Run them as `.venv\Scripts\lapbench …` or activate the venv first. `python -m lapbench …` works
too.

A CSV lap needs the columns `time` (s), `speed` (km/h), `x` and `z` (m). Optional columns:
`dist`, `throttle`, `brake`, `steer`, `gear`, `rpm`, `y`, `wheel_fl`, `wheel_fr`, `wheel_rl`,
`wheel_rr`, `g_lat` and `g_lon`.

## Configuration

There is no config file. The few settings are constants in the code:

| Setting           | Where                                             | Default                      |
| ----------------- | ------------------------------------------------- | ---------------------------- |
| Laps folder       | `DATA_DIR` in `src/lapbench/storage.py`           | `<project>\data`             |
| Web address       | `HOST`, `PORT` in `src/lapbench/__main__.py`      | `127.0.0.1:8765`             |
| AC recording rate | `SAMPLE_HZ` in `src/lapbench/sources/ac/live.py`  | 60 samples/s                 |
| AC install folder | `AC_ROOT` in `src/lapbench/sources/ac/install.py` | `None` (found through Steam) |

## Adding a source

Sources are plugins in `src/lapbench/sources/` and are picked up automatically. A source turns a
game's data into laps with the channels above; see `sources/demo.py` for a small example and
`sources/ac/` for a full one.

## Development

```
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m pytest
node --test "src/lapbench/web/js/tests/*.test.mjs"
.venv\Scripts\python scripts\smoke_ui.py         # checks the real app in headless Edge
```

Python is formatted with `ruff format`, the web app with Prettier (`.prettierrc.json`).

## License

MIT, see [LICENSE](LICENSE). Bundled: [uPlot](https://github.com/leeoniya/uPlot) (MIT) and the
[Geist](https://github.com/vercel/geist-font) fonts (SIL Open Font License).

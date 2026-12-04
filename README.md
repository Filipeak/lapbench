# lapbench

lapbench records your laps in Assetto Corsa and lets you compare them in your browser. It shows
where you lose time, corner by corner, and what you did differently there: braking earlier,
carrying less speed, getting back on the throttle later.

Everything runs on your own PC. Nothing gets uploaded.

![Two laps of Silverstone compared in lapbench](assets/overview.png)

## Getting started

You need Windows and Assetto Corsa.

1. Install Python 3.11 or newer from [python.org](https://www.python.org/downloads/). In the
   installer, tick "Add python.exe to PATH" before you click Install.
2. Download [lapbench.zip](https://github.com/Filipeak/lapbench/releases/latest/download/lapbench.zip).
   Right-click it and choose Extract All. Put it somewhere you'll find it again, for example your
   Documents folder.
3. Open the unzipped lapbench folder and double-click `start.bat`.

The first time, `start.bat` sets lapbench up, which takes a minute or two. After that it starts
right away. It opens lapbench in your browser and waits for Assetto Corsa, so it doesn't matter
whether the game is already running, or whether you start it from Steam or Content Manager.

Then go and drive. Each lap shows up in the browser a few seconds after you cross the line. Leave
the black window open while you drive and close it when you're done.

Windows might warn you about `start.bat` the first time, because it came from the internet. Click
"More info" and then "Run anyway".

## Comparing laps

Your laps are listed on the left, grouped by session. When you open lapbench it ticks your best
lap and the best lap of your latest session. Tick up to four laps to compare them. The reference
lap is the one the others are measured against: it's the fastest lap you ticked, unless you click
a lap to choose it yourself.

The plots show speed, throttle, brake, wheel slip, steering, gear and RPM along the lap, and the
delta, which is how far behind or ahead of the reference you were at each point. Move the mouse
over any plot or over the track map and all of them follow along. Drag across a plot to zoom in on
that part of the lap. The buttons above the plots hide the ones you don't need.

![Hovering over the plots and zooming in](assets/hover-zoom.gif)

The track map shows the real track edges with each lap's line on it. Scroll to zoom and drag to
move around. The button with the triangle colours your line green where you gain on the reference
and red where you lose.

Under the plots, the G-G circle shows how much grip you used: sideways in the corners against
forward and back under braking and acceleration.

## Corners

The Corners panel splits the lap into corners and lists how much time you gained or lost in each
one, biggest loss first. You can compare against the reference lap or against your best ever run
through each corner.

Click a corner, in the list or on the map, to zoom in on it. You'll see both runs side by side:
entry speed, slowest point, exit speed, where you started braking and where you were back on full
throttle. Lock-ups and wheelspin are flagged.

At the top of the panel is your theoretical best: your best run through every corner, added up
from all your clean laps. It's what you'd do if you put all your best corners into one lap.

The Typical column shows how far a normal lap of yours is from your best in that corner. Sort by
it to find the corners where you're least consistent.

Corner names come from the track. Tracks that don't name their corners get T1, T2 and so on.

![The Corners panel with Becketts selected](assets/corners.png)

## Your laps

Laps are saved in the `data\laps` folder inside lapbench, one folder per session. Copy that folder
to back them up, and delete a session's folder to get rid of it. When you update lapbench to a new
version, copy the `data` folder into the new lapbench folder. Out laps, in laps and laps over
track limits are tagged, and they don't count towards your theoretical best.

## If something goes wrong

- If the browser doesn't open, go to http://127.0.0.1:8765/ yourself.
- If a lap doesn't show up, it isn't finished yet: laps appear once you cross the line. Your first
  lap out of the pits counts as an out lap.
- If the black window says port 8765 is already in use, lapbench is already running in another
  window. Use that one, or close it and start again.
- If `start.bat` says it needs Python even though you installed it, run the Python installer again
  and make sure "Add python.exe to PATH" is ticked.
- If the map has no track edges or corner names, lapbench couldn't find your Assetto Corsa
  install (it looks for it through Steam). Open `src\lapbench\sources\ac\install.py` in Notepad
  and change the line `AC_ROOT: Path | None = None` to point at your game folder, for example
  `AC_ROOT: Path | None = Path(r"D:\Steam\steamapps\common\assettocorsa")`. Keep the `r` and the
  quotes.

## For developers

lapbench is Python (Flask and numpy) with a plain JavaScript page, no build step. Recording and
the web app are separate programs that only share the lap files, so either can be restarted at
any time. `start` runs both from one window.

```
git clone https://github.com/Filipeak/lapbench.git
cd lapbench
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"

.venv\Scripts\lapbench record ac            # record laps from Assetto Corsa
.venv\Scripts\lapbench serve                # the web app (--no-browser to skip opening it)
.venv\Scripts\lapbench start ac             # both at once; this is what start.bat runs
.venv\Scripts\lapbench demo                 # sample laps on a built-in test track
.venv\Scripts\lapbench import lap.csv --track spa
.venv\Scripts\lapbench ac-probe --out captures\first.acprobe.gz
```

`ac-probe` saves a raw capture of the game's shared memory, which is handy for debugging.

A CSV lap needs the columns `time` (s), `speed` (km/h), `x` and `z` (m). It can also have `dist`,
`throttle`, `brake`, `steer`, `gear`, `rpm`, `y`, `wheel_fl`, `wheel_fr`, `wheel_rl`, `wheel_rr`,
`g_lat` and `g_lon`.

There's no config file. The few settings are constants in the code: `DATA_DIR` in `storage.py`,
`HOST` and `PORT` in `__main__.py`, and `SAMPLE_HZ` and `AC_ROOT` in the `sources/ac` folder.

Other games can be added as source plugins in `src/lapbench/sources/`. `demo.py` is a small
example and `ac/` a full one.

Tests and formatting:

```
.venv\Scripts\python -m pytest
node --test "src/lapbench/web/js/tests/*.test.mjs"
.venv\Scripts\python scripts\smoke_ui.py
.venv\Scripts\python -m ruff format .
npx prettier --write "src/lapbench/web/**/*.{js,mjs,css,html}"
```

`smoke_ui.py` checks the real app in headless Microsoft Edge.

## License

MIT, see [LICENSE](LICENSE). lapbench includes [uPlot](https://github.com/leeoniya/uPlot) (MIT)
and the [Geist](https://github.com/vercel/geist-font) fonts (SIL Open Font License).

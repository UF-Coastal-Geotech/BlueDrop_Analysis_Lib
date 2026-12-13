#import "../template.typ": *

= Library Structure

#table(
  columns: (auto, 1fr),
  stroke: none,
  table.hline(),
  [*Module*], [*Contents*],
  table.hline(stroke: 0.5pt),
  [`config`, `survey`], [`SurveyConfig`, `Survey`, `SurveyResult`: processing a survey, tables, review, saving],
  [`plotting`], [`plot_file`, `plot_drop`, `plot_bearing`],
  [`cli`], [The `bluedrop` command: `process`, `review`, `calibrations`],
  [`pipeline`], [`process_file`: one file from raw counts to drop profiles, with a status and reasons],
  [`io`], [Raw file reading, calibration factors, tip properties],
  [`detection`], [Drop windows; the original detection algorithm in `detection.legacy`],
  [`processing`], [Accelerometer stitching, integration, contact area and bearing capacity],
  [`mechanics`], [Bearing capacity, fluid forces, friction angle, relative density, White et al. framework],
  [`geometry`], [Tip geometry and soil contact area],
  [`constants`, `units`], [Constants (gravity, sample rate, tip types) and unit conversions],
  [`machine_learning`], [Random forest sediment classifier],
  table.hline(),
)

Processing a survey:

```python
import bluedrop as bd

cfg = bd.SurveyConfig(data_dir="BD 3 Brazos River July 19 bin files",
                      unit=3, calibration="Texas_2018",
                      tip_type="cone", tip_date="April_2024",
                      k_factors=[0.5, 1.0])
cfg.set_drop_type("air", files=["bLog04FC"])     # overrides, saved with the config
result = bd.Survey(cfg).process()

result.files_table()      # status (processed, no_drop, needs_review, unreadable) and reasons
result.drops_table()      # one row per drop: impact velocity, depth, bearing summaries
result.needs_review()     # files to look at by hand
result.save("outputs/brazos")
```

A file that might contain a drop is never classified `no_drop`: if a drop can't be
processed automatically the file is marked `needs_review`, its other drops are still
processed, and the reason is recorded. After picking a drop by hand with
`cfg.add_manual_drop(file, release, impulse_start, impulse_end)` the file can be
reprocessed with `bd.Survey(cfg).process(files=[file])`.

Processing a whole dataset (every folder with `.bin` files under a directory), one
folder at a time with a line of progress per folder:

```python
summary = bd.process_tree("test_data/VT-14098790-Kiptoo", "outputs/kiptoo", workers=8)
```

or `bluedrop process-tree ROOT --out OUT --workers 8`. Each folder's calibration is
identified (`bd.best_calibration`; its verdict is recorded and a calibration that
doesn't fit is still used), the results are saved to `OUT/<folder>/` as soon as the
folder is done, and `OUT/summary.csv` gets one row per folder: calibration and
verdict, sensors left out, drops, possible drops, files for review, pressure
verdict, time and any error. Running it again skips the folders already in the
summary, so an interrupted run continues; `redo=True` (`--redo`) processes
everything again. A folder that fails is recorded with its error (`error.txt` in its
output folder) and the run goes on.

The full function-level API reference is generated with Sphinx and hosted at
#link("https://bluedrop-analysis-lib.readthedocs.io")[Read the Docs].

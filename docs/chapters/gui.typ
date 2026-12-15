#import "../template.typ": *

= The Desktop App

The library can be used three ways: from Python code (large and automated runs,
notebooks), from the command line (`bluedrop process`, `bluedrop process-tree`)
and in the desktop app, for day to day projects where you look at the data:

```bash
bluedrop gui                          # start with an empty project
bluedrop gui outputs/my_survey        # open a project
bluedrop gui "path/to/bin files"      # set up a project for a data folder
```

All three work on the same *project*: an output folder with `config.json` (every
setting, the review decisions) and the results (`files.csv`, `drops.csv`,
`detections.json` with the drop windows, one profile per drop in `drops/`).
Nothing is written to the data folder. In code a project is `bluedrop.Project`:

```python
project = bd.Project.new("data/May 22", "outputs/may22")   # identifies the calibration
project.process(progress=print, workers=4)                 # saved in outputs/may22
project.review_files()
project.decide("bLog0054", 71902, "drop")                  # saved, the file processed again
project = bd.Project.open("outputs/may22")                 # later
project.load_results()                                     # the saved results
project.notes                                              # what changed since
```

Opening a project loads the saved results without processing (about 2 s for
357 files): the tables, the drop windows and candidates, and the profiles of the
processed drops. `result.json` records the library version and the settings
they were made with. Files whose review decisions changed since the results were
saved (a decision made but the results not saved) or whose raw data changed are
processed again; other differences, a newer library version, changed settings,
new files in the data folder, are listed in the log: process again to bring them
in. The sensor check is saved too and not repeated while the raw files are the
same.

== Workflow

+ *Set up.* Pick the data folder and the output folder, then *Identify from the
  data*: the calibrations are ranked against the raw files, with their score,
  verdict and the checks that are off. The best one is selected; click another
  row to use it. Then tip, drop type, strain rate
  correction, K factors and contact areas.
+ *Process.* Runs in the background with a progress bar (parallel workers start
  as separate processes). Stored drop windows and review decisions of the output
  folder are reused unless *Detect the drops again* is ticked. The summary gives
  the files by status, the drops processed, accelerometers left out by the sensor
  check and whether the pore pressure followed the falls.
+ *Review.* The files that need review, with why. The deceleration and the pore
  pressure are shown on linked time axes, with the neighbouring files shaded as
  context (time is from the start of the file, so a drop starting in the previous
  file has a negative release). Every acceleration peak of at least 2 g is a
  candidate with its tier (drop, possible, rejected) and evidence. For the
  selected candidate:
  - *Drop* (D) accepts it, *Not a drop* (N) rejects it;
  - *Pick window* (P): click the release, the impact start and the impact end;
  - *Add missed drop* (A): the same for a drop the detector didn't find (its
    peak is the largest reading between the impact start and end);
  - *Clear decision* (C); *File reviewed* (R) takes the file off the review
    list with a note, keeping its reasons.

  Each decision is saved in `config.json` straight away and the file is processed
  again, so its status and drops update. ←/→ go to the previous and next file.
+ *Results.* The drops table (sortable, all columns on request) and, for the
  selected drop, the deceleration, velocity and $q_"sbc"$ against depth. Export
  the drops table (CSV or Excel) or a drop's profile.

Decisions are applied every time the files are processed, also from code and the
command line; see the review section of the processing chapter.

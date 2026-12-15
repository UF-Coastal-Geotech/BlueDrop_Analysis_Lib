---
name: bluedrop
description: Working with the BlueDrop Analysis Library (UF Coastal Geotech) and BlueDrop portable free fall penetrometer (PFFP) data. Use when processing BlueDrop .bin files, choosing calibration factors, running or changing drop detection, bearing capacity or soil property calculations, running the regression tests or detection survey, finding BlueDrop data on DesignSafe, or editing the Typst manual.
---

# BlueDrop Analysis Library

Repo: `UF-Coastal-Geotech/BlueDrop_Analysis_Lib`. Python package is `bluedrop/` (`from bluedrop.io import ...`;
it was `lib` before the restructure). Install: `pip install git+https://github.com/UF-Coastal-Geotech/BlueDrop_Analysis_Lib`,
or for development `conda env create --file environment.yml` (env `PFFP_Analysis`, editable install). Python 3.10+.
Versions from git tags (setuptools-scm); `bd.__version__` is saved in every config.json. Spreadsheets ship in
`bluedrop/data/`. `conda run` does not pass stdin, so
write scripts to a file instead of using heredocs with `conda run ... python -`.

## Working rules

- Never commit to `master`; work on a branch.
- Document every change in `CHANGELOG.md` (Unreleased: Added / Changed / Removed / Fixed) and, for theory or
  behavior changes, in the Typst manual (`docs/`, build with `make pdf`). Remove replaced functions instead of
  keeping old versions, and note the removal in the changelog.
- Run `python -m pytest -q tests` before committing. Regression baselines must not change unless the change is
  intended; regenerate with `python -m tests.regression.make_baseline [dataset]` and say why in the commit.
- Downloaded data: raw files and metadata only (field logs, readmes, `.ini`, processing scripts). No processed
  results (processed Excel sheets, figures). Data lives in `test_data/` (git-ignored) with a `SOURCE.md` per
  dataset recording provenance and calibration.
- Field logs and published results (e.g. Albatal's FRF workbooks) are reference points, not ground truth; they
  may contain errors. Report disagreements and check the raw signal; don't tune the code to match them.
- Don't touch GitHub issues/PRs (comment, close) without asking.

## The instrument

- BlueDrop by BlueCDesigns, 63.1 cm long, 8.75 cm diameter, ~7.7 kg with the 60 deg cone tip.
- Samples continuously at **2 kHz**. Each `.bin` file is 120,000 rows = 60 s, 3.6 MB.
- Five vertical accelerometers (2g, 18g, 50g, 200g, 250g; the 2g saturates at ~2.0 g), a dual axis 55g tilt
  accelerometer (x, y) and a pore pressure transducer behind the tip (u2, up to ~2 MPa).
- Deployed in free fall from a boat on a rope, or by hand on beaches ("air drops").

## Raw file format

- 10 columns of 3-byte **big-endian signed** integers per row:
  `[Count, Unknown, 2g, 18g, 50g, pore_pressure, 200g, 55g_x_tilt, 55g_y_tilt, 250g]`.
- `Count` is a sample counter, +1 per row, continuous across consecutive files (a missing file shows as a gap of
  exactly 120,000). It's 24-bit signed and wraps at 2^24, so compare `(b - a) % 2**24`. A drop crossing a file
  boundary (Brazos bLog059C -> 059D) shows no time gap (at most 1-2 samples), so recordings are treated as continuous.
- `Unknown` is constant `-4194304` (`0xC00000`).
- Conversion: `value = (raw + offset) / scale`; accelerometers in g, pressure in psi (library converts to kPa
  with 6.89476). MATLAB scripts use `(raw - c)/scale`, so `offset = -c`.
- File names `bLogXXXX.bin`, XXXX is a hex file number that increments per minute of recording.

## Calibration

`bluedrop/data/BlueDrop_Calibration_Factors.xlsx`, one sheet per unit (`bluedrop_1`, `_2`, `_3`, `_9`), columns
`<date>_offset` / `<date>_scale`. Load with `bluedrop.io.load_calibration(unit, "<date>")`.

| Unit | Columns | Source |
|---|---|---|
| 1 | March_2023, Duck_2019, Duck_2021 | Duck from DUNEX MATLAB (Brilli et al., VT 22329502) |
| 2 | March_2023, Texas_2018, Duck_2021 | Texas_2018 from PRJ-2661 MATLAB, Duck_2021 from DUNEX |
| 3 | Sequim_2021, Texas_2018 | Texas_2018 from PRJ-2661 MATLAB script |
| 9 | October_2023 | |

Calibrations carry over between years. To identify the unit/calibration for unknown data, score each calibration:
the vertical accelerometers must agree inside their ranges and the magnitude of (axial, x, y) at rest must be 1 g.
This picks the right calibration on every dataset where it's known: `bluedrop identify-calibration FOLDER` (or `bluedrop.io.identify_calibration`). The 200g sensor is often unreliable.
The ranking always has a top entry, even when nothing fits: use `bd.best_calibration(folder)` -> (unit, calibration,
verdict "fits" < 1 / "check" 1-3 / "no fit" > 3, table); `sensors_off` names the sensors outside tolerance (Herschel
Island and VT Cannon Beach fit BD1 Duck_2019 except the 250g). The pressure calibration isn't checked there; the
pressure response check after processing catches it (Delaware 2019, Louisiana 2014).
Surveys check their accelerometers against the calibration before processing (`check_sensors=True` default) and leave
out the ones that don't fit, with a warning (`result.accelerometers`, `result.sensor_check`); impacts beyond the
remaining range are flagged as clipped.
`<date>_sample_shift` columns: the 50g and 250g channels lag the 2g/18g by one sample (issue #8), shift +1 where
measured (every unit/year measured has it: BD1 2019/2021, BD2 2018/2021/2023, BD3 2017-2021), 0 = not measured
(BD1 March_2023, BD9 October_2023); estimate with
`python -m tools.estimate_sensor_shifts --data-dir D --unit U --calibration C`.
Tip properties: `bluedrop/data/BlueDrop_Cone_Values.xlsx` (cone / parabola / blunt, `April_2024`). The
parabola `radius_coeff` is a length in cm (r^2 = radius_coeff * depth).
The tip sheet has formula cells (cone `tip_height` = `=8.48-0.93`): saving it with openpyxl drops the cached
values and pandas then reads NaN. Edit those workbooks in Excel/LibreOffice or by editing the sheet XML.

## Library pipeline

```python
import bluedrop as bd
cfg = bd.SurveyConfig(data_dir=folder, unit=3, calibration="Texas_2018", k_factors=[0.5])  # JSON save/load
cfg.set_drop_type("air", files=["bLog04FC"]); cfg.add_manual_drop("bLog059D", release, start, end)
result = bd.Survey(cfg).process(files=None, progress=None, workers=8)   # identical to workers=1
result.files_table(); result.drops_table(); result.needs_review(); result.save(out_dir)
drop = result.drop("bLog0595", 1)   # .window, .impulse, .release, .bearing[area], .drop_type
```

Lower level: `bluedrop.io` (read_raw, load_calibration, calibrate, load_tip, identify_calibration),
`bluedrop.pipeline.process_file`, `bluedrop.processing` (stitch_accelerometers, integrate_drop, bearing_table),
`bluedrop.detection` (legacy, phases), `bluedrop.mechanics` (bearing, fluid, friction_angle, geotech,
relative_density, soil, white), `bluedrop.geometry`, `bluedrop.constants` (GRAVITY, SAMPLE_RATE_HZ), `bluedrop.units`.
Lint: `ruff check .` (pyflakes rules).

- Rewrite complete (steps 1-4). Next: drag coefficient fit from the free fall, sensor switch offsets, then the new
  detection (phase model + feature classifier, legacy detector kept as the baseline in the survey).
- Plots: `bluedrop.plotting.plot_file(survey.load_signals(f), result.file(f).drops, interactive=False)`,
  `plot_drop(drop)`, `plot_bearing(drop, area)`; figures returned, never shown.
- CLI: `bluedrop process --data-dir D --unit 3 --calibration X --out O --workers 8` (or `--config`),
  `bluedrop review O`, `bluedrop calibrations 3`. Walkthrough: `Examples/walkthrough.ipynb`.
- Files written back to back form recordings (`bluedrop.io.find_recordings`, counter continuity). Each file is
  processed with its neighbours as context, so drops crossing file boundaries are handled (`spans_files` in the
  drops table). No time gap between files was found (Brazos bLog059C -> 059D). The old `data_classes` (pffpFolder/pffpFile/Drop) are removed; `Examples/` notebooks
  still use them (marked legacy in `Examples/README.md`).
- File status: `needs_review` whenever a possible drop isn't fully processed (unconfirmed acceleration peaks,
  count mismatches with a >= 2 g peak, missing release/impulse points). Never silently `no_drop` a file with an
  impact-sized peak. Complete drops are processed even in review files.
- Accelerometers are stitched per sample: smallest-range sensor that contains the largest reading magnitude, the
  largest-range sensor when all are saturated.
- Detection: peaks in the stitched acceleration, cross-checked against pore pressure derivative peaks; a count
  mismatch marks the file for review. Release = first ~1 g point before the peak; impulse start/end by gradient
  tolerances. Tolerances are hardcoded and unit dependent (issues #6, #14); release can land in a pre-impact peak
  (#9).
- Drag in water: `drag_coeff` 0.33 + `rope_drag_per_m` 0.017 x rope paid out in water (ODE fit, BlueDrop_Learned_Parameters);
  0.38 with rope 0 is the old constant (contains the rope's average). Never add the rope term to 0.38.
- Velocity is integrated from the release (user's choice; the impulse end isn't reliably at rest). Drift (0.01-0.03 g
  reading errors) is reported as `integration_residual_m_s` (velocity at the first still moment: quiet 1 g AND flat
  pressure) and > 0.5 m/s means review; it's not corrected (zero velocity correction tested, not adopted).
- Pore pressure is corrected for filter lag (tau = 75 ms) and Bernoulli suction (Cp = -0.4, before impact only),
  fitted with `python -m tools.fit_pressure`; per drop `drop.pressure`, drops table `max_excess_pore_pressure_kpa`.
- Three ways in: code, CLI, desktop app (`bluedrop gui [FOLDER]`, `bluedrop/gui/`, PySide6 + pyqtgraph, optional
  extra `gui`). The app is a thin layer over `bluedrop.Project` (config + output folder + result; decide/undecide/
  mark_reviewed reprocess one file). Keep logic in Project/library, not in the GUI. GUI test: tests/test_gui.py
  (offscreen, workers=1; scripts that use workers>1 need an `if __name__ == "__main__"` guard, spawn).
- Saved results load without processing: `SurveyResult.load(out)` (needs result.json, written by save);
  `Project.load_results()` reprocesses only files whose decisions/raw data changed, `project.notes` lists other
  differences. Sensor check is saved in result.json and reused when raw files are unchanged.
- Review decisions: `cfg.decide(file, peak, 'drop'|'not a drop', release, impulse_start, impulse_end)`,
  `cfg.mark_reviewed(file, note)`; saved in config.json and applied on every processing (per candidate, unlike
  `add_manual_drop` which replaces detection for the file).
- Whole datasets: `bd.process_tree(root, out_dir, workers=8)` / `bluedrop process-tree ROOT --out OUT`: per folder
  calibration (best_calibration), results saved per folder, summary.csv, resumable. Use this instead of ad hoc loops.
- `result.save(dir)` writes detections.json; `Survey(cfg).process(reuse=dir)` reuses windows of unchanged files
  (`redetect=True` to detect again); results are identical and files without drops aren't read.
- Candidates have a tier: drop / possible (weaker fall that stands out from the noise: impact SNR >= 100 or a quiet
  fall; processed, file to review) / rejected, plus a 0-1 score and evidence (noise_g, impact_snr, ...). Label them by
  eye with `python -m tools.label_candidates` (labels in test_data/labels/candidate_labels.csv).
- Pressure evidence counts only above the record's own noise (pressure_change_noise): noisy channels (+-40 kPa) no
  longer confirm bumps or flag files.
- Detection (`bluedrop.detection.falls`, default): candidates = acceleration peaks >= 2 g, window from the phase
  model, a drop if a fall comes before it (magnitude of vertical+tilt below 0.6 g for >= 0.2 s, or pressure rising
  >= 4 kPa/s before the impact), else `rejected` (kept, no review). Evidence per candidate in the drops table
  (`dip_s`, `pressure_rate_before_impact_kpa_s`). `LegacyDetectionConfig()` runs the original detector.
  Measure any detection change with `python -m tools.evaluate_detection` (field logs, Mouth_1).
- Pressure: `pressure_response` per drop (~1 when the sensor follows the fall); surveys with median < 0.5 get no
  corrected/excess pore pressure (`result.pressure_ok`). Bad: York July 2020, Delaware 2019, Louisiana 2014.
- Each drop has `medium` (air / water / air_then_water) from the reading at the end of the fall; `drop_type="auto"`
  (default) uses it, air drops don't need a pressure match. `identify_calibration` scores < ~0.7 are good; NaN checks
  (never still, no impacts) are left out of the score.
- q_sbc columns: `qsbc_<area[:4]>_<k>` for `log`, `qsbc_<area[:4]>_<type>_<k>` for `Brilli`, `invHyperSin`,
  `powerLaw`. No strain rate correction (f_SR = 1) where velocity <= 0.
- Theory, equations and verified references (Albatal 2020, Jaber & Stark 2023, Brilli 2023, Jamiolkowski 2003,
  White 2018) are in the Typst manual, `docs/chapters/`.

## Tests and tools

- `tests/regression/`: end-to-end baselines per dataset (`mouth_1`, `brazos`), plus drop counts vs the field log.
  Datasets are defined in `tests/regression/pipeline.py`; missing data skips the test.
- `python -m tools.detection_survey --out survey.csv`: runs `process_file` on every PRJ-2661 file, one row per
  file (status, reasons, detected/processed drops, expected drops from the field logs).
  Use it to measure any detection change.

## Data

| Dataset | Location | Unit / calibration | Ground truth |
|---|---|---|---|
| Mouth_1 (VIMS) | `Mouth_1/` (8 files, tracked in git so CI runs its regression test) | BD3 Sequim_2021, cone April_2024, water | 1 drop per file |
| DesignSafe PRJ-2661, Texas rivers 2018 (Jaber, Stark) | `test_data/PRJ-2661/` (1,628 files) | BD2 and BD3, Texas_2018, water, rope | BD3 field logs give drops per file; BD2 logs only file ranges |
| VT figshare 14101769 (Albatal), FRF Duck NC 2015-16 | `test_data/VT-14101769/FRF_Beach/` | BD2 Texas_2018 fits | FRF workbooks: 413 drops with water depth 0.06-14 m, impact velocity, max decel (only shallowest are air/swash candidates) |
| VT figshare 14101769, Alaska 2014-15 | `test_data/VT-14101769/` | 200g/250g don't fit any calibration | ignored (user's choice) |

DesignSafe public API (no login):
- list: `https://www.designsafe-ci.org/api/datafiles/tapis/public/listing/designsafe.storage.published/<path>/?limit=500`
- download: `.../tapis/public/preview/designsafe.storage.published/<path>/` returns `href`, a one-time Tapis postit
  link. For Office files `href` is an officeapps viewer URL; use its `src` query parameter.
- search: `https://www.designsafe-ci.org/api/publications/v2/?q=<term>`. Large projects (e.g. PRJ-5667) time out
  on a full recursive listing.

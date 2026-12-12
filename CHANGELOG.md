# Changelog

## Unreleased

### Added
- Finishing the restructure (step 4):
  - `bluedrop.plotting`: `plot_file` (accelerometers, pore pressure and tilt with drop windows marked; `interactive=True` gives a plotly figure where hovering shows sample indices for hand picking), `plot_drop` (release to end and impact profiles), `plot_bearing` (q_dyn / q_sbc against depth). Figures are returned, never shown.
  - `bluedrop` command line: `bluedrop process` (from options or a saved config.json, `--workers`), `bluedrop review` (files that need review and why), `bluedrop calibrations <unit>`.
  - `Examples/walkthrough.ipynb`: the whole workflow with the new API on the Mouth_1 data. `Examples/README.md` marks the older notebooks as written for the removed classes.
- Recordings and parallel processing, step 3 of the restructure:
  - `bluedrop.io.find_recordings` groups files written back to back (sample counter continuous across the files). Each file is processed with its neighbours in the recording as context, so a drop's release can be in the previous file and its impulse end in the next one; drops are still found in the file that holds their peak, so nothing is counted twice. The drops table flags these drops (`spans_files`).
  - A drop crossing a file boundary (Brazos bLog059C -> bLog059D) shows a continuous impact pulse across the boundary, consistent with no time lost between files (at most 1-2 samples). Files of a recording are treated as continuous.
  - `Survey.process(workers=N)` processes chunks of files in parallel; results are identical to `workers=1` (tested). File results keep summaries (samples, max acceleration, max pressure) instead of the full signals; `Survey.load_signals(file)` reloads them.
  - `SurveyConfig.files` limits a survey to a list of files.
  - `tools/detection_survey.py` uses `Survey` and takes `--workers`. On the PRJ-2661 BD3 surveys, 96 of 109 files with logged drops now have the logged number of drops processed (85 before step 2) and 144 of 157 logged drops are processed (118).
- Survey layer, step 2 of the restructure (`import bluedrop as bd`):
  - `bd.SurveyConfig`: all settings for a survey, built in code and saved/loaded as JSON (unknown keys raise an error). Drop type per survey, file or drop (`set_drop_type`), and hand picked drops (`add_manual_drop`) that replace detection for a file.
  - `bd.Survey(config).process(files=None, progress=None)` returns a `SurveyResult` with `files_table()` (status and reasons per file), `drops_table()` (window, drop type and its source, impact velocity, max deceleration, penetration depth, and per bearing column the max, the value at max deceleration, the median over the loading phase and the depth of the max), `needs_review()`, `drop_profile()`, `save(output_dir)` (config.json, files.csv, drops.csv, one profile CSV per drop; the data folder is never changed) and `export_review_folder()` (copies the files that need review).
  - Acceleration peaks without a matching pressure drop are listed as candidate drops with their detected window, marked "no matching pressure drop" and not processed, so a reviewer can see where they are.
- New processing API, step 1 of the restructure:
  - `bluedrop.io`: `read_raw` (raw counts, keeps the sample counter, ignores an incomplete last row, raises `UnreadableFileError` for empty files), `load_calibration` / `calibrate`, `load_tip` (tip properties in SI units).
  - `bluedrop.processing`: `stitch_accelerometers`, `integrate_drop`, `bearing_table` (contact area, qDyn, qsbc).
  - `bluedrop.detection`: `DropWindow` and the original detection algorithm in `detection.legacy`, unchanged apart from the review rules below.
  - `bluedrop.pipeline.process_file`: one file from raw counts to drop profiles. Nothing is moved on disk or printed; each file gets a status (`processed`, `no_drop`, `needs_review`, `unreadable`) and its reasons.
- Typst user and theory manual in `docs/` with references verified against the source papers. Build with `make pdf`.
- End-to-end regression test on the Mouth_1 data (`tests/regression/`). The `.bin` files aren't tracked; the test is skipped when they're missing. Set `BLUEDROP_TEST_DATA` to point at another copy of the data.
- Second regression dataset: raw Brazos River data from DesignSafe PRJ-2661 (BlueDrop 3, July 2018), also checked against the drop counts in the field log. See `test_data/PRJ-2661/SOURCE.md` for where to get it.
- `Texas_2018` calibration factors for BlueDrop 2 and 3 in `BlueDrop_Calibration_Factors.xlsx`, from the PRJ-2661 MATLAB scripts.
- `tools/detection_survey.py`: runs drop detection on every file of the PRJ-2661 surveys and writes one row per file (outcome, reasons, crashes, expected drops from the field logs), to measure detection changes.
- `skills/bluedrop/`: Claude Code skill describing the instrument, data formats, calibrations, library workflow and data sources.
- `BinaryFile.read_binary_integers()`: reads a binary file straight into a numpy integer array.

### Changed
- The default drag coefficient is now a provisional 0.38 (`bluedrop.config.PROVISIONAL_DRAG_COEFF`, was 0). It's fitted to the free fall through water of BlueDrop 3 drops with the cone tip (`tools/fit_drag.py`: median 0.37, interquartile range 0.34-0.41 over 105 drops) and includes the rope, which isn't separated. It removes most of the force wrongly assigned to the soil at contact on short falls (Brazos regression: 22 N -> 4 N, max qDyn at the first sample in 31 % of drops instead of 88 %); q at max deceleration changes by < 2 % and the median by < 6 %. On deep drops (Mouth_1, ~13 m) about 35 N of rope tension remains. The drops table has a `drag_coeff` column and the CLI a `--drag-coeff` option.
- File classification (replaces the funky folder). A file needs review when detection is unsure instead of being treated as having no drop. In the PRJ-2661 survey this means no file with a logged drop is classified `no_drop` any more (the old code missed 3), at the cost of 110 files to review instead of 43:
  - acceleration peaks without a matching pressure drop are flagged instead of dropped silently (e.g. the second logged drop in Brazos bLog04FE);
  - a pressure/acceleration drop count mismatch only means review when the acceleration reaches the minimum peak height (2 g); otherwise the file is `no_drop` with the pressure reason recorded (462 PRJ-2661 files where the probe was lowered or raised but never decelerated);
  - drops with a complete window are processed even when their file needs review.
- Regression baselines use the new pipeline: processed drops are unchanged; the status lists and the extra drops processed in review files are new.
- The package is renamed from `lib` to `bluedrop` (`from bluedrop.data_classes...`). `setup.py` is replaced by `pyproject.toml`; install with `pip install -e .`. scikit-learn and joblib for the random forest model are an optional extra (`pip install -e .[ml]`).
- `BinaryFile.binary_file_2_df()` decodes all values at once with numpy instead of one 3-byte chunk at a time.
- `pffpFile.stitch_accelerometers()` selects the sensor for every row at once instead of with a row-wise `DataFrame.apply`.
- Together these make `pffpDataFolder.analyze_all_files()` about 70x faster on the Mouth_1 data (30 s to 0.4 s). Output is unchanged.

### Removed
- Dead code left over from the old classes: `general_functions.helper_functions` `create_folder_if_not_exists`, `apply_mask_to_list`, `progress_bar`, `convert_time_units`, `convert_accel_units`; `global_constants.test_func` and `DEBUG` (it was `True`, so `calc_qNet_dyn_at_vel` printed debug output on every call); empty or broken `if __name__ == "__main__"` blocks in the mechanics, geometry and helper modules; the empty `Mouth_1.zip`; `setup_instructions.md` (an older copy of the README setup steps).
- `bluedrop.data_classes` (`pffpDataFolder`, `pffpFile`, `Drop`, `BinaryFile`, `File`, `Folder`, `TypeMixin`, `exceptions`), `bluedrop.signal_processing` and `general_functions.arrayIO`, replaced by the modules above. Notebooks in `Examples/` still use the old classes and will be rewritten for the new API.
- `BinaryFile.read_binary()`: replaced by `read_binary_integers()`.
- `TypeMixin.binary_arr_2_integer_arr()`: replaced by `BinaryFile.read_binary_integers()`.
- `pffpFile.get_tightest_sensor()`: the logic now lives inside `stitch_accelerometers()`.

### Fixed
- Invalid escape sequences in docstrings (SyntaxWarnings on import).
- Time offset between accelerometers (#8): the 50g and 250g channels record events one sample (0.5 ms) after the 2g and 18g channels, measured on BlueDrop 3 (Texas_2018, Sequim_2021) and BlueDrop 2 (Texas_2018), 50g against 18g best aligned at +1 sample in 118 of 133 impacts. The calibration sheet has new `<date>_sample_shift` columns (50g and 250g: +1 where measured, 0 where not measured) and `calibrate()` applies them. This removes the 0.5-1 g step where the stitched record switches from the 18g to the 50g sensor (largest dip while the deceleration rises: median 0.24 g -> 0 in the Brazos regression drops). Drop windows, impact velocity and max deceleration are unchanged; penetration depth changes by -0.8 % (median), at most -2 %. Mouth_1 impacts stay below 18 g and don't change. `tools/estimate_sensor_shifts.py` measures the shifts for a calibration.
- Sample times were `linspace(0, 1, N)` minutes, which spaces 120,000 samples 60/119,999 s apart instead of 1/2000 s (0.0008% too long). Times are now `i / 2000` s (`SAMPLE_RATE_HZ`). Velocities and depths change by ~1e-5. The impulse start moves by one sample on about half the regression drops because detection thresholds are compared against time derivatives; impact velocity changes by < 0.1% and depth by < 5% on those drops, but max qDyn can change a lot (see the note on max qDyn in the manual).
- Drag force used the base radius as the frontal area instead of the base area, pi * r^2 (#18). Only affects results with a non-zero `drag_coeff`.
- Quasi-static bearing capacity gave NaN once the velocity reached zero or went negative at the end of the impulse with the `Brilli` and `powerLaw` corrections, and a near-zero value at exactly zero velocity with `log` (#4). No strain rate correction (f_SR = 1) is now applied where velocity <= 0, for every correction type.
- `calc_qs_bearing_capacity` created but didn't raise the `ValueError` for an unknown correction type.
- `calc_drop_qs_bearing` used the same column name for every correction type, so e.g. `log` and `invHyperSin` with the same k overwrote each other. Non-`log` corrections are now named `qsbc_<area>_<type>_<k>`; `log` keeps `qsbc_<area>_<k>`.
- Parabola tips: `radius_coeff` (r^2 = radius_coeff * depth) is a length in cm but wasn't converted to m with the other tip lengths, so parabola radii were ~10x and mantle areas ~100x too large (#17). `calcParabolaSurfaceArea` also raised an error at zero depth; it now returns 0. The surface area formula itself was checked against a numerical integral. The `radius_coeff` units in `BluedDrop_Cone_Values.xlsx` were "-" and are now "cm": with r^2 = radius_coeff * depth, 2.4184 cm = 4.375^2 / 7.915 is exactly the value that makes the parabola reach the base radius at the tip height.
- `find_qNet_dry_2` and `calc_qNet_dyn_at_vel` now take `rel_density_params` to pass soil unit weight, K0 and the Jamiolkowski coefficients through to `calc_Jamiolkowski_relative_density` (#7). `calc_qNet_dyn_at_vel` with `calc_relative_density=True` now uses the relative density from the solved qNet_dry for the undrained terms instead of the input value (under review, see the note in the manual's Soil Properties chapter). Removed the warning printed on every solver iteration.
- `pffpFile.stitch_accelerometers()` failed when only one accelerometer was selected (#8).
- `pffpFile.stitch_accelerometers()` now picks the sensor using the largest reading magnitude, so negative readings beyond a sensor's range (e.g. rebound after impact) no longer use a saturated sensor. When every sensor is saturated the largest range sensor is used instead of the smallest. In the Mouth_1 data this only changes samples in `bLog0D39.bin` outside the drop.

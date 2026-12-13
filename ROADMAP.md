# Roadmap

Open work, collected from the former `TODO/` lists and the 0.2 restructure. Done items are in `CHANGELOG.md`.

## Detection
- Check the possible-drop noise filter on candidates it wasn't tuned on (label the Kiptoo possible drops with
  `tools/label_candidates.py`), and label a sample of rejected candidates.
- Drop / not a drop classifier from the labels (evidence and SNR features are logged per candidate), replacing the
  hand set tiers, validated on held out surveys.
- Add the Kiptoo hand picks (18 sheets) and field logs, the VT FRF workbooks and Bilici FRF 2016 to
  `tools/evaluate_detection.py`.
- Drops without a free fall (probe already at terminal velocity on the rope) rely on the pressure; surveys whose
  pressure sensor doesn't follow (York July 2020) can lose long falls.
- Partly submerged probes in shallow water.

## Physics
- Pore pressure: remove the in air zero offset (water depth from the pressure); check the pressure correction on more
  sites and on deep falls (Mouth_1 doesn't fit); velocity from the corrected pressure as a check.
- Pore pressure dissipation after the impact: square root of time method (Mumtaz and Stark 2020) for t50 and the
  coefficient of consolidation, which the White et al. framework needs.
- Rope: the drag term (0.017 per metre) is in; buoyancy of the rope, rope types and hand friction (it varies per
  drop, so a per drop calibration against the free fall may work better); Mouth_1's higher drag is unexplained.
- Drag coefficients for the parabola and blunt tips (0.33 + rope is for the cone).
- Tilt from the x and y accelerometers.
- Integration drift: per sensor offsets measured at rest.

## Examples
- Bearing capacity notebooks: strain rate corrections for clays, White et al. framework for sands.

## Machine learning
- The code that generated the random forest prior model; tests for `RandForest`; move it to the new API.

## Database (`BlueDrop_db_lib`)
- Tests and documentation for `dbClass` and `db_general_functions`.
- Examples of loading data into and extracting data from the database.
- Tables for soil parameters, pressure data, raw data and grain sizes; joining project level databases.
- Possibly its own repository with its own documentation.
- DesignSafe: a database and a notebook so project data can be read on DesignSafe without downloading it.

## Documentation and GitHub
- Fix the Read the Docs build.
- Update or close the GitHub issues fixed by 0.2 (#4, #6, #7, #8, #9, #10, #17, #18).

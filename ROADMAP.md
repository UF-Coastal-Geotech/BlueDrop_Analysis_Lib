# Roadmap

Open work, collected from the former `TODO/` lists and the 0.2 restructure. Done items are in `CHANGELOG.md`.

## Detection
- Make the phase model (`bluedrop.detection.phases`) the default; handle drops without a free fall (probe already at
  terminal velocity on the rope).
- Drop type per drop (`air`, `water`, `air_then_water`) with buoyancy and drag only applied in water; partly
  submerged probes in shallow water.
- Drop / not a drop classifier with review thresholds, validated on held out surveys.

## Physics
- Pore pressure: remove the in air zero offset (water depth from the pressure); check the pressure correction on more
  sites and on deep falls (Mouth_1 doesn't fit); velocity from the corrected pressure as a check.
- Pore pressure dissipation after the impact: square root of time method (Mumtaz and Stark 2020) for t50 and the
  coefficient of consolidation, which the White et al. framework needs.
- Rope: drag and buoyancy as a function of the paid out length; rope types and friction factors (they vary per
  drop, so a per drop calibration against the free fall may work better).
- Drag coefficients for the parabola and blunt tips (the provisional 0.38 is for the cone).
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

#import "../template.typ": *

= Datasets and Validation

== Datasets

#table(
  columns: (1.4fr, 1fr, 1.6fr),
  stroke: none,
  table.hline(),
  [*Dataset*], [*Unit, calibration*], [*Notes*],
  table.hline(stroke: 0.5pt),
  [Mouth_1 (VIMS), 8 files], [BD3 Sequim_2021], [Water drops, about 11 m of water; tracked in the repository],
  [DesignSafe PRJ-2661, Texas rivers 2018 (Jaber, Stark), 1,628 files],
    [BD2 and BD3 Texas_2018], [Brazos, Colorado and Guadalupe rivers; BD3 field logs give the drops per file],
  [VT 22329502 (Brilli et al.), DUNEX Duck NC 2019 and 2021, 425 files],
    [BD1 Duck_2019, BD1/BD2 Duck_2021, BD3 Sequim_2021], [Beach drops; 2021 folders labelled by unit, field log],
  [Zenodo 22920058 (Stark, Hsu, Hubler), Duck NC 2023, 7 files], [BD2 March_2023 (identified)], [Beach drops with hand picked impact windows],
  [VT 14099525 (Mumtaz, Stark), 279 files], [BD3 Texas_2018; early BD2 (Herschel)], [Clay Bank, Herschel Island, Yakutat, Yorktown],
  [VT data repository 14101769 (Albatal), FRF Duck NC 2015--2016, 288 files],
    [BD2 Texas_2018 (identified)], [Workbooks give water depth (0.06--14 m), impact velocity and deceleration per drop],
  table.hline(),
)

Raw data is kept in `test_data/` (not in the repository) with a `SOURCE.md` per
dataset. Field logs and published results are reference points, not ground
truth: they can contain errors, so disagreements are checked against the raw
signal.

== Regression tests

`tests/regression` processes Mouth_1 and 17 Brazos files with `bluedrop.Survey`
and compares every processed drop (windows, profiles, bearing tables, file
statuses) with a stored baseline. A baseline is only regenerated for an intended
change, which is recorded in the changelog. The test also checks that parallel
and serial processing give identical results and compares the processed drops
per file with the field log.

== Detection survey

`tools/detection_survey.py` processes every PRJ-2661 file and compares the
processed drops with the BlueDrop 3 field logs:

#table(
  columns: (1fr, auto, auto),
  stroke: none,
  table.hline(),
  [], [*Original code*], [*Current*],
  table.hline(stroke: 0.5pt),
  [Files with the logged number of drops processed], [85 of 109], [96 of 109],
  [Logged drops processed], [118 of 157], [144 of 157],
  [Files with logged drops classified as having no drop], [3], [0],
  [Files to review (six surveys)], [43], [102],
  [Survey time], [77 s], [54 s with 8 workers],
  table.hline(),
)

== Hand picked drop windows

The Duck NC beach drops of Zenodo 22920058 (March 2023, BlueDrop 2) come with the
sample ranges picked when they were processed. On the 7 drops whose files are in
the dataset (`tests/test_detection_truth.py`):

- the impact start of both detectors is within 0--2 samples (1 ms) of the hand
  pick (mean 1.3 samples for the legacy detector, 1.0 for the phase model);
- the impact end ("back below 1.05 g") is 1--15 samples before the hand picked
  end;
- the peak deceleration matches the published values (e.g. 15.5 and 15 g, 66.8
  and 66 g), which confirms the BlueDrop 2 March_2023 calibration;
- the phase model classifies all of them as air drops.

== Checks of the data

- *Time between files.* An impact that crosses a file boundary (Brazos bLog059C
  to bLog059D) rises smoothly across it; the step at the boundary is within the
  sample-to-sample rise of other impacts, so at most 1--2 samples could be
  missing.
- *Accelerometer timing.* The 50g and 250g channels are one sample late
  against the 2g and 18g channels (best alignment of the 50g against the 18g at
  +1 sample in 118 of 133 impacts, BlueDrop 2 and 3, 2018 and 2021).
- *Drag coefficient.* 0.37 (interquartile range 0.34--0.41) from the free fall
  of 105 drops by regression, 0.38 by an ODE fit of 80 drops; with a rope term
  0.33 plus 0.017 per metre of rope (see Bearing Capacity).
- *Brazos drops.* Most fall partly through air into 0--16 cm of water (see Known
  Issues).
- *Impact start sensitivity.* Moving the impact start by one sample changes
  every bearing summary by 8--30 % (see Known Issues).

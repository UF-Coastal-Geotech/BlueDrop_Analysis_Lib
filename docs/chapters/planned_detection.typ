#import "../template.typ": *

= Planned Detection

The current detector compares single threshold crossings, which makes the
impact start flip by a sample with tiny changes and misses drops that don't
match the pressure signal. The planned detector matches the whole drop.

== Phases of a drop

#table(
  columns: (auto, 1fr, 1fr),
  stroke: none,
  table.hline(),
  [*Phase*], [*Acceleration*], [*Pore pressure*],
  table.hline(stroke: 0.5pt),
  [At rest (hand, deck)], [about 1 g, quiet], [flat],
  [Free fall], [about 0 g in air; in water a step to about 0.33 g (buoyancy) rising towards 1 g (drag)], [rising in water],
  [Impact], [sharp pulse, 20--250 ms], [jump],
  [In the sediment], [about 1 g, quiet], [elevated, dissipating],
  table.hline(),
)

A phase model fits this sequence to every candidate event. The release, water
entry, impact start and impact end become the boundaries between fitted phases
(change points) instead of threshold crossings, which should make the impact
start stable and the release always come before the impact (issue #9). The level
of the free fall phase classifies each drop as `air`, `water` or
`air_then_water` with the sample of the water entry, so buoyancy and drag are
only applied in water.

== Status

A first version of the phase model is in `bluedrop.detection.phases`
(experimental, compared with the legacy detector by `tools/compare_detectors.py`).
On 185 confirmed drops of PRJ-2661 and Mouth_1:

- The impact start is stable (unchanged under a $10^(-9)$ g perturbation) and
  within a few samples of the legacy impact start.
- The impact end is taken where the velocity integrated from the release
  returns to zero. On long falls through water it doesn't: integrated over
  seconds, a few hundredths of a g of sensor bias or tilt leave about 1 m/s
  after the impact (57 drops). The legacy pipeline integrates from the release
  in the same way, so its impact velocities and depths on long falls carry the
  same drift.
- Some releases are gradual (the reading slides from 1 to 0 g over about
  0.2 s) and some drops have no free fall: the reading stays at 0.9--1 g because
  the probe is already at terminal velocity on the rope (15 drops).

The open question is how to get the impact velocity without the drift:
integrating from the release, integrating the impact alone backwards from rest
at its end, or the velocity from the pore pressure in the last part of the fall
in water (the rate of change of the hydrostatic pressure).

== Classifier

+ Generate candidates generously: every acceleration peak above about 1.5 g and
  every pressure jump. Missing a candidate is the only error that can't be
  recovered later.
+ Describe each candidate with features: peak deceleration, impulse duration,
  fall duration and level, pressure rise during the fall, pressure step at the
  impact, quiet signal before and after, quality of the phase model fit.
+ Classify drop or not a drop with a gradient boosted tree or random forest:
  small enough for the available labels and it shows which features drove a
  decision.
+ Use the predicted probability for the file status: confident drops are
  processed, confident non-drops are `no_drop`, everything in between needs
  review.

Labels come from the BlueDrop 3 field logs, the FRF workbooks and reviewed
files; confident disagreements with a label are checked against the raw signal.
The classifier is validated on held out surveys and compared with the current
detector in the detection survey.

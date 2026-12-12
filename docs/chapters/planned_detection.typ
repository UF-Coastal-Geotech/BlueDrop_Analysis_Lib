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
The impact start is where the reading leaves the free fall level by more than its
noise, the release where it leaves the held level, and the impact end where it
falls back below 1.05 g after the peak. On 185 confirmed drops of PRJ-2661 and
Mouth_1:

- Coverage: 170 complete windows (legacy 175).
- The impact end agrees with the legacy one within 2 samples for 99 % of drops;
  the impact start within a few samples.
- Stability: no window changes under a $10^(-9)$ g change of the signal; 7.6 %
  of the legacy windows do.
- Release: integrating from the phase release leaves less velocity at the first
  still moment after the impact than from the legacy release in 86 % of the 87
  drops where both can be compared (median 0.31 to 0.20 m/s). The phase release
  is a median 56 ms later, where the reading leaves the held level, while the
  legacy release can sit before a gradual let-go.
- 15 drops have no held period before the fall (the probe is already at
  terminal velocity on the rope) and get no release.

There is no ground truth for the release and impact start; hand picked windows
on a sample of drops would be the definitive test.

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

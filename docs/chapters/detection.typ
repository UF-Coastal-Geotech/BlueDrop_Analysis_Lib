#import "../template.typ": *

= Drop Detection

A drop is an impact that follows a fall. The fall detector
(`bluedrop.detection.falls`) looks for impacts, then for the fall that has to
come before each one, and keeps what it measured so every decision can be
checked.

== Phases of a drop

#table(
  columns: (auto, 1fr, 1fr),
  stroke: none,
  table.hline(),
  [*Phase*], [*Acceleration*], [*Pore pressure*],
  table.hline(stroke: 0.5pt),
  [Held (hand, deck, rope)], [about 1 g, quiet], [flat],
  [Free fall], [about 0 g on every axis in air; in water a step to about 0.35 g (buoyancy) rising towards 1 g (drag)], [rising about 10 kPa/s per m/s in water],
  [Impact], [sharp pulse, 20--250 ms], [jump],
  [In the sediment], [about 1 g, quiet], [elevated, dissipating],
  table.hline(),
)

== Steps

+ *Candidates.* Peaks of the stitched acceleration of at least 2 g, at least 1 s
  apart. Fixed thresholds, not fractions of the file's largest peak, and no
  branch on whether the pressure is usable.
+ *Window.* The phase model (`bluedrop.detection.phases`) finds the impact
  start where the reading leaves the free fall level by more than its noise,
  the release at the end of the last quiet held period (at least 0.2 s, ending
  within 1 s of the free fall) before the fall, and the impact end where the
  reading falls back below 1.05 g. The release always comes before the impact.
  The medium of the fall (air, water, released above the water) comes from the
  reading at the end of the fall.
+ *Evidence.* For every candidate: the peak, the fall time, the longest stretch
  of the fall with the magnitude of the acceleration (vertical and both tilt
  axes) below 0.6 g (`dip_s`), and the rate of the pore pressure over the 0.5 s
  before the impact (`pressure_rate_before_impact_kpa_s`). The magnitude is used
  because a probe lying on its side reads 0 g vertically, like a free fall, but
  1 g on a tilt axis. Only the pressure rate is used, so a wrong pressure zero
  (common in old surveys) doesn't matter.
+ *Decision.* A drop if the dip lasts at least 0.2 s (about 20 cm of free fall in
  air) or the pressure rose at least 4 kPa/s (falling through water; boat waves
  on a hanging probe give at most about 2 kPa/s, lowering on the rope about
  3 kPa/s). Otherwise the candidate is rejected: knocks against the boat or deck,
  the probe laid down, bounces. Rejected candidates stay in the drops table with
  the reason and don't put the file up for review.
+ *Missed drops.* A stretch where the pressure rose at least 4 kPa/s for 0.25 s
  by at least 5 kPa, or is still rising at the end of the file, without a
  candidate at its end puts the file up for review.
+ *Plausibility.* After integration a fall longer than 10 s or an impact faster
  than 10 m/s means the release wasn't found properly; the drift check (velocity
  when still after the impact) applies as before. Both put the file up for
  review.

All thresholds are in `FallDetectionConfig`.

== Evaluation

`python -m tools.evaluate_detection` runs the detectors on every dataset with a
reference: the PRJ-2661 BD3 field logs, the Jaber and Bilici field logs
(`tools/field_log_check.py`, James River excluded because most of its logged
files weren't published), Pea Island (total count only) and Mouth_1 (one drop per
file). The logs are references, not ground truth: every disagreement below was
checked in the signal.

#table(
  columns: (1fr, auto, auto),
  stroke: none,
  table.hline(),
  [], [*Legacy*], [*Falls*],
  table.hline(stroke: 0.5pt),
  [PRJ-2661 logged drops found], [144 / 157], [154 / 157],
  [PRJ-2661 files for review], [103], [96],
  [Field logs, logged drops found], [508 / 547], [536 / 547],
  [Field logs, drops in unlogged files], [253], [68],
  [Pea Island processed / logged], [86 / 94], [100 / 94],
  [Mouth_1 files with exactly one drop], [8 / 8], [8 / 8],
  table.hline(),
)

Logged drops that aren't found and whose file isn't put up for review:

- Guadalupe bLog032B (GR23, logged "around there"): a single 10.6 g spike with
  the probe on its side and flat pressure, no drop in the neighbouring files.
- Guadalupe bLog0369: two clear drops, the log has three; no third impact or
  pressure rise in the signal.
- Delaware Bay bLog0276: two drops, the log has three, but the next file has
  four drops where the log has two; the log is likely shifted by a file.
- Louisiana bLog0054 ("shallow"): the first of two peaks (2.4 g) has a free fall
  of only 0.11 s before it.

The legacy detector missed Louisiana bLog0081 and bLog0082 completely (11 logged
drops of 2.2--2.4 g in marsh mud, pressure zero at $-20$ kPa) and processed
false drops on deck in many unlogged files.

== Classifier

The evidence stored for every candidate (`dip_s`, pressure rate, peak, fall
time, medium, impact duration) is the input a classifier would use. With labels
from hand review, a gradient boosted tree or random forest could replace the
fixed thresholds and give a probability for the file status: confident drops
processed, confident non-drops `no_drop`, everything in between up for review.

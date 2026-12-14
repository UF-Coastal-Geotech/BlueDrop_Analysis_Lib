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
  A free fall has to stay below 0.6 g for at least 50 ms (a one sample dip at
  the impact onset made the release land at the impact, with an impact velocity
  of 0 m/s); a probe held but moving on the rope (no quiet period) is released
  at the last sample at about 1 g (at least 0.8 g) before the free fall.
  The medium of the fall (air, water, released above the water) comes from the
  reading at the end of the fall.
+ *Evidence.* Every candidate gets a tier (drop, possible, rejected), a score
  from 0 to 1 (1 when a drop rule is met, up to 0.75 from the evidence of a weaker
  fall) and its evidence, all in the drops table and `detections.json`: the peak,
  the fall time, the longest stretch
  of the fall with the magnitude of the acceleration (vertical and both tilt
  axes) below 0.6 g (`dip_s`), and the rate of the pore pressure over the 0.5 s
  before the impact (`pressure_rate_before_impact_kpa_s`). The magnitude is used
  because a probe lying on its side reads 0 g vertically, like a free fall, but
  1 g on a tilt axis. Only the pressure rate is used, so a wrong pressure zero
  (common in old surveys) doesn't matter.
+ *Pressure noise.* Pressure evidence only counts when it stands out from the
  record's own noise: how much the pressure (smoothed over 0.1 s) changes over
  0.5 s by itself, from the quietest quarter of the record. A rate must be at
  least 3 times the larger of that variation and its fit's standard error, a
  rise without an impact at least 5 times the variation. On some Kiptoo channels
  the pressure jumps by $plus.minus 40$ kPa from sample to sample; without this
  chance rises put 692 of 11,835 files up for review and chance rates confirmed
  bumps without a fall as drops.
+ *Decision.* A drop if the dip lasts at least 0.2 s (about 20 cm of free fall in
  air) or the pressure rose at least 4 kPa/s (falling through water; boat waves
  on a hanging probe give at most about 2 kPa/s, lowering on the rope about
  3 kPa/s). Otherwise the candidate is rejected: knocks against the boat or deck,
  the probe laid down, bounces. Rejected candidates stay in the drops table with
  the reason and don't put the file up for review.
+ *Possible drops.* A candidate that isn't a drop by the rules above but has a
  release, after which the magnitude (smoothed over 20 ms) stayed at least
  0.3 g below the held level for at least 0.15 s, is a weaker fall: a short drop
  with the rope still partly holding the probe reads about 0.5 g instead of 0.3 g
  or less. It also has to stand out from the noise of the record: an impact at
  least 100 noise levels above the held level, or a quiet fall (at least 0.4 g
  below a held level whose noise is at most 0.15 g). The noise level is the
  robust spread of the magnitude over the 2 s before the release. A possible
  drop is processed and its file goes to review with the evidence in the reason;
  a weak fall that doesn't stand out is rejected as "a weak fall within the
  noise".
+ *Several drops in a file.* Candidates are decided in time order, and a fall
  can't run through an impact: the release of each candidate is looked for after
  the impact of the previous accepted drop (in the previous file, after any peak
  of at least 2 g). Without this an event after a drop (pulling the probe out of
  the bed, a knock after retrieval) borrowed that drop's fall. When a candidate
  within 3 s of an accepted drop has no release only because of that drop, the
  speed the earlier impact took out decides: at least half the arrival speed
  means a real impact, and the later peak is a bounce or the probe settling;
  less means the earlier peak was a jolt during the fall (a rope snag), and the
  later one gets the whole fall.
+ *Long falls.* The free-fall dip alone confirms falls up to 2 s (20 m in air);
  a longer fall is through deep water, where the reading is back near 1 g like
  a probe lowered on the rope, so it needs the pressure rise. The pressure
  before an impact near the start of a file comes from the previous file.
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
  [PRJ-2661 logged drops found], [144 / 157], [153 / 157],
  [PRJ-2661 files for review], [103], [55],
  [Field logs, logged drops found], [508 / 547], [538 / 547],
  [Field logs, drops in unlogged files], [253], [78],
  [Pea Island processed / logged], [86 / 94], [105 / 94],
  [Mouth_1 files with exactly one drop], [8 / 8], [8 / 8],
  table.hline(),
)

The falls column includes possible drops (processed, file up for review).
Logged drops that aren't found and whose file isn't put up for review:

- Guadalupe bLog032B (GR23, logged "around there"): a single 10.6 g spike with
  the probe on its side and flat pressure, no drop in the neighbouring files.
- Guadalupe bLog0369: two clear drops, the log has three; no third impact or
  pressure rise in the signal.
- Delaware Bay bLog0276: two drops, the log has three, but the next file has
  four drops where the log has two; the log is likely shifted by a file.
- Delaware Bay bLog00EA: two drops with falls and pressure rises; the log has
  three, the third candidate is a pair of 9 and 6 g spikes without a fall.
- Louisiana bLog00F5 ("lake test"): one drop processed, the log has two.

All 34 drops picked by hand at Potomac sites G3 and C1 (Kiptoo, 2019) are
processed, with impact starts typically 10--17 ms after the hand pick (the pick
marks the first rise, the detector the end of the free fall noise band).

The legacy detector missed Louisiana bLog0081 and bLog0082 completely (11 logged
drops of 2.2--2.4 g in marsh mud, pressure zero at $-20$ kPa) and processed
false drops on deck in many unlogged files.

== Labelling candidates

`python -m tools.label_candidates` shows one candidate at a time (20 s around
it and a zoom from the release to the impact, with the vertical reading, the
magnitude, the pressure and the evidence) and saves a label per key press
(drop, not a drop, unsure) with all the evidence to
`test_data/labels/candidate_labels.csv`; `--tiers possible rejected
--max-per-tier N` adds a sample of rejected candidates.

The first round labelled the 134 possible drops of the evaluation folders
(before the noise filter): 3 drops, 121 not a drop, 10 unsure. The non-drops
happen while the probe is jostled: the noise before them is 0.22 g (median)
against 0.06 g before the 901 confident drops of the same folders. How well each
feature separates drops (confident and labelled) from the labelled non-drops
(area under the ROC curve): impact SNR 0.92, fall SNR 0.92, noise level 0.91,
peak 0.84, fall depth below the held level 0.61. The noise filter keeps all 3
labelled drops and 30 of the 121 non-drops (40 of the 134 candidates).
The thresholds were chosen on these labels, with only 3 positives. A second round
on candidates they weren't chosen on, the 60 possible drops of the Kiptoo
surveys, gave 0 drops, 57 not a drop and 3 unsure: there the non-drops come in
quiet conditions (noise 0.08 g, impact SNR 76), so the filter doesn't separate
them. Over both rounds 3 of 194 possible drops were drops; the weaker-fall rule
mostly finds the probe moving on the rope. Possible drops still put their files
up for review: a single survey has a handful, and a real weak drop (Louisiana
bLog0054) isn't lost.

The evidence stored for every candidate is the input a classifier would use.
With more labels, a gradient boosted tree or random forest could replace the
hand set tiers and give a probability for the file status: confident drops
processed, confident non-drops rejected, everything in between up for review.

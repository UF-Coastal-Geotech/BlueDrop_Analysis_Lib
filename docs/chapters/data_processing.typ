#import "../template.typ": *

= Processing Workflow

== Surveys

A survey is a folder of raw files from one BlueDrop and one calibration. All
settings live in a `SurveyConfig`, which is built in code and saved as JSON with
the results so a survey can be reprocessed the same way:

```python
import bluedrop as bd

cfg = bd.SurveyConfig(data_dir="BD 3 Brazos River July 19 bin files",
                      unit=3, calibration="Texas_2018", k_factors=[0.5, 1.0])
cfg.set_drop_type("air", files=["bLog04FC"])   # only to override the detected medium
result = bd.Survey(cfg).process(workers=8)
result.save("outputs/brazos")
```

Processing never changes the data folder. Each file is processed on its own with
its neighbours as context, so `workers > 1` runs files in parallel with results
identical to `workers = 1`.

== File status and review

Every file gets a status and the reasons for it:

#table(
  columns: (auto, 1fr),
  stroke: none,
  table.hline(),
  [*Status*], [*Meaning*],
  table.hline(stroke: 0.5pt),
  [`processed`], [Every drop found and processed],
  [`no_drop`], [No drop: no acceleration peak large enough to be an impact],
  [`needs_review`], [A possible drop couldn't be processed automatically],
  [`unreadable`], [The file has no complete row (e.g. 0 bytes)],
  table.hline(),
)

A file that might contain a drop is never `no_drop`. With the fall detector
(see Drop Detection) a file needs review when it has a possible drop, when the
pressure rose without an impact at the end of the rise, when a drop's release or
impact can't be found, or when a drop's fall (over 10 s), impact velocity (over
10 m/s) or integration drift (over 0.5 m/s) is implausible. Rejected candidates
(no fall before the peak, a weak fall within the noise, a bounce, a jolt during
the fall) are kept in the drops table with the reason but don't put the file up
for review. All other drops of a file that needs review are processed, so only
the uncertain parts have to be looked at again.

Review decisions are saved in the config and applied every time the file is
processed, from code, the command line or the GUI. They refer to a candidate by its
peak sample (the candidate within 0.5 s of it), so they survive changes of the
detector:

```python
cfg.decide("bLog0054", 71902, "drop")                        # accept a candidate
cfg.decide("bLog0054", 71902, "drop", 71162, 71768, 72011)   # with a window picked by hand
cfg.decide("bLog0054", 25734, "not a drop")                  # reject one
cfg.decide("bLog0054", 90000, "drop", 89000, 89900, 90200)   # add a drop the detector missed
cfg.mark_reviewed("bLog0054", "pressure rise is the probe being lowered")
```

Decided candidates lose their review reasons; a file marked as reviewed leaves
the review list with its reasons kept and marked as reviewed. The drops table
says which drops were decided (`reviewed`). `cfg.add_manual_drop(file, release,
impulse_start, impulse_end)` still replaces detection for the whole file. `result.export_review_folder(folder)` copies the files that need
review to a folder for people who prefer working with files.

== Stitching accelerometers

Each BlueDrop carries several accelerometers with different ranges
(2 g, 18 g, 50 g, 200 g, 250 g). #fn("bluedrop.processing.stitch_accelerometers") builds a
single acceleration record by selecting, at every sample, the sensor with the
tightest range that still contains the largest reading magnitude, so negative
readings are handled too. If no sensor range contains it, every sensor is
saturated and the sensor with the largest range is used.

The 200g sensor is left out by default (`SurveyConfig.accelerometers`; it was
already left out in version 0.1 as "kind of sketchy"). Checked like the others on
19 folders, its impact ratio against the 18g sensor is 0.85--1.13 (0.08 on Pea
Island) where the 250g sensor's is 0.98--1.05: it passes the 10 % tolerance in 9
folders and the 250g in 18, and where it passes it still reads typically 5--9 %
off during impacts. Its range is covered by the 250g sensor, so using it would
trade 1--3 % for 5--9 % errors between 50 and 200 g. The calibration table
reports its offset and impact ratio (`200g-2g`, `200g/18g`); added to
`accelerometers` it is checked and left out like any other sensor. Before processing, the survey checks the
remaining accelerometers against its calibration on the folder's files
(`bluedrop.io.identify.check_sensors`, the checks of calibration identification;
`SurveyConfig.check_sensors`, on by default): a sensor whose offset against the
2g sensor or whose impact ratio against the 18g sensor is outside its tolerance
is left out of the stitched record, with a warning naming it and the check. The
2g sensor is the reference and is never left out. With the 250g left out, an
impact beyond the 50g range is clipped there; such a drop puts the file up for
review ("the deceleration reaches the top of the 50 g sensor's range"). The
sensors used are in `result.accelerometers` and the check in
`result.sensor_check`. Herschel Island (BlueDrop 1, Duck_2019) loses its 250g
sensor this way (offset $-0.40$ g).

== Time alignment of the accelerometers

The 50g and 250g channels record events one sample (0.5 ms) after the 2g and 18g
channels. During an impact the deceleration rises by 1--2 g per sample, so
without a correction the stitched record steps back by half a millisecond where
it switches from the 18g to the 50g sensor (a 0.5--1 g step). The calibration
sheet stores a whole sample shift per sensor (`<date>_sample_shift`, +1 for the
50g and 250g sensors where it was measured) and the shifted channels are moved
one sample earlier when the data is calibrated. After the shift the overlapping
sensors agree to about 0.1 g. The shift is measured from impacts with
`tools/estimate_sensor_shifts.py`. It's the same in every unit and year measured:
BlueDrop 1 (2019, 2021), 2 (2018, 2021, 2023) and 3 (2017, 2018, 2021). Brilli's
DUNEX scripts correct it for BlueDrop 3 by delaying the 2g, 18g and 200g
channels. It hasn't been measured for BlueDrop 1 March_2023 and BlueDrop 9
October_2023 (left at 0).

== Recordings and drops across files

Each file holds 60 s of data. The first column of every row is a sample counter
that carries on from one file to the next, so files written back to back can
be found from the counter (`find_recordings`). A drop's impact is detected in
the file that holds its peak, but its release can be in the previous file and
its impulse end in the next one, so each file is processed with its neighbours
as context. A drop in the Brazos River data that crosses a file boundary shows
a continuous impact pulse across it: the jump at the boundary is within the
sample-to-sample rise of normal impacts, so at most 1--2 samples ($<= 1$ ms)
could be missing and no gap is consistent with the data. Files of a recording
are treated as continuous.

== Drop detection

Drops are found by the fall detector (`bluedrop.detection.falls`, the default),
described in the Drop Detection chapter: every acceleration peak of at least
2 g is a candidate, and it is a drop when a fall comes before it, seen as a
free fall in the acceleration or as the pressure rising. The original detector
(`bluedrop.detection.legacy`) is kept for comparisons:
`SurveyConfig(..., detection=LegacyDetectionConfig())`. It takes peaks above a
fraction of the file's largest peak and confirms them with peaks of the pressure
derivative within 1.2 s (threshold 12 times the file's maximum pressure per
minute); unconfirmed peaks put the file up for review.

== Air or water

Each drop's fall (release to impact start) is classified from the stitched
reading: in air the probe is in free fall and reads about 0 g (air drag is
negligible), in water it reads at least the buoyancy fraction (about 0.33 g)
plus drag. The medium at the impact is the median reading over the last 20 ms of
the fall: above 0.25 g is water. A fall that starts below 0.15 g and ends in
water was released above the water surface (`air_then_water`); the water entry
is the end of the last stretch in air.

On data with a known medium this separates cleanly: beach drops read 0.0 g at
the impact (10th to 90th percentile), river and estuary drops 0.3--1.6 g. Every
apparent error checked was either a labelling error (DUNEX "beach transect"
folders contain nearshore drops, with a pressure rise of 28--78 kPa during the
fall), a real air drop (Brazos bLog04FC--04FE, on the bank) or a drop whose
release point was wrong. The pressure rise during the fall is not used: swash
drops in a few centimetres of water barely change it, and on a rope the probe is
often lowered before it is released.

With `drop_type="auto"` (the default) the drop type used for buoyancy and drag is
"air" for falls through air only and "water" otherwise; `set_drop_type` overrides
it for a survey, file or drop. The drops table has `medium`, `air_fraction`,
`drop_type` and `drop_type_source`.

== Integration to velocity and depth

From the release to the end of the impact the probe acceleration is
$a_p = (a_"reading" - 1) g$, integrated with the trapezoidal rule from rest at
the release:

$ v(t) = integral_(t_"release")^t a_p dif t, quad z(t) = integral_(t_"release")^t v dif t $

The impact profile is the part from the impact start to its end, with the
velocity positive downward and the penetration depth measured from the impact
start. Sample times are $i \/ 2000$ s.

*Integration drift.* The integration scheme isn't a significant error source:
trapezoid and Simpson integration agree to 0.005 m/s at impact. The reading
itself is off by about 0.01--0.03 g (sensor offset, tilt), which integrates to a
velocity error that grows with time: about 0.1 m/s per second of integration for
0.01 g. To measure it, the velocity is integrated on to the first moment after
the impact when the probe is still, which needs a quiet 1 g reading *and* flat
pore pressure, because a probe pulled up at constant speed also reads a quiet
1 g. There the velocity should be zero; the drops table reports it as
`integration_residual_m_s` (median 0.15 m/s in the PRJ-2661 and Mouth_1 data)
and a file with a residual above 0.5 m/s needs review.

The residual isn't used to correct the profiles. A zero velocity correction
(removing the residual as a constant bias) lowers the residual at a later still
moment from 0.56 to 0.20 m/s, but it can't be verified independently and it
changes q#sub[sbc] by 5 % (median, 44 % at the 90th percentile) through the
penetration depth, about 20 % on the short Brazos penetrations. The impact
velocity from integrating the impact alone backwards from rest agrees with the
one from the release to 0.1--0.3 m/s, but the end of the impact isn't
necessarily at rest because the accelerometers oscillate there.

== Pore pressure correction

While the probe falls through water the pore pressure sensor behind the cone
reads less than the hydrostatic pressure, for two reasons:

- *Bernoulli.* The water speeds up around the base of the cone, which lowers the
  pressure at the filter by $1/2 rho v^2 C_p$ with $C_p < 0$. Mumtaz (2018)
  computed $C_p = -0.5$ at 6 m/s with CFD and found that it under-corrects
  slower drops.
- *Filter lag.* The porous filter responds to pressure changes with a delay
  $tau$, so while the pressure rises at $rho g v$ the reading trails by about
  $rho g v tau$.

Fitting both to the falls through water of 98 river drops (PRJ-2661, the
hydrostatic pressure taken from the pressure before the release plus $rho g s$
with $s$ the integrated fall distance, `tools/fit_pressure.py`) gives
$C_p = -0.39$ (interquartile range $-0.54$ to $-0.26$) and $tau = 77$ ms (56 to
122 ms), with $R^2$ 0.93--0.98. Without the lag term the fitted $C_p$ depends on
the speed ($-1.17$ at 1.5 m/s, $-0.62$ at 6 m/s), which explains why a single
$C_p$ under-corrects slow drops. The corrected pressure is

$ p = p_"measured" + tau (dif p_"measured")/(dif t) - 1/2 rho v^2 C_p $

with $C_p = -0.4$ and $tau = 0.075$ s by default (`SurveyConfig.pressure_cp`,
`pressure_lag_s`); the Bernoulli term is only applied before the impact, the lag
term throughout. On the river drops it lowers the difference from the
hydrostatic pressure during the fall from 6--8 kPa to 2.4--5.7 kPa (RMS); part of
the rest is error in the hydrostatic reference itself, which comes from the
integrated fall distance. The deep Mouth_1 falls (13 m) don't fit this model
(negative lag), most likely because of integration drift and the rope.

The lag correction stops at the impact: during the deceleration the transducer
shows a spike of about 10 ms (likely its sensitivity to acceleration) that a
derivative would turn into swings of hundreds of kPa, and in the sediment the
pressure isn't a fall any more. From the impact on, the filter error at the
impact decays as $e^(-t slash tau)$, which is what a first order filter does once
the true pressure stops changing. The derivative is smoothed with a centred
window that narrows at the ends of the record (an earlier version padded with
zeros, which put the corrected pressure about 40 kPa off for the first 10 ms
after the release).

=== Is the pressure sensor following?

Falling through water must raise the pressure by $rho g$ per metre. The pressure
response of a drop is the corrected rise over the part of the fall in water
divided by $rho g$ times the distance fallen in water (at least 0.5 m); it is
about 1 when the sensor follows. Single drops scatter (wrong windows, shallow
falls), so the survey is judged on the median: below 0.5
(`SurveyConfig.min_pressure_response`) the corrected and excess pore pressure of
every drop are left out and a warning says why. Accelerations, velocities and
bearing capacity are not affected.

#table(
  columns: (1fr, auto),
  stroke: none,
  table.hline(),
  [*Survey*], [*Median response*],
  table.hline(stroke: 0.5pt),
  [PRJ-2661 BD3 (2018), Mouth_1 (2021), Yakutat (2017), York River (2016, 2017)], [0.76--1.07],
  [York River May 27--28, 2020 (BD2)], [0.96, 1.06],
  [York River July 19--20, 2020 (BD2)], [0.34, 0.38],
  [Delaware Bay 2019 (BD1, BD2)], [0.17--0.28],
  [Louisiana 2014 (BD1)], [0.22--0.46],
  table.hline(),
)

York River July 2020 is the same probe and calibration as May 2020, so its
calibration isn't the cause: fitting a first order lag to the July falls gives
response times of seconds instead of 75 ms (a clogged or unsaturated filter), and
the readings at rest in the bed (220--285 kPa in about 4 m of water) can't be pore
pressure either. Delaware Bay 2019 and Louisiana 2014 use calibrations from other
years whose pressure factors don't fit.

At the impact the correction is 7--10 kPa, about the size of the excess pore
pressure measured during penetration (median ratio 1.2), so without it the sign
of the excess pore pressure can be wrong and the water depth from the pressure
is 0.75--1 m too shallow. It doesn't change the bearing capacity, which only uses
the accelerometers. Each processed drop has the measured and corrected pressure
and the excess pore pressure (corrected pressure minus the hydrostatic pressure at
the impact start plus $rho g z$) in its profile; the drops table has the corrected
pressure at the impact and the maximum excess pore pressure.

== Stored detections

`result.save(folder)` writes `detections.json` next to the tables: for every
file, with or without drops, the drop windows, rejected peaks and detection
reasons, the file's size and first and last sample counter, and the settings the
detection used (unit, calibration, accelerometers, detection settings, library
version). A later run can reuse them:

```python
result = bd.Survey(cfg).process(reuse="outputs/brazos")       # or reuse=result
result = bd.Survey(cfg).process(reuse="outputs/brazos", redetect=True)
```

Unchanged files keep their stored windows; integration, pressure correction,
bearing capacity and status are recomputed with the current settings, so a new
drag coefficient, k factor or tip doesn't need detection again. A file whose
size or counters changed, or that is new, is detected. A file stored without a
drop isn't read at all. Hand picked drops still win. When the stored detection
settings differ from the current ones a warning lists them; `redetect=True`
detects everything again. On the York River survey of 12 June 2017 (582 files)
reuse gives identical results in 13 s instead of 58 s (5.5 s instead of 22 s
with 8 workers). From the command line: `bluedrop process ... --reuse
outputs/brazos`.

== Reprocessing

Every result folder holds the `config.json` it was produced with, so after a
change to the methods (detection, drag, drift handling) a survey is reprocessed
with

```
bluedrop process --config outputs/brazos/config.json --out outputs/brazos_v2
```

which makes it practical to back process the historic BlueDrop data whenever
the methods improve. The changelog lists every change that affects results.

== Results

`result.drops_table()` has one row per drop: the drop window, drop type and
where it came from, the drag coefficient, whether it spans files, the fall time,
impulse duration, impact velocity, maximum deceleration and penetration depth,
and for every bearing column (q#sub[Dyn] and q#sub[sbc] per contact area and k
factor) four summaries:

- the maximum,
- the value at the maximum deceleration,
- the median over the loading phase (until the maximum depth),
- the depth of the maximum.

The maximum is often at the first samples of the impact, where the contact area
is only the cone tip (see the caution in the Bearing Capacity chapter). The value
at the maximum deceleration is the most stable summary: it changes by 8 % when
the impact start moves by one sample, against 32 % for the maximum.
`result.save()` writes `config.json`, `files.csv`, `drops.csv` and one profile CSV
per drop (time, deceleration, velocity, depth, contact area, q#sub[Dyn],
q#sub[sbc]).

#import "../template.typ": *

= Introduction

The BlueDrop Analysis Library (`bluedrop`) processes, formats, and analyzes
data recorded by the BlueDrop portable free fall penetrometer (PFFP). It reads
the raw binary files written by the instrument, converts sensor counts to
engineering units using per-unit calibration factors, finds the drops,
integrates the deceleration to velocity and penetration depth, and computes soil
properties such as dynamic and quasi-static bearing capacity, relative density,
and friction angle.

#note[The library is still under development. Check the Known Issues chapter
and the GitHub issues before relying on results.]

== Conventions

- Units are SI unless stated otherwise (m, s, kg, N, kPa). Accelerometer
  readings are in g, where g = 9.80665 m/s².
- Sample indices count from the start of the file a drop is in, so a release in
  the previous file has a negative index.
- The accelerometers read 1 g at rest and about 0 g in free fall in air. The
  probe acceleration used in the force balance is the reading minus 1 g,
  $a_p = (a_"reading" - 1) g$; deceleration is positive.

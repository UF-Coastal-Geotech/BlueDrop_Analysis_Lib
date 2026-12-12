#import "../template.typ": *

= Introduction

The BlueDrop Analysis Library processes, formats, and analyzes data recorded by
the BlueDrop portable free fall penetrometer (PFFP). It reads the raw binary
files written by the instrument, converts sensor counts to engineering units
using per-unit calibration factors, detects drops, and computes soil properties
such as dynamic and quasi-static bearing capacity, relative density, and
friction angle.

#note[The library is still under development. Check the GitHub issues for known
problems before relying on results.]

== Conventions

- Units are SI unless stated otherwise (m, s, kg, N, kPa).
- The positive direction is toward the sky.
- Accelerations passed to the bearing capacity functions are the sensor
  reading offset by 1 g, i.e. $a_p = a_"sensor" - g$.

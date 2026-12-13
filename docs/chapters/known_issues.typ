#import "../template.typ": *

= Known Issues

Open problems found while checking results, to be resolved separately.

== Rope tension at contact on deep drops

The drag coefficient removes most of the force wrongly assigned to the soil at
the moment of contact on short falls (22 N to 4 N on the Brazos regression
drops) but about 35 N remained on falls of about 13 m (Mouth_1), most likely
rope tension. The rope drag term (proportional to $v^2$ and the rope paid out,
see Bearing Capacity) now removes the velocity dependent part; a rope held or
braked by hand adds a force that isn't modelled. Since the rope changes from drop to drop, the planned
fix is to calibrate each drop against its own free fall: the reading just
before impact measures all fluid and rope forces, which can be fitted
($prop v^2$) and subtracted during the impact.

== Pore pressure offset in air and pressure correction on deep falls

The pressure correction (see Processing Workflow) doesn't fit the 13 m Mouth_1
falls.

The pore pressure reads about 6--12 kPa while the probe is still in air, and
the offset drifts during a survey. Water depth or excess pore pressure taken
from the absolute pressure needs this zero offset removed first.

== Drops falling through air into shallow water

Most Brazos River drops fall partly through air: 13--50 % of the fall reads
close to 0 g and the pressure rises by only 0--1.6 kPa (0--16 cm of water)
before impact. Treating them as water drops overstates the buoyancy of a
partly submerged probe. These need the `air_then_water` drop type planned for
the new detection.

== Sensitivity to the impact start

All bearing summary values change by 8--30 % when the detected impact start
moves by one sample (0.5 ms), because the depth origin, and therefore the
contact area, moves. The current impact start comes from a threshold on a
smoothed jerk and can flip by one sample with tiny changes. The detection
redesign should find the impact start by fitting the deceleration onset.

== Pressure sensor not following the falls

Surveys whose median pressure response is below 0.5 have their corrected and
excess pore pressure left out (see Processing Workflow): York River July 2020
(slow filter), Delaware Bay 2019 and Louisiana 2014 (pressure calibration from
another year). The cause in July 2020 (filter clogged or not saturated, or a
changed sensor) isn't known; the field notes might say. `identify_calibration`
only checks the accelerometers, so a pressure calibration that doesn't fit is
only found by this check after processing.

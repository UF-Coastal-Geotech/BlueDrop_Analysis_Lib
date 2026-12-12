#import "../template.typ": *

= Known Issues

Open problems found while checking results, to be resolved separately.

== Spike in $q_"Dyn"$ and $q_"sbc"$ at the start of the impulse

Just before impact in water the probe is close to terminal velocity, so drag
carries its submerged weight and the sensor reads about 1 g. With
`drag_coeff = 0` the force balance assigns that weight (about 51 N for the
7.71 kg cone probe) to the soil. At zero penetration the contact area is only
the cone tip area ($approx 0.15 "cm"^2$), giving 1--5 MPa at the first
samples. The spike is in $q_"Dyn"$ as well as $q_"sbc"$, so it comes from the
force balance rather than the strain rate correction. Including the drag force,
from a drag coefficient derived from the free fall, should remove most of it.

== Step in the stitched acceleration at sensor changes

Where the stitched record switches between accelerometers (e.g. from the 18g to
the 50g sensor at about 18 g) the two sensors can disagree by 0.5--1 g. This
shows as a step in the deceleration and a kink in the bearing profiles (Brazos
bLog0597 drop 1 at about 2.5 cm, bLog059E drop 3 at about 3.3 cm). Possible
fixes: an offset correction between sensors from their overlapping range, or
blending across the switch.

== Sensitivity to the impact start

All bearing summary values change by 8--30 % when the detected impact start
moves by one sample (0.5 ms), because the depth origin, and therefore the
contact area, moves. The current impact start comes from a threshold on a
smoothed jerk and can flip by one sample with tiny changes. The detection
redesign should find the impact start by fitting the deceleration onset.

#import "../template.typ": *

= Bearing Capacity

== Dynamic bearing capacity

The force of soil bearing resistance is found from a force balance on the
penetrometer, where self-weight is opposed by buoyancy and drag in the fluid
and by the sediment resistance @albatal2020[Eq. 1]. Soil buoyancy and soil drag
are neglected; for penetration depths under 20 cm, neglecting soil buoyancy
introduces an error of about 1% @albatal2020. For an air drop:

$ F_"Br" = m_p a_p + m_p g - 1/2 rho_"air" v_p^2 C_D A_f $ <eq-air>

For a water drop, buoyancy is also included:

$ F_"Br" = m_p a_p + m_p g - rho_w g V_p - 1/2 rho_w v_p^2 C_D A_f $ <eq-water>

The dynamic bearing capacity is the bearing force divided by the soil contact
area $A_c$ @albatal2020[Eq. 2] @brilli2023[Eq. 1.5]:

$ q_"Dyn" = F_"Br" / A_c $

#table(
  columns: (auto, 1fr),
  stroke: none,
  table.hline(),
  [*Symbol*], [*Description*],
  table.hline(stroke: 0.5pt),
  [$m_p$], [Mass of the penetrometer],
  [$a_p$], [Penetrometer acceleration (sensor reading minus $g$)],
  [$v_p$], [Penetrometer velocity],
  [$C_D$], [Drag coefficient],
  [$A_f$], [Frontal area of the penetrometer],
  [$A_c$], [Soil contact area (depends on tip geometry and depth)],
  [$V_p$], [Penetrometer volume],
  [$rho_"air", rho_w$], [Density of air and water],
  table.hline(),
)

The frontal area is the area of the circular base, $A_f = pi r_"base"^2$.

#note(kind: "Caution")[At the start of the impulse the penetration depth is
close to zero, so the contact area is only the area of the cone tip
($pi (0.22 "cm")^2 approx 0.15 "cm"^2$ for the standard cone). Dividing the
bearing force by this area gives very large $q_"Dyn"$ values (1--5 MPa in the
Mouth_1 and Brazos regression data) that come from the choice of the first
impulse sample, not from the soil. In 31 of 33 regression drops the maximum
$q_"Dyn"$ is at the first sample, and moving the impulse start by one sample
(0.5 ms) changes it by up to 85 %. Don't use the maximum over the whole impulse
as a summary value; use the profile below a minimum penetration depth.]

Implemented in #fn("calc_air_drop_dyn_bearing") and
#fn("calc_water_drop_dyn_bearing").

== Drag coefficient (provisional)

During the free fall through water the accelerometer reads every force except
gravity, so the reading minus the buoyancy fraction ($rho_w V_p \/ m_p approx 0.33$ g)
is the drag force divided by $m_p g$, and the velocity is the integral of the
reading. Fitting

$ "reading" - (rho_w V_p) / m_p = (rho_w C_D A_f) / (2 m_p g) v^2 $

to the in-water part of each fall (`tools/fit_drag.py`) gives $C_D = 0.37$
(median, interquartile range 0.34--0.41) over 105 BlueDrop 3 drops with the cone
tip (Colorado and Guadalupe rivers, Mouth_1). The default is $C_D = 0.38$.

The rope isn't modelled and changes from drop to drop, so the fitted value
includes it: falls of about 13 m (Mouth_1) give an apparent $C_D approx 0.6$,
falls of 1--8 m give 0.34--0.42. Fitting rope terms that grow with the fall
distance isn't reliable yet because integration drift, the release point and
tilt also grow with the fall.

For comparison, published fluid drag coefficients of free fall penetrometers
and penetrators are about 0.33--0.57 depending on the shape, and free falling
torpedo anchors (with fins) about 0.46--0.83 (Cenac 2011). A fully streamlined
body of revolution with a tapered tail is far lower (below 0.1), while a
cylinder moving along its axis with flat ends is about 0.8--0.9. The BlueDrop
(length to diameter about 7, 60° cone nose, blunt tail) falls between these,
where most of the drag is the separated flow behind the blunt tail.

With the drag term the force assigned to the soil at the moment of contact
drops from 22 to 4 N on short falls (Brazos regression drops); summary values
deeper in the profile change little (q at maximum deceleration $< 2$ %).

== Quasi-static bearing capacity

The quasi-static bearing capacity removes strain rate effects
@jaber2023[Eq. 10]:

$ q_"sbc" = q_"Dyn" / f_"SR" $

where the strain rate factor $f_"SR"$ is chosen with `strainrateCorrectionType`.
$K$ is `k_factor`, $v_"ref"$ is `ref_velocity` (typically 2 cm/s), and $v_i$
is the impact velocity (taken as the maximum velocity of the drop).

#table(
  columns: (auto, 1fr, auto),
  stroke: none,
  table.hline(),
  [*Type*], [*Strain rate factor*], [*Source*],
  table.hline(stroke: 0.5pt),
  [`log`], [$f_"SR" = 1 + K log_10(v / v_"ref")$], [@jaber2023[Eq. 11]],
  [`Brilli`], [$f_"SR" = 1 + 0.31 v_i log_10(v / v_"ref")$], [@brilli2023[Eq. 3.9]],
  [`invHyperSin`], [$f_"SR" = 1 + K / ln(10) sinh^(-1)(v / v_"ref")$], [@albatal2020[Eq. 5]],
  [`powerLaw`], [$f_"SR" = (v / v_"ref")^beta$], [@jaber2023[Eq. 12]],
  table.hline(),
)

Where $v <= 0$ (the probe has stopped or is rebounding) no correction is
applied, $f_"SR" = 1$.

Typical values are $K = 0.1$ to $0.15$ and $beta = 0.035$ to $0.085$
@jaber2023. For the `Brilli` correction, $K_"mod" = 0.31 v_i$ was calibrated for
emerged beach environments @brilli2023.

#import "../template.typ": *

= Bearing Capacity

== Dynamic bearing capacity

The force of soil bearing resistance is found from a force balance on the
penetrometer. For an air drop:

$ F_"Br" = m_p a_p + m_p g - 1/2 rho_"air" v_p^2 C_D A_f $ <eq-air>

For a water drop, buoyancy is also included:

$ F_"Br" = m_p a_p + m_p g - rho_w g V_p - 1/2 rho_w v_p^2 C_D A_f $ <eq-water>

The dynamic bearing capacity is the bearing force divided by the soil contact
area $A_c$:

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

Implemented in #fn("calc_air_drop_dyn_bearing") and
#fn("calc_water_drop_dyn_bearing").

== Quasi-static bearing capacity

The quasi-static bearing capacity removes strain rate effects:

$ q_"sbc" = q_"Dyn" / f_"SR" $

where the strain rate factor $f_"SR"$ is chosen with `strainrateCorrectionType`
($K$ is `k_factor`, $v_"ref"$ is `ref_velocity`):

#table(
  columns: (auto, 1fr),
  stroke: none,
  table.hline(),
  [*Type*], [*Strain rate factor*],
  table.hline(stroke: 0.5pt),
  [`log`], [$f_"SR" = 1 + K log_10(v / v_"ref")$],
  [`Brilli`], [$f_"SR" = 1 + K v_"max" log_10(v / v_"ref")$],
  [`invHyperSin`], [$f_"SR" = 1 + K / ln(10) sinh^(-1)(v / v_"ref")$],
  [`powerLaw`], [$f_"SR" = (v / v_"ref")^K$],
  table.hline(),
)

// TODO: add source references (paper, page, and equation number) for each form.

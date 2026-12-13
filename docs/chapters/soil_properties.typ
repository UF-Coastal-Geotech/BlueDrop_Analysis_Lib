#import "../template.typ": *

= Soil Properties

== Relative density from deceleration

An empirical fit between maximum deceleration $a_"max"$ (in $g$) and relative
density for nearshore quartz sand @albatal2020[Eq. 11]:

$ D_r = -2.18 times 10^(-4) a_"max"^3 + 1.29 times 10^(-2) a_"max"^2
  + 1.61 a_"max" - 13.09 $

Implemented in #fn("calc_albatal_relative_density").

== Relative density from drained resistance

Following #cite(<jamiolkowski2003>, form: "prose") (Table 4, CPT, $sigma' =
sigma'_"mo"$), as used by #cite(<jaber2023>, form: "prose", supplement: [Eq. 3]):

$ D_r = 1/C_2 ln(q_"net,d" / (C_0 (p'_0)^(C_1))) $

with $C_0 = 300$, $C_1 = 0.46$ and $C_2 = 2.96$. The mean effective stress is
$p'_0 = (sigma'_v + 2 K_0 sigma'_v) / 3$ with $sigma'_v = (gamma - gamma_w) z$.

#note[Jamiolkowski et al. give the normalized form
$q_c\/p_a = C_0 (sigma'\/p_a)^(C_1) exp(C_2 D_r)$ with $C_0 = 24.94$.
Since $24.94 dot 101.325^(1 - 0.46) approx 302$, the value $C_0 = 300$ used
here assumes $q_"net,d"$ and $p'_0$ are in kPa.]

Implemented in #fn("calc_jamiolkowski_relative_density").

== Drainage-dependent resistance (White et al. framework)

The net dynamic resistance is interpolated between drained and undrained
values using the dimensionless velocity $V = v D \/ c_h$
@white2018 @jaber2023[Eqs. 1--2]:

$ q_"net,dyn" = q_"net,ud" + (q_"net,d" - q_"net,ud") 1 / (1 + V / V_50) $

with $V_50 approx 1$. The undrained contribution uses a cone factor
$N_"kt" = 12$ @mayne2018 @jaber2023[Eqs. 5--7]:

$ p'_f = e^(Q - 1 \/ D_r), quad
  s_u = 1/2 p'_f (6 sin phi_"cv") / (3 - sin phi_"cv"), quad
  q_"net,ud" = N_"kt" s_u $

where $Q approx 10$ is a crushing strength parameter and
$phi_"cv" = 31 degree$ to $33 degree$.

Implemented in #fn("calc_white_qnet_dyn"), #fn("calc_white_failure_mean_eff_stress"),
#fn("calc_mohr_coulomb_su") and #fn("calc_qnet_undrained").

#note(kind: "Under review")[When #fn("calc_qnet_dyn_at_velocity") is called with
`calc_relative_density=True`, $q_"net,d"$ is solved together with
$D_r = D_r^"Jamiolkowski" (q_"net,d")$. Previously the undrained term
$q_"net,ud"$ at the target velocity was then computed from the
`relative_density` argument, so the drained and undrained terms could use
different relative densities. It now uses the $D_r$ that matches the solved
$q_"net,d"$, so a single $D_r$ is used for both terms, as in
#cite(<white2018>, form: "prose"). This change is kept for now but is still
being reviewed: the input value may have been intended as a known relative
density for the undrained term.]

== Friction angle

The density method @albatal2020[Eq. 9]:

$ phi' = A + B D_r - [C + D D_r] log_10(sigma'_N / P_a) $

#table(
  columns: (auto, auto, auto, auto, auto),
  stroke: none,
  table.hline(),
  [*Function*], [$A$], [$B$], [$C$], [$D$],
  table.hline(stroke: 0.5pt),
  [#fn("calc_duncan_friction_angle")], [34], [10], [3], [2],
  [#fn("calc_albatal_friction_angle")], [34], [10], [2], [5],
  table.hline(),
)

The first row is the original poorly graded sand calibration by Duncan et al.
(2014); the second is the recalibration for nearshore sand by
#cite(<albatal2020>, form: "prose").

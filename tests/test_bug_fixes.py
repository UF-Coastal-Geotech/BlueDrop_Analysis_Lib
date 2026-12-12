"""
Tests for fixes to issues #4, #7, #17, #18 and the strain rate correction error handling.
"""
import numpy as np
import pandas as pd
import pytest
from scipy.integrate import quad

from bluedrop.io.tips import Tip, load_tip
from bluedrop.processing.bearing import bearing_table, dynamic_bearing
from bluedrop.mechanics_functions.bearing_capacity_funcs import calc_qs_bearing_capacity
from bluedrop.mechanics_functions.relative_density_funcs import calc_Jamiolkowski_relative_density
from bluedrop.mechanics_functions.white_bearing_capacity import find_qNet_dry_2, calc_white_qNet_dyn, calc_qNet_undrained
from bluedrop.mechanics_functions.general_geotech_funcs import calc_white_failure_mean_eff_stress, calc_mohr_coulomb_su
from bluedrop.pffp_functions.basic_geometry_funcs import calcParabolaSurfaceArea

CORRECTIONS = [("log", 0.5), ("Brilli", 0.31), ("invHyperSin", 0.5), ("powerLaw", 0.05)]


CONE = Tip("cone", "test", {"pffp_mass": 7.71, "tip_height": 0.0755, "base_radius": 0.04375, "tip_radius": 0.0022,
                            "radius_coeff": 0.0, "pffp_volume": 0.002473})
IMPULSE = pd.DataFrame({"accel": [5.0, 20.0, 10.0, 0.0], "velocity": [3.0, 2.0, 1.0, -0.05],
                        "displacement": [0.0, 0.01, 0.02, 0.025]})
AREA = np.array([1e-3, 2e-3, 3e-3, 3e-3])


# ---------- #18: drag uses the frontal area, not the base radius ----------

@pytest.mark.parametrize("water_drop", [True, False])
def test_drag_uses_frontal_area(water_drop):
    cd, g = 0.8, 9.81
    qdyn = np.asarray(dynamic_bearing(IMPULSE, AREA, CONE, water_drop, drag_coeff=cd, gravity=g))

    m, V, r = 7.71, 0.002473, 0.04375
    a, v = IMPULSE["accel"].to_numpy(), IMPULSE["velocity"].to_numpy()
    rho = 1020 if water_drop else 1.293
    force = m * a + m * g - 0.5 * rho * v**2 * cd * np.pi * r**2
    if water_drop:
        force -= rho * g * V
    np.testing.assert_allclose(qdyn, force / AREA)


# ---------- #4: no NaN/inf when the velocity reaches zero or rebounds ----------

@pytest.mark.parametrize("correction,k", CORRECTIONS)
def test_qs_bearing_no_nan_when_stopped(correction, k):
    velocity = np.array([3.0, 1.0, 0.02, 0.0, -0.1])
    qdyn = np.array([100.0, 200.0, 300.0, 400.0, 500.0])
    qsbc = calc_qs_bearing_capacity(velocity, correction, qdyn, k_factor=k)
    assert np.all(np.isfinite(qsbc))
    # No strain rate correction once the probe has stopped
    np.testing.assert_allclose(qsbc[3:], qdyn[3:])


def test_qs_bearing_formulas_while_moving():
    v, vref, k = np.array([3.0, 1.0, 0.5]), 0.02, 0.4
    qdyn = np.ones(3)
    expected = {"log": 1 + k * np.log10(v / vref),
                "Brilli": 1 + k * v.max() * np.log10(v / vref),
                "invHyperSin": 1 + k / np.log(10) * np.arcsinh(v / vref),
                "powerLaw": (v / vref)**k}
    for correction, f_sr in expected.items():
        np.testing.assert_allclose(calc_qs_bearing_capacity(v, correction, qdyn, k, vref), 1 / f_sr)


def test_qs_bearing_invalid_correction_raises():
    with pytest.raises(ValueError):
        calc_qs_bearing_capacity(np.array([1.0]), "not_a_type", np.array([1.0]))


def test_qs_bearing_columns_dont_overwrite():
    log = bearing_table(IMPULSE, CONE, True, "mantle", k_factors=[0.5], correction="log")
    ihs = bearing_table(IMPULSE, CONE, True, "mantle", k_factors=[0.5], correction="invHyperSin")
    assert "qsbc_mant_0.5" in log.columns and "qsbc_mant_invHyperSin_0.5" in ihs.columns
    assert not np.allclose(log["qsbc_mant_0.5"], ihs["qsbc_mant_invHyperSin_0.5"])


# ---------- #17: parabola surface area ----------

@pytest.mark.parametrize("depth,coeff", [(0.01, 0.024184), (0.07915, 0.024184), (10, 5)])
def test_parabola_area_matches_numerical_integral(depth, coeff):
    # r(z) = sqrt(c z), dA = 2 pi r sqrt(1 + r'^2) dz
    integrand = lambda z: 2 * np.pi * np.sqrt(coeff * z) * np.sqrt(1 + coeff / (4 * z))
    expected, _ = quad(integrand, 0, depth)
    np.testing.assert_allclose(calcParabolaSurfaceArea(depth, coeff), expected, rtol=1e-8)


def test_parabola_area_zero_depth():
    assert calcParabolaSurfaceArea(0.0, 0.024184) == 0.0


# ---------- #7: relative density parameters are passed through ----------

def test_find_qNet_dry_2_uses_rel_density_params():
    qNet_d, qNet_dyn, depth, V = 5000.0, 1200.0, 0.5, 5.0
    params = {"soil_unit_wt": 19.5, "k0": 0.4, "C0": 250}

    rd = calc_Jamiolkowski_relative_density(qNet_d, depth, **params)
    su = calc_mohr_coulomb_su(calc_white_failure_mean_eff_stress(rd, 10), 32)
    expected = calc_white_qNet_dyn(calc_qNet_undrained(su, 12), qNet_d, V, 1) - qNet_dyn

    np.testing.assert_allclose(find_qNet_dry_2(qNet_d, qNet_dyn, depth, V, rel_density_params=params), expected)
    assert not np.isclose(find_qNet_dry_2(qNet_d, qNet_dyn, depth, V), expected)


def test_parabola_tip_from_tip_sheet():
    # radius_coeff is a length (r^2 = radius_coeff * depth) stored in cm in the tip sheet, converted to m
    tip = load_tip(3, "parabola", "April_2024")
    np.testing.assert_allclose(np.sqrt(tip["radius_coeff"] * tip["tip_height"]), tip["base_radius"], rtol=1e-3)
    assert tip["base_radius"] == pytest.approx(0.04375)

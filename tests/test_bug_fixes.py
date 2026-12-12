"""
Tests for fixes to issues #4, #7, #17, #18 and the strain rate correction error handling.
"""
import numpy as np
import pandas as pd
import pytest
from scipy.integrate import quad

from bluedrop.data_classes.dropClass import Drop
from bluedrop.mechanics_functions.bearing_capacity_funcs import calc_qs_bearing_capacity
from bluedrop.mechanics_functions.relative_density_funcs import calc_Jamiolkowski_relative_density
from bluedrop.mechanics_functions.white_bearing_capacity import find_qNet_dry_2, calc_white_qNet_dyn, calc_qNet_undrained
from bluedrop.mechanics_functions.general_geotech_funcs import calc_white_failure_mean_eff_stress, calc_mohr_coulomb_su
from bluedrop.pffp_functions.basic_geometry_funcs import calcParabolaSurfaceArea

CORRECTIONS = [("log", 0.5), ("Brilli", 0.31), ("invHyperSin", 0.5), ("powerLaw", 0.05)]


def make_drop(water_drop=True, base_radius=0.04375, tip_type="cone"):
    """
    Minimal Drop with tip properties already in SI units.
    """
    drop = Drop.__new__(Drop)
    drop.impulse_df = pd.DataFrame({"accel": [5.0, 20.0, 10.0, 0.0], "velocity": [3.0, 2.0, 1.0, -0.05],
                                    "displacement": [0.0, 0.01, 0.02, 0.025]})
    props = pd.DataFrame({"Properties": ["pffp_mass", "tip_height", "base_radius", "tip_radius", "radius_coeff",
                                         "pffp_volume"],
                          "units": ["kg", "m", "m", "m", "m", "m^3"],
                          "vals": [7.71, 0.0755, base_radius, 0.0022, 0.024184, 0.002473]})
    drop.pffp_config = {"tip_props": props, "tip_col_name": "vals", "tip_type": tip_type}
    drop.bearing_dfs = {"mantle": pd.DataFrame({"contact_area_mantle": [1e-3, 2e-3, 3e-3, 3e-3]}), "projected": None}
    drop.water_drop = water_drop
    drop.ref_velocities = {}
    return drop


# ---------- #18: drag uses the frontal area, not the base radius ----------

@pytest.mark.parametrize("water_drop", [True, False])
def test_drag_uses_frontal_area(water_drop):
    drop = make_drop(water_drop)
    cd, g = 0.8, 9.81
    drop.calc_drop_dynamic_bearing("mantle", gravity=g, drag_coeff=cd)
    qdyn = drop.bearing_dfs["mantle"]["qDyn_mantle"].to_numpy()

    m, V, r = 7.71, 0.002473, 0.04375
    a, v = drop.impulse_df["accel"].to_numpy(), drop.impulse_df["velocity"].to_numpy()
    rho = 1020 if water_drop else 1.293
    force = m * a + m * g - 0.5 * rho * v**2 * cd * np.pi * r**2
    if water_drop:
        force -= rho * g * V
    np.testing.assert_allclose(qdyn, force / drop.bearing_dfs["mantle"]["contact_area_mantle"].to_numpy())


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
    drop = make_drop()
    drop.calc_drop_dynamic_bearing("mantle")
    drop.calc_drop_qs_bearing("mantle", strain_rate_correc_type="log", k_factor=0.5)
    drop.calc_drop_qs_bearing("mantle", strain_rate_correc_type="invHyperSin", k_factor=0.5)
    cols = drop.bearing_dfs["mantle"].columns
    assert "qsbc_mant_0.5" in cols and "qsbc_mant_invHyperSin_0.5" in cols
    assert not np.allclose(drop.bearing_dfs["mantle"]["qsbc_mant_0.5"],
                           drop.bearing_dfs["mantle"]["qsbc_mant_invHyperSin_0.5"])


# ---------- #17: parabola surface area ----------

@pytest.mark.parametrize("depth,coeff", [(0.01, 0.024184), (0.07915, 0.024184), (10, 5)])
def test_parabola_area_matches_numerical_integral(depth, coeff):
    # r(z) = sqrt(c z), dA = 2 pi r sqrt(1 + r'^2) dz
    integrand = lambda z: 2 * np.pi * np.sqrt(coeff * z) * np.sqrt(1 + coeff / (4 * z))
    expected, _ = quad(integrand, 0, depth)
    np.testing.assert_allclose(calcParabolaSurfaceArea(depth, coeff), expected, rtol=1e-8)


def test_parabola_area_zero_depth():
    assert calcParabolaSurfaceArea(0.0, 0.024184) == 0.0


def test_parabola_radius_coeff_converted_with_lengths():
    drop = make_drop(tip_type="parabola")
    props = drop.pffp_config["tip_props"]
    # Values as they come from the tip spreadsheet, in cm
    props["units"] = ["kg", "cm", "cm", "cm", "cm", "m^3"]
    props["vals"] = [9.15, 7.915, 4.375, 0.0, 2.4184, 0.002473]
    drop.units = {"mass": "kg", "displacement": "m"}
    drop.convert_tip_vals()
    get = lambda name: props.loc[props["Properties"] == name, "vals"].iloc[0]
    # At the tip height the parabola radius sqrt(c * h) should equal the base radius
    np.testing.assert_allclose(np.sqrt(get("radius_coeff") * get("tip_height")), get("base_radius"), rtol=1e-3)
    np.testing.assert_allclose(get("base_radius"), 0.04375)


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
    # radius_coeff is a length (r^2 = radius_coeff * depth) stored in cm in the tip sheet
    from bluedrop.io.tips import load_tip
    tip = load_tip(3, "parabola", "April_2024")
    np.testing.assert_allclose(np.sqrt(tip["radius_coeff"] * tip["tip_height"]), tip["base_radius"], rtol=1e-3)
    assert tip["base_radius"] == pytest.approx(0.04375)

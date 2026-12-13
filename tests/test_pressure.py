"""
Pore pressure correction on a synthetic fall through water.
"""
import numpy as np

from bluedrop.processing.pressure import correct_pressure

FS = 2000


def test_correction_recovers_hydrostatic_pressure():
    rho, g, cp, tau = 1000.0, 9.80665, -0.4, 0.075
    t = np.arange(0, 3, 1 / FS)
    v = np.minimum(t * 4.0, 5.0)                               # accelerates to 5 m/s
    depth = np.cumsum(v) / FS
    true = 10 + rho * g * depth / 1e3                          # hydrostatic, kPa
    at_filter = true + 0.5 * rho * v ** 2 * cp / 1e3           # Bernoulli suction at the filter
    # The filter responds to the pressure at its face with a first order lag (time constant tau)
    measured = np.empty_like(at_filter)
    measured[0] = at_filter[0]
    for i in range(1, len(t)):
        measured[i] = measured[i - 1] + (at_filter[i] - measured[i - 1]) / (tau * FS)
    corrected = correct_pressure(measured, v, impact_index=len(t), cp=cp, lag_s=tau)
    steady = slice(int(0.5 * FS), -int(0.1 * FS))
    assert np.max(np.abs(measured[steady] - true[steady])) > 5          # about 9 kPa low before correcting
    assert np.max(np.abs(corrected[steady] - true[steady])) < 0.3


def test_no_bernoulli_term_after_impact():
    p = np.full(100, 50.0)
    v = np.full(100, 4.0)
    corrected = correct_pressure(p, v, impact_index=60, cp=-0.4, lag_s=0.0)
    assert np.allclose(corrected[:60], 50 + 0.5 * 1000 * 16 * 0.4 / 1e3)
    assert np.allclose(corrected[60:], 50)


def test_signal_shorter_than_smoothing_window():
    """A drop with only a few samples in the file (release in the previous file) crashed the smoothing."""
    for n in (1, 2, 5, 39):
        p = np.linspace(50, 51, n)
        assert correct_pressure(p, np.full(n, 3.0), impact_index=n).shape == (n,)


def test_derivative_has_no_edge_jump():
    """A steady rise has the same derivative at the ends as in the middle (zero padding made it jump)."""
    from bluedrop.processing.pressure import smoothed_derivative
    p = 10 + 20 * np.arange(1000) / FS                 # 20 kPa/s
    np.testing.assert_allclose(smoothed_derivative(p), 20, rtol=1e-6)


def test_impact_spike_is_not_amplified():
    """The lag correction stops at the impact: a 10 ms transducer spike stays a spike, the remaining filter
    error decays with the lag time."""
    n, impact = 4000, 2000
    p = 10 + 20 * np.minimum(np.arange(n), impact) / FS   # rising 20 kPa/s until the impact, then constant
    p[impact:impact + 20] += 120                          # spike during the deceleration
    corrected = correct_pressure(p, np.zeros(n), impact_index=impact, cp=-0.4, lag_s=0.075)
    assert np.max(np.abs(corrected[impact:] - p[impact:])) < 0.075 * 20 + 0.1
    assert abs(corrected[-1] - p[-1]) < 0.01


def test_survey_pressure_check():
    import os
    import warnings
    import bluedrop as bd
    mouth_1 = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Mouth_1")
    if not os.path.isdir(mouth_1):
        return
    cfg = bd.SurveyConfig(data_dir=mouth_1, unit=3, calibration="Sequim_2021")
    result = bd.Survey(cfg).process()
    assert result.pressure_ok and 0.8 < result.median_pressure_response < 1.1
    processed = result.drops_table().query("processed")
    assert processed["max_excess_pore_pressure_kpa"].notna().all()
    cfg.min_pressure_response = 2.0                       # pretend the sensor didn't follow
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        bad = bd.Survey(cfg).process()
    assert bad.pressure_ok is False and any("didn't follow" in str(w.message) for w in caught)
    assert bad.drops_table()["max_excess_pore_pressure_kpa"].isna().all()

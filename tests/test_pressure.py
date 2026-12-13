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

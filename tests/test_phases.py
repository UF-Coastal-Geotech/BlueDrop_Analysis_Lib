"""
Phase based drop windows on synthetic drops.
"""
import numpy as np

from bluedrop.detection import phases

FS = 2000


def synthetic_drop(fall_level, fall_s=0.5, peak_g=30.0, impact_s=0.04, noise=0.002, seed=0):
    """Held at 1 g, free fall at `fall_level`, a half sine impact strong enough to stop the probe, then at rest."""
    rng = np.random.default_rng(seed)
    held = np.ones(int(0.5 * FS))
    fall = np.full(int(fall_s * FS), fall_level)
    n = int(impact_s * FS)
    impact = fall_level + (peak_g - fall_level) * np.sin(np.linspace(0, np.pi, n))
    rest = np.ones(int(0.3 * FS))
    accel = np.concatenate([held, fall, impact, rest]) + rng.normal(0, noise, len(held) + len(fall) + n + len(rest))
    return accel, {"release": len(held) - 1, "impulse_start": len(held) + len(fall) - 1,
                   "peak": len(held) + len(fall) + n // 2}


def test_air_drop_window():
    accel, truth = synthetic_drop(fall_level=0.0)
    window, info = phases.find_window(accel, truth["peak"])
    assert abs(window.release - truth["release"]) <= 2
    assert abs(window.impulse_start - truth["impulse_start"]) <= 2
    assert window.impulse_end > truth["peak"]
    assert info.drop_type == "air"


def test_water_drop_type():
    accel, truth = synthetic_drop(fall_level=0.4)
    window, info = phases.find_window(accel, truth["peak"])
    assert abs(window.impulse_start - truth["impulse_start"]) <= 2
    assert info.drop_type == "water"


def test_window_is_stable_under_tiny_changes():
    accel, truth = synthetic_drop(fall_level=0.0)
    w1, _ = phases.find_window(accel, truth["peak"])
    w2, _ = phases.find_window(accel + 1e-9, truth["peak"])
    assert (w1.release, w1.impulse_start, w1.impulse_end) == (w2.release, w2.impulse_start, w2.impulse_end)


def test_release_before_impact_with_pre_impact_bump():
    # Issue #9: a small peak before the impact mustn't be taken as the release
    accel, truth = synthetic_drop(fall_level=0.0, fall_s=0.6)
    bump = truth["impulse_start"] - 400
    accel[bump:bump + 40] += 2.0 * np.sin(np.linspace(0, np.pi, 40))
    window, _ = phases.find_window(accel, truth["peak"])
    assert abs(window.release - truth["release"]) <= 2


def test_integration_residual_measures_drift():
    from bluedrop.detection.common import DropWindow
    from bluedrop.processing.integration import find_still_period, integration_residual
    accel, truth = synthetic_drop(fall_level=0.0)
    accel = np.concatenate([accel, np.ones(3 * FS)])
    pressure = np.zeros(len(accel))
    window = DropWindow(peak=truth["peak"], release=truth["release"], impulse_start=truth["impulse_start"],
                        impulse_end=truth["peak"] + 40)
    still = find_still_period(accel, pressure, window.impulse_end)
    assert still is not None
    exact = integration_residual(accel, window, still)
    # A constant reading error of +0.01 g over the integration time shows as the matching velocity
    biased = integration_residual(accel + 0.01, window, still)
    seconds = (still - window.release) / FS
    assert abs((exact - biased) - 0.01 * 9.80665 * seconds) < 1e-6
    # A probe moving steadily (pressure changing) isn't still
    assert find_still_period(accel, np.linspace(0, 50, len(accel)), window.impulse_end) is None

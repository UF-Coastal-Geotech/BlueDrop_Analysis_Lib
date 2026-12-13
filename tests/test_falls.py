"""
The fall based drop detector (`bluedrop.detection.falls`) on synthetic signals, and its config.
"""
import numpy as np

import bluedrop as bd
from bluedrop.detection import falls
from bluedrop.detection.legacy import LegacyDetectionConfig

FS = 2000


def signal(*parts, noise=0.003, seed=0):
    """Readings (g) from (duration s, level g) parts, with a little noise so held periods look real."""
    rng = np.random.default_rng(seed)
    a = np.concatenate([np.full(int(d * FS), level) for d, level in parts])
    return a + rng.normal(0, noise, len(a))


def impact(peak_g=20.0, duration_s=0.03):
    n = int(duration_s * FS)
    return [(1 / FS, 1 + (peak_g - 1) * np.sin(np.pi * i / n)) for i in range(n)]


def drop_signal(fall_level=0.0, fall_s=0.5, peak_g=20.0):
    return signal((2.0, 1.0), (fall_s, fall_level), *impact(peak_g), (2.0, 1.0))


def test_fall_then_impact_is_a_drop():
    a = drop_signal()
    candidates, problems = falls.detect(a, np.zeros(len(a)))
    assert len(candidates) == 1 and not problems
    c = candidates[0]
    assert c.is_drop and c.rejected is None
    assert abs(c.evidence["dip_s"] - 0.5) < 0.02
    assert abs(c.evidence["fall_s"] - 0.5) < 0.02
    assert c.medium == "air"


def test_knock_without_fall_is_rejected():
    a = signal((3.0, 1.0), *impact(15.0, 0.004), (3.0, 1.0))
    (c,), _ = falls.detect(a, np.zeros(len(a)))
    assert not c.is_drop and c.rejected == "no fall before the peak"


def test_probe_on_its_side_is_rejected():
    """Vertical reading ~0 g for seconds (on its side), knocked upright: the magnitude never dipped."""
    a = signal((3.0, 0.0), *impact(8.0, 0.004), (3.0, 1.0))
    tilt = np.where(np.arange(len(a)) < 3 * FS, 1.0, 0.0)
    magnitude = np.sqrt(a ** 2 + tilt ** 2)
    (c,), _ = falls.detect(a, np.zeros(len(a)), magnitude=magnitude)
    assert not c.is_drop
    (c,), _ = falls.detect(a, np.zeros(len(a)))      # vertical reading alone can't tell
    assert c.is_drop


def test_pressure_rise_confirms_a_fall_at_terminal_velocity():
    """Deep fall: the reading is back near 1 g before the impact, the pressure rises ~45 kPa/s."""
    a = signal((2.0, 1.0), (4.0, 0.9), *impact(10.0), (2.0, 1.0))
    t = np.arange(len(a)) / FS
    impact_s = 6.0
    pressure = 10.0 + 45 * np.clip(t - 2.0, 0, impact_s - 2.0)
    (c,), _ = falls.detect(a, pressure)
    assert c.evidence["dip_s"] == 0
    assert c.evidence["pressure_rate_kpa_s"] > 30 and c.is_drop


def test_pressure_rise_without_impact_needs_review():
    a = signal((10.0, 1.0))
    t = np.arange(len(a)) / FS
    pressure = 10 + np.clip(t - 4, 0, 2) * 20          # 40 kPa rise over 2 s, no impact
    candidates, problems = falls.detect(a, pressure)
    assert not candidates and len(problems) == 1 and "without an acceleration peak" in problems[0]


def test_config_round_trip():
    cfg = bd.SurveyConfig(data_dir=".", unit=3, calibration="Texas_2018")
    assert isinstance(cfg.detection, falls.FallDetectionConfig)
    cfg.detection.min_dip_s = 0.3
    cfg.detection.phases.held_band_g = (0.7, 1.3)
    back = bd.SurveyConfig.from_dict(cfg.to_dict())
    assert back.detection == cfg.detection
    legacy = bd.SurveyConfig(data_dir=".", unit=3, calibration="Texas_2018", detection=LegacyDetectionConfig())
    assert isinstance(bd.SurveyConfig.from_dict(legacy.to_dict()).detection, LegacyDetectionConfig)
    # Configs saved before the fall detector have legacy settings without a method
    old = legacy.to_dict()
    old["detection"].pop("method")
    assert isinstance(bd.SurveyConfig.from_dict(old).detection, LegacyDetectionConfig)

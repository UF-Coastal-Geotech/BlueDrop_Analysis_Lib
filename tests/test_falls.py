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


def hauled(duration_s, seed=1):
    """Probe pulled up on the rope: reading 1.0-1.3 g, never quiet."""
    t = np.arange(int(duration_s * FS)) / FS
    return [(1 / FS, 1.15 + 0.15 * np.sin(2 * np.pi * 1.5 * x)) for x in t]


def test_several_drops_in_one_file():
    """Held drop, rest, a re-drop straight from hauling (no quiet held period), rest, a pull-out jerk without a
    fall. Both drops are found with their own releases; the jerk is rejected instead of borrowing a fall."""
    a = signal((2.0, 1.0), (0.5, 0.0), *impact(20.0), (3.0, 1.0),       # drop 1
               *hauled(2.0), (0.5, 0.0), *impact(15.0), (3.0, 1.0),   # drop 2, released while hauling
               *impact(4.0, 0.01), (2.0, 1.0))                        # pull-out jerk, no fall
    candidates, _ = falls.detect(a, np.zeros(len(a)))
    assert [c.is_drop for c in candidates] == [True, True, False]
    first, second, jerk = candidates
    assert second.window.release > first.window.impulse_end           # not before the first impact
    assert abs(second.evidence["fall_s"] - 0.5) < 0.05                 # its own fall, from the hauled release
    assert jerk.rejected and jerk.window.release is None or jerk.window.release > second.window.impulse_end


def test_long_fall_needs_pressure():
    """A dip followed by seconds at 1 g (probe lowered after a short drop of the rope) isn't a 6 s fall."""
    a = signal((2.0, 1.0), (0.3, 0.0), (6.0, 0.97), *impact(3.0), (2.0, 1.0))
    (c,), _ = falls.detect(a, np.zeros(len(a)))
    assert c.evidence["fall_s"] > 2 and not c.is_drop



def test_jolt_during_fall_is_not_a_drop():
    """A rope snag mid-fall (3 g, then falling on) mustn't cut the fall: the real impact keeps its release."""
    a = signal((2.0, 1.0), (0.6, 0.0), *impact(3.0, 0.01), (1.2, 0.0), *impact(15.0), (2.0, 1.0))
    candidates, _ = falls.detect(a, np.zeros(len(a)))
    jolt, drop = candidates
    assert drop.is_drop and drop.evidence["fall_s"] > 1.7
    assert not jolt.is_drop and jolt.rejected == "a jolt during the fall of the next drop"


def test_bounce_after_drop_is_not_a_drop():
    """A real impact, the probe bounces (airborne, no rest in between) and lands again 1 s later with a small
    peak: the impact stays the drop, the second contact is rejected instead of taking the impact for a jolt."""
    a = signal((2.0, 1.0), (0.5, 0.0), *impact(12.0, 0.05), (1.0, 0.3), *impact(2.5, 0.02), (2.0, 1.0))
    candidates, _ = falls.detect(a, np.zeros(len(a)))
    drop, bounce = candidates
    assert drop.is_drop and not bounce.is_drop
    assert bounce.rejected == "a bounce or settling after the previous drop"


def test_pressure_before_the_file_start_confirms_a_drop():
    """Long fall (only confirmed by the pressure) whose impact is 0.4 s into the file: the pressure check needs
    the previous file's pressure (Colorado bLog048E)."""
    prev = signal((3.0, 1.0), (0.4, 0.4), (2.0, 0.97))                 # release, short dip, ~1 g at terminal speed
    cur = signal((0.4, 0.97), *impact(30.0), (3.0, 1.0), seed=2)
    accel = np.concatenate([prev, cur])
    t = np.arange(len(accel)) / FS
    pressure = 10 + 40 * np.clip(t - 3.0, 0, 2.8)                      # rising 40 kPa/s through the fall
    origin = len(prev)
    (c,), _ = falls.detect(accel, pressure[origin:], origin=origin, num_samples=len(cur))
    assert c.evidence["pressure_rate_kpa_s"] is None and not c.is_drop  # file only: no pressure before the impact
    (c,), _ = falls.detect(accel, pressure, origin=origin, num_samples=len(cur))
    assert c.evidence["pressure_rate_kpa_s"] > 30 and c.is_drop


def test_weak_fall_is_a_possible_drop():
    """Short drop with the rope still partly holding the probe (Louisiana bLog0054): the reading only falls to
    0.55-0.65 g, too little for the free fall rule, but clearly below the held level after a release."""
    a = signal((2.0, 1.0), (0.12, 0.65), (0.07, 0.55), (0.11, 0.65), *impact(2.5, 0.03), (2.0, 1.0))
    (c,), _ = falls.detect(a, np.zeros(len(a)))
    assert c.tier == "possible" and not c.is_drop and c.rejected is None
    assert c.evidence["fall_depth_g"] > 0.3 and 0.4 < c.evidence["score"] < 1
    (k,), _ = falls.detect(signal((3.0, 1.0), *impact(15.0, 0.004), (3.0, 1.0)), np.zeros(int(6 * FS) + 8))
    assert k.tier == "rejected" and k.evidence["score"] < 0.2


def test_weak_fall_in_noise_is_rejected():
    """The same weak fall while the probe is jostled (noise 0.2 g before the release) is noise, not a possible drop."""
    rng = np.random.default_rng(3)
    held = 1.0 + 0.2 * rng.standard_normal(int(2.0 * FS))
    a = np.concatenate([held, signal((0.12, 0.65), (0.07, 0.55), (0.11, 0.65), *impact(2.5, 0.03), (2.0, 1.0))])
    (c,), _ = falls.detect(a, np.zeros(len(a)))
    assert c.tier == "rejected" and c.rejected in ("a weak fall within the noise", "no fall before the peak")


def test_noisy_pressure_is_not_evidence():
    """A pressure channel that is mostly noise (+-40 kPa, Kiptoo Coast Guard) neither confirms a drop nor puts the
    file up for review with chance rises; a real rise on a quiet channel still does."""
    rng = np.random.default_rng(5)
    a = signal((3.0, 1.0), *impact(8.0, 0.004), (5.0, 1.0))            # a knock, no fall
    candidates, problems = falls.detect(a, 300 + 40 * rng.standard_normal(len(a)))
    assert not problems and all(not c.is_drop for c in candidates)
    quiet = 300 + 0.05 * rng.standard_normal(10 * FS)
    quiet[2 * FS:int(3.2 * FS)] += np.linspace(0, 30, int(1.2 * FS))    # a real 30 kPa rise, no impact
    quiet[int(3.2 * FS):] += 30
    _, problems = falls.detect(signal((10.0, 1.0)), quiet)
    assert len(problems) == 1

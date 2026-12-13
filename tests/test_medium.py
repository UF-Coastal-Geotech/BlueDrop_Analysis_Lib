"""
Air / water classification of the fall and the "auto" drop type.
"""
import glob
import os

import numpy as np
import pytest

import bluedrop as bd
from bluedrop.detection.phases import classify_medium

FS = 2000
REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def fall(*parts):
    """Readings (g): held at 1 g, then (duration s, level g) parts, then the impact."""
    return np.concatenate([np.ones(FS)] + [np.full(int(d * FS), level) for d, level in parts] + [np.full(200, 20.0)])


@pytest.mark.parametrize("parts, medium", [
    ([(0.5, 0.0)], "air"),                          # beach drop
    ([(1.5, 0.6)], "water"),                        # released in the water
    ([(0.4, 0.0), (0.6, 0.5)], "air_then_water"),   # released above the water
])
def test_classify_medium(parts, medium):
    accel = fall(*parts)
    impact = len(accel) - 200
    found, entry, air_fraction = classify_medium(accel, FS - 1, impact)
    assert found == medium
    if medium == "air_then_water":
        assert entry == FS + int(0.4 * FS)


def test_splash_after_water_entry():
    """Noise right after the entry (the old rule needed 10 ms above 0.25 g straight after the last air sample)."""
    accel = fall((0.4, 0.0), (0.6, 0.5))
    accel[FS + 800:FS + 900:7] = 0.05                # splash dips below the air level
    assert classify_medium(accel, FS - 1, len(accel) - 200)[0] == "air_then_water"


def test_auto_drop_type():
    cfg = bd.SurveyConfig(data_dir=".", unit=3, calibration="Texas_2018")
    assert cfg.drop_type == "auto"
    assert cfg.drop_type_for("bLog0001", 1, "air") == ("air", "detected")
    assert cfg.drop_type_for("bLog0001", 1, "air_then_water") == ("water", "detected")
    assert cfg.drop_type_for("bLog0001", 1, None) == ("water", "default")
    cfg.set_drop_type("water", files=["bLog0001"])
    assert cfg.drop_type_for("bLog0001", 1, "air") == ("water", "file override")
    cfg.set_drop_type("air")
    assert cfg.drop_type_for("bLog0002", 1, "water") == ("air", "survey")


BRAZOS = glob.glob(os.path.join(REPO_DIR, "test_data", "PRJ-2661", "Brazos*", "Field*", "Raw*", "Bluedrop", "BD 3*"))


@pytest.mark.skipif(not BRAZOS, reason="PRJ-2661 Brazos data not available")
def test_air_drop_without_pressure_signal_is_processed():
    """bLog04FC is a drop on the bank: no pressure drop, so it used to be left for review."""
    survey = bd.Survey(bd.SurveyConfig(data_dir=BRAZOS[0], unit=3, calibration="Texas_2018"))
    result = survey.process(files=["bLog04FC"]).file("bLog04FC")
    assert result.status == bd.PROCESSED
    drop = result.drops[0]
    assert drop.processed and drop.medium == "air" and drop.drop_type == "air"
